extends RefCounted

## Strict, bounded history-lane parsing.
##
## Every parser receives already-decoded JSON and returns safe presentation
## rows. Unknown, stale, or mismatched identities fail closed. Coverage and
## publication metadata are preserved instead of being flattened into "no data".

const MultiscaleModels := preload("res://scripts/protocol/multiscale_models.gd")
const V4ObjectiveModels := preload("res://scripts/protocol/v4_objective_models.gd")
const Civilization := preload("res://scripts/protocol/civilization.gd")
const ObserverLog := preload("res://scripts/log.gd")

const PAGE_ROWS := 25
const MAX_PAGES := 4
const MAX_RETAINED := 100
const MAX_PAGE_BYTES := 1048576
const WINDOW_TICKS := 32

const STATUSES := ["loading", "available", "empty", "partial", "unavailable", "off"]
const REASON_CODES := [
	"",
	"restricted",
	"debug_required",
	"not_captured",
	"feature_disabled",
	"source_unconfigured",
	"outside_coverage",
	"boundary_not_retained",
	"boundary_unavailable",
	"publication_required",
	"cursor_rejected",
	"stale_scope",
	"malformed_response",
	"timeout",
	"overloaded",
	"response_too_large",
	"page_limit",
	"request_failed",
	"unsupported",
	"invalid_json",
	"run_mismatch",
	"cursor_mismatch",
	"layer_mismatch",
	"window_mismatch",
	"first_seen_mismatch",
	"civilization_invalid",
	"civilization_schema_unsupported",
	"unavailable",
	"publication_pending",
	"boundary_not_captured",
	"channel_absent",
]


static func lane_state(
	lane: String,
	status: String,
	reason_code: String,
	rows: Array,
	coverage: Variant = null,
	publication: Variant = null,
	window: Variant = null,
	evidence_class: String = "OBJECTIVE",
) -> Dictionary:
	var normalized := status if status in STATUSES else "unavailable"
	var reason := reason_code if reason_code in REASON_CODES else "malformed_response"
	if normalized == "available" and rows.is_empty() and str(reason) == "":
		normalized = "empty"
	return {
		"lane": lane,
		"status": normalized,
		"reason_code": reason,
		"rows": rows.slice(0, MAX_RETAINED),
		"row_count": rows.size(),
		"retained": mini(rows.size(), MAX_RETAINED),
		"truncated": rows.size() > MAX_RETAINED,
		"coverage": coverage,
		"publication": publication,
		"window": window,
		"evidence_class": evidence_class,
	}


const MAJOR_CATEGORIES := {
	"population": ["AGENT_CREATED", "AGENT_ENTERED_WORLD", "AGENT_DIED"],
	"environment": ["RESOURCE_NODE_DEPLETED", "RESOURCE_NODE_RECOVERED", "ENVIRONMENTAL_HAZARD_STARTED", "ENVIRONMENTAL_HAZARD_ENDED"],
	"infrastructure": ["PROJECT_COMPLETED", "REPOSITORY_ESTABLISHED"],
	"movement": ["JOURNEY_ARRIVED", "EXCHANGE_COMPLETED"],
}


static func marker_category(event_type: String) -> String:
	for category in MAJOR_CATEGORIES.keys():
		if event_type in MAJOR_CATEGORIES[category]:
			return category
	return ""


static func marker_query(
	from_tick: int, to_tick: int, cursor: String, limit: int = 50
) -> Dictionary:
	## Build the bounded marker request. The server echoes the inclusive window
	## and, only when it opted in and more rows exist, a scan continuation.
	var query := {
		"from_tick": from_tick,
		"to_tick": to_tick,
		"limit": limit,
		"include_scan_cursor": true,
	}
	if cursor != "":
		var parts := cursor.split(":", false)
		if parts.size() == 2:
			query["after_tick"] = int(parts[0])
			query["after_sequence"] = int(parts[1])
	return query


