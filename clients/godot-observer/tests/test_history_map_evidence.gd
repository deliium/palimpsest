extends RefCounted

const HistoryMapPlan := preload("res://scripts/presentation/history_map_plan.gd")
const HistoryMapModels := preload("res://scripts/protocol/history_map_models.gd")

const DIGEST := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_check_objective_plan(failures)
	_check_occupancy_comparison(failures)
	_check_trade_parser(failures)
	_check_organization_parser(failures)
	_check_fragmentation_parser(failures)
	_check_civilization_overlay(failures)
	_check_marker_window(failures)
	_check_render_model(failures)
	return failures


func _check_render_model(failures: Array) -> void:
	var plan: Dictionary = HistoryMapPlan.from_frame(_frame())
	var lanes := {
		"trade": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"corridor_id": "c1", "origin_id": "a", "destination_id": "b", "transfer_count": 3, "window_index": 1},
			{"corridor_id": "c2", "origin_id": "a", "destination_id": "missing", "transfer_count": 1, "window_index": 1},
		]},
		"infrastructure": {"status": "available", "evidence_class": "OBJECTIVE", "rows": [
			{"asset_id": "well-1", "location_id": "a"},
		]},
	}
	var model: Dictionary = HistoryMapPlan.build_render(
		plan, lanes, ["population", "migration", "trade", "infrastructure"]
	)
	if not bool(model.get("ok", false)):
		failures.append("render model failed")
		return
	if (model.get("links", []) as Array).size() != 2:
		failures.append("one migration and one proved trade link should draw")
	if (model.get("unplaced", []) as Array).is_empty():
		failures.append("a trade row without both endpoints must stay unplaced")
	if (model.get("glyphs", []) as Array).size() < 4:
		failures.append("population and infrastructure glyphs should draw")
	var pinned: Dictionary = HistoryMapPlan.occupancy_snapshot(plan)
	var next := _frame()
	next["agents"][0]["location_id"] = "c"
	var compared: Dictionary = HistoryMapPlan.build_render(
		HistoryMapPlan.from_frame(next), lanes, ["population"], pinned
	)
	if (compared.get("comparison", []) as Array).is_empty():
		failures.append("pinned comparison should surface signed changes")


func _check_marker_window(failures: Array) -> void:
	var body := {
		"run_id": "run-1",
		"event_window": {"from_tick": 0, "to_tick": 2},
		"events": [
			{"type": "AGENT_CREATED", "tick": 0, "sequence": 0, "event_id": "e1"},
			{"type": "PROJECT_COMPLETED", "tick": 1, "sequence": 0, "event_id": "e2"},
			{"type": "UNKNOWN_EVENT", "tick": 2, "sequence": 0, "event_id": "e3"},
		],
		"scan_cursor": {"after_tick": 2, "after_sequence": 0},
	}
	var parsed: Dictionary = HistoryMapModels.parse_marker_window(
		body,
		{"run_id": "run-1", "from_tick": 0, "to_tick": 2},
		["population", "infrastructure"],
	)
	if not bool(parsed.get("ok", false)):
		failures.append("marker window should parse")
		return
	if (parsed.get("rows", []) as Array).size() != 2:
		failures.append("unknown event categories must be excluded")
	var first: Dictionary = parsed["rows"][0]
	if int(first.get("boundary", -1)) != 1:
		failures.append("a receipt at T must navigate to T+1")
	if str(parsed.get("next_cursor", "")) != "2:0":
		failures.append("scan continuation should be preserved")
	var wrong: Dictionary = HistoryMapModels.parse_marker_window(
		body,
		{"run_id": "run-1", "from_tick": 0, "to_tick": 1},
		["population"],
	)
	if bool(wrong.get("ok", false)):
		failures.append("a mismatched echoed window must fail closed")


func _load_fixture(name: String) -> Variant:
	return JSON.parse_string(FileAccess.get_file_as_string(
		"res://fixtures/protocol/civilization/" + name
	))


