extends Node

## Dedicated latest-wins transport for observer-institutions-v1.

signal state_changed(states: Dictionary)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/institutions_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 256 * 1024
const TIMEOUT_SECONDS := 10.0

var _origin := ""
var _token_resolver: Callable
var _transport: Callable
var _run_id := ""
var _epoch := 0
var _credential_generation := 0
var _perspective_generation := 0
var _perspective_active := false
var _generation := 0
var _request_serial := 0
var _requests: Dictionary = {}
var _states: Dictionary = {}
var _supported := false
var _enabled := false
var _debug_present := false
var _retry_counts: Dictionary = {}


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


func set_credentials(debug_present: bool) -> void:
	if debug_present != _debug_present:
		clear("credential_changed")
	_debug_present = debug_present


func set_perspective(active: bool, generation: int) -> void:
	_perspective_generation = generation
	_perspective_active = active
	if active:
		clear("perspective")


func request_page(intent: Dictionary) -> void:
	if not _enabled or not _supported or _perspective_active:
		return
	var family := str(intent.get("family", ""))
	if family not in Models.FAMILIES:
		return
	if not _debug_present:
		_fail(_key(intent), "restricted")
		return
	var next := intent.duplicate(true)
	next["generation"] = _generation
	_start(next)


func request_occurrence(intent: Dictionary) -> void:
	if not _enabled or not _supported or _perspective_active:
		return
	if not _debug_present:
		_fail("occurrence:%s" % str(intent.get("row_id", "")), "restricted")
		return
	var next := intent.duplicate(true)
	next["generation"] = _generation
	next["occurrence"] = true
	_start(next)


func clear(reason: String = "") -> void:
	_generation += 1
	_requests.clear()
	_states.clear()
	busy_changed.emit(false)
	state_changed.emit({})
	if reason != "":
		ObserverLog.debug("institutions", "cleared reason=%s" % reason)


func states_snapshot() -> Dictionary:
	return _states.duplicate(true)


func _start(intent: Dictionary) -> void:
	var key := _key(intent)
	for existing in _requests.keys():
		if str(_requests[existing].get("key", "")) == key:
			_requests.erase(existing)
	_request_serial += 1
	var serial := _request_serial
	_requests[serial] = {
		"key": _key(intent),
		"generation": int(intent.get("generation", _generation)),
		"intent": intent.duplicate(true),
	}
	var query := {
		"boundary": int(intent.get("boundary", 0)),
		"limit": int(intent.get("limit", 25)),
	}
	var revision_value: Variant = intent.get("revision", null)
	if revision_value != null and str(revision_value) != "":
		query["revision"] = str(revision_value)
	var path := "/v1/simulations/%s/observer/institutions" % str(_run_id).uri_encode()
	if bool(intent.get("occurrence", false)):
		path += (
			"/%s/occurrences/%s"
			% [
				str(intent.get("organization_id", "")).uri_encode(),
				str(intent.get("row_id", "")).uri_encode(),
			]
		)
	else:
		query["family"] = str(intent.get("family", ""))
		if intent.get("organization_id", null) != null:
			query["organization_id"] = str(intent["organization_id"])
		if intent.get("lane", null) != null:
			query["lane"] = str(intent["lane"])
		var cursor := str(intent.get("cursor", ""))
		if cursor.length() > 0:
			query["cursor"] = cursor
	_dispatch(path, query, serial)