static func parse_marker_window(body: Variant, expected: Dictionary, enabled: Array) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _failure("invalid_json")
	if str(body.get("run_id", "")) != str(expected.get("run_id", "")):
		return _failure("run_mismatch")
	var window: Variant = body.get("event_window", null)
	if typeof(window) != TYPE_DICTIONARY:
		return _failure("unsupported")
	var from_tick := int(window.get("from_tick", -1))
	var to_tick := int(window.get("to_tick", -1))
	if from_tick != int(expected.get("from_tick", -1)) or to_tick != int(expected.get("to_tick", -1)):
		return _failure("window_mismatch")
	var events: Variant = body.get("events", [])
	if typeof(events) != TYPE_ARRAY or (events as Array).size() > 50:
		return _failure("malformed_response")
	var page_limit := int(body.get("limit", expected.get("limit", 50)))
	if page_limit != int(expected.get("limit", page_limit)) or page_limit < 1:
		return _failure("malformed_response")
	if int(body.get("count", events.size())) != (events as Array).size():
		return _failure("malformed_response")
	var rows: Array = []
	var last_tick := -1
	var last_sequence := -1
	var seen := {}
	for item in events:
		if typeof(item) != TYPE_DICTIONARY:
			return _failure("malformed_response")
		if not _is_nonneg(item.get("tick", null)) or not _is_nonneg(item.get("sequence", null)):
			return _failure("malformed_response")
		var tick := int(item["tick"])
		var sequence := int(item["sequence"])
		if tick < from_tick or tick > to_tick:
			return _failure("window_mismatch")
		if tick < last_tick or (tick == last_tick and sequence <= last_sequence):
			return _failure("malformed_response")
		last_tick = tick
		last_sequence = sequence
		var pair := "%d:%d" % [tick, sequence]
		if seen.has(pair):
			return _failure("malformed_response")
		seen[pair] = true
		var event_type := str(item.get("type", ""))
		var category := marker_category(event_type)
		if category == "" or category not in enabled:
			continue
		rows.append({
			"boundary": tick + 1,
			"tick": tick,
			"sequence": sequence,
			"event_id": str(item.get("event_id", "")),
			"type": event_type,
			"category": category,
			"placed": false,
		})
	var scan: Variant = body.get("scan_cursor", null)
	var next_cursor: Variant = null
	if typeof(scan) == TYPE_DICTIONARY:
		if not _is_nonneg(scan.get("after_tick", null)) or not _is_nonneg(scan.get("after_sequence", null)):
			return _failure("malformed_response")
		var after_tick := int(scan["after_tick"])
		var after_sequence := int(scan["after_sequence"])
		if after_tick < from_tick or after_tick > to_tick:
			return _failure("window_mismatch")
		if (events as Array).is_empty() or (after_tick != last_tick or after_sequence != last_sequence):
			return _failure("cursor_mismatch")
		next_cursor = "%d:%d" % [after_tick, after_sequence]
	return {
		"ok": true,
		"reason_code": "",
		"status": "available",
		"coverage": null,
		"publication": null,
		"rows": rows,
		"next_cursor": next_cursor,
	}

