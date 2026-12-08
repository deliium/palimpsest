extends RefCounted

## Dedicated, read-only historical reads for the observer.
##
## Phase 1 owns the pinned `/observer/run` head and the admitted-generation
## marker page. Later phases extend this source with the isolated sidecar lane
## slot. Nothing here mutates the run or the accepted frame.

const Demographics := preload("res://scripts/protocol/demographics.gd")
const ObserverLog := preload("res://scripts/log.gd")
const HistoryMapModels := preload("res://scripts/protocol/history_map_models.gd")

const LANE_IDS: Array[String] = [
	"settlements",
	"infrastructure",
	"migration",
	"population",
	"trade",
	"organizations",
	"institutions",
	"institutions_owner",
	"technology",
	"fragmentation",
	"fragmentation_windows",
	"markers",
]
const SIDECAR_TIMEOUT_SECONDS := 8.0

const MARKER_LIMIT := 50
const PREVIOUS_STACK_LIMIT := 16

signal changed
signal lane_changed(lane: String, state: Dictionary)


var run_id := ""
var head := -1
var head_state := "unavailable"
var head_reason := ""
var head_intent := ""
var marker_state := "off"
var marker_reason := ""
var marker_rows: Array = []
var marker_next: Variant = null
var marker_limit := MARKER_LIMIT
var marker_revision := -1
var marker_requested_head := -1

var _epoch := 0
var _credential_generation := 0
var _sink: Callable
var _serial := 0
var _pending: Dictionary = {}
var _inflight: Dictionary = {}
var _queued: Dictionary = {}
var _previous: Array = []
var _current_cursor: Variant = null
var _requested_cursor: Variant = null
var _limit_retried := false

var _sidecar_get: Callable
var _sidecar_clear: Callable
var _read_scope: Dictionary = {}
var _read_plan: Array = []
var _queue: Array = []
var _active: Dictionary = {}
var _lanes: Dictionary = {}
var _cursors: Dictionary = {}
var _pages: Dictionary = {}
var _lane_serial := 0
var _pending_seek := false


func set_request_sink(sink: Callable) -> void:
	_sink = sink


func set_context(next_run_id: String, epoch: int, credential_generation: int) -> void:
	var changed_run := next_run_id != run_id
	run_id = next_run_id
	_epoch = epoch
	_credential_generation = credential_generation
	if changed_run:
		clear("source_changed")


func clear(reason: String = "cleared") -> void:
	head = -1
	head_state = "unavailable"
	head_reason = reason
	head_intent = ""
	marker_state = "off"
	marker_reason = ""
	marker_rows = []
	marker_next = null
	marker_revision = -1
	marker_requested_head = -1
	_previous = []
	_current_cursor = null
	_requested_cursor = null
	_limit_retried = false
	_pending.clear()
	_inflight.clear()
	_queued.clear()
	changed.emit()


func request_head(intent: String = "") -> void:
	if _sink.is_null() or run_id.is_empty():
		return
	var path := "/v1/simulations/%s/observer/run" % run_id
	head_state = "loading"
	head_reason = ""
	head_intent = intent
	changed.emit()
	_request_path(
		"history_head",
		path,
		{
			"source": "history",
			"kind": "history_head",
			"capability": "inspection",
			"epoch": _epoch,
			"credential_generation": _credential_generation,
			"serial": _next_serial("history_head"),
			"head_intent": intent,
		},
		{},
	)


func request_first_markers() -> void:
	_request_markers(null, true)


func request_next_markers() -> void:
	if marker_next == null or marker_state in ["loading", "unavailable"]:
		return
	if _previous.size() >= PREVIOUS_STACK_LIMIT:
		_previous.pop_front()
	_previous.append(_current_cursor)
	_request_markers(marker_next, false)


func request_previous_markers() -> void:
	if _previous.is_empty():
		return
	var cursor: Variant = _previous.pop_back()
	_request_markers(cursor, false)


func can_request_markers() -> bool:
	return head >= 0 and marker_state not in ["loading"]


