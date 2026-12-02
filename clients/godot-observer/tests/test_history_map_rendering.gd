extends RefCounted

const HistoryMapPlan := preload("res://scripts/presentation/history_map_plan.gd")
const HistoryMapModels := preload("res://scripts/protocol/history_map_models.gd")

const DIGEST := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_check_nine_lanes(failures)
	_check_missing_and_unavailable(failures)
	_check_comparison_reversal(failures)
	_check_caps_and_clearing(failures)
	_check_fragmentation_proof(failures)
	return failures


func _frame(tick: int = 12) -> Dictionary:
	return {
		"tick": tick,
		"revision": tick,
		"locations": [
			{"location_id": "a", "name": "A", "region_id": "r1", "region_label": "R1"},
			{"location_id": "b", "name": "B", "region_id": "r1", "region_label": "R1"},
			{"location_id": "c", "name": "C", "region_id": null},
		],
		"structures": [{"location_id": "a"}, {"location_id": "b"}],
		"agents": [
			{"entity_id": "one", "location_id": "a", "life_status": "alive"},
			{"entity_id": "two", "location_id": "b", "life_status": "alive", "journey": {
				"origin_location_id": "b",
				"destination_location_id": "a",
				"phase": "preparing",
			}},
			{"entity_id": "three", "location_id": "c", "life_status": "alive"},
		],
	}


func _lanes() -> Dictionary:
	return {
		"settlements": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"candidate_id": "s1", "location_id": "a"},
			{"candidate_id": "s2", "placed": false},
		]},
		"infrastructure": {"status": "available", "evidence_class": "OBJECTIVE", "rows": [
			{"asset_id": "i1", "location_id": "a", "kind": "well"},
			{"asset_id": "i2", "location_id": "missing", "kind": "road"},
		]},
		"migration": {"status": "available", "evidence_class": "OBJECTIVE", "rows": []},
		"population": {"status": "available", "evidence_class": "OBJECTIVE", "rows": []},
		"trade": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"corridor_id": "t1", "origin_id": "a", "destination_id": "b", "transfer_count": 2, "window_index": 0},
			{"corridor_id": "t2", "origin_id": "a", "destination_id": "absent", "transfer_count": 1, "window_index": 0},
		]},
		"organizations": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"organization_id": "o1", "placed": false},
		]},
		"institutions": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"institution_id": "n1", "location_id": "b"},
			{"institution_id": "n2", "placed": false},
		]},
		"technology": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"knowledge_id": "k1", "location_id": "c"},
		]},
		"fragmentation": {"status": "available", "evidence_class": "ANALYTICAL", "rows": [
			{"transition_id": "f1", "source_id": "civ-a", "target_id": "civ-b", "placed": false},
		]},
	}


const ALL_LANES := [
	"settlements", "infrastructure", "migration", "population", "trade",
	"organizations", "institutions", "technology", "fragmentation",
]


func _check_nine_lanes(failures: Array) -> void:
	var plan := HistoryMapPlan.from_frame(_frame())
	var model := HistoryMapPlan.build_render(plan, _lanes(), ALL_LANES)
	if not bool(model.get("ok", false)):
		failures.append("nine-channel render failed")
		return
	var glyph_kinds := {}
	for glyph in model.get("glyphs", []):
		glyph_kinds[str(glyph.get("kind", ""))] = true
	for kind in ["population", "settlements", "infrastructure", "institutions", "technology"]:
		if not glyph_kinds.has(kind):
			failures.append("missing positive glyph channel %s" % kind)
	var link_kinds := {}
	for link in model.get("links", []):
		link_kinds[str(link.get("kind", ""))] = true
	for kind in ["migration", "trade"]:
		if not link_kinds.has(kind):
			failures.append("missing positive link channel %s" % kind)
	var unplaced_lanes := {}
	for row in model.get("unplaced", []):
		unplaced_lanes[str(row.get("lane", ""))] = str(row.get("reason", ""))
	for lane in ["settlements", "infrastructure", "organizations", "institutions", "fragmentation"]:
		if not unplaced_lanes.has(lane):
			failures.append("unplaced evidence for %s should stay inspectable" % lane)
	var counts: Dictionary = model.get("lane_counts", {})
	for lane in ALL_LANES:
		if not counts.has(lane):
			failures.append("lane count missing for %s" % lane)
	if str((counts.get("infrastructure", {}) as Dictionary).get("status", "")) != "available":
		failures.append("infrastructure status should be preserved")
	if not _has_evidence(model, "OBJECTIVE") or not _has_evidence(model, "ANALYTICAL"):
		failures.append("objective and analytical evidence must stay distinct")


