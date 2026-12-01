extends Node

## Single bounded read source for the multiscale evidence lanes.
##
## The source owns one HTTPRequest, never stages playback and never changes the
## accepted cursor. A scope intent names the lens and exact scope; lanes run in
## a fixed order and the newest intent replaces the remaining queue.

signal lane_changed(lane: String, state: Dictionary)
signal scope_started(intent: Dictionary)
signal busy_changed(busy: bool)

const Models := preload("res://scripts/protocol/multiscale_models.gd")
const Civ := preload("res://scripts/protocol/civilization.gd")
const HttpClient := preload("res://scripts/net/http_client.gd")
const ObserverLog := preload("res://scripts/log.gd")

const LANE_EVENTS := "events"
const LANE_SETTLEMENTS := "settlements"
const LANE_INSTITUTIONS := "institutions"
const LANE_TRADE := "trade"
const LANE_ORGANIZATIONS := "organizations"
const LANE_MACRO := "macro_society"
const LANE_CLAIMS := "claims"
const MAX_LANES := 8
const MAX_BODY := 1024 * 1024
const COALESCE_MSEC := 250
const MAX_EVENT_PAGES := 4

var lanes: Dictionary = {}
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
var _queue: Array = []
var _intent: Dictionary = {}
var _pending_intent: Dictionary = {}
var _coalesce: Timer
var _last_start_msec := 0
var _research := false
var _claims := false
var _v4_supported := false
var _inspection_present := false
var _debug_present := false
var _event_rows: Array = []
var _event_pages := 0
var _event_scan: Variant = null
var _event_window: Dictionary = {}
var _event_intervals: Array = []
var _event_interval_index := 0
var _event_partial_reason := ""
var _claims_summary: Dictionary = {}
var _claims_rows: Array = []
var _claims_pages := 0
var _claims_cursor: Variant = null
var _claims_recheck := false
var _claims_expected: Dictionary = {}
var _v4_revision: Dictionary = {}
var _v4_after_key: Dictionary = {}
var _v4_pages: Dictionary = {}
var _v4_rows: Dictionary = {}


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
	var changed := (
		run_id != _run_id
		or epoch != _epoch
		or credential_generation != _credential_generation
	)
	if changed:
		var reason := "source_changed" if run_id != _run_id or epoch != _epoch else "credential_changed"
		clear(reason)
	_run_id = run_id
	_epoch = epoch
	_credential_generation = credential_generation


func set_credentials(inspection_present: bool, debug_present: bool) -> void:
	var changed := inspection_present != _inspection_present or debug_present != _debug_present
	_inspection_present = inspection_present
	_debug_present = debug_present
	if not changed:
		return
	_cancel_live_request()
	_generation += 1
	_queue.clear()
	_pending_intent = {}
	if not inspection_present:
		clear("credentials")
		return
	_clear_lanes([LANE_SETTLEMENTS, LANE_INSTITUTIONS, LANE_TRADE, LANE_ORGANIZATIONS, LANE_MACRO, LANE_CLAIMS])
	_claims_summary = {}
	_claims_rows = []
	_claims_pages = 0
	_claims_cursor = null
	_claims_recheck = false
	_claims_expected = {}
	_v4_revision = {}
	_v4_after_key = {}
	_v4_pages = {}
	_v4_rows = {}


func set_capabilities(v4_supported: bool) -> void:
	_v4_supported = v4_supported


func set_research(enabled: bool) -> void:
	if enabled == _research:
		return
	_research = enabled
	if not enabled:
		if _inflight != "" and _inflight != LANE_EVENTS:
			_cancel_live_request()
			_generation += 1
		_clear_lanes([LANE_SETTLEMENTS, LANE_INSTITUTIONS, LANE_TRADE, LANE_ORGANIZATIONS, LANE_MACRO, LANE_CLAIMS])
		_claims_summary = {}


func set_claims(enabled: bool) -> void:
	if enabled == _claims:
		return
	_claims = enabled
	if not enabled:
		if _inflight == LANE_CLAIMS:
			_cancel_live_request()
			_generation += 1
		_clear_lanes([LANE_CLAIMS])
		_claims_summary = {}


func lanes_snapshot() -> Dictionary:
	var result := {}
	for lane in lanes.keys():
		var state: Dictionary = lanes[lane]
		result[lane] = state.duplicate(true)
	return result