func invalidate_pending(reason: String) -> void:
	## Transport cancellation clears Session pending metadata; retire our slots
	## explicitly so a late ignored callback cannot leave a lane stuck loading.
	var had_work := not _inflight.is_empty() or not _queued.is_empty()
	_inflight.clear()
	_queued.clear()
	_requested_cursor = null
	if marker_state == "loading":
		if marker_rows.is_empty():
			marker_state = "unavailable"
			marker_reason = reason
			marker_next = null
		else:
			marker_state = "partial" if marker_next != null else "available"
			marker_reason = ""
	if had_work:
		ObserverLog.debug("history", "requests_invalidated reason=%s" % reason)
		changed.emit()


func set_sidecar_transport(get_callable: Callable, clear_callable: Callable) -> void:
	_sidecar_get = get_callable
	_sidecar_clear = clear_callable


func set_read_scope(scope: Dictionary) -> void:
	## A scope change removes every lane row immediately and rejects late work.
	var changed_scope := (
		_read_scope.is_empty()
		or str(_read_scope.get("run_id", "")) != str(scope.get("run_id", ""))
		or str(_read_scope.get("layout_id", "")) != str(scope.get("layout_id", ""))
		or int(_read_scope.get("head", -1)) != int(scope.get("head", -1))
		or int(_read_scope.get("credential_generation", -1)) != int(scope.get("credential_generation", -1))
		or int(_read_scope.get("epoch", -1)) != int(scope.get("epoch", -1))
	)
	_read_scope = scope.duplicate(true)
	if changed_scope:
		_cancel_lane_work("scope_changed")
		_lanes.clear()
		_pages.clear()
		_cursors.clear()
		_lane_serial = 0


func set_pending_seek(pending: bool) -> void:
	_pending_seek = pending
	if not pending:
		_pump_lane()


func request_read_plan(descriptors: Array) -> void:
	## One current target read plan. Input order is preserved and only enabled
	## lanes are queued; duplicate descriptors replace their lane.
	var seen: Array = []
	_read_plan = []
	for descriptor in descriptors:
		if typeof(descriptor) != TYPE_DICTIONARY:
			continue
		var lane := str(descriptor.get("lane", ""))
		if lane not in LANE_IDS or lane in seen:
			continue
		seen.append(lane)
		_read_plan.append(lane)
		var existing: Dictionary = _lanes.get(lane, {})
		var wanted_scope := str(descriptor.get("scope_key", ""))
		if not existing.is_empty() and str(existing.get("scope_key", "")) == wanted_scope:
			continue
		_lanes[lane] = {
			"lane": lane,
			"status": "loading",
			"reason_code": "",
			"rows": [],
			"coverage": descriptor.get("coverage", null),
			"publication": descriptor.get("publication", null),
			"window": descriptor.get("window", null),
			"evidence_class": str(descriptor.get("evidence_class", "OBJECTIVE")),
			"descriptor": descriptor.duplicate(true),
			"scope_key": wanted_scope,
			"page": 0,
		}
		_pages[lane] = 0
		_cursors.erase(lane)
		if lane not in _queue:
			_queue.append(lane)
		_lane_changed(lane)
	for lane in _lanes.keys():
		if lane not in seen:
			_lanes.erase(lane)
			_pages.erase(lane)
			_cursors.erase(lane)
	_pump_lane()
	ObserverLog.debug(
		"history",
		"read_plan lanes=%s queued=%s names=%s" % [
			_read_plan.size(), _queue.size(), ",".join(_read_plan)
		],
	)


func retry_lane(lane: String) -> void:
	if not _lanes.has(lane):
		return
	_queue.erase(lane)
	_queue.push_front(lane)
	_pages[lane] = 0
	_cursors.erase(lane)
	var state: Dictionary = _lanes[lane]
	state["status"] = "loading"
	state["reason_code"] = ""
	_state(lane, state)
	_pump_lane()


func lane_state(lane: String) -> Dictionary:
	if not _lanes.has(lane):
		return HistoryMapModels.lane_state(lane, "off", "", [])
	return (_lanes[lane] as Dictionary).duplicate(true)


func lane_snapshot() -> Dictionary:
	var result := {}
	for lane in LANE_IDS:
		result[lane] = lane_state(lane)
	return result


