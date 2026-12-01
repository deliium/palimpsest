extends RefCounted

## Pure validation and aggregation for the multiscale read lanes.
##
## Every function accepts decoded JSON and returns safe presentation rows. No
## function mutates the accepted frame, invents geography, or reads a hidden
## event type.

const PROTOCOL := "observer-protocol-v1"
const SCHEMA_VERSION := "observer-v4-representation-v1"
const WINDOW_TICKS := 32
const PAGE_LIMIT := 50
const MAX_SEQUENCE := 2147483647
const TAIL_TICKS := 4
const MAX_EVENT_ROWS := 100
const MAX_OPTIONAL_ROWS := 100
const MAX_WINDOWS := 2

const MAJOR_EVENT_TYPES: Array[String] = [
	"ENVIRONMENTAL_HAZARD_STARTED",
	"ENVIRONMENTAL_HAZARD_ENDED",
	"PROJECT_COMPLETED",
	"PROJECT_ABANDONED",
	"JOURNEY_ARRIVED",
	"CONTACT_RECORDED",
	"REPOSITORY_ESTABLISHED",
]

const ORGANIZATION_PRIORITY: Array[String] = [
	"recognized",
	"fragmented",
	"disputed",
	"partial",
	"temporary",
	"dissolved",
]

const ANALYSIS_FAMILIES: Array[String] = [
	"trade",
	"organizations",
	"macro-society-analytics",
]


static func event_window(tick: int, through_sequence: Variant) -> Dictionary:
	if tick < 0:
		return {"lower_tick": 0, "upper_tick": -1, "through_sequence": null, "empty": true}
	return {
		"lower_tick": maxi(0, tick + 1 - WINDOW_TICKS),
		"upper_tick": tick,
		"through_sequence": through_sequence,
		"empty": false,
	}


static func event_intervals(window: Dictionary, lens: String) -> Array:
	if bool(window.get("empty", false)):
		return []
	var lower := int(window.get("lower_tick", 0))
	var upper := int(window.get("upper_tick", -1))
	if upper < lower:
		return []
	var through: Variant = window.get("through_sequence", null)
	var split := lens in ["agent", "region", "world"] and (upper - lower + 1) > TAIL_TICKS
	if not split:
		return [{
			"kind": "whole",
			"lower_tick": lower,
			"upper_tick": upper,
			"through_sequence": through,
			"budget": 4,
		}]
	var tail_lower := maxi(lower, upper - TAIL_TICKS + 1)
	return [
		{
			"kind": "tail",
			"lower_tick": tail_lower,
			"upper_tick": upper,
			"through_sequence": through,
			"budget": 2,
		},
		{
			"kind": "earlier",
			"lower_tick": lower,
			"upper_tick": tail_lower - 1,
			"through_sequence": null,
			"budget": 2,
		},
	]


static func event_query(window: Dictionary, filter: Dictionary) -> Dictionary:
	var query := {
		"include_scan_cursor": "true",
		"limit": PAGE_LIMIT,
	}
	for key in ["agent_id", "location_id"]:
		var value: Variant = filter.get(key)
		if value != null and str(value) != "":
			query[key] = str(value)
	var lower := int(window.get("lower_tick", 0))
	if lower > 0:
		query["after_tick"] = lower - 1
		query["after_sequence"] = MAX_SEQUENCE
	return query


