extends RefCounted

## Pure validation for the diplomacy/conflict sidecar.
##
## The parser accepts decoded JSON and returns safe presentation rows. It never
## invents geography, joins across runs, or treats a response from another
## accepted boundary as a normalization.

const SCHEMA := "observer-diplomacy-conflict-envelope-v1"
const PROTOCOL := "observer-diplomacy-conflict-v1"
const MAX_ROWS := 25
const MAX_LINKS := 100
const MAX_BYTES := 256 * 1024
const MAX_SEQUENCE := 2147483647

const FAMILIES: Array[String] = [
	"territorial_claims",
	"disputed_claims",
	"representatives",
	"diplomatic_communication",
	"border_agreements",
	"diplomatic_agreements",
	"treaties",
	"ceasefires",
	"organized_conflict",
	"movement_groups",
	"route_blockages",
	"physical_control",
	"analytical_society_boundary",
]

const AUTHORITIES: Array[String] = ["OBJECTIVE", "SUBJECTIVE", "ANALYTICAL"]
const COVERAGE_STATUSES: Array[String] = [
	"available", "partial", "empty", "disabled", "not_captured",
	"outside_coverage", "unavailable",
]
const COVERAGE_REASONS: Array[String] = [
	"feature_disabled", "source_unconfigured", "source_missing",
	"boundary_not_retained", "unprovable_as_of", "event_unavailable",
	"read_budget", "cursor_key_missing", "overloaded",
]
const RELATIONS: Array[String] = [
	"predecessor_version", "declared", "responded", "reported",
	"committed_member",
]
const ANCHOR_TYPES: Array[String] = [
	"location_id", "border_location_token", "migration_location_token",
	"route_edge",
]
const SELECTABLE: Array[String] = [
	"border_agreements", "diplomatic_agreements", "treaties", "ceasefires",
	"organized_conflict",
]

const ENVELOPE_KEYS: Array[String] = [
	"schema_version", "run_id", "family", "authority", "tick",
	"through_sequence", "publication_boundary", "revision", "coverage",
	"items", "next_cursor",
]
const LINEAGE_KEYS: Array[String] = [
	"schema_version", "run_id", "family", "authority", "tick",
	"through_sequence", "publication_boundary", "revision", "coverage",
	"items", "next_cursor", "row_id", "links", "unavailable_link_count",
]
const ROW_KEYS: Array[String] = [
	"row_id", "kind", "status", "start_tick", "end_tick", "attribution",
	"anchors", "truncated",
]
const ANCHOR_KEYS: Array[String] = [
	"anchor_type", "location_id", "token", "route_key", "origin_id",
	"destination_id",
]
const LINK_KEYS: Array[String] = [
	"relation", "from_version_id", "to_version_id", "episode_id", "event",
]
const EVENT_KEYS: Array[String] = [
	"tick", "sequence", "event_type", "display_code",
]
const COVERAGE_KEYS: Array[String] = [
	"status", "reason", "completeness", "publication_boundary",
]


static func parse_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, ENVELOPE_KEYS):
		return _fail("unknown_field")
	if str(body.get("schema_version", "")) != SCHEMA:
		return _fail("unsupported_schema")
	if str(body.get("run_id", "")) != str(expected.get("run_id", "")):
		return _fail("run_mismatch")
	var family := str(body.get("family", ""))
	if family != str(expected.get("family", "")) or family not in FAMILIES:
		return _fail("family_mismatch")
	var authority := str(body.get("authority", ""))
	if authority != str(expected.get("authority", "")) or authority not in AUTHORITIES:
		return _fail("authority_mismatch")
	if not _same_cursor(body, expected):
		return _fail("cursor_mismatch")
	var coverage := _coverage(body.get("coverage", null), expected)
	if not bool(coverage.get("ok", false)):
		return {"ok": false, "reason_code": str(coverage.get("reason_code", "invalid_coverage"))}
	var revision: Variant = body.get("revision", null)
	var items: Variant = body.get("items", [])
	if typeof(items) != TYPE_ARRAY:
		return _fail("invalid_items")
	if items.size() > MAX_ROWS:
		return _fail("row_limit")
	var rows: Array = []
	var seen := {}
	var previous := ""
	for item in items:
		var row := _row(item)
		if not bool(row.get("ok", false)):
			return {"ok": false, "reason_code": str(row.get("reason_code", "invalid_row"))}
		var value: Dictionary = row["row"]
		if seen.has(value["row_id"]):
			return _fail("duplicate_row")
		if previous != "" and str(value["row_id"]) < previous:
			return _fail("row_order")
		previous = str(value["row_id"])
		seen[value["row_id"]] = true
		rows.append(value)
	var status := str(coverage["status"])
	if status in ["available", "partial", "empty"]:
		if not _is_revision(revision):
			return _fail("revision_required")
		if expected.get("revision", null) != null and revision != expected.get("revision"):
			return _fail("revision_mismatch")
	elif not rows.is_empty() or revision != null:
		return _fail("unavailable_has_rows")
	var next_cursor: Variant = body.get("next_cursor", null)
	if next_cursor != null and (typeof(next_cursor) != TYPE_STRING or str(next_cursor).is_empty()):
		return _fail("invalid_cursor")
	if status not in ["available", "partial", "empty"] and next_cursor != null:
		return _fail("unavailable_has_cursor")
	return {
		"ok": true,
		"reason_code": "",
		"family": family,
		"authority": authority,
		"tick": int(body.get("tick", -1)),
		"through_sequence": body.get("through_sequence", null),
		"publication_boundary": body.get("publication_boundary", null),
		"revision": revision,
		"coverage": coverage["coverage"],
		"items": rows,
		"next_cursor": next_cursor,
	}