func request_scope(intent: Dictionary, immediate: bool = false) -> void:
	if int(intent.get("tick", -1)) < 0:
		return
	var next := _normalize_intent(intent)
	if _intent.get("key", "") != next["key"]:
		_event_rows = []
		_event_pages = 0
		_event_scan = null
		_event_window = Models.event_window(int(next["tick"]), next["through_sequence"])
		_event_intervals = Models.event_intervals(_event_window, str(next.get("lens", "")))
		_event_interval_index = 0
		_event_partial_reason = ""
		_claims_rows = []
		_claims_pages = 0
		_claims_summary = {}
		_claims_cursor = null
		_claims_recheck = false
		_claims_expected = {}
		_v4_revision = {}
		_v4_after_key = {}
		_v4_pages = {}
		_v4_rows = {}
		for lane in lanes.keys():
			lanes.erase(lane)
	if immediate:
		_pending_intent = {}
		_generation += 1
		_intent = next
		_queue = _lane_order(next)
		_cancel_live_request()
		_scope_changed()
		_start_next()
		return
	if _inflight != "":
		# A newer accepted cursor supersedes the whole remaining lane queue.
		_pending_intent = next
		_cancel_live_request()
		if _coalesce.is_stopped():
			_coalesce.start()
		return
	var since := Time.get_ticks_msec() - _last_start_msec
	if since < COALESCE_MSEC:
		_pending_intent = next
		if _coalesce.is_stopped():
			_coalesce.start()
		return
	_intent = next
	_queue = _lane_order(next)
	_scope_changed()
	_start_next()


func _cancel_live_request() -> void:
	if _inflight == "":
		return
	_inflight = ""
	_request_meta = {}
	if _http != null:
		_http.cancel_request()
	busy_changed.emit(false)
	ObserverLog.debug("acceptance", "multiscale_inflight count=0 queued=0 lens=source_cancelled")


func clear(reason: String = "") -> void:
	_cancel_live_request()
	_generation += 1
	_intent = {}
	_pending_intent = {}
	_queue.clear()
	_inflight = ""
	_request_meta = {}
	lanes.clear()
	_event_rows = []
	_event_pages = 0
	_event_scan = null
	_event_window = {}
	_event_intervals = []
	_event_interval_index = 0
	_event_partial_reason = ""
	_claims_summary = {}
	_claims_rows = []
	_claims_pages = 0
	_claims_cursor = null
	_claims_recheck = false
	_claims_expected = {}
	_v4_revision = {}
	_v4_after_key = {}
	_v4_pages = {}
	_v4_rows = {}
	busy_changed.emit(false)
	ObserverLog.debug("multiscale", "source_cleared reason=%s" % reason)


func retry() -> void:
	if _intent.is_empty():
		return
	_generation += 1
	_queue = _lane_order(_intent)
	_start_next()


func deliver(lane: String, response_code: int, body_text: String, serial: int = -1) -> void:
	if serial < 0:
		serial = int(_request_meta.get("serial", -1))
	_on_response(lane, response_code, body_text, serial)


func _normalize_intent(intent: Dictionary) -> Dictionary:
	var scope: Dictionary = intent.get("scope", {})
	var anchors: Dictionary = scope.get("anchors", {})
	var normalized := {
		"run_id": str(intent.get("run_id", _run_id)),
		"tick": int(intent.get("tick", -1)),
		"through_sequence": intent.get("through_sequence", null),
		"lens": str(intent.get("lens", "location")),
		"scope_kind": str(scope.get("scope_kind", "")),
		"scope_id": str(scope.get("scope_id", "")),
		"entity_id": str(anchors.get("entity_id", "")),
		"agent_id": str(anchors.get("agent_id", "")),
		"location_id": str(anchors.get("location_id", "")),
		"region_id": anchors.get("region_id", null),
		"settlement_candidate_id": str(anchors.get("settlement_candidate_id", "")),
		"institution_owner_id": str(intent.get("institution_owner_id", "")),
		"layout_id": str(intent.get("layout_id", "")),
		"research": _research,
		"claims": _claims,
		"world": intent.get("world", null),
	}
	normalized["key"] = "%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s" % [
		normalized["run_id"],
		normalized["tick"],
		str(normalized["through_sequence"]),
		normalized["lens"],
		normalized["scope_kind"],
		normalized["scope_id"],
		str(normalized["location_id"]),
		str(normalized["institution_owner_id"]),
		str(normalized["layout_id"]),
		str(normalized["research"]),
		str(normalized["claims"]),
	]
	return normalized


