extends RefCounted

## Pure accepted-frame facts for the historical map.
##
## Only the accepted replay frame is read. Nothing here interpolates occupancy,
## invents a mid-edge position, or assigns a generation. Travelers stay counted
## at their folded origin; destination occupancy is never synthesized.

const UNASSIGNED := "__unassigned__"
const UNASSIGNED_LABEL := "Unassigned region"


static func from_frame(world: Variant) -> Dictionary:
	if world == null:
		return {"ok": false, "reason_code": "missing_world"}
	var tick := int(_field(world, "tick", -1))
	if tick < 0:
		return {"ok": false, "reason_code": "invalid_frame"}
	var locations := _world_locations(world)
	var location_ids: Array = locations.keys()
	location_ids.sort()
	var living := {}
	var bodies := {}
	var journeys: Array = []
	var unplaced_living := 0
	for agent in _as_array(_field(world, "agents", [])):
		var entity_id := str(_field(agent, "entity_id", ""))
		var location_id := str(_field(agent, "location_id", ""))
		if str(_field(agent, "life_status", "")) == "alive":
			if locations.has(location_id):
				living[location_id] = int(living.get(location_id, 0)) + 1
				if not bodies.has(location_id):
					bodies[location_id] = []
				bodies[location_id].append(entity_id)
			else:
				unplaced_living += 1
		var journey: Variant = _field(agent, "journey", null)
		if journey == null:
			continue
		journeys.append({
			"entity_id": entity_id,
			"origin": str(_field(journey, "origin_location_id", location_id)),
			"destination": str(_field(journey, "destination_location_id", "")),
			"phase": str(_field(journey, "phase", "")),
			"phase_label": _phase_label(str(_field(journey, "phase", ""))),
			"body_count": 1,
			"origin_placed": locations.has(str(_field(journey, "origin_location_id", location_id))),
			"destination_placed": locations.has(str(_field(journey, "destination_location_id", ""))),
		})
	var structures := {}
	for structure in _as_array(_field(world, "structures", [])):
		var structure_location := str(_field(structure, "location_id", ""))
		if structure_location != "":
			structures[structure_location] = int(structures.get(structure_location, 0)) + 1
	var region_counts := {}
	var region_structures := {}
	var rows: Array = []
	for location_id in location_ids:
		var location: Variant = locations[location_id]
		var region_id: Variant = _field(location, "region_id", null)
		var region_key := UNASSIGNED if region_id == null or str(region_id) == "" else str(region_id)
		var count := int(living.get(location_id, 0))
		var structure_count := int(structures.get(location_id, 0))
		region_counts[region_key] = int(region_counts.get(region_key, 0)) + count
		region_structures[region_key] = int(region_structures.get(region_key, 0)) + structure_count
		rows.append({
			"location_id": location_id,
			"label": str(_field(location, "display_name", _field(location, "name", location_id))),
			"region_id": region_id,
			"region_key": region_key,
			"region_label": (
				UNASSIGNED_LABEL
				if region_key == UNASSIGNED
				else str(_field(location, "region_label", region_key))
			),
			"living": count,
			"structures": structure_count,
			"bodies": bodies.get(location_id, []).duplicate(),
			"placed": true,
		})
	var placed_journeys := 0
	var unplaced_journeys := 0
	var grouped: Dictionary = {}
	for journey in journeys:
		var key := "%s|%s|%s" % [
			str(journey.get("origin", "")),
			str(journey.get("destination", "")),
			str(journey.get("phase", "")),
		]
		if not grouped.has(key):
			grouped[key] = {
				"origin": str(journey.get("origin", "")),
				"destination": str(journey.get("destination", "")),
				"phase": str(journey.get("phase", "")),
				"phase_label": str(journey.get("phase_label", "")),
				"body_count": 0,
				"origin_placed": bool(journey.get("origin_placed", false)),
				"destination_placed": bool(journey.get("destination_placed", false)),
			}
		grouped[key]["body_count"] = int(grouped[key]["body_count"]) + 1
	var flows: Array = grouped.values()
	flows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		var left_key := "%s|%s|%s" % [left.get("origin", ""), left.get("destination", ""), left.get("phase", "")]
		var right_key := "%s|%s|%s" % [right.get("origin", ""), right.get("destination", ""), right.get("phase", "")]
		return left_key < right_key
	)
	for flow in flows:
		if bool(flow.get("origin_placed", false)):
			placed_journeys += int(flow.get("body_count", 0))
		else:
			unplaced_journeys += int(flow.get("body_count", 0))
	var region_rows: Array = []
	for region_key in region_counts.keys():
		region_rows.append({
			"region_key": region_key,
			"label": UNASSIGNED_LABEL if region_key == UNASSIGNED else region_key,
			"living": int(region_counts[region_key]),
			"structures": int(region_structures.get(region_key, 0)),
		})
	region_rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return str(left.get("region_key", "")) < str(right.get("region_key", ""))
	)
	return {
		"ok": true,
		"reason_code": "",
		"tick": tick,
		"revision": int(_field(world, "revision", 0)),
		"locations": rows,
		"regions": region_rows,
		"journeys": flows,
		"living_total": _sum(living) + unplaced_living,
		"placed_living": _sum(living),
		"unplaced_living": unplaced_living,
		"structure_total": _sum(structures),
		"placed_journeys": placed_journeys,
		"unplaced_journeys": unplaced_journeys,
		"journey_total": journeys.size(),
		"location_count": rows.size(),
		"structure_locations": structures.keys().size(),
	}