static func parse_events_page(body: Variant, run_id: String, window: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if str(body.get("run_id", "")) != run_id:
		return _fail("run_mismatch")
	var count: Variant = body.get("count")
	if not _nonneg_int(count):
		return _fail("invalid_count")
	var raw_events: Variant = body.get("events")
	if typeof(raw_events) != TYPE_ARRAY:
		return _fail("invalid_events")
	var rows: Array = []
	var seen := {}
	for item in raw_events:
		if typeof(item) != TYPE_DICTIONARY:
			return _fail("invalid_event")
		if str(item.get("protocol_version", "")) != PROTOCOL:
			return _fail("unsupported_observer_protocol")
		var event_id := str(item.get("event_id", ""))
		if event_id.is_empty():
			return _fail("missing_event_id")
		var tick: Variant = item.get("tick")
		var sequence: Variant = item.get("sequence")
		if not _nonneg_int(tick) or not _nonneg_int(sequence):
			return _fail("invalid_event_cursor")
		var key := "%d|%d" % [int(tick), int(sequence)]
		if seen.has(key):
			return _fail("duplicate_event")
		seen[key] = true
		rows.append(_safe_event(item))
	var cursor: Variant = body.get("scan_cursor", null)
	var scan_cursor: Variant = null
	if cursor != null:
		if typeof(cursor) != TYPE_DICTIONARY:
			return _fail("invalid_scan_cursor")
		if not _nonneg_int(cursor.get("after_tick")) or not _nonneg_int(cursor.get("after_sequence")):
			return _fail("invalid_scan_cursor")
		scan_cursor = {
			"after_tick": int(cursor["after_tick"]),
			"after_sequence": int(cursor["after_sequence"]),
		}
	return {
		"ok": true,
		"reason_code": "",
		"rows": rows,
		"scan_cursor": scan_cursor,
		"count": int(count),
		"page_limit": int(body.get("limit", PAGE_LIMIT)),
	}


static func clip_events(rows: Array, window: Dictionary) -> Dictionary:
	var lower := int(window.get("lower_tick", 0))
	var upper := int(window.get("upper_tick", -1))
	var through: Variant = window.get("through_sequence", null)
	if upper < lower:
		return {"rows": [], "dropped_below": 0, "ordered": true, "conflict": false}
	var kept: Array = []
	var seen := {}
	var dropped := 0
	for row in rows:
		if typeof(row) != TYPE_DICTIONARY:
			continue
		var tick := int(row.get("tick", -1))
		var sequence := int(row.get("sequence", -1))
		if tick < lower:
			dropped += 1
			continue
		if tick > upper:
			continue
		if tick == upper and through != null and sequence > int(through):
			continue
		var key := "%d|%d" % [tick, sequence]
		if seen.has(key):
			var prior: Dictionary = seen[key]
			if str(prior.get("event_id", "")) != str(row.get("event_id", "")):
				return {"rows": kept, "dropped_below": dropped, "ordered": true, "conflict": true}
			continue
		seen[key] = row
		kept.append(row)
	kept.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if int(left["tick"]) != int(right["tick"]):
			return int(left["tick"]) > int(right["tick"])
		return int(left["sequence"]) > int(right["sequence"])
	)
	return {"rows": kept, "dropped_below": dropped, "ordered": true, "conflict": false}


static func page_complete(parsed: Dictionary, window: Dictionary, _rows_seen: int) -> bool:
	var cursor: Variant = parsed.get("scan_cursor", null)
	if cursor == null:
		return false
	if int(cursor.get("after_tick", -1)) > int(window.get("upper_tick", -1)):
		return true
	if int(cursor.get("after_tick", -1)) == int(window.get("upper_tick", -1)):
		var through: Variant = window.get("through_sequence", null)
		if through == null:
			return true
		return int(cursor.get("after_sequence", -1)) > int(through)
	return false


static func is_major_event(type_name: String) -> bool:
	return type_name in MAJOR_EVENT_TYPES


static func event_region_match(row: Dictionary, world: Variant, region_id: Variant) -> String:
	var locations := _world_locations(world)
	var wanted := UNASSIGNED_TEXT if region_id == null else str(region_id)
	var endpoints: Array = [
		row.get("origin_location_id", null),
		row.get("destination_location_id", null),
		row.get("journey_origin", null),
		row.get("journey_destination", null),
	]
	var known: Array = []
	var unknown := false
	for endpoint in endpoints:
		if endpoint == null or str(endpoint) == "":
			continue
		var key := str(endpoint)
		if not locations.has(key):
			unknown = true
			continue
		known.append(_region_token(locations[key]))
	if known.is_empty():
		return "unplaced" if unknown else "outside"
	if wanted in known:
		return "match"
	return "outside"