func _lane_order(intent: Dictionary) -> Array:
	var order: Array = [LANE_EVENTS]
	var lens := str(intent.get("lens", ""))
	if not _research or not _debug_present:
		return order
	if lens == "settlement":
		order.append(LANE_SETTLEMENTS)
		order.append(LANE_INSTITUTIONS)
	elif lens in ["region", "world"]:
		if _v4_supported:
			order.append(LANE_TRADE)
			order.append(LANE_ORGANIZATIONS)
			order.append(LANE_MACRO)
	elif lens == "location":
		order.append(LANE_INSTITUTIONS)
	if (
		_claims
		and lens in ["region", "world"]
		and intent.get("through_sequence", null) == null
		and LANE_CLAIMS not in order
	):
		order.append(LANE_CLAIMS)
	return order


func _scope_changed() -> void:
	scope_started.emit({
		"run_id": _intent.get("run_id", ""),
		"tick": _intent.get("tick", -1),
		"through_sequence": _intent.get("through_sequence", null),
		"lens": _intent.get("lens", ""),
		"scope_kind": _intent.get("scope_kind", ""),
		"lanes": _queue.duplicate(),
	})


func _start_pending() -> void:
	if _pending_intent.is_empty() or _inflight != "":
		return
	_intent = _pending_intent
	_pending_intent = {}
	_queue = _lane_order(_intent)
	_scope_changed()
	_start_next()


func _start_next() -> void:
	if _inflight != "":
		return
	if not _pending_intent.is_empty():
		_intent = _pending_intent
		_pending_intent = {}
		_queue = _lane_order(_intent)
		_scope_changed()
	if _queue.is_empty():
		busy_changed.emit(false)
		if not _pending_intent.is_empty():
			_start_pending()
		return
	var lane: String = str(_queue.pop_front())
	if lane != LANE_EVENTS and (not _research or not _debug_present):
		_set_lane(lane, _unavailable(lane, "restricted", _evidence_for(lane)))
		_start_next()
		return
	if lane == LANE_CLAIMS and not _claims:
		_set_lane(lane, _unavailable(lane, "restricted", "ANALYTICAL"))
		_start_next()
		return
	if lane in [LANE_SETTLEMENTS, LANE_INSTITUTIONS] and _intent.get("through_sequence", null) != null:
		_set_lane(lane, _unavailable(lane, "finalized_boundary_required", _evidence_for(lane)))
		_start_next()
		return
	if lane == LANE_CLAIMS and _intent.get("through_sequence", null) != null:
		_set_lane(lane, _unavailable(lane, "finalized_boundary_required", "ANALYTICAL"))
		_start_next()
		return
	if lane == LANE_EVENTS and int(_intent.get("tick", -1)) == 0 and _intent.get("through_sequence", null) == null:
		_set_lane(lane, _page_state(lane, "OBJECTIVE", {
			"events": [],
			"window": Models.event_window(0, null),
			"history": "complete",
			"exhausted": true,
			"coverage": {"state": "available", "reason": null},
		}))
		_start_next()
		return
	_start_lane(lane)


func _current_event_interval() -> Dictionary:
	while _event_interval_index < _event_intervals.size():
		var interval: Dictionary = _event_intervals[_event_interval_index]
		if not bool(interval.get("done", false)):
			if not interval.has("pages"):
				interval["pages"] = 0
			if not interval.has("cursor"):
				interval["cursor"] = null
			if not interval.has("complete"):
				interval["complete"] = false
			return interval
		_event_interval_index += 1
	return {}


