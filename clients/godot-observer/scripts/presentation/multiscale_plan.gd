extends RefCounted

## Presentation plan for the five lenses. Pure: accepted world and ready lane
## states in, ordered bounded sections and draw intents out.

const Models := preload("res://scripts/protocol/multiscale_models.gd")

const MAX_SECTION_ROWS := 25
const EVIDENCE_LABEL := {
	"OBJECTIVE": "objective",
	"SUBJECTIVE": "owner belief",
	"ANALYTICAL": "analytical",
	"CLAIM": "published claim",
}


static func build(resolved: Dictionary, world: Variant, lanes: Dictionary, summary: Dictionary, claims_enabled: bool = false) -> Dictionary:
	var lens := str(resolved.get("lens", "location"))
	var sections: Array = []
	match lens:
		"agent":
			sections.append(_agent_section(resolved, world, summary))
			sections.append(_events_section(lanes.get("events", {}), "Individual events"))
		"location":
			sections.append(_population_section(summary))
			sections.append(_structures_section(summary))
			sections.append(_events_section(lanes.get("events", {}), "Recent activity"))
		"settlement":
			sections.append(_population_section(summary, lanes.get("settlements", {})))
			sections.append(_events_section(lanes.get("events", {}), "Activity", true))
			sections.append(_structures_section(summary))
			sections.append(_institutions_section(lanes.get("institutions", {})))
		"region":
			sections.append(_migration_section(summary))
			sections.append(_trade_section(lanes.get("trade", {})))
			sections.append(_organizations_section(lanes.get("organizations", {})))
			if claims_enabled:
				sections.append(_claims_section(lanes.get("claims", {})))
			sections.append(_events_section(lanes.get("events", {}), "Major events"))
			sections.append(_macro_section(lanes.get("macro_society", {})))
		_:
			sections.append(_migration_section(summary))
			sections.append(_trade_section(lanes.get("trade", {})))
			sections.append(_organizations_section(lanes.get("organizations", {})))
			if claims_enabled:
				sections.append(_claims_section(lanes.get("claims", {})))
			sections.append(_events_section(lanes.get("events", {}), "Major events"))
			sections.append(_macro_section(lanes.get("macro_society", {})))
	var kept: Array = []
	for section in sections:
		if section.is_empty():
			continue
		var raw_rows: Array = section.get("rows", [])
		section["truncated"] = bool(section.get("truncated", false)) or raw_rows.size() > MAX_SECTION_ROWS
		section["rows"] = raw_rows.slice(0, MAX_SECTION_ROWS)
		kept.append(section)
	return {
		"ok": true,
		"lens": lens,
		"scope_id": str(resolved.get("scope_id", "")),
		"sections": kept,
		"glyphs": _glyphs(kept, resolved, world, lens),
		"links": _links(kept),
		"semantic_only": true,
	}


static func _section(title: String, evidence: String, lane: Dictionary, rows: Array, extra: Dictionary = {}) -> Dictionary:
	var status := str(lane.get("status", ""))
	var coverage: Variant = lane.get("coverage", null)
	var coverage_text := ""
	if typeof(coverage) == TYPE_DICTIONARY:
		coverage_text = str(coverage.get("state", ""))
		if str(coverage.get("reason", "")) != "":
			coverage_text = "%s (%s)" % [coverage_text, str(coverage.get("reason", ""))]
	elif typeof(coverage) == TYPE_STRING:
		coverage_text = str(coverage)
	var section := {
		"title": title,
		"evidence_class": evidence,
		"evidence_label": EVIDENCE_LABEL.get(evidence, evidence.to_lower()),
		"status": status,
		"reason_code": str(lane.get("reason_code", "")),
		"coverage": coverage_text,
		"window": lane.get("window", null),
		"publication": lane.get("publication", null),
		"history": str(lane.get("history", "")),
		"rows": rows,
		"truncated": bool(lane.get("truncated", false)),
		"unplaced": int(lane.get("unplaced", extra.get("unplaced", 0))),
	}
	for key in extra.keys():
		section[key] = extra[key]
	return section