func _has_evidence(model: Dictionary, evidence: String) -> bool:
	for glyph in model.get("glyphs", []):
		if str(glyph.get("evidence", "")) == evidence:
			return true
	for link in model.get("links", []):
		if str(link.get("evidence", "")) == evidence:
			return true
	return false


func _check_missing_and_unavailable(failures: Array) -> void:
	var plan := HistoryMapPlan.from_frame(_frame())
	var lanes := _lanes()
	lanes["settlements"] = {"status": "unavailable", "reason_code": "not_captured", "rows": [{"candidate_id": "s1", "location_id": "a"}]}
	lanes["trade"]["status"] = "partial"
	lanes["technology"]["rows"] = [{"knowledge_id": "k1", "location_id": "absent"}]
	var model := HistoryMapPlan.build_render(plan, lanes, ["settlements", "trade", "technology"])
	if not (model.get("glyphs", []) as Array).is_empty():
		failures.append("an unavailable lane must not draw retained rows")
	if (model.get("links", []) as Array).size() != 1:
		failures.append("a partial trade lane should draw its proved link only")
	var reasons := {}
	for row in model.get("unplaced", []):
		reasons[str(row.get("reason", ""))] = true
	if not reasons.has("missing_placement") or not reasons.has("missing_endpoint"):
		failures.append("missing placement and missing endpoints must stay separate")


func _check_comparison_reversal(failures: Array) -> void:
	var later_frame := _frame(20)
	later_frame["agents"][0]["location_id"] = "c"
	var later := HistoryMapPlan.from_frame(later_frame)
	var pinned := HistoryMapPlan.occupancy_snapshot(later)
	var earlier := HistoryMapPlan.from_frame(_frame(12))
	var compared := HistoryMapPlan.compare_occupancy(earlier, pinned)
	if not bool(compared.get("ok", false)):
		failures.append("reversed occupancy comparison failed")
		return
	var rows := {}
	for row in compared.get("rows", []):
		rows[str(row.get("location_id", ""))] = row
	if int(rows.get("a", {}).get("change", 0)) != 1:
		failures.append("moving from a later pin to an earlier tick must stay signed")
	if int(rows.get("a", {}).get("pinned", -1)) != 0 or int(rows.get("a", {}).get("displayed", -1)) != 1:
		failures.append("both comparison endpoints must be retained")
	if str(rows.get("a", {}).get("direction", "")) != "grew":
		failures.append("comparison direction should follow displayed minus pinned")


func _check_caps_and_clearing(failures: Array) -> void:
	var frame := _frame()
	var locations: Array = []
	for index in 300:
		locations.append({"location_id": "l%03d" % index, "name": "L%d" % index})
	frame["locations"] = locations
	frame["agents"] = [{"entity_id": "one", "location_id": "l000", "life_status": "alive"}]
	var model := HistoryMapPlan.build_render(
		HistoryMapPlan.from_frame(frame), {}, ["population"]
	)
	if int(model.get("total_glyphs", 0)) != 300 or int(model.get("drawn_glyphs", 0)) != 256:
		failures.append("population drawing must cap at 256 while reporting the total")
	var glyphs: Array = model.get("glyphs", [])
	if glyphs.is_empty() or str(glyphs[0].get("id", "")) != "l000":
		failures.append("capped glyphs must keep the stable ordered prefix")
	var cleared := HistoryMapPlan.build_render(HistoryMapPlan.from_frame(_frame()), {}, [])
	if not (cleared.get("glyphs", []) as Array).is_empty() or not (cleared.get("links", []) as Array).is_empty():
		failures.append("disabled lanes must clear their glyphs and links")
	var tick := int(cleared.get("tick", -1))
	if tick != 12:
		failures.append("render must report the accepted boundary tick")