func _start_lane(lane: String) -> void:
	if _origin.is_empty():
		_set_lane(lane, _unavailable(lane, "origin_missing", _evidence_for(lane)))
		_start_next()
		return
	var query := {}
	var path := ""
	match lane:
		LANE_EVENTS:
			path = "/v1/simulations/%s/observer/events" % str(_intent["run_id"]).uri_encode()
			var interval := _current_event_interval()
			if interval.is_empty():
				var all_complete := true
				for item in _event_intervals:
					if not bool(item.get("complete", false)):
						all_complete = false
						break
				_finish_events("complete" if all_complete else "partial", "" if all_complete else "event_page_cap")
				_start_next()
				return
			query = Models.event_query(interval, {
				"agent_id": _intent.get("entity_id", "") if _intent.get("lens", "") == "agent" else "",
				"location_id": _intent.get("location_id", "") if _intent.get("lens", "") in ["location", "settlement"] else "",
			})
			if str(_intent.get("layout_id", "")) != "":
				query["layout_id"] = str(_intent.get("layout_id", ""))
			var interval_cursor: Variant = interval.get("cursor", null)
			if interval_cursor != null:
				query["after_tick"] = int(interval_cursor.get("after_tick", 0))
				query["after_sequence"] = int(interval_cursor.get("after_sequence", 0))
		LANE_SETTLEMENTS, LANE_INSTITUTIONS:
			path = "/v1/simulations/%s/observer/civilization/overlays" % str(_intent["run_id"]).uri_encode()
			var owner_id := str(_intent.get("institution_owner_id", "")) if lane == LANE_INSTITUTIONS else ""
			query = {
				"tick": int(_intent["tick"]),
				"layer": "settlements" if lane == LANE_SETTLEMENTS else "institutions",
				"evidence_class": "SUBJECTIVE" if owner_id != "" else "ANALYTICAL",
				"limit": Models.PAGE_LIMIT,
			}
			if lane == LANE_SETTLEMENTS or lane == LANE_INSTITUTIONS:
				query["location_id"] = str(_intent.get("location_id", ""))
			if owner_id != "":
				query["owner_id"] = owner_id
		LANE_TRADE, LANE_ORGANIZATIONS, LANE_MACRO:
			path = "/v1/simulations/%s/observer/representations/ANALYTICAL/%s" % [
				str(_intent["run_id"]).uri_encode(), _family_for(lane),
			]
			query = {"tick": int(_intent["tick"]), "limit": Models.PAGE_LIMIT}
			if _intent.get("through_sequence", null) != null:
				query["through_sequence"] = int(_intent["through_sequence"])
			if _v4_revision.has(lane):
				query["revision"] = str(_v4_revision[lane])
			if _v4_after_key.has(lane):
				query["after_key"] = str(_v4_after_key[lane])
		LANE_CLAIMS:
			path = "/v1/simulations/%s/borders%s" % [
				str(_intent["run_id"]).uri_encode(),
				"/claims" if not _claims_recheck and not _claims_summary.is_empty() else "",
			]
			query = {"limit": Models.PAGE_LIMIT}
			if not _claims_recheck and not _claims_summary.is_empty() and _claims_cursor != null and str(_claims_cursor) != "":
				query["cursor"] = _claims_cursor
	_request_serial += 1
	_inflight = lane
	_request_meta = {
		"lane": lane,
		"serial": _request_serial,
		"generation": _generation,
		"epoch": _epoch,
		"credential_generation": _credential_generation,
	}
	_last_start_msec = Time.get_ticks_msec()
	busy_changed.emit(true)
	ObserverLog.debug(
		"multiscale",
		"request_started lane=%s lens=%s generation=%s" % [lane, str(_intent.get("lens", "")), _generation],
	)
	ObserverLog.debug(
		"acceptance",
		"multiscale_inflight count=1 queued=%s pending=%s lens=%s lane=%s" % [
			_queue.size(), 0 if _pending_intent.is_empty() else 1,
			str(_intent.get("lens", "")), lane,
		],
	)
	if not _transport.is_null():
		_transport.call(lane, path, query)
		return
	var built := ObserverUrls.build_get(_origin, path, query)
	if not bool(built.get("ok", false)):
		_on_response(lane, 0, "", _request_serial)
		return
	var token := _token_for(_capability_for(lane))
	var headers := HttpClient.build_headers(token)
	var err := _http.request(str(built["url"]), headers, HTTPClient.METHOD_GET)
	if err != OK:
		_on_response(lane, 0, "", _request_serial)


func _on_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	var lane := _inflight
	var serial := int(_request_meta.get("serial", -1))
	if lane == "":
		return
	var limit := MAX_BODY
	if lane in [LANE_TRADE, LANE_ORGANIZATIONS, LANE_MACRO, LANE_CLAIMS]:
		limit = 256 * 1024
	if body.size() > limit:
		_on_response(lane, 413, "", serial)
		return
	if result != HTTPRequest.RESULT_SUCCESS:
		_on_response(lane, 0, "", serial)
		return
	_on_response(lane, response_code, body.get_string_from_utf8(), serial)


