extends Node

## One bounded, latest-wins request slot for diplomacy/conflict reads.
##
## The source owns no camera or playback authority. It accepts one canonical
## scope, one page per family, and one selected lineage detail.

signal state_changed(states: Dictionary)
signal lineage_changed(lineage: Dictionary)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/diplomacy_conflict_models.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const MAX_BODY := 256 * 1024
const MAX_ROWS := 25
const MAX_PAGES := 4
const MAX_LANE_ROWS := 100
const COALESCE_MSEC := 120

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
var _inflight_kind := ""
var _request_meta: Dictionary = {}
var _pending: Dictionary = {}
var _intent: Dictionary = {}
var _coalesce: Timer
var _supported := false
var _enabled := false
var _inspection_present := false
var _debug_present := false
var _states: Dictionary = {}
var _selected_row := ""
var _selected_family := ""
var _lineage: Dictionary = {}
var _lineage_unavailable := 0


func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = 5.0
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
	var changed := run_id != _run_id or epoch != _epoch or credential_generation != _credential_generation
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


func set_credentials(inspection_present: bool, debug_present: bool) -> void:
	var changed := inspection_present != _inspection_present or debug_present != _debug_present
	_inspection_present = inspection_present
	_debug_present = debug_present
	if changed:
		_cancel()
		_generation += 1
		_states.clear()
		_selected_row = ""
		_lineage = {}


func set_families(families: Array) -> void:
	var enabled := {}
	for family in families:
		if str(family) in Models.FAMILIES:
			enabled[str(family)] = true
	for family in _states.keys():
		if not enabled.has(family):
			_states.erase(family)
	if not enabled.has(_selected_family):
		_selected_row = ""
		_selected_family = ""
		_lineage = {}
	state_changed.emit(_states.duplicate(true))


func request_scope(intent: Dictionary, immediate: bool = false) -> void:
	if not _enabled or not _supported:
		return
	if int(intent.get("tick", -1)) < 0:
		return
	var next := _normalize(intent)
	if str(_intent.get("key", "")) != str(next.get("key", "")):
		_states.clear()
		_selected_row = ""
		_lineage = {}
	if immediate:
		_pending = {}
		_generation += 1
		_intent = next
		_cancel()
		_start_next()
		return
	if _inflight != "":
		_pending = next
		_cancel()
		if _coalesce.is_stopped():
			_coalesce.start()
		return
	var since := Time.get_ticks_msec() - int(_request_meta.get("started", 0))
	if since < COALESCE_MSEC:
		_pending = next
		if _coalesce.is_stopped():
			_coalesce.start()
		return
	_intent = next
	_start_next()


func request_lineage(family: String, row_id: String, immediate: bool = true) -> void:
	if not _enabled or not _supported:
		return
	if family not in Models.SELECTABLE or not _states.has(family):
		return
	var state: Dictionary = _states[family]
	if str(state.get("revision", "")) == "":
		return
	_selected_family = family
	_selected_row = row_id
	_lineage = {}
	_generation += 1
	_cancel()
	_inflight_kind = "lineage"
	_inflight = family
	_start_detail(family, row_id, str(state["revision"]), "")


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
	_inflight_kind = "page"
	_inflight = family
	_start_page(family, str(state["revision"]), str(cursor))


func retry() -> void:
	if _intent.is_empty():
		return
	request_scope(_intent, true)


func clear(reason: String = "") -> void:
	_cancel()
	_generation += 1
	_states.clear()
	_selected_row = ""
	_selected_family = ""
	_lineage = {}
	_lineage_unavailable = 0
	_pending = {}
	busy_changed.emit(false)
	state_changed.emit({})
	if reason != "":
		ObserverLog.debug("diplomacy_conflict", "cleared reason=%s" % reason)


func states_snapshot() -> Dictionary:
	return _states.duplicate(true)


func lineage_snapshot() -> Dictionary:
	return _lineage.duplicate(true)