func handle_sidecar(route: String, body: Variant, reason: String, status: int) -> void:
	if _active.is_empty() or str(_active.get("route", "")) != route:
		ObserverLog.debug("history", "lane_ignored reason_code=stale_route")
		_pump_lane()
		return
	var lane := str(_active.get("lane", ""))
	var descriptor: Dictionary = _active.get("descriptor", {})
	var request_scope: Dictionary = _active.get("scope", {})
	_active = {}
	if not _same_read_scope(request_scope):
		ObserverLog.debug("history", "lane_ignored lane=%s reason_code=stale_scope" % lane)
		_pump_lane()
		return
	if reason != "":
		var code := _safe_reason(reason, status)
		_finish_lane(lane, "unavailable", code, [], descriptor)
		_pump_lane()
		return
	var parsed: Dictionary = _parse_lane(lane, body, descriptor)
	if not bool(parsed.get("ok", false)):
		_finish_lane(
			lane,
			"unavailable",
			str(parsed.get("reason_code", "malformed_response")),
			[],
			descriptor,
		)
		_pump_lane()
		return
	if str(parsed.get("status", "available")) != "available":
		var unavailable_reason := str(parsed.get("status", "source_unconfigured"))
		var parsed_coverage: Variant = parsed.get("coverage", null)
		if typeof(parsed_coverage) == TYPE_DICTIONARY:
			var coverage_reason := str((parsed_coverage as Dictionary).get("reason", ""))
			if coverage_reason != "":
				unavailable_reason = coverage_reason
		_finish_lane(
			lane,
			"unavailable",
			unavailable_reason,
			[],
			descriptor,
			parsed,
		)
		_pump_lane()
		return
	var retained: Array = _lanes[lane].get("rows", [])
	retained.append_array(parsed.get("rows", []))
	_lanes[lane]["rows"] = retained
	_lanes[lane]["coverage"] = parsed.get("coverage", descriptor.get("coverage", null))
	_lanes[lane]["publication"] = parsed.get(
		"publication", descriptor.get("publication", null)
	)
	var continuation: Variant = parsed.get("next_after_key", parsed.get("next_cursor", null))
	var pages := int(_pages.get(lane, 0)) + 1
	_pages[lane] = pages
	var max_pages := int(descriptor.get("max_pages", HistoryMapModels.MAX_PAGES))
	if (
		continuation != null
		and not bool(descriptor.get("single_page", false))
		and pages < max_pages
		and retained.size() < HistoryMapModels.MAX_RETAINED
	):
		_cursors[lane] = continuation
		_queue.push_front(lane)
		_lanes[lane]["status"] = "loading"
		_state(lane, _lanes[lane])
		_pump_lane()
		return
	var truncated := continuation != null or retained.size() > HistoryMapModels.MAX_RETAINED
	_finish_lane(
		lane,
		"partial" if truncated else ("empty" if retained.is_empty() else "available"),
		"page_limit" if truncated else "",
		retained,
		descriptor,
		parsed,
	)
	_pump_lane()


func cancel_lanes(reason: String) -> void:
	_cancel_lane_work(reason)
	_lanes.clear()
	_pages.clear()
	_cursors.clear()