func _check_civilization_overlay(failures: Array) -> void:
	var expected := {"run_id": "run-capture", "tick": 4, "layer": "settlements"}
	var parsed: Dictionary = HistoryMapModels.parse_civilization_overlay(
		_load_fixture("overlay_settlements.json"), expected
	)
	if not bool(parsed.get("ok", false)):
		failures.append("settlement overlay should parse: %s" % str(parsed.get("reason_code", "")))
	elif (parsed.get("rows", []) as Array).is_empty():
		failures.append("settlement overlay should retain typed rows")
	var wrong_layer: Dictionary = HistoryMapModels.parse_civilization_overlay(
		_load_fixture("overlay_settlements.json"),
		{"run_id": "run-capture", "tick": 4, "layer": "technology"},
	)
	if bool(wrong_layer.get("ok", false)):
		failures.append("an overlay from another layer must fail closed")
	var markers = _load_fixture("markers_positive.json")
	var marker_rows: Dictionary = HistoryMapModels.parse_civilization_markers(
		markers,
		{
			"run_id": str(markers.get("run_id", "")),
			"boundary": -1,
			"marker_type": "institution_transition",
		},
	)
	if not bool(marker_rows.get("ok", false)):
		failures.append("institution marker page should parse")


func _frame() -> Dictionary:
	return {
		"tick": 12,
		"revision": 5,
		"locations": [
			{"location_id": "a", "name": "A", "region_id": "r1", "region_label": "R1"},
			{"location_id": "b", "name": "B", "region_id": "r1", "region_label": "R1"},
			{"location_id": "c", "name": "C", "region_id": null},
		],
		"structures": [
			{"location_id": "a"},
			{"location_id": "a"},
			{"location_id": "b"},
		],
		"agents": [
			{"entity_id": "one", "location_id": "a", "life_status": "alive"},
			{"entity_id": "two", "location_id": "a", "life_status": "dead"},
			{"entity_id": "three", "location_id": "b", "life_status": "alive", "journey": {
				"origin_location_id": "b",
				"destination_location_id": "a",
				"phase": "preparing",
			}},
			{"entity_id": "four", "location_id": "c", "life_status": "alive"},
			{"entity_id": "five", "location_id": "unknown", "life_status": "alive"},
		],
	}


func _check_objective_plan(failures: Array) -> void:
	var plan: Dictionary = HistoryMapPlan.from_frame(_frame())
	if not bool(plan.get("ok", false)):
		failures.append("objective plan failed")
		return
	if int(plan.get("living_total", -1)) != 4 or int(plan.get("unplaced_living", -1)) != 1:
		failures.append("living totals should come from the full roster")
	if int(plan.get("structure_total", -1)) != 3:
		failures.append("structure total wrong")
	var by_id := {}
	for row in plan.get("locations", []):
		by_id[str(row.get("location_id", ""))] = row
	if int(by_id.get("a", {}).get("living", -1)) != 1:
		failures.append("destination occupancy must not be synthesized for a journey")
	if int(by_id.get("b", {}).get("living", -1)) != 1:
		failures.append("a traveler must stay counted at the folded origin")
	if int(by_id.get("a", {}).get("structures", -1)) != 2:
		failures.append("structure counts must stay exact")
	if int(by_id.get("c", {}).get("living", -1)) != 1:
		failures.append("a zero-body layout location should still be listed")
	if int(plan.get("journey_total", -1)) != 1 or int(plan.get("placed_journeys", -1)) != 1:
		failures.append("journey endpoints should be preserved")
	var journeys: Array = plan.get("journeys", [])
	if str(journeys[0].get("origin", "")) != "b" or str(journeys[0].get("destination", "")) != "a":
		failures.append("journey origin/destination drifted")
	var regions := {}
	for row in plan.get("regions", []):
		regions[str(row.get("region_key", ""))] = row
	if int(regions.get("r1", {}).get("living", -1)) != 2:
		failures.append("region grouping should use frame membership")
	if int(regions.get(HistoryMapPlan.UNASSIGNED, {}).get("living", -1)) != 1:
		failures.append("unassigned region should stay visible")