static func occupancy_snapshot(plan: Dictionary) -> Dictionary:
	## One accepted objective count map suitable for a later pinned comparison.
	if not bool(plan.get("ok", false)):
		return {}
	var counts := {}
	for row in plan.get("locations", []):
		counts[str(row.get("location_id", ""))] = int(row.get("living", 0))
	return {
		"tick": int(plan.get("tick", -1)),
		"counts": counts,
	}


static func compare_occupancy(plan: Dictionary, pinned: Dictionary) -> Dictionary:
	## Signed per-location change from the pinned boundary to the displayed one.
	if pinned.is_empty() or not bool(plan.get("ok", false)):
		return {"ok": false, "reason_code": "comparison_unavailable"}
	if int(pinned.get("tick", -1)) < 0:
		return {"ok": false, "reason_code": "comparison_unavailable"}
	var current: Dictionary = occupancy_snapshot(plan).get("counts", {})
	var previous: Dictionary = pinned.get("counts", {})
	var keys: Array = []
	for key in current.keys():
		keys.append(key)
	for key in previous.keys():
		if key not in keys:
			keys.append(key)
	keys.sort()
	var rows: Array = []
	for key in keys:
		var now := int(current.get(key, 0))
		var before := int(previous.get(key, 0))
		rows.append({
			"location_id": key,
			"pinned": before,
			"displayed": now,
			"change": now - before,
			"direction": "same" if now == before else ("grew" if now > before else "declined"),
		})
	return {
		"ok": true,
		"pinned_tick": int(pinned.get("tick", -1)),
		"displayed_tick": int(plan.get("tick", -1)),
		"rows": rows,
	}