func _pump_lane() -> void:
	if _pending_seek or not _active.is_empty() or _queue.is_empty():
		return
	if not _sidecar_get.is_valid():
		return
	var lane := str(_queue.pop_front())
	if not _lanes.has(lane):
		_pump_lane()
		return
	var state: Dictionary = _lanes[lane]
	var descriptor: Dictionary = state.get("descriptor", {})
	_lane_serial += 1
	var route := "history-lane-%d" % _lane_serial
	var page := int(_pages.get(lane, 0)) + 1
	_pages[lane] = page - 1  # completed pages; incremented on response
	if page == 1:
		_lanes[lane]["rows"] = []
	var expected: Dictionary = descriptor.get("expected", {}).duplicate(true)
	expected["run_id"] = str(_read_scope.get("run_id", ""))
	if not expected.has("tick"):
		expected["tick"] = int(_read_scope.get("tick", -1))
	if not expected.has("through_sequence"):
		expected["through_sequence"] = null
	descriptor["expected"] = expected
	var query: Dictionary = descriptor.get("query", {}).duplicate(true)
	query["limit"] = int(descriptor.get("page_rows", HistoryMapModels.PAGE_ROWS))
	var cursor: Variant = _cursors.get(lane, null)
	if cursor != null:
		var cursor_param := str(descriptor.get("cursor_param", "after_key"))
		if cursor_param == "cursor":
			query["cursor"] = str(cursor)
		elif cursor_param == "scan":
			var parts := str(cursor).split(":", false)
			if parts.size() == 2:
				query["after_tick"] = int(parts[0])
				query["after_sequence"] = int(parts[1])
		else:
			query["after_key"] = str(cursor)
	_active = {
		"lane": lane,
		"route": route,
		"descriptor": descriptor,
		"scope": _read_scope.duplicate(true),
	}
	_sidecar_get.call(
		route,
		str(descriptor.get("path", "")),
		query,
		str(descriptor.get("capability", "inspection")),
		"object",
		HistoryMapModels.PAGE_ROWS,
	)
	_lanes[lane]["status"] = "loading"
	_state(lane, _lanes[lane])
	ObserverLog.debug(
		"history",
		"lane_requested lane=%s page=%s rows=%s" % [
			lane, page, (_lanes[lane].get("rows", []) as Array).size(),
		],
	)


func _parse_lane(lane: String, body: Variant, descriptor: Dictionary) -> Dictionary:
	var kind := str(descriptor.get("kind", ""))
	var expected: Dictionary = descriptor.get("expected", {})
	match kind:
		"civilization_overlay":
			return HistoryMapModels.parse_civilization_overlay(body, expected)
		"civilization_markers":
			return HistoryMapModels.parse_civilization_markers(body, expected)
		"objective_infrastructure":
			return HistoryMapModels.parse_objective_infrastructure(body, expected)
		"trade_window":
			return HistoryMapModels.parse_trade_page(
				body, expected, int(descriptor.get("window_index", -1))
			)
		"organization_first_observed":
			return HistoryMapModels.parse_organization_first_observed(body, expected)
		"fragmentation_windows":
			return HistoryMapModels.parse_fragmentation_windows(body, expected)
		"fragmentation_transitions":
			return HistoryMapModels.parse_fragmentation_transitions(body, expected)
		"marker_window":
			return HistoryMapModels.parse_marker_window(
				body, expected, descriptor.get("enabled_categories", [])
			)
		_:
			return {"ok": false, "reason_code": "unsupported"}


func _finish_lane(
	lane: String,
	status: String,
	reason_code: String,
	rows: Array,
	descriptor: Dictionary,
	parsed: Dictionary = {},
) -> void:
	var state := HistoryMapModels.lane_state(
		lane,
		status,
		reason_code,
		rows,
		parsed.get("coverage", descriptor.get("coverage", null)),
		parsed.get("publication", descriptor.get("publication", null)),
		descriptor.get("window", null),
		str(descriptor.get("evidence_class", "OBJECTIVE")),
	)
	_lanes[lane] = state
	_lanes[lane]["next_cursor"] = parsed.get("next_cursor", parsed.get("next_after_key", null))
	_lanes[lane]["descriptor"] = descriptor.duplicate(true)
	_lanes[lane]["scope_key"] = str(descriptor.get("scope_key", ""))
	_state(lane, state)
	ObserverLog.debug(
		"history",
		"lane_finished lane=%s status=%s rows=%s reason=%s" % [
			lane, status, rows.size(), reason_code,
		],
	)
	_pump_lane()


func _state(lane: String, state: Dictionary) -> void:
	lane_changed.emit(lane, state.duplicate(true))


func _lane_changed(lane: String) -> void:
	if _lanes.has(lane):
		_state(lane, _lanes[lane])


func _cancel_lane_work(reason: String) -> void:
	_queue.clear()
	_active = {}
	if _sidecar_clear.is_valid():
		_sidecar_clear.call(reason)