func _normalize(intent: Dictionary) -> Dictionary:
	var tick := int(intent.get("tick", -1))
	var through: Variant = intent.get("through_sequence", null)
	var key := "%s|%s|%s|%s" % [
		str(intent.get("run_id", "")), str(tick),
		"" if through == null else str(through), str(intent.get("layout_id", "")),
	]
	return {
		"run_id": str(intent.get("run_id", _run_id)),
		"tick": tick,
		"through_sequence": through,
		"layout_id": str(intent.get("layout_id", "")),
		"families": intent.get("families", []),
		"key": key,
	}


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
	for family in families:
		if str(family) in Models.FAMILIES and not _states.has(family):
			_inflight_kind = "page"
			_inflight = str(family)
			_start_page(str(family), "", "")
			return
	busy_changed.emit(false)


func _start_page(family: String, revision: String, cursor: String) -> void:
	var query := {
		"family": family,
		"tick": int(_intent.get("tick", 0)),
		"limit": MAX_ROWS,
	}
	if _intent.get("through_sequence", null) != null:
		query["through_sequence"] = int(_intent["through_sequence"])
	if revision != "":
		query["revision"] = revision
	if cursor != "":
		query["cursor"] = cursor
	_request_serial += 1
	_request_meta = {
		"kind": "page", "family": family, "serial": _request_serial,
		"generation": _generation, "started": Time.get_ticks_msec(),
	}
	_dispatch(family, "/v1/simulations/%s/observer/diplomacy-conflict" % str(_intent["run_id"]).uri_encode(), query, _capability(family))


func _start_detail(family: String, row_id: String, revision: String, cursor: String) -> void:
	var query := {
		"tick": int(_intent.get("tick", 0)),
		"revision": revision,
		"limit": MAX_ROWS,
	}
	if _intent.get("through_sequence", null) != null:
		query["through_sequence"] = int(_intent["through_sequence"])
	if cursor != "":
		query["cursor"] = cursor
	_request_serial += 1
	_request_meta = {
		"kind": "lineage", "family": family, "row_id": row_id,
		"serial": _request_serial, "generation": _generation,
		"started": Time.get_ticks_msec(),
	}
	_dispatch(family, "/v1/simulations/%s/observer/diplomacy-conflict/%s/%s/lineage" % [
		str(_intent["run_id"]).uri_encode(), family.uri_encode(), row_id.uri_encode(),
	], query, _capability(family))


func _capability(family: String) -> String:
	return "inspection" if family == "route_blockages" else "debug"


func _dispatch(family: String, path: String, query: Dictionary, capability: String) -> void:
	busy_changed.emit(true)
	var token := ""
	if not _token_resolver.is_null():
		token = str(_token_resolver.call(capability))
	if capability == "inspection" and not _inspection_present:
		token = ""
	if capability == "debug" and (not _debug_present or token.is_empty()):
		ObserverLog.debug(
			"diplomacy_conflict", "restricted family=%s" % family
		)
		_states[family] = _unavailable(family, "restricted")
		state_changed.emit(_states.duplicate(true))
		_finish()
		return
	if not _transport.is_null():
		_transport.call("diplomacy_conflict", path, query, _request_serial)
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
	var err := _http.request(url, headers, HTTPClient.METHOD_GET)
	if err != OK:
		_on_response(0, "", _request_serial)


func deliver(_lane: String, response_code: int, body_text: String, serial: int = -1) -> void:
	_on_response(response_code, body_text, _request_serial if serial < 0 else serial)


func _on_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	ObserverLog.debug(
		"diplomacy_conflict",
		"http_completed result=%s status=%s bytes=%s serial=%s" % [
			result, response_code, body.size(), _request_serial,
		],
	)
	if result != HTTPRequest.RESULT_SUCCESS:
		_on_response(0, "", _request_serial)
		return
	if body.size() > MAX_BODY:
		_on_response(413, "", _request_serial)
		return
	_on_response(response_code, body.get_string_from_utf8(), _request_serial)


