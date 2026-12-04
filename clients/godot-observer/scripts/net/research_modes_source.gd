extends Node

## Dedicated, latest-wins transport for observer-research-modes-v1.
##
## The source is default closed, owns one active request and never falls back
## across capabilities or perspectives. A perspective transition clears state
## synchronously before any privileged response can be admitted.

signal state_changed(states: Dictionary)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/research_modes_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 256 * 1024
const MAX_PAGES := 4
const TIMEOUT_SECONDS := 10.0
const ECOLOGY := ["ecology_changes", "ecology_disasters"]

var _http: HTTPRequest
var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _perspective_generation := 0
var _perspective_active := false
var _mode := ""
var _generation := 0
var _request_serial := 0
var _requests: Dictionary = {}
var _intents: Dictionary = {}
var _supported := false
var _enabled := false
var _debug_present := false
var _inspection_present := false
var _states: Dictionary = {}


func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = TIMEOUT_SECONDS
	_http.body_size_limit = MAX_BODY
	_http.max_redirects = 0
	add_child(_http)
	_http.request_completed.connect(_on_completed)


func configure(origin: String, token_resolver: Callable) -> void:
	_origin = origin.strip_edges().trim_suffix("/")
	_token_resolver = token_resolver


func set_transport(callable: Callable) -> void:
	_transport = callable


func set_context(run_id: String, epoch: int, credential_generation: int) -> void:
	if run_id != _run_id or epoch != _epoch or credential_generation != _credential_generation:
		clear("context_changed")
	_run_id = run_id
	_epoch = epoch
	_credential_generation = credential_generation


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear("unsupported")


func set_enabled(enabled: bool) -> void:
	_enabled = enabled
	if not enabled:
		clear("closed")


func set_credentials(debug_present: bool, inspection_present: bool) -> void:
	if debug_present != _debug_present or inspection_present != _inspection_present:
		clear("credential_changed")
	_debug_present = debug_present
	_inspection_present = inspection_present


func set_perspective(active: bool, generation: int) -> void:
	_perspective_generation = generation
	_perspective_active = active
	if active:
		clear("perspective")


func set_mode(mode: String) -> void:
	if mode == _mode:
		return
	_mode = mode
	clear("mode_changed")


func request_scope(intent: Dictionary, immediate: bool = false) -> void:
	if not _enabled or not _supported or _mode == "":
		return
	var family := str(intent.get("family", ""))
	if family not in Models.FAMILIES or family not in Models.FAMILY_ROW_KIND:
		return
	if int(intent.get("boundary", -1)) < 0:
		return
	var next := intent.duplicate(true)
	next["generation"] = _generation
	_intents[family] = next.duplicate(true)
	_cancel_family(family)
	_start(next)


func request_more(family: String) -> void:
	if not _states.has(family):
		return
	var state: Dictionary = _states[family]
	var key: Variant = state.get("next_after_key", null)
	if key == null or int(state.get("pages", 0)) >= MAX_PAGES:
		return
	var intent: Dictionary = (_intents.get(family, {}) as Dictionary).duplicate(true)
	if intent.is_empty():
		return
	intent["family"] = family
	intent["after_key"] = str(key)
	intent["revision"] = str(state.get("revision", ""))
	_cancel_family(family)
	_start(intent)


func clear(reason: String = "") -> void:
	_generation += 1
	_cancel()
	_states.clear()
	_intents.clear()
	busy_changed.emit(false)
	state_changed.emit({})
	if reason != "":
		ObserverLog.debug("research_modes", "cleared reason=%s" % reason)


func states_snapshot() -> Dictionary:
	return _states.duplicate(true)


func _start(intent: Dictionary) -> void:
	var family := str(intent.get("family", ""))
	if not _allowed(family):
		_fail(family, "restricted")
		return
	_request_serial += 1
	var serial := _request_serial
	_requests[serial] = {
		"family": family,
		"generation": int(intent.get("generation", _generation)),
		"intent": intent.duplicate(true),
	}
	var query := {
		"family": family,
		"boundary": int(intent.get("boundary", 0)),
		"limit": int(intent.get("limit", 25)),
	}
	if family in Models.HISTORY_FAMILIES and intent.get("window_start", null) != null:
		query["window_start"] = int(intent["window_start"])
	var after_key := str(intent.get("after_key", ""))
	if after_key.length() > 0:
		query["after_key"] = after_key
		query["revision"] = str(intent.get("revision", ""))
	_dispatch(query, serial)