func _check_occupancy_comparison(failures: Array) -> void:
	var first = HistoryMapPlan.from_frame(_frame())
	var pinned: Dictionary = HistoryMapPlan.occupancy_snapshot(first)
	var next := _frame()
	next["tick"] = 20
	next["agents"][0]["location_id"] = "c"
	var compared: Dictionary = HistoryMapPlan.compare_occupancy(HistoryMapPlan.from_frame(next), pinned)
	if not bool(compared.get("ok", false)):
		failures.append("occupancy comparison failed")
		return
	var rows := {}
	for row in compared.get("rows", []):
		rows[str(row.get("location_id", ""))] = row
	if int(rows.get("a", {}).get("change", 0)) != -1:
		failures.append("decline should be signed")
	if int(rows.get("c", {}).get("change", 0)) != 1:
		failures.append("growth should be signed")
	if str(rows.get("a", {}).get("direction", "")) != "declined":
		failures.append("decline direction missing")


func _trade_body(window_index: int, next_key: Variant = null) -> Dictionary:
	return {
		"schema_version": "observer-v4-representation-v1",
		"run_id": "run-1",
		"channel": "ANALYTICAL",
		"family": "trade",
		"requested_cursor": {"tick": 64, "through_sequence": null},
		"resolved_cursor": {"tick": 64, "through_sequence": null},
		"coverage": {"status": "available", "basis": "retained_publication", "completeness": "complete"},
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


func _check_trade_parser(failures: Array) -> void:
	var expected := {"run_id": "run-1", "family": "trade", "tick": 64, "through_sequence": null, "revision": null}
	var parsed: Dictionary = HistoryMapModels.parse_trade_page(_trade_body(1), expected, 1)
	if not bool(parsed.get("ok", false)) or (parsed.get("rows", []) as Array).size() != 1:
		failures.append("trade page should parse its retained window: %s" % str(parsed.get("reason_code", "")))
	var mismatch: Dictionary = HistoryMapModels.parse_trade_page(_trade_body(2), expected, 1)
	if bool(mismatch.get("ok", false)):
		failures.append("a row from another trade window must fail closed")


func _check_organization_parser(failures: Array) -> void:
	var expected := {
		"as_of": 12,
		"first_seen_boundary": 12,
		"snapshot_digest": DIGEST,
	}
	var body := {
		"snapshot_digest": DIGEST,
		"publication_id": "org-edge-1",
		"as_of": 12,
		"ticks_committed": 12,
		"last_covered_boundary": 12,
		"coverage": [{"status": "captured", "count": 1}],
		"items": [{
			"node_id": "org-node-1",
			"owner_agent_id": "owner-1",
			"organization_id": "org-1",
			"creation_tick": 12,
			"first_seen_boundary": 12,
		}],
		"next_cursor": null,
	}
	var parsed: Dictionary = HistoryMapModels.parse_organization_first_observed(body, expected)
	if not bool(parsed.get("ok", false)) or (parsed.get("rows", []) as Array).size() != 1:
		failures.append("organization first observation page failed")
	var other: Dictionary = HistoryMapModels.parse_organization_first_observed(
		body, {"as_of": 12, "first_seen_boundary": 11, "snapshot_digest": DIGEST}
	)
	if bool(other.get("ok", false)):
		failures.append("a node first observed elsewhere must fail closed")


func _check_fragmentation_parser(failures: Array) -> void:
	var expected := {"snapshot_digest": DIGEST, "target_window_start": 64}
	var body := {
		"snapshot_digest": DIGEST,
		"items": [
			{
				"transition_id": "t1",
				"source_id": "civ-a",
				"target_id": "civ-b",
				"source_window_start": 32,
				"target_window_start": 64,
				"labels": ["fragmentation"],
				"added_region_ids": [],
				"removed_region_ids": ["r2"],
			},
			{
				"transition_id": "t2",
				"source_id": "civ-a",
				"target_id": "civ-c",
				"source_window_start": 32,
				"target_window_start": 64,
				"labels": ["continuation"],
				"added_region_ids": [],
				"removed_region_ids": [],
			},
		],
	}
	var parsed: Dictionary = HistoryMapModels.parse_fragmentation_transitions(body, expected)
	if not bool(parsed.get("ok", false)) or (parsed.get("rows", []) as Array).size() != 1:
		failures.append("only fragmentation-labelled transitions may be admitted")
	var other := body.duplicate(true)
	other["items"][0]["target_window_start"] = 96
	if bool(HistoryMapModels.parse_fragmentation_transitions(other, expected).get("ok", false)):
		failures.append("a transition from another target window must fail closed")