static func _agent_section(resolved: Dictionary, _world: Variant, summary: Dictionary) -> Dictionary:
	var anchors: Dictionary = resolved.get("anchors", {})
	var entity := str(anchors.get("entity_id", ""))
	var rows: Array = []
	if entity != "":
		rows.append({
			"kind": "agent",
			"id": entity,
			"label": "Selected body · %s" % entity,
			"location_id": str(anchors.get("location_id", "")),
		})
	return {
		"title": "Agent",
		"evidence_class": "OBJECTIVE",
		"evidence_label": EVIDENCE_LABEL["OBJECTIVE"],
		"status": "available" if entity != "" else "empty",
		"reason_code": "",
		"coverage": "",
		"window": null,
		"publication": null,
		"history": "",
		"rows": rows,
		"truncated": false,
		"unplaced": 0,
	}


static func _population_section(summary: Dictionary, settlements: Dictionary = {}) -> Dictionary:
	var rows: Array = []
	var location_id := str(summary.get("location_id", ""))
	if location_id != "":
		rows.append({
			"kind": "location",
			"id": location_id,
			"label": "Living bodies · %d" % int(summary.get("living_count", 0)),
			"location_id": location_id,
		})
	for row in settlements.get("rows", []):
		if str(row.get("location_id", "")) != location_id:
			continue
		rows.append({
			"kind": "settlement",
			"id": str(row.get("candidate_id", "")),
			"label": "Settlement candidate · %s · occupancy %d" % [
				str(row.get("status", "")), int(row.get("eligible_occupancy", 0)),
			],
			"location_id": location_id,
		})
	return {
		"title": "Population",
		"evidence_class": "OBJECTIVE",
		"evidence_label": EVIDENCE_LABEL["OBJECTIVE"],
		"status": "available" if not rows.is_empty() else "empty",
		"reason_code": "",
		"coverage": "",
		"window": null,
		"publication": null,
		"history": "",
		"rows": rows,
		"truncated": false,
		"unplaced": 0,
	}


static func _structures_section(summary: Dictionary) -> Dictionary:
	var location_id := str(summary.get("location_id", ""))
	var rows: Array = []
	if location_id != "":
		rows.append({
			"kind": "location",
			"id": location_id,
			"label": "Structures · %d" % int(summary.get("structures", 0)),
			"location_id": location_id,
		})
	return {
		"title": "Structures",
		"evidence_class": "OBJECTIVE",
		"evidence_label": EVIDENCE_LABEL["OBJECTIVE"],
		"status": "available" if not rows.is_empty() else "empty",
		"reason_code": "",
		"coverage": "",
		"window": null,
		"publication": null,
		"history": "",
		"rows": rows,
		"truncated": false,
		"unplaced": 0,
	}


static func _events_section(lane: Dictionary, title: String, include_count: bool = false) -> Dictionary:
	var rows: Array = []
	var window: Variant = lane.get("window", null)
	var window_text := ""
	if typeof(window) == TYPE_DICTIONARY:
		window_text = "t%d–t%d" % [
			int(window.get("lower_tick", 0)),
			int(window.get("upper_tick", 0)),
		]
	if include_count:
		rows.append({
			"kind": "event_summary",
			"id": "activity_count",
			"label": "Unique visible events · %d · %s" % [
				lane.get("rows", []).size(),
				window_text if window_text != "" else "window unavailable",
			],
			"tick": 2147483647,
			"sequence": 2147483647,
		})
	for event in lane.get("rows", []):
		rows.append({
			"kind": "event",
			"id": str(event.get("event_id", "")),
			"label": "%s · t%d s%d" % [
				str(event.get("type", "")), int(event.get("tick", 0)), int(event.get("sequence", 0)),
			],
			"tick": int(event.get("tick", 0)),
			"sequence": int(event.get("sequence", 0)),
			"location_id": str(event.get("origin_location_id", "")) if event.get("origin_location_id", null) != null else "",
		})
	rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		var left_tick := int(left.get("tick", -1))
		var right_tick := int(right.get("tick", -1))
		if left_tick != right_tick:
			return left_tick > right_tick
		return int(left.get("sequence", -1)) > int(right.get("sequence", -1))
	)
	return _section(title, "OBJECTIVE", lane, rows)