func _on_response(lane: String, response_code: int, body_text: String, serial: int) -> void:
	if lane != _inflight or serial != int(_request_meta.get("serial", -1)):
		return
	if int(_request_meta.get("generation", -1)) != _generation:
		return
	if (
		int(_request_meta.get("epoch", -1)) != _epoch
		or int(_request_meta.get("credential_generation", -1)) != _credential_generation
	):
		_inflight = ""
		_request_meta = {}
		busy_changed.emit(false)
		return
	_inflight = ""
	busy_changed.emit(false)
	ObserverLog.debug(
		"acceptance",
		"multiscale_inflight count=0 queued=%s pending=%s lens=%s lane=%s" % [
			_queue.size(), 0 if _pending_intent.is_empty() else 1,
			str(_intent.get("lens", "")), lane,
		],
	)
	if response_code < 200 or response_code >= 300:
		var reason := "restricted" if response_code in [401, 403] else "http_%d" % response_code
		if response_code == 0:
			reason = "transport_failed"
		if response_code == 413:
			reason = "body_too_large"
		_set_lane(lane, _unavailable(lane, reason, _evidence_for(lane)))
		_start_next()
		return
	var parsed: Variant = JSON.parse_string(body_text)
	if typeof(parsed) != TYPE_DICTIONARY:
		_set_lane(lane, _unavailable(lane, "invalid_json", _evidence_for(lane)))
		_start_next()
		return
	match lane:
		LANE_EVENTS:
			_apply_events(parsed)
		LANE_SETTLEMENTS, LANE_INSTITUTIONS:
			_apply_civilization(lane, parsed)
		LANE_TRADE, LANE_ORGANIZATIONS, LANE_MACRO:
			_apply_v4(lane, parsed)
		LANE_CLAIMS:
			_apply_claims(parsed)
	if _inflight == "":
		_start_next()


func _apply_events(parsed: Dictionary) -> void:
	var interval := _current_event_interval()
	if interval.is_empty():
		_finish_events("partial", "event_interval_missing")
		return
	var page := Models.parse_events_page(parsed, str(_intent.get("run_id", "")), interval)
	if not bool(page.get("ok", false)):
		_set_lane(LANE_EVENTS, _unavailable(LANE_EVENTS, str(page.get("reason_code", "invalid_json")), "OBJECTIVE"))
		return
	var cursor: Variant = page.get("scan_cursor", null)
	var prior: Variant = interval.get("cursor", null)
	if cursor != null:
		for row in page.get("rows", []):
			var row_tick := int(row.get("tick", -1))
			var row_sequence := int(row.get("sequence", -1))
			if (
				row_tick > int(cursor.get("after_tick", -1))
				or (
					row_tick == int(cursor.get("after_tick", -1))
					and row_sequence > int(cursor.get("after_sequence", -1))
				)
			):
				interval["done"] = true
				interval["complete"] = false
				_event_partial_reason = "event_scan_behind_row"
				_advance_event_interval()
				return
	if cursor != null and prior != null:
		var regression := (
			int(cursor.get("after_tick", 0)) < int(prior.get("after_tick", 0))
			or (
				int(cursor.get("after_tick", 0)) == int(prior.get("after_tick", 0))
				and int(cursor.get("after_sequence", 0)) <= int(prior.get("after_sequence", 0))
			)
		)
		if regression:
			interval["done"] = true
			interval["complete"] = false
			_event_partial_reason = "event_scan_regression"
			_advance_event_interval()
			return
	interval["cursor"] = cursor
	_event_scan = cursor
	interval["pages"] = int(interval.get("pages", 0)) + 1
	_event_pages += 1
	_event_rows.append_array(page.get("rows", []))
	var complete := Models.page_complete(page, interval, int(page.get("count", 0)))
	var legacy := cursor == null and int(interval.get("pages", 0)) == 1
	if complete:
		interval["done"] = true
		interval["complete"] = true
		_advance_event_interval()
		return
	if legacy:
		interval["done"] = true
		interval["complete"] = false
		_event_partial_reason = "legacy_scan_unproved"
		_advance_event_interval()
		return
	if int(interval.get("pages", 0)) >= int(interval.get("budget", 4)) or _event_pages >= MAX_EVENT_PAGES:
		interval["done"] = true
		interval["complete"] = false
		_event_partial_reason = (
			"event_tail_dense" if str(interval.get("kind", "")) == "tail" else "event_page_cap"
		)
		_advance_event_interval()
		return
	_start_lane(LANE_EVENTS)


