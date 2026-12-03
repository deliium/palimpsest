extends Node

## One bounded, latest-wins request slot for observer-economy-v1 reads.
##
## Research reads only. Objective infrastructure/trade/route lanes stay on the
## existing V4 and legacy transports. The source owns no camera or playback
## authority; scope changes only replace read state.

signal state_changed(states: Dictionary)
signal catalog_changed(catalog: Dictionary)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/economy_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 256 * 1024
const MAX_PAGES := 4
const COALESCE_MSEC := 250
const TIMEOUT_SECONDS := 10.0
const FILTERABLE := ["resource-flows", "supply-dependencies", "production-chains"]

var _http: HTTPRequest
var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _generation := 0
var _request_serial := 0
var _inflight := ""
var _request_meta: Dictionary = {}
var _pending: Dictionary = {}
var _intent: Dictionary = {}
var _coalesce: Timer
var _supported := false
var _enabled := false
var _debug_present := false
var _states: Dictionary = {}
var _catalog: Dictionary = {}


func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = TIMEOUT_SECONDS
	_http.body_size_limit = MAX_BODY
	_http.max_redirects = 0
	add_child(_http)
	_http.request_completed.connect(_on_completed)
	_coalesce = Timer.new()
	_coalesce.one_shot = true
	_coalesce.wait_time = COALESCE_MSEC / 1000.0
	add_child(_coalesce)
	_coalesce.timeout.connect(_start_pending)


func configure(origin: String, token_resolver: Callable) -> void:
	_origin = origin.strip_edges().trim_suffix("/")
	_token_resolver = token_resolver


func set_transport(callable: Callable) -> void:
	_transport = callable


func set_context(run_id: String, epoch: int, credential_generation: int) -> void:
	var changed := (
		run_id != _run_id
		or epoch != _epoch
		or credential_generation != _credential_generation
	)
	if changed:
		clear("source_changed" if run_id != _run_id or epoch != _epoch else "credential_changed")
	_run_id = run_id
	_epoch = epoch
	_credential_generation = credential_generation


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear("unsupported")


func set_enabled(enabled: bool) -> void:
	if enabled == _enabled:
		return
	_enabled = enabled
	if not enabled:
		clear("closed")


func set_credentials(debug_present: bool) -> void:
	if debug_present == _debug_present:
		return
	_debug_present = debug_present
	clear("credential_changed")


func set_families(families: Array) -> void:
	var enabled := {}
	for family in families:
		if str(family) in Models.FAMILIES and str(family) != "catalog":
			enabled[str(family)] = true
	for family in _states.keys():
		if not enabled.has(family):
			_states.erase(family)
	var need_catalog := _needs_catalog(enabled)
	if need_catalog != not _catalog.is_empty():
		_catalog = {}
		catalog_changed.emit({})
	state_changed.emit(_states.duplicate(true))


func set_scope(scope: Dictionary) -> void:
	if _intent.get("scope", {}) == scope:
		return
	_intent["scope"] = scope.duplicate(true)
	_intent["key"] = _scope_key(scope)
	_states.clear()
	_catalog = {}
	state_changed.emit({})
	catalog_changed.emit({})


func request_scope(scope: Dictionary, families: Array, immediate: bool = false) -> void:
	if not _enabled or not _supported:
		return
	if int(scope.get("tick", -1)) < 0:
		return
	var next := {
		"scope": scope.duplicate(true),
		"families": _valid_families(families),
		"key": _scope_key(scope),
	}
	if str(_intent.get("key", "")) != str(next["key"]):
		_states.clear()
		_catalog = {}
		state_changed.emit({})
		catalog_changed.emit({})
	_intent = next
	if immediate:
		_pending = {}
		_generation += 1
		_cancel()
		_start_next()
		return
	if _inflight != "":
		_pending = next
		_cancel()
		if _coalesce.is_stopped():
			_coalesce.start()
		return
	_start_next()