static func _institutions_section(lane: Dictionary) -> Dictionary:
	var rows: Array = []
	var unplaced := 0
	for row in lane.get("rows", []):
		var location_id := str(row.get("location_id", ""))
		var placed := bool(row.get("placed", false)) and location_id != ""
		if not placed:
			unplaced += 1
		rows.append({
			"kind": "institution",
			"id": str(row.get("institution_id", "")),
			"label": "Institution · %s · %s · %s" % [
				str(row.get("status", "")),
				str(row.get("basis", "")),
				location_id if placed else "unplaced",
			],
			"location_id": location_id if placed else "",
			"placed": placed,
		})
	var section := _section("Institutions", str(lane.get("evidence_class", "ANALYTICAL")), lane, rows)
	section["unplaced"] = unplaced
	return section


static func _migration_section(summary: Dictionary) -> Dictionary:
	var rows: Array = []
	for flow in summary.get("flows", []):
		var count := int(flow.get("count", 0))
		if count <= 0:
			continue
		var same_bucket := bool(flow.get("same_bucket", false))
		var anchor_pair := str(flow.get("anchor_pair", ""))
		var label := "%s → %s · %s ×%d" % [
			str(flow.get("origin", flow.get("origin_region", ""))),
			str(flow.get("destination", flow.get("destination_region", ""))),
			str(flow.get("phase", "")),
			count,
		]
		if same_bucket:
			label = "%s internal · %s ×%d" % [
				str(flow.get("origin_region", "")), str(flow.get("phase", "")), count,
			]
		elif bool(flow.get("summarized", false)):
			label = "%s · summarized" % label
		rows.append({
			"kind": "location",
			"id": anchor_pair,
			"label": label,
			"origin": "" if same_bucket or anchor_pair == "" else str(flow.get("origin", "")),
			"destination": "" if same_bucket or anchor_pair == "" else str(flow.get("destination", "")),
		})
	rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return str(left["label"]) < str(right["label"])
	)
	return {
		"title": "Migration",
		"evidence_class": "OBJECTIVE",
		"evidence_label": EVIDENCE_LABEL["OBJECTIVE"],
		"status": "available" if not rows.is_empty() else "empty",
		"reason_code": "",
		"coverage": "",
		"window": null,
		"publication": null,
		"history": "",
		"rows": rows,
		"truncated": false,
		"unplaced": int(summary.get("unplaced", 0)),
	}


static func _trade_section(lane: Dictionary) -> Dictionary:
	var rows: Array = []
	for row in lane.get("rows", []):
		rows.append({
			"kind": "location",
			"id": str(row.get("origin_id", "")),
			"label": "%s → %s · transfers %d · window %d" % [
				str(row.get("origin_id", "")),
				str(row.get("destination_id", "")),
				int(row.get("transfer_count", 0)),
				int(row.get("window_index", 0)),
			],
			"origin": str(row.get("origin_id", "")),
			"destination": str(row.get("destination_id", "")),
		})
	return _section("Trade", "ANALYTICAL", lane, rows)


static func _organizations_section(lane: Dictionary) -> Dictionary:
	var rows: Array = []
	for row in lane.get("rows", []):
		rows.append({
			"kind": "organization",
			"id": str(row.get("organization_id", "")),
			"label": "%s · %s · observed continuity %d" % [
				str(row.get("organization_id", "")),
				str(row.get("status", "")),
				int(row.get("last_tick", 0)) - int(row.get("first_tick", 0)),
			],
			"placed": false,
		})
	var section := _section("Major organizations", "ANALYTICAL", lane, rows)
	section["unplaced"] = rows.size()
	return section