func _same_read_scope(scope: Dictionary) -> bool:
	return (
		str(scope.get("run_id", "")) == str(_read_scope.get("run_id", ""))
		and str(scope.get("layout_id", "")) == str(_read_scope.get("layout_id", ""))
		and int(scope.get("head", -1)) == int(_read_scope.get("head", -1))
		and int(scope.get("tick", -1)) == int(_read_scope.get("tick", -1))
		and int(scope.get("credential_generation", -1))
		== int(_read_scope.get("credential_generation", -1))
		and int(scope.get("epoch", -1)) == int(_read_scope.get("epoch", -1))
	)


func handle_response(meta: Dictionary, body: Variant, reason: String, status: int) -> void:
	var kind := str(meta.get("kind", ""))
	_inflight.erase(kind)
	if int(meta.get("epoch", _epoch)) != _epoch:
		ObserverLog.debug("history", "response_ignored kind=%s reason_code=stale_epoch" % kind)
		_flush_queued(kind)
		return
	if int(meta.get("credential_generation", _credential_generation)) != _credential_generation:
		ObserverLog.debug("history", "response_ignored kind=%s reason_code=stale_credential" % kind)
		_flush_queued(kind)
		return
	if int(meta.get("serial", -1)) != int(_pending.get(kind, -1)):
		ObserverLog.debug("history", "response_ignored kind=%s reason_code=stale_serial" % kind)
		_flush_queued(kind)
		return
	if kind == "history_head":
		_apply_head(body, reason, status)
	elif kind == "history_markers":
		_apply_markers(meta, body, reason, status)
	_flush_queued(kind)


func snapshot() -> Dictionary:
	return {
		"run_id": run_id,
		"head": head,
		"head_state": head_state,
		"head_reason": head_reason,
		"head_intent": head_intent,
		"marker_state": marker_state,
		"marker_reason": marker_reason,
		"marker_rows": marker_rows.duplicate(true),
		"marker_next": marker_next,
		"marker_limit": marker_limit,
		"marker_revision": marker_revision,
		"previous_pages": _previous.size(),
	}


func _apply_head(body: Variant, reason: String, status: int) -> void:
	if reason != "":
		head_state = "unavailable"
		head_reason = _safe_reason(reason, status)
		ObserverLog.warn(
			"history",
			"head_unavailable reason_code=%s status=%s" % [head_reason, status],
		)
		changed.emit()
		return
	if typeof(body) != TYPE_DICTIONARY:
		head_state = "unavailable"
		head_reason = "invalid_json"
		changed.emit()
		return
	var tick: Variant = body.get("tick", null)
	if not _is_nonneg_int(tick):
		head_state = "unavailable"
		head_reason = "invalid_head"
		changed.emit()
		return
	var next_head := int(tick)
	if head >= 0 and next_head < head:
		# A delayed higher-priority poll must never shrink the pinned range.
		ObserverLog.debug("history", "head_ignored reason_code=regressed")
		return
	if next_head != head:
		marker_rows = []
		marker_next = null
		marker_revision = -1
		_previous = []
		_current_cursor = null
		if marker_state != "off":
			marker_state = "loading"
			marker_reason = ""
	head = next_head
	head_state = "available"
	head_reason = ""
	ObserverLog.debug("history", "head_available tick=%s" % head)
	changed.emit()


func _request_markers(after_cursor: Variant, first: bool) -> void:
	if _sink.is_null() or run_id.is_empty() or head < 0:
		return
	if not first and after_cursor == null and marker_next == null and _current_cursor != null:
		pass
	if _inflight.has("history_markers"):
		_queued["history_markers"] = {
			"after": after_cursor,
			"first": first,
		}
		return
	_requested_cursor = after_cursor
	marker_requested_head = head
	marker_state = "loading"
	marker_reason = ""
	changed.emit()
	var query := {
		"tick": head,
		"from_tick": 0,
		"to_tick": head,
		"limit": marker_limit,
	}
	if after_cursor != null:
		query["after_generation_index"] = int(after_cursor)
	var meta := {
		"source": "history",
		"kind": "history_markers",
		"capability": "inspection",
		"epoch": _epoch,
		"credential_generation": _credential_generation,
		"serial": _next_serial("history_markers"),
		"requested_head": head,
		"requested_cursor": after_cursor,
		"first": first,
	}
	_inflight["history_markers"] = true
	ObserverLog.debug(
		"history",
		"markers_requested head=%s first=%s limit=%s" % [
			head, 1 if first else 0, marker_limit,
		],
	)
	_request_path(
		"history_markers",
		"/v1/simulations/%s/observer/generation-markers" % run_id,
		meta,
		query,
	)