static func summarize_frame(world: Variant, lens: String, scope: Dictionary) -> Dictionary:
	if world == null:
		return {"ok": false, "reason_code": "missing_world"}
	var locations := _world_locations(world)
	var region_of := {}
	for key in locations.keys():
		region_of[key] = _region_token(locations[key])
	var anchors: Dictionary = scope.get("anchors", {})
	var location_id := str(anchors.get("location_id", ""))
	var region_id: Variant = anchors.get("region_id", null)
	var body_counts := {}
	var bodies_by_location := {}
	var structures := {}
	for structure in _as_array(_field(world, "structures", [])):
		var sid := str(_field(structure, "location_id", ""))
		structures[sid] = int(structures.get(sid, 0)) + 1
	var journeys: Array = []
	for agent in _as_array(_field(world, "agents", [])):
		var agent_location := str(_field(agent, "location_id", ""))
		if str(_field(agent, "life_status", "")) == "alive":
			body_counts[agent_location] = int(body_counts.get(agent_location, 0)) + 1
			if not bodies_by_location.has(agent_location):
				bodies_by_location[agent_location] = []
			bodies_by_location[agent_location].append(str(_field(agent, "entity_id", "")))
		var journey: Variant = _field(agent, "journey", null)
		if journey == null:
			continue
		journeys.append({
			"origin": str(_field(journey, "origin_location_id", agent_location)),
			"destination": str(_field(journey, "destination_location_id", "")),
			"phase": str(_field(journey, "phase", "")),
			"body_count": 1,
			"entity_id": str(_field(agent, "entity_id", "")),
		})
	var grouped := _group_journeys(journeys)
	var summary := {
		"ok": true,
		"reason_code": "",
		"lens": lens,
		"location_id": location_id,
		"region_id": region_id,
		"living_count": 0,
		"structures": 0,
		"bodies": [],
		"journeys": grouped,
		"flows": [],
		"unplaced": 0,
	}
	if lens in ["location", "settlement"] and location_id != "":
		summary["living_count"] = int(body_counts.get(location_id, 0))
		summary["structures"] = int(structures.get(location_id, 0))
		summary["bodies"] = bodies_by_location.get(location_id, []).duplicate()
		summary["flows"] = _local_flows(grouped, location_id, region_of)
		return summary
	if lens == "agent":
		var entity_id := str(anchors.get("entity_id", ""))
		var agent_location_id := ""
		for agent in _as_array(_field(world, "agents", [])):
			if str(_field(agent, "entity_id", "")) == entity_id:
				agent_location_id = str(_field(agent, "location_id", ""))
				break
		summary["location_id"] = agent_location_id
		summary["living_count"] = 1 if agent_location_id != "" else 0
		summary["structures"] = int(structures.get(agent_location_id, 0))
		summary["flows"] = _local_flows(grouped, agent_location_id, region_of)
		return summary
	if lens == "region":
		var region_key := UNASSIGNED_TEXT if region_id == null else str(region_id)
		summary["living_count"] = _count_in_region(body_counts, region_of, region_key)
		summary["structures"] = _count_in_region(structures, region_of, region_key)
		summary["flows"] = _region_flows(grouped, region_of, region_key)
		for flow in summary["flows"]:
			if str(flow.get("anchor_pair", "")) == "" and int(flow.get("count", 0)) > 0:
				summary["unplaced"] = int(summary["unplaced"]) + int(flow["count"])
		return summary
	summary["living_count"] = _sum_values(body_counts)
	summary["structures"] = _sum_values(structures)
	summary["flows"] = _world_flows(grouped, region_of)
	for flow in summary["flows"]:
		if str(flow.get("anchor_pair", "")) == "" and int(flow.get("count", 0)) > 0:
			summary["unplaced"] = int(summary["unplaced"]) + int(flow["count"])
	return summary