static func _macro_section(lane: Dictionary) -> Dictionary:
	var rows: Array = []
	for row in lane.get("rows", []):
		rows.append({
			"kind": "run",
			"id": str(row.get("key", "")),
			"label": "Society window %d · candidates %d · overlap %d" % [
				int(row.get("window_index", 0)),
				int(row.get("candidate_count", 0)),
				int(row.get("overlap_person_count", 0)),
			],
			"placed": false,
		})
	var section := _section("Macro-society aggregates", "ANALYTICAL", lane, rows)
	section["unplaced"] = rows.size()
	return section


static func _claims_section(lane: Dictionary) -> Dictionary:
	var rows: Array = []
	for row in lane.get("rows", []):
		var tokens: Array = row.get("location_tokens", [])
		rows.append({
			"kind": "claim",
			"id": str(row.get("claim_token", "")),
			"label": "Claim · %s · %s · %s" % [
				str(row.get("domain_token", "")), str(row.get("owner_token", "")), str(row.get("status", "")),
			],
			"location_id": str(tokens[0]) if not tokens.is_empty() else "",
		})
		var edges: Array = row.get("boundary_edge_tokens", [])
		for edge in edges:
			rows.append({
				"kind": "claim_edge",
				"id": "%s:%s" % [str(row.get("claim_token", "")), str(edge)],
				"label": "Claim edge · %s → %s" % [str(row.get("claim_token", "")), str(edge)],
				"location_id": "",
			})
	var section := _section("Society boundaries / claims", "CLAIM", lane, rows)
	section["replay_as_of"] = false
	return section


static func _glyphs(
	sections: Array, resolved: Dictionary, world: Variant = null, lens: String = ""
) -> Array:
	var glyphs: Array = []
	var seen := {}
	if lens in ["region", "world"]:
		for location in Models.location_summary_rows(world):
			var location_id := str(location.get("id", ""))
			if location_id == "" or seen.has(location_id):
				continue
			seen[location_id] = true
			glyphs.append(location)
	for section in sections:
		if str(section.get("evidence_class", "")) != "OBJECTIVE":
			continue
		for row in section.get("rows", []):
			var row_id := str(row.get("id", ""))
			if str(row.get("location_id", "")) == "" or seen.has(row_id):
				continue
			seen[row_id] = true
			glyphs.append({
				"id": row_id,
				"kind": str(row.get("kind", "")),
				"label": str(row.get("label", "")),
				"location_id": str(row.get("location_id", "")),
			})
	var anchors: Dictionary = resolved.get("anchors", {})
	var selected := [
		str(anchors.get("entity_id", "")),
		str(anchors.get("settlement_candidate_id", "")),
		str(anchors.get("location_id", "")),
	]
	glyphs.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		var left_selected := selected.find(str(left.get("id", "")))
		var right_selected := selected.find(str(right.get("id", "")))
		var left_rank := left_selected if left_selected >= 0 else selected.size()
		var right_rank := right_selected if right_selected >= 0 else selected.size()
		if left_rank != right_rank:
			return left_rank < right_rank
		return str(left.get("id", "")) < str(right.get("id", ""))
	)
	return glyphs.slice(0, 160)


static func _links(sections: Array) -> Array:
	var links: Array = []
	for section in sections:
		for row in section.get("rows", []):
			var origin := str(row.get("origin", ""))
			var destination := str(row.get("destination", ""))
			if origin != "" and destination != "":
				links.append({
					"id": str(row.get("id", "")),
					"kind": str(section.get("title", "")).to_lower().replace(" ", "_"),
					"origin": origin,
					"destination": destination,
					"evidence_class": str(section.get("evidence_class", "")),
					"label": str(row.get("label", "")),
				})
	return links.slice(0, 80)
