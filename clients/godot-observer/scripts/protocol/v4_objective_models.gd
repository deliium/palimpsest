extends RefCounted

## Strict parser for the three ordinary objective V4 representation families.
## This file intentionally knows nothing about researcher channels.

const PROTOCOL := "observer-v4-representations-v1"
const FAMILIES := ["infrastructure", "routes", "ecological-state"]
const MAX_ROWS := 200
const MAX_KEY := 256
const MAX_BODY := 262144


static func supported_family(family: String) -> bool:
	return FAMILIES.has(family)


static func _fail(reason_code: String) -> Dictionary:
	return {"ok": false, "reason_code": reason_code}


static func _is_hex64(value: String) -> bool:
	if value.length() != 64:
		return false
	for index in value.length():
		var ch := value.substr(index, 1)
		if not "0123456789abcdef".contains(ch):
			return false
	return true


static func _valid_key(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING:
		return false
	var text := str(value)
	if text.is_empty() or text.length() > MAX_KEY:
		return false
	return text.strip_edges() == text


static func parse_page(body: Variant, family: String) -> Dictionary:
	if not supported_family(family):
		return _fail("unsupported_family")
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	var page: Dictionary = body
	if str(page.get("schema_version", "")) != PROTOCOL:
		return _fail("unsupported_schema")
	if str(page.get("channel", "")) != "OBJECTIVE":
		return _fail("invalid_channel")
	if str(page.get("family", "")) != family:
		return _fail("invalid_family")
	var coverage: Variant = page.get("coverage", {})
	if typeof(coverage) != TYPE_DICTIONARY:
		return _fail("invalid_coverage")
	var rows: Variant = page.get("rows", [])
	if typeof(rows) != TYPE_ARRAY or (rows as Array).size() > MAX_ROWS:
		return _fail("invalid_rows")
	var status := str((coverage as Dictionary).get("status", ""))
	if status == "available":
		if not _is_hex64(str(page.get("revision", ""))):
			return _fail("invalid_revision")
		var next_key: Variant = page.get("next_after_key", null)
		if next_key != null and not _valid_key(next_key):
			return _fail("invalid_continuation")
		for row in rows:
			if typeof(row) != TYPE_DICTIONARY:
				return _fail("invalid_row")
			if not _valid_key((row as Dictionary).get("key", null)):
				return _fail("invalid_key")
	else:
		if (rows as Array).size() != 0:
			return _fail("unavailable_rows")
		if page.get("revision", null) != null:
			return _fail("unavailable_revision")
		if page.get("next_after_key", null) != null:
			return _fail("unavailable_continuation")
	return {"ok": true, "page": page}


static func row_label(family: String, row: Dictionary) -> String:
	match family:
		"infrastructure":
			return "%s  %s  integrity %.2f  %s" % [
				str(row.get("asset_id", "")),
				str(row.get("kind", "")),
				float(row.get("integrity", 0.0)),
				str(row.get("status", "")),
			]
		"routes":
			return "%s -> %s  %s  %s  risk %.2f" % [
				str(row.get("origin_id", "")),
				str(row.get("destination_id", "")),
				str(row.get("status", "")),
				str(row.get("seasonal_availability", "")),
				float(row.get("risk", 0.0)),
			]
		"ecological-state":
			return "%s  %s  effective %d/10  damage %d/10" % [
				str(row.get("resource_id", "")),
				str(row.get("location_id", "")),
				int(row.get("effective_capacity_tenths", 0)),
				int(row.get("damage_tenths", 0)),
			]
	return ""