const UNASSIGNED_TEXT := "__unassigned__"


static func rank_trade(rows: Array) -> Dictionary:
	if rows.is_empty():
		return {"rows": [], "window_index": null, "truncated": false}
	var highest := -1
	for row in rows:
		highest = maxi(highest, int(row.get("window_index", 0)))
	var selected: Array = []
	for row in rows:
		if int(row.get("window_index", 0)) == highest:
			selected.append(row)
	selected.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if int(left.get("transfer_count", 0)) != int(right.get("transfer_count", 0)):
			return int(left.get("transfer_count", 0)) > int(right.get("transfer_count", 0))
		return str(left.get("corridor_id", "")) < str(right.get("corridor_id", ""))
	)
	return {"rows": selected.slice(0, MAX_OPTIONAL_ROWS), "window_index": highest, "truncated": selected.size() > MAX_OPTIONAL_ROWS}


static func rank_organizations(rows: Array) -> Array:
	var copy: Array = rows.duplicate(true)
	copy.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		var left_rank := _priority(left)
		var right_rank := _priority(right)
		if left_rank != right_rank:
			return left_rank < right_rank
		var left_span := int(left.get("last_tick", 0)) - int(left.get("first_tick", 0))
		var right_span := int(right.get("last_tick", 0)) - int(right.get("first_tick", 0))
		if left_span != right_span:
			return left_span > right_span
		return str(left.get("organization_id", "")) < str(right.get("organization_id", ""))
	)
	return copy.slice(0, MAX_OPTIONAL_ROWS)


static func filter_trade_endpoints(rows: Array, world: Variant, region_id: Variant) -> Array:
	var locations := _world_locations(world)
	var keep: Array = []
	for row in rows:
		var origin := str(row.get("origin_id", ""))
		var destination := str(row.get("destination_id", ""))
		if not locations.has(origin) or not locations.has(destination):
			continue
		if region_id != null:
			var wanted := str(region_id)
			if str(_region_token(locations[origin])) != wanted or str(_region_token(locations[destination])) != wanted:
				continue
		keep.append(row)
	return keep


static func parse_v4_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if str(body.get("schema_version", "")) != SCHEMA_VERSION:
		return _fail("unsupported_schema")
	if str(body.get("run_id", "")) != str(expected.get("run_id", "")):
		return _fail("run_mismatch")
	if str(body.get("channel", "")) != "ANALYTICAL":
		return _fail("channel_mismatch")
	var family := str(body.get("family", ""))
	if family != str(expected.get("family", "")) or family not in ANALYSIS_FAMILIES:
		return _fail("family_mismatch")
	var resolved: Variant = body.get("resolved_cursor", null)
	if typeof(resolved) != TYPE_DICTIONARY:
		return _fail("invalid_cursor")
	if resolved.get("tick", null) != expected.get("tick", null):
		return _fail("cursor_mismatch")
	var requested_through: Variant = expected.get("through_sequence", null)
	if resolved.get("through_sequence", null) != requested_through:
		return _fail("cursor_mismatch")
	var coverage: Variant = body.get("coverage", null)
	if typeof(coverage) != TYPE_DICTIONARY:
		return _fail("invalid_coverage")
	var status := str(coverage.get("status", ""))
	if status not in ["available", "disabled", "not_captured", "outside_coverage"]:
		return _fail("invalid_coverage")
	var revision: Variant = body.get("revision", null)
	if expected.get("revision", null) != null and revision != expected.get("revision"):
		return _fail("revision_mismatch")
	if family in ["trade", "macro-society-analytics"] and str(body.get("publication_id", "")) == "":
		return _fail("publication_required")
	var raw_rows: Variant = body.get("rows", [])
	if typeof(raw_rows) != TYPE_ARRAY:
		return _fail("invalid_rows")
	if raw_rows.size() > MAX_OPTIONAL_ROWS:
		return _fail("row_limit")
	var rows: Array = []
	for row in raw_rows:
		if typeof(row) != TYPE_DICTIONARY:
			return _fail("invalid_row")
		if not _row_shape_valid(family, row):
			return _fail("invalid_row")
		rows.append(row.duplicate(true))
	return {
		"ok": true,
		"reason_code": "",
		"family": family,
		"status": status,
		"coverage": coverage.duplicate(true),
		"revision": revision,
		"publication_id": body.get("publication_id", null),
		"rows": rows,
		"next_after_key": body.get("next_after_key", null),
	}