func _advance_event_interval() -> void:
	_event_interval_index += 1
	var interval := _current_event_interval()
	if interval.is_empty():
		var all_complete := true
		for item in _event_intervals:
			if not bool(item.get("complete", false)):
				all_complete = false
				break
		_finish_events("complete" if all_complete else "partial", "" if all_complete else _event_partial_reason)
		return
	_start_lane(LANE_EVENTS)


func _finish_events(history: String, reason: String) -> void:
	var clipped := Models.clip_events(_event_rows, _event_window)
	if bool(clipped.get("conflict", false)):
		_set_lane(LANE_EVENTS, _unavailable(LANE_EVENTS, "event_conflict", "OBJECTIVE"))
		return
	var rows: Array = clipped.get("rows", [])
	if not bool(clipped.get("ordered", true)):
		_set_lane(LANE_EVENTS, _unavailable(LANE_EVENTS, "event_order", "OBJECTIVE"))
		return
	var lens := str(_intent.get("lens", ""))
	var unplaced := 0
	if lens == "region":
		var in_region: Array = []
		for row in rows:
			match Models.event_region_match(row, _intent.get("world", null), _intent.get("region_id", null)):
				"match":
					in_region.append(row)
				"unplaced":
					unplaced += 1
		rows = in_region
		var major: Array = []
		for row in rows:
			if Models.is_major_event(str(row.get("type", ""))):
				major.append(row)
		rows = major
	elif lens == "world":
		var curated: Array = []
		for row in rows:
			if Models.is_major_event(str(row.get("type", ""))):
				curated.append(row)
		rows = curated
	rows = rows.slice(0, Models.MAX_EVENT_ROWS)
	var status := "available"
	if history != "complete":
		status = "partial"
	elif rows.is_empty():
		status = "empty"
	_set_lane(LANE_EVENTS, {
		"status": status,
		"reason_code": reason,
		"evidence_class": "OBJECTIVE",
		"lane": LANE_EVENTS,
		"rows": rows,
		"row_count": rows.size(),
		"unplaced": unplaced,
		"truncated": bool(clipped.get("rows", []).size() > Models.MAX_EVENT_ROWS),
		"window": _event_window.duplicate(true),
		"history": history,
		"pages": _event_pages,
		"scan_cursor": _event_scan,
		"coverage": {"state": "complete" if history == "complete" else "partial", "reason": reason},
	})


func _apply_civilization(lane: String, parsed: Dictionary) -> void:
	var decoded := Civ.parse_overlay(parsed)
	if not bool(decoded.get("ok", false)):
		_set_lane(lane, _unavailable(lane, str(decoded.get("reason_code", "civilization_invalid")), "ANALYTICAL"))
		return
	var model = decoded["value"]
	var requested_tick := int(_intent.get("tick", -1))
	var owner_id := str(_intent.get("institution_owner_id", "")) if lane == LANE_INSTITUTIONS else ""
	var expected_evidence := "SUBJECTIVE" if owner_id != "" else "ANALYTICAL"
	if model.run_id != str(_intent.get("run_id", "")) or int(model.requested_tick) != requested_tick:
		_set_lane(lane, _unavailable(lane, "civilization_cursor_mismatch", expected_evidence))
		return
	if model.scope.evidence_class != expected_evidence:
		_set_lane(lane, _unavailable(lane, "civilization_evidence_mismatch", expected_evidence))
		return
	if owner_id != "" and str(model.scope.owner_id) != owner_id:
		_set_lane(lane, _unavailable(lane, "civilization_owner_mismatch", expected_evidence))
		return
	if model.availability == "unavailable":
		_set_lane(lane, _unavailable(lane, str(model.reason), expected_evidence))
		return
	var rows: Array = []
	for row in model.rows:
		if lane == LANE_SETTLEMENTS:
			rows.append({
				"candidate_id": str(row.candidate_id),
				"location_id": str(row.location_id),
				"status": str(row.status),
				"eligible_occupancy": int(row.eligible_occupancy),
				"infrastructure_count": int(row.infrastructure_count),
				"placed": true,
			})
		else:
			var place := ""
			if row.context != null:
				for anchor in row.context.anchors:
					if anchor.location_id != null:
						place = str(anchor.location_id)
						break
			rows.append({
				"institution_id": str(row.institution_id),
				"native_id": str(row.native_id),
				"status": str(row.status),
				"basis": str(row.basis),
				"placed": place != "",
				"location_id": place,
			})
	_set_lane(lane, _page_state(lane, expected_evidence, {
		"rows": rows.slice(0, Models.MAX_OPTIONAL_ROWS),
		"truncated": rows.size() > Models.MAX_OPTIONAL_ROWS,
		"coverage": model.coverage,
		"publication": _publication(model.publication),
		"history": "complete",
	}))