func load_more(family: String) -> void:
	if not _states.has(family):
		return
	var state: Dictionary = _states[family]
	var cursor: Variant = state.get("cursor", null)
	if cursor == null or str(cursor).is_empty():
		return
	if int(state.get("pages", 0)) >= MAX_PAGES:
		return
	_generation += 1
	_cancel()
	_inflight = family
	_start_page(family, str(state["revision"]), str(cursor))


func retry() -> void:
	if _intent.is_empty():
		return
	request_scope(_intent.get("scope", {}), _intent.get("families", []), true)


func clear(reason: String = "") -> void:
	_cancel()
	_generation += 1
	_states.clear()
	_catalog = {}
	_pending = {}
	busy_changed.emit(false)
	state_changed.emit({})
	catalog_changed.emit({})
	if reason != "":
		ObserverLog.debug("economy", "cleared reason=%s" % reason)


func states_snapshot() -> Dictionary:
	return _states.duplicate(true)


func catalog_snapshot() -> Dictionary:
	return _catalog.duplicate(true)


func _valid_families(families: Array) -> Array:
	var ordered: Array = []
	for family in families:
		var token := str(family)
		if token in Models.FAMILIES and token != "catalog" and token not in ordered:
			ordered.append(token)
	return ordered


func _needs_catalog(families: Dictionary) -> bool:
	for family in FILTERABLE:
		if families.has(family):
			return true
	return false


func _scope_key(scope: Dictionary) -> String:
	return "%s|%s|%s|%s|%s|%s" % [
		_run_id,
		str(scope.get("tick", -1)),
		str(scope.get("publication_cutoff", -1)),
		str(scope.get("window_index", -1)),
		str(scope.get("selector", "")),
		str(scope.get("epoch", "")),
	]


func _start_pending() -> void:
	if _pending.is_empty():
		return
	_intent = _pending
	_pending = {}
	_start_next()


func _start_next() -> void:
	if not _enabled or not _supported or _intent.is_empty() or _inflight != "":
		return
	var families: Array = _intent.get("families", [])
	var need_catalog := false
	for family in families:
		if str(family) in FILTERABLE:
			need_catalog = true
			break
	if need_catalog and _catalog.is_empty():
		_inflight = "catalog"
		_start_page("catalog", "", "")
		return
	for family in families:
		if not _states.has(family):
			_inflight = str(family)
			_start_page(str(family), "", "")
			return
	busy_changed.emit(false)


func _start_page(family: String, revision: String, cursor: String) -> void:
	var scope: Dictionary = _intent.get("scope", {})
	var query := {
		"tick": int(scope.get("tick", 0)),
		"publication_cutoff": int(scope.get("publication_cutoff", 0)),
		"window_index": int(scope.get("window_index", 0)),
	}
	var selector: Variant = scope.get("selector", null)
	if selector != null and str(selector) != "":
		query["selector"] = str(selector)
	if revision != "":
		query["revision"] = revision
	if cursor != "":
		query["cursor"] = cursor
	_request_serial += 1
	_request_meta = {
		"family": family, "serial": _request_serial,
		"generation": _generation, "started": Time.get_ticks_msec(),
	}
	var path := "/v1/simulations/%s/observer/economy/%s" % [
		str(_run_id).uri_encode(), family.uri_encode(),
	]
	_dispatch(path, query)


func _dispatch(path: String, query: Dictionary) -> void:
	busy_changed.emit(true)
	if not _debug_present:
		_state_failed(str(_request_meta.get("family", "")), "restricted")
		_finish()
		return
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call("debug"))
	if token.is_empty():
		_state_failed(str(_request_meta.get("family", "")), "restricted")
		_finish()
		return
	if not _transport.is_null():
		_transport.call("economy", path, query, _request_serial)
		return
	if _origin.is_empty():
		_on_response(0, "", _request_serial)
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_on_response(0, "", _request_serial)
		return
	var headers := HttpClient.build_headers(token)
	call_deferred("_issue_request", str(built["url"]), headers)