static func parse_claims_summary(body: Variant, run_id: String) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if str(body.get("run_id", "")) != run_id:
		return _fail("run_mismatch")
	var publication_id := str(body.get("publication_id", ""))
	var digest := str(body.get("digest", ""))
	if publication_id.is_empty() or digest.is_empty():
		return _fail("publication_required")
	return {
		"ok": true,
		"reason_code": "",
		"publication_id": publication_id,
		"digest": digest,
		"coverage": str(body.get("coverage", "not_applicable")),
		"claim_count": int(body.get("claim_count", 0)),
	}


static func parse_claims_page(body: Variant) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	var raw_items: Variant = body.get("items", [])
	if typeof(raw_items) != TYPE_ARRAY:
		return _fail("invalid_items")
	if raw_items.size() > PAGE_LIMIT:
		return _fail("row_limit")
	var items: Array = []
	for item in raw_items:
		if typeof(item) != TYPE_DICTIONARY:
			return _fail("invalid_claim")
		for key in ["claim_token", "owner_token", "domain_token", "status"]:
			if str(item.get(key, "")) == "":
				return _fail("invalid_claim")
		var tokens: Array = []
		for token in _as_array(item.get("location_tokens", [])):
			tokens.append(str(token))
		var edges: Array = []
		for edge in _as_array(item.get("boundary_edge_tokens", [])):
			if typeof(edge) != TYPE_ARRAY or edge.size() != 2:
				return _fail("invalid_claim")
			edges.append([str(edge[0]), str(edge[1])])
		items.append({
			"claim_token": str(item.get("claim_token", "")),
			"owner_token": str(item.get("owner_token", "")),
			"domain_token": str(item.get("domain_token", "")),
			"status": str(item.get("status", "")),
			"strength": float(item.get("strength", 0.0)),
			"anchor_token": str(item.get("anchor_token", "")),
			"location_tokens": tokens,
			"boundary_edge_tokens": edges,
		})
	return {
		"ok": true,
		"reason_code": "",
		"items": items,
		"next_cursor": body.get("next_cursor", null),
	}


static func claim_rows_for_location(items: Array, location_id: String) -> Array:
	var result: Array = []
	for item in items:
		if location_id in item.get("location_tokens", []):
			result.append(item)
	return result


static func _safe_event(item: Dictionary) -> Dictionary:
	var safe := {
		"protocol_version": PROTOCOL,
		"type": str(item.get("type", "")),
		"event_id": str(item.get("event_id", "")),
		"tick": int(item.get("tick", 0)),
		"sequence": int(item.get("sequence", 0)),
		"actor_id": _optional(item.get("actor_id", null)),
		"target_id": _optional(item.get("target_id", null)),
		"origin_location_id": _optional(item.get("origin_location_id", null)),
		"destination_location_id": _optional(item.get("destination_location_id", null)),
		"structure_id": _optional(item.get("structure_id", null)),
		"repository_id": _optional(item.get("repository_id", null)),
		"journey_origin": null,
		"journey_destination": null,
	}
	var journey: Variant = item.get("journey", null)
	if typeof(journey) == TYPE_DICTIONARY:
		safe["journey_origin"] = _optional(journey.get("origin_location_id", null))
		safe["journey_destination"] = _optional(journey.get("destination_location_id", null))
	return safe