func _check_fragmentation_proof(failures: Array) -> void:
	var rows := [
		{"window_start": 32, "window_end": 64, "status": "matched", "complete": true},
		{"window_start": 64, "window_end": 96, "status": "matched", "complete": true},
	]
	var proof := HistoryMapModels.fragmentation_window_proof(rows, 64, 96)
	if not bool(proof.get("ok", false)):
		failures.append("matched complete adjacent windows should prove fragmentation")
	if int(proof.get("source_window_start", -1)) != 32 or int(proof.get("target_window_start", -1)) != 64:
		failures.append("proof should carry both closing window starts")
	var nonmatching := rows.duplicate(true)
	nonmatching[1]["status"] = "complete_no_match"
	var blocked := HistoryMapModels.fragmentation_window_proof(nonmatching, 64, 96)
	if bool(blocked.get("ok", false)) or str(blocked.get("reason_code", "")) != "insufficient_coverage":
		failures.append("a complete nonmatching target must not prove fragmentation")
	var partial := rows.duplicate(true)
	partial[0]["complete"] = false
	if bool(HistoryMapModels.fragmentation_window_proof(partial, 64, 96).get("ok", false)):
		failures.append("incomplete coverage must not prove fragmentation")
	var missing := HistoryMapModels.fragmentation_window_proof([rows[1]], 64, 96)
	if bool(missing.get("ok", false)) or str(missing.get("reason_code", "")) != "partial":
		failures.append("a bounded page scan that cannot reach both slots stays partial")
	var body := {
		"run_id": "run-1",
		"snapshot_digest": DIGEST,
		"ticks_committed": 96,
		"items": [
			{
				"window_index": 0,
				"tick_start": 0,
				"tick_end": 32,
				"status": "insufficient_coverage",
				"coverage": [{"lane": "physical", "status": "partial", "expected": 4, "observed": 1}],
			},
			{
				"window_index": 1,
				"tick_start": 32,
				"tick_end": 64,
				"status": "matched",
				"coverage": [{"lane": "physical", "status": "complete", "expected": 4, "observed": 4}],
			},
			{
				"window_index": 2,
				"tick_start": 64,
				"tick_end": 96,
				"status": "matched",
				"coverage": [{"lane": "physical", "status": "complete", "expected": 4, "observed": 4}],
			},
		],
		"next_cursor": null,
	}
	var parsed := HistoryMapModels.parse_fragmentation_windows(
		body,
		{
			"run_id": "run-1",
			"snapshot_digest": DIGEST,
			"target_window_start": 64,
			"min_window_start": 32,
			"boundary": 96,
		},
	)
	if not bool(parsed.get("ok", false)):
		failures.append("windows page should parse: %s" % str(parsed.get("reason_code", "")))
	elif (parsed.get("rows", []) as Array).size() != 2:
		failures.append("windows before the proof range should be dropped")
	elif not bool(HistoryMapModels.fragmentation_window_proof(
		parsed.get("rows", []), 64, 96
	).get("ok", false)):
		failures.append("parsed windows should satisfy the proof")
	var out_of_coverage := body.duplicate(true)
	out_of_coverage["ticks_committed"] = 64
	if bool(HistoryMapModels.parse_fragmentation_windows(
		out_of_coverage,
		{"run_id": "run-1", "snapshot_digest": DIGEST, "target_window_start": 64, "boundary": 96},
	).get("ok", false)):
		failures.append("a boundary beyond the publication must stay unavailable")
	var gapped := {
		"snapshot_digest": DIGEST,
		"items": [{
			"transition_id": "gap",
			"source_id": "civ-a",
			"target_id": "civ-b",
			"source_window_start": 0,
			"target_window_start": 64,
			"labels": ["fragmentation"],
			"added_region_ids": [],
			"removed_region_ids": [],
		}],
	}
	if bool(HistoryMapModels.parse_fragmentation_transitions(
		gapped,
		{"snapshot_digest": DIGEST, "source_window_start": 32, "target_window_start": 64},
	).get("ok", false)):
		failures.append("a transition that skips a window must not cross the gap")