static func parse_lineage(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, LINEAGE_KEYS):
		return _fail("unknown_field")
	var envelope: Dictionary = body.duplicate(true)
	for key in ["row_id", "links", "unavailable_link_count"]:
		envelope.erase(key)
	var page := parse_page(envelope, expected)
	if not bool(page.get("ok", false)):
		return page
	if str(body.get("row_id", "")) != str(expected.get("row_id", "")):
		return _fail("row_mismatch")
	var raw_links: Variant = body.get("links", [])
	if typeof(raw_links) != TYPE_ARRAY or raw_links.size() > MAX_LINKS:
		return _fail("invalid_links")
	var links: Array = []
	var seen := {}
	for item in raw_links:
		var link := _link(item)
		if not bool(link.get("ok", false)):
			return {"ok": false, "reason_code": str(link.get("reason_code", "invalid_link"))}
		var value: Dictionary = link["link"]
		var key := "%s|%s|%s|%s|%s|%s" % [
			value["relation"], str(value.get("from_version_id", "")),
			str(value.get("to_version_id", "")), str(value.get("episode_id", "")),
			str(value.get("event", {}).get("tick", "")) if value.get("event") != null else "",
			str(value.get("event", {}).get("sequence", "")) if value.get("event") != null else "",
		]
		if seen.has(key):
			return _fail("duplicate_link")
		seen[key] = true
		links.append(value)
	var unavailable: Variant = body.get("unavailable_link_count", 0)
	if not _nonneg_int(unavailable):
		return _fail("invalid_unavailable")
	page["row_id"] = str(body.get("row_id", ""))
	page["links"] = links
	page["unavailable_link_count"] = int(unavailable)
	return page


static func _coverage(value: Variant, expected: Dictionary) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY or not _exact_keys(value, COVERAGE_KEYS):
		return _fail("invalid_coverage")
	var status := str(value.get("status", ""))
	if status not in COVERAGE_STATUSES:
		return _fail("invalid_coverage")
	var reason: Variant = value.get("reason", null)
	var completeness: Variant = value.get("completeness", null)
	if status in ["available", "partial", "empty"]:
		if reason != null:
			return _fail("available_reason")
		if completeness != "complete" and completeness != "partial":
			return _fail("invalid_completeness")
		if status == "partial" and completeness != "partial":
			return _fail("partial_mismatch")
	else:
		if reason == null or str(reason) not in COVERAGE_REASONS:
			return _fail("invalid_reason")
		if completeness != null:
			return _fail("unavailable_completeness")
	var boundary: Variant = value.get("publication_boundary", null)
	if boundary != null and not _nonneg_int(boundary):
		return _fail("invalid_publication_boundary")
	if expected.get("publication_boundary", null) != null and boundary != expected.get("publication_boundary"):
		return _fail("boundary_mismatch")
	return {"ok": true, "reason_code": "", "status": status, "coverage": value.duplicate(true)}


static func _row(value: Variant) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY or not _exact_keys(value, ROW_KEYS):
		return _fail("invalid_row")
	var row_id := str(value.get("row_id", ""))
	if not _is_key(row_id):
		return _fail("invalid_row_id")
	if not _is_code(str(value.get("kind", ""))) or not _is_code(str(value.get("status", ""))):
		return _fail("invalid_row_code")
	var start: Variant = value.get("start_tick", null)
	var end: Variant = value.get("end_tick", null)
	if start != null and not _nonneg_int(start):
		return _fail("invalid_start_tick")
	if end != null and not _nonneg_int(end):
		return _fail("invalid_end_tick")
	if end != null and start == null:
		return _fail("invalid_tick_pair")
	if start != null and end != null and int(end) < int(start):
		return _fail("invalid_tick_pair")
	var attribution: Variant = value.get("attribution", [])
	if typeof(attribution) != TYPE_ARRAY or attribution.size() > 8:
		return _fail("invalid_attribution")
	var tokens: Array = []
	for item in attribution:
		if not _is_key(str(item)):
			return _fail("invalid_attribution")
		if str(item) in tokens:
			return _fail("duplicate_attribution")
		tokens.append(str(item))
	var raw_anchors: Variant = value.get("anchors", [])
	if typeof(raw_anchors) != TYPE_ARRAY or raw_anchors.size() > 8:
		return _fail("invalid_anchors")
	var anchors: Array = []
	for item in raw_anchors:
		var anchor := _anchor(item)
		if not bool(anchor.get("ok", false)):
			return {"ok": false, "reason_code": str(anchor.get("reason_code", "invalid_anchor"))}
		anchors.append(anchor["anchor"])
	if typeof(value.get("truncated", false)) != TYPE_BOOL:
		return _fail("invalid_truncated")
	return {
		"ok": true,
		"reason_code": "",
		"row": {
			"row_id": row_id,
			"kind": str(value.get("kind", "")),
			"status": str(value.get("status", "")),
			"start_tick": start,
			"end_tick": end,
			"attribution": tokens,
			"anchors": anchors,
			"truncated": bool(value.get("truncated", false)),
		},
	}