static func parse_civilization_overlay(body: Variant, expected: Dictionary) -> Dictionary:
	var parsed: Dictionary = Civilization.parse_overlay(body)
	if not bool(parsed.get("ok", false)):
		return _failure(str(parsed.get("reason_code", "malformed_response")))
	var model = parsed["value"]
	if model.run_id != str(expected.get("run_id", "")):
		return _failure("run_mismatch")
	if int(model.requested_tick) != int(expected.get("tick", -1)):
		return _failure("cursor_mismatch")
	if model.scope == null or str(model.scope.layer) != str(expected.get("layer", "")):
		return _failure("layer_mismatch")
	var rows: Array = []
	if model.availability == "available":
		for row in model.rows:
			var location_id: Variant = null
			if row.context != null:
				for anchor in row.context.anchors:
					if anchor.location_id != null:
						location_id = str(anchor.location_id)
						break
			rows.append({
				"row_id": str(row.context.row_id if row.context != null else ""),
				"kind": str(row.kind),
				"location_id": location_id,
				"placed": location_id != null,
				"candidate_id": null if row.candidate_id == null else str(row.candidate_id),
				"institution_id": null if row.institution_id == null else str(row.institution_id),
				"native_id": null if row.native_id == null else str(row.native_id),
				"knowledge_id": null if row.knowledge_id == null else str(row.knowledge_id),
				"attribution": null if row.attribution == null else str(row.attribution),
				"source_owner_id": null if row.source_owner_id == null else str(row.source_owner_id),
				"acquisition_boundary": row.acquisition_boundary,
				"living_holder_count": row.living_holder_count,
				"eligible_occupancy": int(row.eligible_occupancy),
				"infrastructure_count": int(row.infrastructure_count),
				"status": null if row.status == null else str(row.status),
				"evidence_start_tick": row.evidence_start_tick,
				"evidence_end_tick": row.evidence_end_tick,
				"journey_id": null if row.journey_id == null else str(row.journey_id),
				"origin_location_id": null if row.origin_location_id == null else str(row.origin_location_id),
				"destination_location_id": null if row.destination_location_id == null else str(row.destination_location_id),
				"participant_count": int(row.participant_count),
				"arrival_count": int(row.arrival_count),
				"ended_count": int(row.ended_count),
				"started_tick": row.started_tick,
				"arrived_tick": row.arrived_tick,
				"ended_tick": row.ended_tick,
			})
	return {
		"ok": true,
		"reason_code": "",
		"status": "available" if model.availability == "available" else "unavailable",
		"coverage": {
			"status": model.coverage.state if model.coverage != null else "unavailable",
			"reason": model.reason,
		},
		"publication": (
			null
			if model.publication == null
			else {
				"publication_id": model.publication.publication_id,
				"digest": model.publication.digest,
			}
		),
		"window": (
			null
			if model.window == null
			else {"start_tick": model.window.start_tick, "end_tick": model.window.end_tick}
		),
		"rows": rows,
		"next_cursor": model.next_cursor,
	}


static func parse_civilization_markers(body: Variant, expected: Dictionary) -> Dictionary:
	var parsed: Dictionary = Civilization.parse_markers(body)
	if not bool(parsed.get("ok", false)):
		return _failure(str(parsed.get("reason_code", "malformed_response")))
	var model = parsed["value"]
	if model.run_id != str(expected.get("run_id", "")):
		return _failure("run_mismatch")
	var wanted_boundary := int(expected.get("boundary", -1))
	var rows: Array = []
	for marker in model.markers:
		if str(marker.marker_type) != str(expected.get("marker_type", "institution_transition")):
			continue
		if expected.get("owner_id", null) != null and str(marker.owner_id) != str(expected.get("owner_id")):
			continue
		if int(marker.seek_boundary) != wanted_boundary:
			continue
		rows.append({
			"marker_id": str(marker.marker_id),
			"marker_type": str(marker.marker_type),
			"seek_boundary": int(marker.seek_boundary),
			"owner_id": null if marker.owner_id == null else str(marker.owner_id),
			"layer": str(marker.layer),
			"row_id": str(marker.row_id),
			"placed": false,
		})
	return {
		"ok": true,
		"reason_code": "",
		"status": "available",
		"coverage": null,
		"publication": null,
		"rows": rows,
		"next_cursor": null,
	}