static func build_render(
	plan: Dictionary,
	lanes: Dictionary,
	enabled: Array,
	pinned: Dictionary = {},
) -> Dictionary:
	if not bool(plan.get("ok", false)):
		return {"ok": false, "reason_code": "missing_plan", "glyphs": [], "links": [], "unplaced": []}
	var glyphs: Array = []
	var links: Array = []
	var unplaced: Array = []
	var counts := {}
	var locations: Dictionary = {}
	for row in plan.get("locations", []):
		locations[str(row.get("location_id", ""))] = row
	if "population" in enabled:
		for row in plan.get("locations", []):
			glyphs.append({
				"kind": "population",
				"id": str(row.get("location_id", "")),
				"location_id": str(row.get("location_id", "")),
				"label": str(row.get("label", "")),
				"count": int(row.get("living", 0)),
				"evidence": "OBJECTIVE",
			})
		counts["population"] = {
			"lane": "population",
			"status": "available",
			"reason_code": "",
			"retained": (plan.get("locations", []) as Array).size(),
			"truncated": false,
		}
	if "migration" in enabled:
		for flow in plan.get("journeys", []):
			var origin := str(flow.get("origin", ""))
			var destination := str(flow.get("destination", ""))
			if bool(flow.get("origin_placed", false)) and bool(flow.get("destination_placed", false)):
				links.append({
					"kind": "migration",
					"id": "%s>%s" % [origin, destination],
					"origin_id": origin,
					"destination_id": destination,
					"phase": str(flow.get("phase", "")),
					"count": int(flow.get("body_count", 0)),
					"evidence": "OBJECTIVE",
				})
			else:
				unplaced.append({
					"lane": "migration",
					"label": "%s -> %s" % [origin, destination],
					"reason": "missing_endpoint",
				})
	var lane_glyph_lanes := ["settlements", "infrastructure", "institutions", "technology"]
	for lane in lane_glyph_lanes:
		if lane not in enabled:
			continue
		var state: Dictionary = lanes.get(lane, {})
		counts[lane] = _count_state(lane, state)
		if str(state.get("status", "")) not in ["available", "partial"]:
			continue
		for row in state.get("rows", []):
			var location_id: Variant = row.get("location_id", null)
			if location_id != null and locations.has(str(location_id)):
				glyphs.append({
					"kind": lane,
					"id": str(row.get("row_id", row.get("asset_id", row.get("candidate_id", row.get("institution_id", row.get("knowledge_id", "")))))),
					"location_id": str(location_id),
					"label": _lane_label(lane, row),
					"count": 1,
					"evidence": str(state.get("evidence_class", "ANALYTICAL")),
				})
			else:
				unplaced.append({
					"lane": lane,
					"label": _lane_label(lane, row),
					"reason": "missing_placement",
				})
	if "migration" in enabled:
		counts["migration"] = _count_state("migration", lanes.get("migration", {}))
	if "trade" in enabled:
		var trade: Dictionary = lanes.get("trade", {})
		counts["trade"] = _count_state("trade", trade)
		for row in trade.get("rows", []):
			var origin := str(row.get("origin_id", ""))
			var destination := str(row.get("destination_id", ""))
			if locations.has(origin) and locations.has(destination):
				links.append({
					"kind": "trade",
					"id": str(row.get("corridor_id", "")),
					"origin_id": origin,
					"destination_id": destination,
					"count": int(row.get("transfer_count", 0)),
					"evidence": "ANALYTICAL",
					"window_index": int(row.get("window_index", -1)),
				})
			else:
				unplaced.append({
					"lane": "trade",
					"label": "%s -> %s" % [origin, destination],
					"reason": "missing_endpoint",
				})
	for lane in ["organizations", "fragmentation", "institutions", "technology"]:
		if lane not in enabled:
			continue
		var state: Dictionary = lanes.get(lane, {})
		counts[lane] = _count_state(lane, state)
		if str(state.get("status", "")) not in ["available", "partial"]:
			continue
		for row in state.get("rows", []):
			if bool(row.get("placed", false)):
				continue
			unplaced.append({
				"lane": lane,
				"label": _lane_label(lane, row),
				"reason": "unplaced_evidence",
			})
	var comparison: Array = []
	if not pinned.is_empty():
		var compared := compare_occupancy(plan, pinned)
		if bool(compared.get("ok", false)):
			for row in compared.get("rows", []):
				if int(row.get("change", 0)) != 0:
					comparison.append(row)
	glyphs.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if str(left.get("kind", "")) != str(right.get("kind", "")):
			return str(left.get("kind", "")) < str(right.get("kind", ""))
		return str(left.get("id", "")) < str(right.get("id", ""))
	)
	links.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if str(left.get("kind", "")) != str(right.get("kind", "")):
			return str(left.get("kind", "")) < str(right.get("kind", ""))
		return str(left.get("id", "")) < str(right.get("id", ""))
	)
	var total_glyphs := glyphs.size()
	var total_links := links.size()
	return {
		"ok": true,
		"tick": int(plan.get("tick", -1)),
		"glyphs": glyphs.slice(0, 256),
		"links": links.slice(0, 128),
		"total_glyphs": total_glyphs,
		"total_links": total_links,
		"drawn_glyphs": mini(total_glyphs, 256),
		"drawn_links": mini(total_links, 128),
		"unplaced": unplaced.slice(0, 100),
		"total_unplaced": unplaced.size(),
		"comparison": comparison,
		"lane_counts": counts,
	}


static func _count_state(lane: String, state: Dictionary) -> Dictionary:
	return {
		"lane": lane,
		"status": str(state.get("status", "off")),
		"reason_code": str(state.get("reason_code", "")),
		"retained": int(state.get("retained", (state.get("rows", []) as Array).size())),
		"truncated": bool(state.get("truncated", false)),
	}


static func _lane_label(lane: String, row: Dictionary) -> String:
	match lane:
		"settlements":
			return str(row.get("candidate_id", "settlement"))
		"infrastructure":
			return str(row.get("asset_id", row.get("kind", "asset")))
		"organizations":
			return str(row.get("organization_id", "organization"))
		"institutions":
			return str(row.get("institution_id", "institution"))
		"technology":
			return str(row.get("knowledge_id", "technology"))
		"fragmentation":
			return "%s -> %s" % [row.get("source_id", ""), row.get("target_id", "")]
		_:
			return "evidence"


static func _phase_label(phase: String) -> String:
	match phase:
		"preparing":
			return "preparing"
		"capacity_wait":
			return "waiting for capacity"
		_:
			return phase


static func _world_locations(world: Variant) -> Dictionary:
	var found := {}
	for location in _as_array(_field(world, "locations", [])):
		var location_id := str(_field(location, "location_id", ""))
		if location_id == "":
			continue
		found[location_id] = location
	return found


static func _sum(values: Dictionary) -> int:
	var total := 0
	for value in values.values():
		total += int(value)
	return total


static func _as_array(value: Variant) -> Array:
	return value if typeof(value) == TYPE_ARRAY else []


static func _field(value: Variant, key: String, fallback: Variant = null) -> Variant:
	if typeof(value) == TYPE_DICTIONARY:
		return value.get(key, fallback)
	if value != null and typeof(value) == TYPE_OBJECT and value.get(key) != null:
		return value.get(key)
	return fallback
