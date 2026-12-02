extends RefCounted

const HistoryMapModels := preload("res://scripts/protocol/history_map_models.gd")
const HistorySource := preload("res://scripts/net/history_map_source.gd")


func run() -> Array:
	var failures: Array = []
	_check_query_builder(failures)
	_check_category_mapping(failures)
	_check_window_bounds(failures)
	_check_dense_pages(failures)
	_check_invalid_pages(failures)
	_check_source_paging(failures)
	return failures


func _check_query_builder(failures: Array) -> void:
	var first := HistoryMapModels.marker_query(3, 5, "", 50)
	if not bool(first.get("include_scan_cursor", false)):
		failures.append("marker query must opt into the scan continuation")
	if int(first.get("from_tick", -1)) != 3 or int(first.get("to_tick", -1)) != 5:
		failures.append("marker query must keep the inclusive window")
	if first.has("after_tick") or first.has("after_sequence"):
		failures.append("an empty cursor must start at the window lower bound")
	var next := HistoryMapModels.marker_query(3, 5, "4:2", 50)
	if int(next.get("after_tick", -1)) != 4 or int(next.get("after_sequence", -2)) != 2:
		failures.append("a scan cursor must become the keyset resume pair")


func _check_category_mapping(failures: Array) -> void:
	var expected := {
		"AGENT_CREATED": "population",
		"RESOURCE_NODE_DEPLETED": "environment",
		"PROJECT_COMPLETED": "infrastructure",
		"JOURNEY_ARRIVED": "movement",
	}
	for event_type in expected.keys():
		if HistoryMapModels.marker_category(event_type) != expected[event_type]:
			failures.append("unexpected marker category for %s" % event_type)
	if HistoryMapModels.marker_category("AGENT_MOVED") != "":
		failures.append("a non-major event must not become a marker")


func _window_body(from_tick: int, to_tick: int, events: Array, scan: Variant) -> Dictionary:
	var body := {
		"run_id": "run-1",
		"count": events.size(),
		"limit": 50,
		"event_window": {"from_tick": from_tick, "to_tick": to_tick},
		"events": events,
	}
	if scan != null:
		body["scan_cursor"] = scan
	return body


func _expected(from_tick: int, to_tick: int) -> Dictionary:
	return {
		"run_id": "run-1",
		"from_tick": from_tick,
		"to_tick": to_tick,
		"limit": 50,
	}


func _check_window_bounds(failures: Array) -> void:
	var events := [
		{"type": "AGENT_CREATED", "tick": 0, "sequence": 0, "event_id": "e0"},
		{"type": "AGENT_DIED", "tick": 31, "sequence": 0, "event_id": "e31"},
	]
	var body := _window_body(0, 31, events, {"after_tick": 31, "after_sequence": 0})
	var parsed := HistoryMapModels.parse_marker_window(
		body, _expected(0, 31), ["population"]
	)
	if not bool(parsed.get("ok", false)):
		failures.append("head-bounded marker page should parse")
		return
	var rows: Array = parsed.get("rows", [])
	if rows.size() != 2:
		failures.append("both boundary receipts should be retained")
	if int(rows[0].get("boundary", -1)) != 1 or int(rows[1].get("boundary", -1)) != 32:
		failures.append("a receipt at T must seek the T+1 boundary")
	if str(parsed.get("next_cursor", "")) != "31:0":
		failures.append("the continuation must equal the last visible key")


func _check_dense_pages(failures: Array) -> void:
	var events: Array = []
	for index in 50:
		var event_type := "AGENT_CREATED" if index % 2 == 0 else "UNKNOWN_EVENT"
		events.append({
			"type": event_type,
			"tick": index / 2,
			"sequence": index % 2,
			"event_id": "d%d" % index,
		})
	var body := _window_body(0, 24, events, {"after_tick": 24, "after_sequence": 1})
	var parsed := HistoryMapModels.parse_marker_window(
		body, _expected(0, 24), ["population"]
	)
	if not bool(parsed.get("ok", false)):
		failures.append("a full dense page should parse: %s" % str(parsed.get("reason_code", "")))
		return
	if (parsed.get("rows", []) as Array).size() != 25:
		failures.append("dense page should retain only matching categories")
	if str(parsed.get("next_cursor", "")) != "24:1":
		failures.append("dense page should expose the explicit next cursor")
	var later := _window_body(0, 24, [
		{"type": "PROJECT_COMPLETED", "tick": 20, "sequence": 2, "event_id": "late"},
	], null)
	var later_parsed := HistoryMapModels.parse_marker_window(
		later, _expected(0, 24), ["infrastructure"]
	)
	if not bool(later_parsed.get("ok", false)):
		failures.append("a late matching marker after no-match pages should parse")
	elif (later_parsed.get("rows", []) as Array).size() != 1:
		failures.append("a late matching marker must remain reachable")