func _apply_markers(meta: Dictionary, body: Variant, reason: String, status: int) -> void:
	_inflight.erase("history_markers")
	if int(meta.get("requested_head", -1)) != head:
		ObserverLog.debug("history", "markers_ignored reason_code=head_changed")
		changed.emit()
		return
	if reason != "":
		if (
			reason == "limit_exceeds_maximum"
			and bool(meta.get("first", false))
			and not _limit_retried
			and marker_limit > 1
		):
			_limit_retried = true
			marker_limit = 1
			ObserverLog.debug("history", "markers_retry reason_code=limit_exceeds_maximum limit=1")
			_request_markers(meta.get("requested_cursor", null), true)
			return
		marker_state = "unavailable"
		marker_reason = _safe_reason(reason, status)
		marker_rows = []
		marker_next = null
		ObserverLog.warn(
			"history",
			"markers_unavailable reason_code=%s status=%s" % [marker_reason, status],
		)
		changed.emit()
		return
	var parsed: Dictionary = Demographics.parse_markers(body)
	if not bool(parsed.get("ok", false)):
		marker_state = "unavailable"
		marker_reason = str(parsed.get("reason_code", "markers_invalid"))
		marker_rows = []
		marker_next = null
		changed.emit()
		return
	var model = parsed["value"]
	if model.run_id != run_id:
		marker_state = "unavailable"
		marker_reason = "markers_mismatch"
		marker_rows = []
		marker_next = null
		changed.emit()
		return
	if model.requested_tick != head or int(meta.get("requested_head", -1)) != head:
		marker_state = "unavailable"
		marker_reason = "markers_head_mismatch"
		marker_rows = []
		marker_next = null
		changed.emit()
		return
	if model.availability != "available":
		marker_state = "unavailable"
		marker_reason = "" if model.reason_code == null else str(model.reason_code)
		marker_rows = []
		marker_next = null
		marker_revision = model.revision
		changed.emit()
		return
	var rows: Array = []
	for marker in model.markers:
		rows.append({
			"generation_index": marker.generation_index,
			"first_entry_tick": marker.first_entry_tick,
			"seek_tick": marker.seek_tick,
			"admitted_count": marker.admitted_count,
			"label_code": marker.label_code,
		})
	marker_rows = rows
	marker_next = model.next_after_generation_index
	marker_revision = model.revision
	_current_cursor = meta.get("requested_cursor", null)
	_limit_retried = false
	marker_state = "partial" if marker_next != null else "available"
	marker_reason = ""
	ObserverLog.debug(
		"history",
		"markers_applied rows=%s continuation=%s limit=%s" % [
			rows.size(), 1 if marker_next != null else 0, model.limit,
		],
	)
	changed.emit()


func _request_path(kind: String, path: String, meta: Dictionary, query: Dictionary) -> void:
	# Session owns the HTTP transport; this source only shapes a read request.
	_sink.call(kind, path, meta, query)


func _flush_queued(kind: String) -> void:
	if not _queued.has(kind):
		return
	var queued: Dictionary = _queued[kind]
	_queued.erase(kind)
	_request_markers(queued.get("after", null), bool(queued.get("first", false)))


func _next_serial(kind: String) -> int:
	_serial += 1
	_pending[kind] = _serial
	return _serial


static func _safe_reason(reason: String, status: int) -> String:
	if reason != "":
		return reason
	if status == 401:
		return "unauthorized"
	if status == 403:
		return "forbidden"
	if status == 404:
		return "unsupported"
	if status == 410:
		return "cursor_gone"
	if status == 503:
		return "replay_unavailable"
	return "request_failed"


static func _is_nonneg_int(value: Variant) -> bool:
	if typeof(value) == TYPE_INT:
		return int(value) >= 0
	if typeof(value) == TYPE_FLOAT:
		return is_finite(value) and float(value) == floor(float(value)) and float(value) >= 0.0
	return false