static func _anchor(value: Variant) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY or not _exact_keys(value, ANCHOR_KEYS):
		return _fail("invalid_anchor")
	var anchor_type := str(value.get("anchor_type", ""))
	if anchor_type not in ANCHOR_TYPES:
		return _fail("invalid_anchor")
	var location_id: Variant = value.get("location_id", null)
	var token: Variant = value.get("token", null)
	var route_key: Variant = value.get("route_key", null)
	var origin: Variant = value.get("origin_id", null)
	var destination: Variant = value.get("destination_id", null)
	if anchor_type == "location_id":
		if location_id == null or route_key != null or origin != null or destination != null:
			return _fail("invalid_anchor")
	elif anchor_type == "route_edge":
		if route_key == null or origin == null or destination == null or location_id != null or token != null:
			return _fail("invalid_anchor")
	elif token == null or location_id != null:
		return _fail("invalid_anchor")
	for item in [location_id, token, route_key, origin, destination]:
		if item != null and typeof(item) != TYPE_STRING:
			return _fail("invalid_anchor")
	return {"ok": true, "reason_code": "", "anchor": value.duplicate(true)}


static func _link(value: Variant) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY or not _exact_keys(value, LINK_KEYS):
		return _fail("invalid_link")
	var relation := str(value.get("relation", ""))
	if relation not in RELATIONS:
		return _fail("invalid_relation")
	var from_version: Variant = value.get("from_version_id", null)
	var to_version: Variant = value.get("to_version_id", null)
	var episode: Variant = value.get("episode_id", null)
	if relation == "predecessor_version" and (from_version == null or to_version == null):
		return _fail("invalid_predecessor")
	if relation == "committed_member" and episode == null:
		return _fail("invalid_member")
	var event: Variant = value.get("event", null)
	if event != null:
		if typeof(event) != TYPE_DICTIONARY or not _exact_keys(event, EVENT_KEYS):
			return _fail("invalid_event")
		if not _nonneg_int(event.get("tick", -1)) or not _nonneg_int(event.get("sequence", -1)):
			return _fail("invalid_event")
		if not _is_code(str(event.get("event_type", ""))) or not _is_code(str(event.get("display_code", ""))):
			return _fail("invalid_event")
	return {"ok": true, "reason_code": "", "link": value.duplicate(true)}


static func _same_cursor(body: Dictionary, expected: Dictionary) -> bool:
	if body.get("tick", null) != expected.get("tick", null):
		return false
	if body.get("through_sequence", null) != expected.get("through_sequence", null):
		return false
	return true


static func _exact_keys(value: Dictionary, keys: Array[String]) -> bool:
	if value.size() != keys.size():
		return false
	for key in keys:
		if not value.has(key):
			return false
	return true


static func _is_revision(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING or str(value).length() != 64:
		return false
	for index in range(64):
		if str(value)[index] not in "0123456789abcdef":
			return false
	return true


static func _is_key(value: String) -> bool:
	if value.is_empty() or value.length() > 128:
		return false
	for index in range(value.length()):
		var code := value.unicode_at(index)
		if code < 33 or code > 126:
			return false
	return true


static func _is_code(value: String) -> bool:
	if value.is_empty() or value.length() > 64:
		return false
	if value.unicode_at(0) < 97 or value.unicode_at(0) > 122:
		return false
	for index in range(value.length()):
		var code := value.unicode_at(index)
		if not ((code >= 97 and code <= 122) or (code >= 48 and code <= 57) or code == 95):
			return false
	return true


static func _nonneg_int(value: Variant) -> bool:
	if typeof(value) == TYPE_INT:
		return int(value) >= 0 and int(value) <= MAX_SEQUENCE
	if typeof(value) == TYPE_FLOAT:
		return value == floor(value) and value >= 0 and value <= MAX_SEQUENCE
	return false


static func _fail(reason: String) -> Dictionary:
	return {"ok": false, "reason_code": reason}