func _dispatch(path: String, query: Dictionary, serial: int) -> void:
	busy_changed.emit(true)
	(
		ObserverLog
		. debug(
			"institutions",
			(
				"request serial=%s family=%s boundary=%s org=%s revision=%s lane=%s"
				% [
					serial,
					str(query.get("family", "")),
					str(query.get("boundary", "")),
					str(query.get("organization_id", "")),
					str(query.get("revision", "")) != "",
					str(query.get("lane", "")),
				]
			),
		)
	)
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call("debug"))
	if token.is_empty():
		_finish_failed(serial, "restricted")
		return
	if not _transport.is_null():
		_transport.call("institutions", path, query, serial)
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
	var request := HTTPRequest.new()
	request.timeout = TIMEOUT_SECONDS
	request.body_size_limit = MAX_BODY
	request.max_redirects = 0
	add_child(request)
	request.request_completed.connect(
		func(
			result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray
		) -> void:
			request.queue_free()
			_on_completed(result, response_code, body, serial)
	)
	var issued := request.request(url, headers, HTTPClient.METHOD_GET)
	ObserverLog.debug("institutions", "http_issue serial=%s result=%s" % [serial, issued])
	if issued != OK:
		request.queue_free()
		var attempts := int(_retry_counts.get(serial, 0))
		if attempts < 2:
			_retry_counts[serial] = attempts + 1
			get_tree().create_timer(0.05).timeout.connect(
				func() -> void: _issue(url, headers, serial)
			)
		else:
			_retry_counts.erase(serial)
			_on_response(0, "", serial)


func deliver(_lane: String, response_code: int, body_text: String, serial: int = -1) -> void:
	var chosen := serial
	if chosen < 0:
		chosen = _request_serial
	_on_response(response_code, body_text, chosen)


func _on_completed(
	result: int,
	response_code: int,
	body: PackedByteArray,
	serial: int,
) -> void:
	(
		ObserverLog
		. debug(
			"institutions",
			"http_completed serial=%s result=%s status=%s" % [serial, result, response_code],
		)
	)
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
	var intent: Dictionary = request.get("intent", {})
	var key := str(request.get("key", ""))
	if response_code != 200:
		(
			ObserverLog
			. debug(
				"institutions",
				"http_error status=%s body=%s" % [response_code, body_text.substr(0, 200)],
			)
		)
		_fail(key, "http_%s" % str(response_code))
		_finish(serial)
		return
	var parsed_value: Variant = JSON.parse_string(body_text) if _is_json(body_text) else null
	var parsed: Dictionary = parsed_value if typeof(parsed_value) == TYPE_DICTIONARY else {}
	var expected := {
		"run_id": _run_id,
		"boundary": int(intent.get("boundary", 0)),
		"organization_id": intent.get("organization_id", null),
		"row_id": intent.get("row_id", ""),
		"revision": intent.get("revision", null),
	}
	if bool(intent.get("occurrence", false)):
		if expected["revision"] == null:
			expected["revision"] = ""
		var occurrence: Dictionary = Models.parse_occurrence(parsed, expected)
		if not bool(occurrence.get("ok", false)):
			_fail(key, str(occurrence.get("reason_code", "invalid")))
			_finish(serial)
			return
		_states[key] = occurrence["value"]
		_finish(serial)
		state_changed.emit(_states.duplicate(true))
		return
	expected["family"] = str(intent.get("family", ""))
	expected["lane"] = intent.get("lane", null)
	var page: Dictionary = Models.parse_page(parsed, expected)
	if not bool(page.get("ok", false)):
		_fail(key, str(page.get("reason_code", "invalid")))
		_finish(serial)
		return
	_states[key] = page["value"]
	_finish(serial)
	state_changed.emit(_states.duplicate(true))


func _finish(serial: int) -> void:
	_requests.erase(serial)
	busy_changed.emit(not _requests.is_empty())


func _finish_failed(serial: int, reason: String) -> void:
	var request: Dictionary = _requests.get(serial, {})
	_fail(str(request.get("key", "")), reason)
	_finish(serial)


func _fail(key: String, reason: String) -> void:
	_states[key] = {
		"availability": "unavailable",
		"reason_code": reason,
		"rows": [],
		"next_cursor": null,
		"restricted": reason == "restricted",
	}
	state_changed.emit(_states.duplicate(true))


static func _key(intent: Dictionary) -> String:
	if bool(intent.get("occurrence", false)):
		return "occurrence:%s" % str(intent.get("row_id", ""))
	var family := str(intent.get("family", ""))
	var lane_value: Variant = intent.get("lane", "")
	var lane := "" if lane_value == null else str(lane_value)
	return "%s|%s" % [family, lane]


static func _is_json(text: String) -> bool:
	return text.begins_with("{") and text.ends_with("}")