func _issue_request(url: String, headers: PackedStringArray) -> void:
	if _http.request(url, headers, HTTPClient.METHOD_GET) != OK:
		_on_response(0, "", _request_serial)


func deliver(_lane: String, response_code: int, body_text: String, serial: int = -1) -> void:
	_on_response(response_code, body_text, _request_serial if serial < 0 else serial)


func _on_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result != HTTPRequest.RESULT_SUCCESS:
		_on_response(0, "", _request_serial)
		return
	if body.size() > MAX_BODY:
		_on_response(413, "", _request_serial)
		return
	_on_response(response_code, body.get_string_from_utf8(), _request_serial)


func _on_response(response_code: int, body_text: String, serial: int) -> void:
	if serial != int(_request_meta.get("serial", -1)):
		return
	if int(_request_meta.get("generation", -1)) != _generation:
		return
	var family := _inflight
	if family == "":
		return
	if response_code != 200:
		_state_failed(family, "http_%s" % str(response_code))
		_finish()
		return
	var parsed_value: Variant = JSON.parse_string(body_text) if _is_json(body_text) else null
	var parsed: Dictionary = parsed_value if typeof(parsed_value) == TYPE_DICTIONARY else {}
	var scope: Dictionary = _intent.get("scope", {})
	var expected := {
		"run_id": _run_id,
		"family": family,
		"authority": _authority(family),
		"tick": int(scope.get("tick", 0)),
		"cutoff": int(scope.get("publication_cutoff", 0)),
		"window_index": scope.get("window_index", null),
		"selector": scope.get("selector", null),
	}
	if _states.has(family) and str((_states[family] as Dictionary).get("revision", "")) != "":
		expected["revision"] = str((_states[family] as Dictionary)["revision"])
	var result: Dictionary = (
		Models.parse_catalog(parsed, expected)
		if family == "catalog"
		else Models.parse_page(parsed, expected)
	)
	if not bool(result.get("ok", false)):
		_state_failed(family, str(result.get("reason_code", "invalid")))
		_finish()
		return
	var value: Dictionary = result["value"]
	if family == "catalog":
		_catalog = {
			"family": "catalog",
			"selectors": value.get("selectors", []),
			"revision": value.get("revision", null),
			"coverage": value.get("coverage", ""),
			"restricted": false,
		}
		catalog_changed.emit(_catalog.duplicate(true))
	else:
		var existing: Array = []
		var pages := 1
		if _states.has(family):
			existing = (_states[family] as Dictionary).get("rows", [])
			pages = int((_states[family] as Dictionary).get("pages", 0)) + 1
		var rows: Array = existing.duplicate()
		for row in value.get("rows", []):
			rows.append(row)
		_states[family] = {
			"family": family,
			"rows": rows,
			"revision": value.get("revision", null),
			"cursor": value.get("next_cursor", null),
			"coverage": value.get("coverage", ""),
			"reason": value.get("reason", ""),
			"pages": pages,
			"restricted": false,
		}
	_finish()
	state_changed.emit(_states.duplicate(true))


func _finish() -> void:
	_inflight = ""
	_request_meta = {}
	busy_changed.emit(false)
	_start_next()


func _cancel() -> void:
	if _inflight != "" and _http != null:
		_http.cancel_request()
	_inflight = ""
	_request_meta = {}


func _state_failed(family: String, reason: String) -> void:
	_states[family] = {
		"family": family, "rows": [], "revision": null, "cursor": null,
		"coverage": "unavailable", "reason": "event_unavailable",
		"pages": 0, "restricted": reason == "restricted",
		"reason_code": reason,
	}
	state_changed.emit(_states.duplicate(true))


func _authority(family: String) -> String:
	return "subjective" if family == "credit-debt" else "analytical"


func _is_json(text: String) -> bool:
	return text.begins_with("{") and text.ends_with("}")