func _check_invalid_pages(failures: Array) -> void:
	var duplicate := [
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "a"},
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "b"},
	]
	var duplicate_body := _window_body(0, 2, duplicate, null)
	if bool(HistoryMapModels.parse_marker_window(
		duplicate_body, _expected(0, 2), ["population"]
	).get("ok", false)):
		failures.append("duplicate receipt pairs must fail closed")
	var legacy := _window_body(0, 2, [
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "a"},
	], null)
	legacy.erase("event_window")
	if bool(HistoryMapModels.parse_marker_window(
		legacy, _expected(0, 2), ["population"]
	).get("ok", false)):
		failures.append("a legacy reply without an echoed window must be unsupported")
	var bad_cursor := _window_body(0, 2, [
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "a"},
	], {"after_tick": 9, "after_sequence": 0})
	if bool(HistoryMapModels.parse_marker_window(
		bad_cursor, _expected(0, 2), ["population"]
	).get("ok", false)):
		failures.append("a cursor outside the window must fail closed")
	var nonadvancing := _window_body(0, 2, [
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "a"},
	], {"after_tick": 0, "after_sequence": 0})
	if bool(HistoryMapModels.parse_marker_window(
		nonadvancing, _expected(0, 2), ["population"]
	).get("ok", false)):
		failures.append("a nonadvancing cursor must fail closed")
	var wrong_count := _window_body(0, 2, [
		{"type": "AGENT_CREATED", "tick": 1, "sequence": 0, "event_id": "a"},
	], null)
	wrong_count["count"] = 2
	if bool(HistoryMapModels.parse_marker_window(
		wrong_count, _expected(0, 2), ["population"]
	).get("ok", false)):
		failures.append("a mismatched page count must fail closed")


func _source(calls: Array) -> HistorySource:
	var source = HistorySource.new()
	source.set_sidecar_transport(
		func(route: String, _path: String, query: Dictionary, _capability: String, _root: String, _limit: int) -> void:
			calls.append({"route": route, "query": query.duplicate(true)}),
		func(_reason: String) -> void:
			calls.append({"cleared": true}),
	)
	source.set_read_scope({
		"run_id": "run-1",
		"layout_id": "layout-1",
		"head": 64,
		"tick": 63,
		"epoch": 1,
		"credential_generation": 0,
	})
	return source


func _descriptor(cursor: String) -> Dictionary:
	var query := HistoryMapModels.marker_query(0, 2, cursor, 50)
	return {
		"lane": "markers",
		"kind": "marker_window",
		"path": "/v1/simulations/run-1/observer/events",
		"query": query,
		"capability": "inspection",
		"evidence_class": "OBJECTIVE",
		"scope_key": "markers:0:2:%s" % cursor,
		"enabled_categories": ["population"],
		"page_rows": 50,
		"single_page": true,
		"cursor_param": "scan",
		"expected": _expected(0, 2),
	}


func _check_source_paging(failures: Array) -> void:
	var calls: Array = []
	var source = _source(calls)
	source.request_read_plan([_descriptor("")])
	var routed := _routed(calls)
	var first: Dictionary = routed[0] if not routed.is_empty() else {}
	var query: Dictionary = first.get("query", {})
	if not bool(query.get("include_scan_cursor", false)):
		failures.append("the source must request the bounded scan continuation")
	var route := str(source._active.get("route", ""))
	source.handle_sidecar(route, _window_body(0, 2, [
		{"type": "AGENT_CREATED", "tick": 2, "sequence": 1, "event_id": "a"},
	], {"after_tick": 2, "after_sequence": 1}), "", 200)
	var state: Dictionary = source.lane_state("markers")
	if str(state.get("status", "")) != "partial":
		failures.append("a page with a continuation should stay partial")
	if str(state.get("next_cursor", "")) != "2:1":
		failures.append("the source must retain the next scan cursor")
	if _routed(calls).size() != 1:
		failures.append("marker paging must wait for an explicit Next request")
	calls.clear()
	source.request_read_plan([_descriptor("2:1")])
	var next_routed := _routed(calls)
	var next_query: Dictionary = (next_routed[0] if not next_routed.is_empty() else {}).get("query", {})
	if int(next_query.get("after_tick", -1)) != 2 or int(next_query.get("after_sequence", -1)) != 1:
		failures.append("Next must resume at the confirmed scan cursor")
	source = null


func _routed(calls: Array) -> Array:
	var out: Array = []
	for call in calls:
		if call.has("route"):
			out.append(call)
	return out
