extends RefCounted

## Strict parser for the observer-economy-v1 envelope.
##
## The parser accepts only the closed transport shape. It never infers
## geography, merges pages across revisions, or treats an unproved window as a
## captured empty. Callers pass the expected run/family/scope and receive safe
## presentation rows.

const PROTOCOL := "observer-economy-v1"
const MAX_ROWS := 25
const MAX_SELECTORS := 100
const MAX_BYTES := 256 * 1024
const MAX_SEQUENCE := 2147483647

const FAMILIES: Array[String] = [
	"trade", "resource-flows", "supply-dependencies", "production-chains",
	"market-locations", "credit-debt", "inequality", "catalog",
]
const ROW_TYPES: Array[String] = [
	"trade_corridor", "resource_movement", "resource_activity",
	"supply_dependency", "production_site", "production_chain",
	"market_venue", "credit_relationship", "inequality_dimension",
]
const PROVED_STATUSES: Array[String] = [
	"complete", "partial", "missing", "selector_unavailable",
]
const UNPROVED_STATUSES: Array[String] = [
	"disabled", "not_captured", "outside_coverage",
]
const REASONS: Array[String] = [
	"none", "not_captured", "source_partial", "limit_reached",
	"source_missing", "source_unconfigured", "window_unavailable",
	"window_not_elapsed", "cutoff_before_publication",
	"selector_not_observed",
]

const ENVELOPE_KEYS: Array[String] = [
	"protocol", "run_id", "family", "authority", "coverage", "reason",
	"tick", "publication_cutoff", "window_index", "selector",
	"window_start", "window_end", "terminal_partial",
	"publication_boundary", "revision", "rows", "selectors", "next_cursor",
]
const SELECTOR_KEYS: Array[String] = ["selector_key", "label"]


static func parse_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, ENVELOPE_KEYS):
		return _fail("unknown_field")
	if str(body.get("protocol", "")) != PROTOCOL:
		return _fail("unsupported_protocol")
	if str(body.get("run_id", "")) != str(expected.get("run_id", "")):
		return _fail("run_mismatch")
	var family := str(body.get("family", ""))
	if family != str(expected.get("family", "")) or family not in FAMILIES:
		return _fail("family_mismatch")
	var authority := str(body.get("authority", ""))
	if authority != str(expected.get("authority", "")):
		return _fail("authority_mismatch")
	if not _nonneg_int(body.get("tick", -1)):
		return _fail("invalid_tick")
	if int(body.get("tick", -1)) != int(expected.get("tick", -1)):
		return _fail("tick_mismatch")
	if not _nonneg_int(body.get("publication_cutoff", -1)):
		return _fail("invalid_cutoff")
	if int(body.get("publication_cutoff", -1)) != int(expected.get("cutoff", -1)):
		return _fail("cutoff_mismatch")
	var status := str(body.get("coverage", ""))
	if status not in PROVED_STATUSES and status not in UNPROVED_STATUSES:
		return _fail("invalid_coverage")
	if status in PROVED_STATUSES and body.get("window_index", null) != expected.get("window_index", null):
		return _fail("window_mismatch")
	if body.get("selector", null) != expected.get("selector", null):
		return _fail("selector_mismatch")
	var reason := str(body.get("reason", ""))
	if reason not in REASONS:
		return _fail("invalid_reason")
	var revision: Variant = body.get("revision", null)
	var rows: Variant = body.get("rows", [])
	var selectors: Variant = body.get("selectors", [])
	if typeof(rows) != TYPE_ARRAY or rows.size() > MAX_ROWS:
		return _fail("invalid_rows")
	if typeof(selectors) != TYPE_ARRAY or selectors.size() > MAX_SELECTORS:
		return _fail("invalid_selectors")
	if status in UNPROVED_STATUSES:
		if revision != null or not rows.is_empty() or not selectors.is_empty():
			return _fail("unproved_has_data")
		if body.get("window_index", null) != null:
			return _fail("unproved_window")
		if body.get("window_start", null) != null or body.get("window_end", null) != null:
			return _fail("unproved_bounds")
		if body.get("terminal_partial", null) != null:
			return _fail("unproved_terminal")
		if body.get("publication_boundary", null) != null:
			return _fail("unproved_boundary")
		if body.get("next_cursor", null) != null:
			return _fail("unproved_cursor")
		return {"ok": true, "reason_code": "", "value": _value(body, [], [])}
	if not _is_revision(revision):
		return _fail("revision_required")
	if expected.get("revision", null) != null and revision != expected.get("revision"):
		return _fail("revision_mismatch")
	if not _nonneg_int(body.get("publication_cutoff", -1)):
		return _fail("invalid_cutoff")
	if not _nonneg_int(body.get("publication_boundary", -1)):
		return _fail("invalid_boundary")
	var start: Variant = body.get("window_start", null)
	var end: Variant = body.get("window_end", null)
	if not _nonneg_int(start) or not _nonneg_int(end) or int(end) <= int(start):
		return _fail("invalid_bounds")
	var terminal: Variant = body.get("terminal_partial", null)
	if typeof(terminal) != TYPE_BOOL:
		return _fail("invalid_terminal")
	var parsed_rows: Array = []
	var seen := {}
	var previous := ""
	for item in rows:
		var parsed := _row(item, int(expected.get("window_index", 0)))
		if not bool(parsed.get("ok", false)):
			return parsed
		var row: Dictionary = parsed["row"]
		if seen.has(row["row_id"]):
			return _fail("duplicate_row")
		if previous != "" and str(row["row_id"]) < previous:
			return _fail("row_order")
		previous = str(row["row_id"])
		seen[row["row_id"]] = true
		parsed_rows.append(row)
	var parsed_selectors: Array = []
	var seen_selectors := {}
	for item in selectors:
		var parsed_selector := _selector(item)
		if not bool(parsed_selector.get("ok", false)):
			return parsed_selector
		var selector: Dictionary = parsed_selector["selector"]
		if seen_selectors.has(selector["selector_key"]):
			return _fail("duplicate_selector")
		seen_selectors[selector["selector_key"]] = true
		parsed_selectors.append(selector)
	if not _selector_order(parsed_selectors):
		return _fail("selector_order")
	var next_cursor: Variant = body.get("next_cursor", null)
	if next_cursor != null and (
		typeof(next_cursor) != TYPE_STRING or str(next_cursor).is_empty()
	):
		return _fail("invalid_cursor")
	if status in ["missing", "selector_unavailable"]:
		if not parsed_rows.is_empty():
			return _fail("unavailable_has_rows")
		if next_cursor != null:
			return _fail("unavailable_has_cursor")
	return {"ok": true, "reason_code": "", "value": _value(body, parsed_rows, parsed_selectors)}