func _on_response(response_code: int, body_text: String, serial: int) -> void:
	ObserverLog.debug(
		"diplomacy_conflict",
		"http_response status=%s serial=%s inflight=%s expected=%s" % [
			response_code, serial, _inflight,
			int(_request_meta.get("serial", -1)),
		],
	)
	if serial != int(_request_meta.get("serial", -1)):
		return
	if int(_request_meta.get("generation", -1)) != _generation:
		return
	if _inflight == "":
		return
	var family := _inflight
	var kind := str(_request_meta.get("kind", "page"))
	if response_code != 200:
		_states[family] = _unavailable(family, "http_%s" % str(response_code))
		_finish()
		return
	var parsed_value: Variant = JSON.parse_string(body_text) if _is_json(body_text) else null
	var parsed: Dictionary = parsed_value if typeof(parsed_value) == TYPE_DICTIONARY else {}
	var expected := {
		"run_id": str(_intent.get("run_id", "")),
		"family": family,
		"authority": _authority(family),
		"tick": int(_intent.get("tick", 0)),
		"through_sequence": _intent.get("through_sequence", null),
	}
	var result: Dictionary
	if kind == "lineage":
		expected["row_id"] = str(_request_meta.get("row_id", ""))
		expected["revision"] = str((_states.get(family, {}) as Dictionary).get("revision", ""))
		result = Models.parse_lineage(parsed, expected)
	else:
		var state: Dictionary = _states.get(family, {})
		if str(state.get("revision", "")) != "":
			expected["revision"] = str(state["revision"])
		result = Models.parse_page(parsed, expected)
	if not bool(result.get("ok", false)):
		_state_failed(family, str(result.get("reason_code", "invalid")))
		_finish()
		return
	if kind == "lineage":
		_lineage = result
		_lineage_unavailable = int(result.get("unavailable_link_count", 0))
		lineage_changed.emit(_lineage.duplicate(true))
	else:
		var existing: Array = []
		var pages := 1
		if _states.has(family):
			existing = (_states[family] as Dictionary).get("rows", [])
			pages = int((_states[family] as Dictionary).get("pages", 0)) + 1
		var rows: Array = existing.duplicate()
		for row in result.get("items", []):
			rows.append(row)
		if rows.size() > MAX_LANE_ROWS:
			rows = rows.slice(0, MAX_LANE_ROWS)
		_states[family] = {
			"family": family,
			"rows": rows,
			"revision": result.get("revision", null),
			"cursor": result.get("next_cursor", null),
			"coverage": result.get("coverage", {}),
			"pages": pages,
			"restricted": false,
		}
	_finish()
	state_changed.emit(_states.duplicate(true))


func _finish() -> void:
	_inflight = ""
	_inflight_kind = ""
	_request_meta = {}
	busy_changed.emit(false)
	_start_next()


func _cancel() -> void:
	if _inflight != "" and _http != null:
		_http.cancel_request()
	_inflight = ""
	_inflight_kind = ""
	_request_meta = {}


func _state_failed(family: String, reason: String) -> void:
	ObserverLog.debug("diplomacy_conflict", "state_failed family=%s reason=%s" % [family, reason])
	_states[family] = _unavailable(family, reason)
	state_changed.emit(_states.duplicate(true))


func _unavailable(family: String, reason: String) -> Dictionary:
	return {
		"family": family, "rows": [], "revision": null, "cursor": null,
		"coverage": {"status": "unavailable", "reason": "event_unavailable"},
		"pages": 0, "restricted": reason == "restricted",
		"reason_code": reason,
	}


func _authority(family: String) -> String:
	if family == "route_blockages" or family == "physical_control":
		return "OBJECTIVE"
	if family in ["organized_conflict", "movement_groups", "analytical_society_boundary"]:
		return "ANALYTICAL"
	return "SUBJECTIVE"


func _is_json(text: String) -> bool:
	return text.begins_with("{") and text.ends_with("}")