static func parse_objective_infrastructure(body: Variant, expected: Dictionary) -> Dictionary:
	var parsed: Dictionary = V4ObjectiveModels.parse_page(body, "infrastructure")
	if not bool(parsed.get("ok", false)):
		return _failure(str(parsed.get("reason_code", "invalid_json")))
	var page: Dictionary = parsed["page"]
	if str(page.get("run_id", "")) != str(expected.get("run_id", "")):
		return _failure("run_mismatch")
	var resolved: Variant = page.get("resolved_cursor", null)
	if typeof(resolved) != TYPE_DICTIONARY or resolved.get("tick", null) != expected.get("tick", null):
		return _failure("cursor_mismatch")
	if resolved.get("through_sequence", null) != expected.get("through_sequence", null):
		return _failure("cursor_mismatch")
	var coverage: Dictionary = page.get("coverage", {})
	var rows: Array = []
	for row in page.get("rows", []):
		var location_id: Variant = row.get("location_id", null)
		var origin_id: Variant = row.get("origin_id", null)
		var destination_id: Variant = row.get("destination_id", null)
		rows.append({
			"key": str(row.get("key", "")),
			"asset_id": str(row.get("asset_id", "")),
			"kind": str(row.get("kind", "")),
			"status": str(row.get("status", "")),
			"integrity": float(row.get("integrity", 0.0)),
			"location_id": null if location_id == null else str(location_id),
			"origin_id": null if origin_id == null else str(origin_id),
			"destination_id": null if destination_id == null else str(destination_id),
			"placed": location_id != null or (origin_id != null and destination_id != null),
		})
	return {
		"ok": true,
		"reason_code": "",
		"status": str(coverage.get("status", "")),
		"coverage": coverage.duplicate(true),
		"revision": page.get("revision", null),
		"publication_id": page.get("publication_id", null),
		"rows": rows,
		"next_after_key": page.get("next_after_key", null),
	}


static func parse_trade_page(body: Variant, expected: Dictionary, window_index: int) -> Dictionary:
	var parsed: Dictionary = MultiscaleModels.parse_v4_page(body, expected)
	if not bool(parsed.get("ok", false)):
		return _failure(str(parsed.get("reason_code", "invalid_json")))
	var page: Dictionary = parsed
	var rows: Array = []
	for row in page.get("rows", []):
		if int(row.get("window_index", -1)) != window_index:
			return _failure("window_mismatch")
		rows.append({
			"key": str(row.get("key", "")),
			"corridor_id": str(row.get("corridor_id", "")),
			"window_index": int(row.get("window_index", -1)),
			"origin_id": str(row.get("origin_id", "")),
			"destination_id": str(row.get("destination_id", "")),
			"transfer_count": int(row.get("transfer_count", 0)),
			"placed": false,
		})
	rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if int(left.get("window_index", 0)) != int(right.get("window_index", 0)):
			return int(left.get("window_index", 0)) < int(right.get("window_index", 0))
		if str(left.get("corridor_id", "")) != str(right.get("corridor_id", "")):
			return str(left.get("corridor_id", "")) < str(right.get("corridor_id", ""))
		if str(left.get("origin_id", "")) != str(right.get("origin_id", "")):
			return str(left.get("origin_id", "")) < str(right.get("origin_id", ""))
		return str(left.get("destination_id", "")) < str(right.get("destination_id", ""))
	)
	return {
		"ok": true,
		"reason_code": "",
		"status": str(page.get("status", "available")),
		"coverage": page.get("coverage", null),
		"revision": page.get("revision", null),
		"publication_id": page.get("publication_id", null),
		"rows": rows,
		"next_after_key": page.get("next_after_key", null),
		"window_index": window_index,
	}