static func parse_catalog(body: Variant, expected: Dictionary) -> Dictionary:
	var parsed := parse_page(body, expected)
	if not bool(parsed.get("ok", false)):
		return parsed
	var value: Dictionary = parsed["value"]
	if value["family"] != "catalog":
		return _fail("catalog_family")
	if not value["rows"].is_empty():
		return _fail("catalog_has_rows")
	return parsed


static func _value(body: Dictionary, rows: Array, selectors: Array) -> Dictionary:
	return {
		"protocol": PROTOCOL,
		"run_id": str(body.get("run_id", "")),
		"family": str(body.get("family", "")),
		"authority": str(body.get("authority", "")),
		"coverage": str(body.get("coverage", "")),
		"reason": str(body.get("reason", "")),
		"tick": int(body.get("tick", -1)),
		"publication_cutoff": int(body.get("publication_cutoff", -1)),
		"window_index": body.get("window_index", null),
		"selector": body.get("selector", null),
		"window_start": body.get("window_start", null),
		"window_end": body.get("window_end", null),
		"terminal_partial": body.get("terminal_partial", null),
		"publication_boundary": body.get("publication_boundary", null),
		"revision": body.get("revision", null),
		"rows": rows,
		"selectors": selectors,
		"next_cursor": body.get("next_cursor", null),
	}


static func _row(value: Variant, window_index: int) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY:
		return _fail("invalid_row")
	var row_type := str(value.get("row_type", ""))
	if row_type not in ROW_TYPES:
		return _fail("invalid_row_type")
	var row_id := str(value.get("row_id", ""))
	if not _is_row_id(row_id):
		return _fail("invalid_row_id")
	if value.has("window_index") and int(value.get("window_index", -1)) != window_index:
		return _fail("row_window_mismatch")
	if not value.has("coverage") or str(value.get("coverage", "")) not in [
		"complete", "partial", "missing",
	]:
		return _fail("invalid_row_coverage")
	return {"ok": true, "reason_code": "", "row": value.duplicate(true)}


static func _selector(value: Variant) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY or not _exact_keys(value, SELECTOR_KEYS):
		return _fail("invalid_selector")
	var key := str(value.get("selector_key", ""))
	var label := str(value.get("label", ""))
	if not _is_selector(key) or label.is_empty() or label.length() > 128:
		return _fail("invalid_selector")
	return {
		"ok": true, "reason_code": "",
		"selector": {"selector_key": key, "label": label},
	}


static func _selector_order(selectors: Array) -> bool:
	var previous := ""
	for selector in selectors:
		var key := str(selector["selector_key"])
		var kind := key.split(":", true, 1)[0]
		var current := "%s|%s|%s" % [kind, str(selector["label"]), key]
		if previous != "" and current < previous:
			return false
		previous = current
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


static func _is_row_id(value: String) -> bool:
	if value.length() != 68 or not value.begins_with("eco-"):
		return false
	for index in range(4, 68):
		if value[index] not in "0123456789abcdef":
			return false
	return true


static func _is_selector(value: String) -> bool:
	var parts := value.split(":", true, 1)
	if parts.size() != 2 or (parts[0] != "product" and parts[0] != "resource"):
		return false
	if parts[1].length() != 64:
		return false
	for index in range(64):
		if parts[1][index] not in "0123456789abcdef":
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
