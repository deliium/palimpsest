extends RefCounted

const HistorySource := preload("res://scripts/net/history_map_source.gd")

const DIGEST := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_check_round_trip(failures)
	_check_pending_seek(failures)
	_check_stale_scope(failures)
	_check_page_cap(failures)
	_check_marker_single_page(failures)
	return failures


func _check_marker_single_page(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.request_read_plan([{
		"lane": "markers",
		"kind": "marker_window",
		"path": "/v1/simulations/run-1/observer/events",
		"query": {"from_tick": 0, "to_tick": 2},
		"capability": "inspection",
		"evidence_class": "OBJECTIVE",
		"scope_key": "markers:0:2",
		"enabled_categories": ["population"],
		"page_rows": 50,
		"single_page": true,
		"cursor_param": "scan",
		"expected": {"run_id": "run-1", "from_tick": 0, "to_tick": 2},
	}])
	var route := str(source._active.get("route", ""))
	source.handle_sidecar(route, {
		"run_id": "run-1",
		"event_window": {"from_tick": 0, "to_tick": 2},
		"events": [
			{"type": "AGENT_CREATED", "tick": 0, "sequence": 0, "event_id": "e1"},
		],
		"scan_cursor": {"after_tick": 0, "after_sequence": 0},
	}, "", 200)
	var state: Dictionary = source.lane_state("markers")
	if str(state.get("status", "")) != "partial" or str(state.get("next_cursor", "")) != "0:0":
		failures.append("a marker page with continuation should stay partial")
	if _calls(calls).size() != 1:
		failures.append("marker paging must wait for an explicit Next request")
	source = null


func _scope(head: int = 64) -> Dictionary:
	return {
		"run_id": "run-1",
		"layout_id": "layout-1",
		"head": head,
		"tick": 63,
		"epoch": 1,
		"credential_generation": 0,
	}


func _descriptor(scope_key: String = "trade:64:0") -> Dictionary:
	return {
		"lane": "trade",
		"kind": "trade_window",
		"path": "/v1/simulations/run-1/observer/representations/ANALYTICAL/trade",
		"query": {"tick": 64, "window_index": 0},
		"capability": "debug",
		"evidence_class": "ANALYTICAL",
		"window_index": 0,
		"scope_key": scope_key,
		"expected": {"family": "trade", "tick": 64, "through_sequence": null},
	}


func _body(window_index: int = 0, next_key: Variant = null) -> Dictionary:
	return {
		"schema_version": "observer-v4-representation-v1",
		"run_id": "run-1",
		"channel": "ANALYTICAL",
		"family": "trade",
		"requested_cursor": {"tick": 64, "through_sequence": null},
		"resolved_cursor": {"tick": 64, "through_sequence": null},
		"coverage": {"status": "available"},
		"revision": "b".repeat(64),
		"publication_id": DIGEST,
		"rows": [{
			"key": "corridor-1",
			"corridor_id": "corridor-1",
			"window_index": window_index,
			"origin_id": "a",
			"destination_id": "b",
			"transfer_count": 3,
		}],
		"next_after_key": next_key,
	}


func _calls(calls: Array) -> Array:
	var routed: Array = []
	for call in calls:
		if call.has("route"):
			routed.append(call)
	return routed


func _source(calls: Array) -> HistorySource:
	var source = HistorySource.new()
	source.set_sidecar_transport(
		func(route: String, path: String, query: Dictionary, capability: String, root: String, limit: int) -> void:
			calls.append({
				"route": route,
				"path": path,
				"query": query.duplicate(true),
				"capability": capability,
				"root": root,
				"limit": limit,
			}),
		func(_reason: String) -> void:
			calls.append({"cleared": true}),
	)
	source.set_read_scope(_scope())
	return source


func _check_round_trip(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.request_read_plan([_descriptor()])
	var routed := _calls(calls)
	if routed.size() != 1:
		failures.append("an enabled lane should issue exactly one sidecar read")
		return
	if int(routed[0]["query"].get("limit", -1)) != 25:
		failures.append("history lanes should page at 25 rows")
	var route := str(source._active.get("route", ""))
	source.handle_sidecar(route, _body(0), "", 200)
	var state: Dictionary = source.lane_state("trade")
	if str(state.get("status", "")) != "available" or (state.get("rows", []) as Array).size() != 1:
		failures.append("a valid trade page should become available: %s" % str(state))
	if str(state.get("evidence_class", "")) != "ANALYTICAL":
		failures.append("evidence class should be preserved")
	source = null


func _check_pending_seek(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.set_pending_seek(true)
	source.request_read_plan([_descriptor()])
	if not _calls(calls).is_empty():
		failures.append("optional reads must wait while a frame seek is queued")
	source.set_pending_seek(false)
	if _calls(calls).size() != 1:
		failures.append("a released seek should start the optional lane")
	source = null


func _check_stale_scope(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.request_read_plan([_descriptor()])
	var route := str(source._active.get("route", ""))
	source.set_read_scope(_scope(65))
	source.handle_sidecar(route, _body(0), "", 200)
	if str(source.lane_state("trade").get("status", "")) != "off":
		failures.append("a scope change must remove old lane rows")
	if not source._lanes.is_empty():
		failures.append("stale lane state must be evicted")
	source = null


func _check_page_cap(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.request_read_plan([_descriptor()])
	for page in 4:
		var route := str(source._active.get("route", ""))
		if route == "":
			break
		source.handle_sidecar(route, _body(0, "corridor-1"), "", 200)
	var state: Dictionary = source.lane_state("trade")
	if str(state.get("status", "")) != "partial" or str(state.get("reason_code", "")) != "page_limit":
		failures.append("a capped continuation should stay partial")
	if (state.get("rows", []) as Array).size() > 100:
		failures.append("retained rows must stay bounded")
	source = null