static func _optional(value: Variant) -> Variant:
	if value == null:
		return null
	return str(value)


static func _fail(reason: String) -> Dictionary:
	return {"ok": false, "reason_code": reason, "rows": [], "items": [], "scan_cursor": null}


static func _nonneg_int(value: Variant) -> bool:
	if typeof(value) not in [TYPE_INT, TYPE_FLOAT]:
		return false
	var number := float(value)
	return is_finite(number) and number == floor(number) and number >= 0.0


static func _field(source: Variant, key: String, fallback: Variant = null) -> Variant:
	if source == null:
		return fallback
	if typeof(source) == TYPE_DICTIONARY:
		return source.get(key, fallback)
	if source is Object:
		var value: Variant = source.get(key)
		return fallback if value == null else value
	return fallback


static func _as_array(value: Variant) -> Array:
	if value == null or typeof(value) != TYPE_ARRAY:
		return []
	return value


static func location_summary_rows(world: Variant) -> Array:
	var rows: Array = []
	for location in _as_array(_field(world, "locations", [])):
		var location_id := str(_field(location, "location_id", ""))
		if location_id == "":
			continue
		var region: Variant = _field(location, "region_id", null)
		rows.append({
			"id": location_id,
			"kind": "location",
			"label": "Location · %s" % (
				"Unassigned"
				if region == null or str(region) == ""
				else str(region)
			),
			"location_id": location_id,
		})
	return rows


static func _world_locations(world: Variant) -> Dictionary:
	var result := {}
	for location in _as_array(_field(world, "locations", [])):
		var key := str(_field(location, "location_id", ""))
		if key != "":
			result[key] = location
	return result


static func _region_token(location: Variant) -> String:
	var value: Variant = _field(location, "region_id", null)
	if value == null or str(value) == "":
		return UNASSIGNED_TEXT
	return str(value)


static func _group_journeys(journeys: Array) -> Array:
	var groups := {}
	var order: Array = []
	for journey in journeys:
		var key := "%s|%s|%s" % [journey["origin"], journey["destination"], journey["phase"]]
		if not groups.has(key):
			groups[key] = {
				"origin": str(journey["origin"]),
				"destination": str(journey["destination"]),
				"phase": str(journey["phase"]),
				"count": 0,
			}
			order.append(key)
		groups[key]["count"] = int(groups[key]["count"]) + 1
	var result: Array = []
	for key in order:
		result.append(groups[key])
	result.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		var left_key := "%s|%s|%s" % [left["origin"], left["destination"], left["phase"]]
		var right_key := "%s|%s|%s" % [right["origin"], right["destination"], right["phase"]]
		return left_key < right_key
	)
	return result


static func _local_flows(journeys: Array, location_id: String, region_of: Dictionary) -> Array:
	var flows: Array = []
	for journey in journeys:
		if journey["origin"] != location_id and journey["destination"] != location_id:
			continue
		var kind := "internal"
		if journey["destination"] != location_id:
			kind = "outbound"
		elif journey["origin"] != location_id:
			kind = "inbound"
		var drawable := region_of.has(journey["origin"]) and region_of.has(journey["destination"])
		flows.append({
			"kind": kind,
			"origin": journey["origin"] if drawable else "",
			"destination": journey["destination"] if drawable else "",
			"phase": journey["phase"],
			"count": int(journey["count"]),
			"anchor_pair": journey["origin"] if drawable else "",
		})
	return flows