func _apply_v4(lane: String, parsed: Dictionary) -> void:
	var family := _family_for(lane)
	var expected := {
		"run_id": str(_intent.get("run_id", "")),
		"family": family,
		"tick": int(_intent.get("tick", -1)),
		"through_sequence": _intent.get("through_sequence", null),
		"revision": _v4_revision.get(lane, null),
	}
	var page := Models.parse_v4_page(parsed, expected)
	if not bool(page.get("ok", false)):
		_set_lane(lane, _unavailable(lane, str(page.get("reason_code", "invalid_json")), "ANALYTICAL"))
		return
	var status := str(page.get("status", "available"))
	if status != "available":
		_set_lane(lane, _unavailable(lane, status, "ANALYTICAL"))
		return
	var rows: Array = _v4_rows.get(lane, [])
	rows.append_array(page.get("rows", []))
	_v4_rows[lane] = rows
	_v4_pages[lane] = int(_v4_pages.get(lane, 0)) + 1
	var next_key: Variant = page.get("next_after_key", null)
	var revision: Variant = page.get("revision", null)
	if revision != null:
		_v4_revision[lane] = str(revision)
	if next_key != null and int(_v4_pages.get(lane, 0)) < 2:
		_v4_after_key[lane] = str(next_key)
		_start_lane(lane)
		return
	_v4_after_key.erase(lane)
	var window_text := ""
	if lane == LANE_TRADE:
		var ranked := Models.rank_trade(rows)
		rows = ranked.get("rows", [])
		window_text = "window_index=%s" % str(ranked.get("window_index", ""))
	elif lane == LANE_ORGANIZATIONS:
		rows = Models.rank_organizations(rows)
	else:
		rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
			return int(left.get("window_index", 0)) > int(right.get("window_index", 0))
		)
	rows = rows.slice(0, Models.MAX_OPTIONAL_ROWS)
	_set_lane(lane, _page_state(lane, "ANALYTICAL", {
		"rows": rows,
		"truncated": next_key != null or rows.size() >= Models.MAX_OPTIONAL_ROWS,
		"coverage": page.get("coverage", null),
		"publication": {"publication_id": page.get("publication_id", null), "digest": null},
		"revision": page.get("revision", null),
		"window": window_text,
		"history": "complete",
	}))


func _apply_claims(parsed: Dictionary) -> void:
	if _claims_recheck:
		var summary := Models.parse_claims_summary(parsed, str(_intent.get("run_id", "")))
		if not bool(summary.get("ok", false)):
			_set_lane(LANE_CLAIMS, _unavailable(LANE_CLAIMS, str(summary.get("reason_code", "invalid_json")), "ANALYTICAL"))
			return
		if (
			str(summary.get("run_id", "")) != str(_claims_expected.get("run_id", ""))
			or str(summary.get("publication_id", "")) != str(_claims_expected.get("publication_id", ""))
			or str(summary.get("digest", "")) != str(_claims_expected.get("digest", ""))
		):
			_claims_rows = []
			_claims_recheck = false
			_set_lane(LANE_CLAIMS, _unavailable(LANE_CLAIMS, "claims_publication_changed", "ANALYTICAL"))
			return
		_claims_recheck = false
		_publish_claims()
		return
	if _claims_summary.is_empty():
		var summary := Models.parse_claims_summary(parsed, str(_intent.get("run_id", "")))
		if not bool(summary.get("ok", false)):
			_set_lane(LANE_CLAIMS, _unavailable(LANE_CLAIMS, str(summary.get("reason_code", "invalid_json")), "ANALYTICAL"))
			return
		_claims_summary = summary
		_claims_expected = {
			"run_id": str(summary.get("run_id", "")),
			"publication_id": str(summary.get("publication_id", "")),
			"digest": str(summary.get("digest", "")),
		}
		_claims_rows = []
		_claims_pages = 0
		_claims_cursor = null
		_start_lane(LANE_CLAIMS)
		return
	var page := Models.parse_claims_page(parsed)
	if not bool(page.get("ok", false)):
		_set_lane(LANE_CLAIMS, _unavailable(LANE_CLAIMS, str(page.get("reason_code", "invalid_json")), "ANALYTICAL"))
		return
	for item in page.get("items", []):
		_claims_rows.append(item)
	_claims_pages += 1
	var next: Variant = page.get("next_cursor", null)
	_claims_cursor = next
	if next != null and _claims_pages < Models.MAX_WINDOWS and _claims_rows.size() < Models.MAX_OPTIONAL_ROWS:
		_start_lane(LANE_CLAIMS)
		return
	_claims_recheck = true
	_start_lane(LANE_CLAIMS)