func _dispatch(query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	var request: Dictionary = _requests.get(serial, {})
	var family := str(request.get("family", ""))
	var capability := "inspection" if family in ECOLOGY else "debug"
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call(capability))
	if token.is_empty():
		_fail(family, "restricted")
		_finish(serial)
		return
	var path := "/v1/simulations/%s/observer/research-modes" % str(_run_id).uri_encode()
	if not _transport.is_null():
		_transport.call("research_modes", path, query, serial)
		return
	if _origin.is_empty():
		_on_response(0, "", serial)
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_on_response(0, "", serial)
		return
	var headers := HttpClient.build_headers(token)
	call_deferred("_issue", str(built["url"]), headers, serial)


func _issue(url: String, headers: PackedStringArray, serial: int) -> void:
	if _http.request(url, headers, HTTPClient.METHOD_GET) != OK:
		_on_response(0, "", serial)


func deliver(_lane: String, response_code: int, body_text: String, serial: int = -1) -> void:
	var chosen := serial
	if chosen < 0:
		chosen = _request_serial
	_on_response(response_code, body_text, chosen)


func _on_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	var serial := _request_serial
	if result != HTTPRequest.RESULT_SUCCESS:
		_on_response(0, "", serial)
		return
	if body.size() > MAX_BODY:
		_on_response(413, "", serial)
		return
	_on_response(response_code, body.get_string_from_utf8(), serial)


func _on_response(response_code: int, body_text: String, serial: int) -> void:
	var request: Dictionary = _requests.get(serial, {})
	if request.is_empty():
		return
	if int(request.get("generation", -1)) != _generation:
		_finish(serial)
		return
	var family := str(request.get("family", ""))
	if family == "":
		_finish(serial)
		return
	if response_code != 200:
		_fail(family, "http_%s" % str(response_code))
		_finish(serial)
		return
	var parsed_value: Variant = JSON.parse_string(body_text) if _is_json(body_text) else null
	var parsed: Dictionary = parsed_value if typeof(parsed_value) == TYPE_DICTIONARY else {}
	var intent: Dictionary = request.get("intent", {})
	var expected := {
		"run_id": _run_id,
		"family": family,
		"boundary": int(intent.get("boundary", 0)),
		"window_start": intent.get("window_start", null),
		"evidence_class": _evidence_class(family),
	}
	if _states.has(family) and str((_states[family] as Dictionary).get("revision", "")) != "":
		expected["revision"] = str((_states[family] as Dictionary)["revision"])
	var result: Dictionary = Models.parse_page(parsed, expected)
	if not bool(result.get("ok", false)):
		_fail(family, str(result.get("reason_code", "invalid")))
		_finish(serial)
		return
	var value: Dictionary = result["value"]
	var rows: Array = []
	var pages := 1
	if _states.has(family):
		rows = (_states[family] as Dictionary).get("rows", []).duplicate()
		pages = int((_states[family] as Dictionary).get("pages", 0)) + 1
	for row in value.get("rows", []):
		rows.append(row)
	_states[family] = {
		"family": family,
		"boundary": value["boundary"],
		"window_start": value["window_start"],
		"evidence_class": value["evidence_class"],
		"availability": value["availability"],
		"reason": value["reason"],
		"revision": value["revision"],
		"publication_id": value["publication_id"],
		"rows": rows,
		"next_after_key": value["next_after_key"],
		"pages": pages,
	}
	_finish(serial)
	state_changed.emit(_states.duplicate(true))


func _finish(serial: int) -> void:
	_requests.erase(serial)
	busy_changed.emit(not _requests.is_empty())


func _cancel() -> void:
	_requests.clear()


func _cancel_family(family: String) -> void:
	for serial in _requests.keys():
		var request: Dictionary = _requests[serial]
		if str(request.get("family", "")) == family:
			_requests.erase(serial)


func _fail(family: String, reason: String) -> void:
	_states[family] = {
		"family": family, "rows": [], "revision": null,
		"next_after_key": null, "availability": "unavailable",
		"reason": reason, "pages": 0, "restricted": reason == "restricted",
	}
	state_changed.emit(_states.duplicate(true))


func _allowed(family: String) -> bool:
	if _perspective_active:
		return false
	if family in ECOLOGY:
		return _inspection_present
	return _debug_present


func _evidence_class(family: String) -> String:
	if family in ECOLOGY:
		return "objective"
	if family in ["epidemic_infections", "epidemic_symptoms", "epidemic_spread"]:
		return "restricted_objective"
	if family in ["science_diffusion", "science_theories"]:
		return "analytical"
	return "subjective_evidence"


func _is_json(text: String) -> bool:
	return text.begins_with("{") and text.ends_with("}")