static func parse_organization_first_observed(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _failure("invalid_json")
	var digest := str(body.get("snapshot_digest", ""))
	var publication_id := str(body.get("publication_id", ""))
	var as_of: Variant = body.get("as_of", null)
	var wanted_boundary := int(expected.get("first_seen_boundary", -1))
	if not _is_digest(digest) or publication_id == "" or not _is_nonneg(as_of):
		return _failure("malformed_response")
	if int(as_of) != int(expected.get("as_of", -1)):
		return _failure("cursor_mismatch")
	if digest != str(expected.get("snapshot_digest", digest)):
		return _failure("run_mismatch")
	var coverage: Variant = body.get("coverage", [])
	if typeof(coverage) != TYPE_ARRAY:
		return _failure("malformed_response")
	var items: Variant = body.get("items", [])
	if typeof(items) != TYPE_ARRAY:
		return _failure("malformed_response")
	var rows: Array = []
	for item in items:
		if typeof(item) != TYPE_DICTIONARY:
			return _failure("malformed_response")
		var first_seen: Variant = item.get("first_seen_boundary", null)
		if not _is_nonneg(first_seen) or int(first_seen) != wanted_boundary:
			return _failure("first_seen_mismatch")
		if str(item.get("node_id", "")) == "":
			return _failure("malformed_response")
		rows.append({
			"node_id": str(item.get("node_id", "")),
			"owner_agent_id": str(item.get("owner_agent_id", "")),
			"organization_id": str(item.get("organization_id", "")),
			"creation_tick": int(item.get("creation_tick", 0)),
			"first_seen_boundary": int(first_seen),
			"placed": false,
		})
	return {
		"ok": true,
		"reason_code": "",
		"status": "available",
		"coverage": coverage.duplicate(true),
		"publication": {
			"snapshot_digest": digest,
			"publication_id": publication_id,
			"as_of": int(as_of),
		},
		"rows": rows,
		"next_cursor": body.get("next_cursor", null),
	}


static func parse_fragmentation_windows(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _failure("invalid_json")
	if str(body.get("snapshot_digest", "")) != str(expected.get("snapshot_digest", "")):
		return _failure("run_mismatch")
	if (
		body.has("run_id")
		and str(body.get("run_id", "")) != str(expected.get("run_id", ""))
	):
		return _failure("run_mismatch")
	var ticks_committed := int(body.get("ticks_committed", -1))
	if ticks_committed < 0 or int(expected.get("boundary", -1)) > ticks_committed:
		return _failure("outside_coverage")
	var items: Variant = body.get("items", [])
	if typeof(items) != TYPE_ARRAY:
		return _failure("malformed_response")
	var min_start := int(expected.get("min_window_start", -1))
	var rows: Array = []
	for item in items:
		if typeof(item) != TYPE_DICTIONARY:
			return _failure("malformed_response")
		if not _is_nonneg(item.get("tick_start", null)) or not _is_nonneg(item.get("tick_end", null)):
			return _failure("malformed_response")
		var tick_start := int(item.get("tick_start", 0))
		var tick_end := int(item.get("tick_end", 0))
		if tick_end <= tick_start:
			return _failure("malformed_response")
		if min_start >= 0 and tick_start < min_start:
			continue
		var status := str(item.get("status", ""))
		if status not in ["matched", "complete_no_match", "insufficient_coverage"]:
			return _failure("malformed_response")
		var coverage: Array = []
		var coverage_complete := status == "matched"
		for raw in _as_array(item.get("coverage", [])):
			if typeof(raw) != TYPE_DICTIONARY:
				return _failure("malformed_response")
			var lane := str(raw.get("lane", ""))
			var lane_status := str(raw.get("status", ""))
			if lane == "" or lane_status not in ["complete", "partial", "unavailable"]:
				return _failure("malformed_response")
			var expected_count := int(raw.get("expected", 0))
			var observed_count := int(raw.get("observed", 0))
			if lane_status != "complete" or expected_count != observed_count:
				coverage_complete = false
			coverage.append({
				"lane": lane,
				"status": lane_status,
				"expected": expected_count,
				"observed": observed_count,
				"reason_code": str(raw.get("reason_code", "")),
			})
		rows.append({
			"window_start": tick_start,
			"window_end": tick_end,
			"window_index": int(item.get("window_index", 0)),
			"status": status,
			"coverage": coverage,
			"complete": coverage_complete,
		})
	return {
		"ok": true,
		"reason_code": "",
		"status": "available",
		"publication": {"snapshot_digest": str(body.get("snapshot_digest", ""))},
		"rows": rows,
		"next_cursor": body.get("next_cursor", null),
	}


static func fragmentation_window_proof(
	rows: Array, target_start: int, boundary: int
) -> Dictionary:
	## Both closing windows must be published, matched and completely covered.
	if target_start < 32 or target_start % 32 != 0 or boundary < target_start + 32:
		return {"ok": false, "reason_code": "outside_coverage"}
	var wanted := [target_start - 32, target_start]
	var found := {}
	for row in rows:
		var start := int(row.get("window_start", -1))
		if start not in wanted:
			continue
		if int(row.get("window_end", -1)) != start + 32:
			continue
		if str(row.get("status", "")) != "matched" or not bool(row.get("complete", false)):
			return {"ok": false, "reason_code": "insufficient_coverage"}
		found[start] = row
	for start in wanted:
		if not found.has(start):
			return {"ok": false, "reason_code": "partial"}
	return {
		"ok": true,
		"reason_code": "",
		"source_window_start": target_start - 32,
		"target_window_start": target_start,
		"rows": found,
	}


static func parse_fragmentation_transitions(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _failure("invalid_json")
	if str(body.get("snapshot_digest", "")) != str(expected.get("snapshot_digest", "")):
		return _failure("run_mismatch")
	var wanted := int(expected.get("target_window_start", -1))
	var wanted_source := int(expected.get("source_window_start", wanted - 32))
	var items: Variant = body.get("items", [])
	if typeof(items) != TYPE_ARRAY:
		return _failure("malformed_response")
	var rows: Array = []
	for item in items:
		if typeof(item) != TYPE_DICTIONARY:
			return _failure("malformed_response")
		if int(item.get("target_window_start", -1)) != wanted:
			return _failure("window_mismatch")
		if int(item.get("source_window_start", -1)) != wanted_source:
			return _failure("window_mismatch")
		var labels: Array = item.get("labels", [])
		if typeof(labels) != TYPE_ARRAY:
			return _failure("malformed_response")
		if "fragmentation" not in labels:
			continue
		rows.append({
			"transition_id": str(item.get("transition_id", "")),
			"source_id": str(item.get("source_id", "")),
			"target_id": str(item.get("target_id", "")),
			"source_window_start": int(item.get("source_window_start", 0)),
			"target_window_start": int(item.get("target_window_start", 0)),
			"added_region_ids": item.get("added_region_ids", []).duplicate() if typeof(item.get("added_region_ids", [])) == TYPE_ARRAY else [],
			"removed_region_ids": item.get("removed_region_ids", []).duplicate() if typeof(item.get("removed_region_ids", [])) == TYPE_ARRAY else [],
			"labels": labels.duplicate(),
			"placed": false,
		})
	return {
		"ok": true,
		"reason_code": "",
		"status": "available",
		"publication": {"snapshot_digest": str(body.get("snapshot_digest", ""))},
		"rows": rows,
		"next_cursor": body.get("next_cursor", null),
	}


static func is_debug_lane(lane: String) -> bool:
	return lane in [
		"settlements",
		"trade",
		"organizations",
		"institutions",
		"technology",
		"fragmentation",
	]


static func _failure(reason_code: String) -> Dictionary:
	return {"ok": false, "reason_code": reason_code}


static func _as_array(value: Variant) -> Array:
	return value if typeof(value) == TYPE_ARRAY else []


static func _is_digest(value: String) -> bool:
	if value.length() != 64:
		return false
	for index in value.length():
		if not "0123456789abcdef".contains(value.substr(index, 1)):
			return false
	return true


static func _is_nonneg(value: Variant) -> bool:
	if typeof(value) == TYPE_INT:
		return int(value) >= 0
	if typeof(value) == TYPE_FLOAT:
		return is_finite(value) and float(value) == floor(float(value)) and float(value) >= 0.0
	return false