func _publish_claims() -> void:
	_set_lane(LANE_CLAIMS, _page_state(LANE_CLAIMS, "ANALYTICAL", {
		"rows": _claims_rows.slice(0, Models.MAX_OPTIONAL_ROWS),
		"truncated": _claims_rows.size() > Models.MAX_OPTIONAL_ROWS or (_claims_cursor != null and _claims_pages >= Models.MAX_WINDOWS),
		"coverage": {"state": str(_claims_summary.get("coverage", "not_applicable"))},
		"publication": {
			"publication_id": _claims_summary.get("publication_id", null),
			"digest": _claims_summary.get("digest", null),
		},
		"history": "complete",
		"replay_as_of": false,
	}))


func _page_state(lane: String, evidence: String, extra: Dictionary) -> Dictionary:
	var state := {
		"status": "available",
		"reason_code": extra.get("reason_code", ""),
		"evidence_class": evidence,
		"lane": lane,
		"rows": extra.get("rows", []),
		"row_count": extra.get("rows", []).size(),
		"truncated": bool(extra.get("truncated", false)),
		"window": extra.get("window", null),
		"coverage": extra.get("coverage", null),
		"publication": extra.get("publication", null),
		"history": str(extra.get("history", "")),
		"replay_as_of": bool(extra.get("replay_as_of", true)),
		"pages": int(extra.get("pages", 1)),
	}
	if str(state["status"]) == "available" and int(state["row_count"]) == 0:
		state["status"] = "empty"
	var coverage: Variant = state.get("coverage", null)
	if (
		typeof(coverage) == TYPE_DICTIONARY
		and str(coverage.get("state", "")) == "partial"
		and str(state["status"]) in ["available", "empty"]
	):
		state["status"] = "partial"
	return state


func _set_lane(lane: String, state: Dictionary) -> void:
	state["lane"] = lane
	lanes[lane] = state
	lane_changed.emit(lane, state.duplicate(true))
	ObserverLog.debug(
		"multiscale",
		"lane_state lane=%s status=%s rows=%s" % [lane, str(state.get("status", "")), int(state.get("row_count", 0))],
	)


func _unavailable(lane: String, reason: String, evidence: String) -> Dictionary:
	return {
		"status": "unavailable",
		"reason_code": reason,
		"evidence_class": evidence,
		"lane": lane,
		"rows": [],
		"row_count": 0,
		"truncated": false,
		"window": null,
		"coverage": null,
		"publication": null,
		"history": "",
		"replay_as_of": true,
		"retry": true,
	}


func _clear_lanes(targets: Array) -> void:
	for lane in targets:
		if lanes.erase(lane):
			lane_changed.emit(lane, _unavailable(lane, "restricted", "ANALYTICAL"))


func _evidence_for(lane: String) -> String:
	if lane == LANE_EVENTS:
		return "OBJECTIVE"
	if lane == LANE_INSTITUTIONS and str(_intent.get("institution_owner_id", "")) != "":
		return "SUBJECTIVE"
	return "ANALYTICAL"


func _family_for(lane: String) -> String:
	match lane:
		LANE_TRADE:
			return "trade"
		LANE_ORGANIZATIONS:
			return "organizations"
		LANE_MACRO:
			return "macro-society-analytics"
	return ""


func _capability_for(lane: String) -> String:
	return "inspection" if lane == LANE_EVENTS else "debug"


func _token_for(capability: String) -> String:
	if _token_resolver.is_null():
		return ""
	return str(_token_resolver.call(capability))


func _publication(value: Variant) -> Variant:
	if value == null:
		return null
	return {
		"publication_id": value.publication_id,
		"digest": value.digest,
		"policy_version": value.policy_version,
	}