static func _region_flows(journeys: Array, region_of: Dictionary, region_key: String) -> Array:
	var flows: Array = []
	for journey in journeys:
		var origin_region := str(region_of.get(journey["origin"], UNASSIGNED_TEXT))
		var destination_region := str(region_of.get(journey["destination"], UNASSIGNED_TEXT))
		if origin_region != region_key and destination_region != region_key:
			continue
		var kind := "internal"
		if origin_region == region_key and destination_region != region_key:
			kind = "outbound"
		elif destination_region == region_key and origin_region != region_key:
			kind = "inbound"
		var drawable := region_of.has(journey["origin"]) and region_of.has(journey["destination"])
		flows.append({
			"kind": kind,
			"origin": journey["origin"] if drawable else "",
			"destination": journey["destination"] if drawable else "",
			"phase": journey["phase"],
			"count": int(journey["count"]),
			"anchor_pair": journey["origin"] if drawable else "",
		})
	return flows


static func _world_flows(journeys: Array, region_of: Dictionary) -> Array:
	var groups := {}
	for journey in journeys:
		var origin_region := str(region_of.get(journey["origin"], UNASSIGNED_TEXT))
		var destination_region := str(region_of.get(journey["destination"], UNASSIGNED_TEXT))
		var key := "%s|%s|%s" % [origin_region, destination_region, journey["phase"]]
		if not groups.has(key):
			groups[key] = {
				"origin_region": origin_region,
				"destination_region": destination_region,
				"phase": journey["phase"],
				"count": 0,
				"anchor_pair": "",
				"same_bucket": origin_region == destination_region,
				"summarized": origin_region != destination_region,
			}
		groups[key]["count"] = int(groups[key]["count"]) + 1
		if region_of.has(journey["origin"]) and region_of.has(journey["destination"]):
			var anchor := "%s|%s" % [journey["origin"], journey["destination"]]
			if str(groups[key]["anchor_pair"]) == "" or anchor < str(groups[key]["anchor_pair"]):
				groups[key]["anchor_pair"] = anchor
	var result: Array = []
	for key in groups.keys():
		result.append(groups[key])
	result.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return str(left.get("origin_region", "")) + str(left.get("destination_region", "")) < str(right.get("origin_region", "")) + str(right.get("destination_region", ""))
	)
	return result


static func _count_in_region(counts: Dictionary, region_of: Dictionary, region_key: String) -> int:
	var total := 0
	for location_id in counts.keys():
		if str(region_of.get(location_id, UNASSIGNED_TEXT)) == region_key:
			total += int(counts[location_id])
	return total


static func _sum_values(counts: Dictionary) -> int:
	var total := 0
	for value in counts.values():
		total += int(value)
	return total


static func _priority(row: Dictionary) -> int:
	var status := str(row.get("status", ""))
	var index := ORGANIZATION_PRIORITY.find(status)
	return ORGANIZATION_PRIORITY.size() if index < 0 else index


static func _row_shape_valid(family: String, row: Dictionary) -> bool:
	match family:
		"trade":
			return (
				_is_text(row.get("key"))
				and _is_text(row.get("corridor_id"))
				and _nonneg_int(row.get("window_index"))
				and _is_text(row.get("origin_id"))
				and _is_text(row.get("destination_id"))
				and _nonneg_int(row.get("transfer_count"))
			)
		"organizations":
			return (
				_is_text(row.get("key"))
				and _is_text(row.get("organization_id"))
				and _is_text(row.get("status"))
				and _nonneg_int(row.get("first_tick"))
				and _nonneg_int(row.get("last_tick"))
				and int(row["first_tick"]) <= int(row["last_tick"])
			)
		"macro-society-analytics":
			return (
				_is_text(row.get("key"))
				and _nonneg_int(row.get("window_index"))
				and _nonneg_int(row.get("tick_start"))
				and _nonneg_int(row.get("tick_end"))
				and _nonneg_int(row.get("candidate_count"))
				and _nonneg_int(row.get("overlap_person_count"))
				and _nonneg_int(row.get("known_person_count"))
				and int(row["tick_start"]) <= int(row["tick_end"])
			)
	return false


static func _is_text(value: Variant) -> bool:
	return typeof(value) == TYPE_STRING and not str(value).is_empty()
