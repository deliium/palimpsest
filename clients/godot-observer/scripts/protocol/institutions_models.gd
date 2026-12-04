extends RefCounted

## Strict parser for observer-institutions-v1 pages and occurrences.

const PROTOCOL := "observer-institutions-v1"
const SCHEMA := "observer-institutions-page-v1"
const OCCURRENCE_SCHEMA := "observer-institutions-occurrence-v1"
const MAX_ROWS := 25
const MAX_SEQUENCE := 2147483647
const FAMILIES: Array[String] = [
	"boundaries",
	"organizations",
	"membership",
	"roles",
	"resources",
	"procedures",
	"decisions",
	"lineage",
	"disputes_rules",
	"agreements",
	"timeline",
]
const LANES: Array[String] = [
	"membership",
	"roles",
	"resources",
	"procedures",
	"decisions",
	"lineage",
	"disputes_rules",
	"agreements",
]
const ENVELOPE_KEYS: Array[String] = [
	"schema_version",
	"run_id",
	"family",
	"organization_id",
	"boundary",
	"lane",
	"revision",
	"availability",
	"reason_code",
	"rows",
	"next_cursor",
]
const ROW_KEYS: Array[String] = [
	"id",
	"organization_id",
	"kind",
	"evidence_class",
	"source",
	"first_tick",
	"last_tick",
	"recorded_boundary",
	"data",
	"display_tick",
	"family",
]
const DATA_KEYS := {
	"candidate": ["status", "evidence_span_start", "evidence_span_end"],
	"membership":
	[
		"member_token",
		"status",
		"basis",
		"temporal_scope",
		"support_count",
		"contest_count",
		"expiry_tick",
	],
	"role":
	[
		"role_ref",
		"record_kind",
		"status",
		"owner_token",
		"occupant_token",
		"predecessor_ref",
		"occupant_ref",
	],
	"resource": ["reference", "reference_kind", "status"],
	"procedure": ["reference", "status"],
	"decision":
	[
		"decision_kind",
		"status",
		"support_count",
		"contest_count",
		"parent_ref",
	],
	"lineage":
	[
		"transition_id",
		"transition_kind",
		"provenance",
		"predecessor_ids",
		"successor_ids",
	],
	"dispute_rule":
	[
		"record_kind",
		"status",
		"currentness",
		"owner_token",
		"parent_ref",
		"authority_ref",
	],
	"agreement": ["instrument_kind", "status", "parent_ref"],
	"boundary": ["boundary", "publication_revision"],
}
const OCCURRENCE_KEYS: Array[String] = [
	"schema_version",
	"run_id",
	"organization_id",
	"row_id",
	"boundary",
	"revision",
	"availability",
	"reason_code",
	"target",
]
const TARGET_KEYS: Array[String] = [
	"tick",
	"sequence",
	"event_type",
	"after_boundary",
]


static func parse_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, ENVELOPE_KEYS):
		return _fail("unknown_field")
	if str(body.get("schema_version", "")) != SCHEMA:
		return _fail("unsupported_protocol")
	if str(body.get("run_id", "")) != str(expected.get("run_id", "")):
		return _fail("run_mismatch")
	var family := str(body.get("family", ""))
	if family != str(expected.get("family", "")) or family not in FAMILIES:
		return _fail("family_mismatch")
	if not _nonneg_int(body.get("boundary", -1)):
		return _fail("invalid_boundary")
	if int(body.get("boundary", -1)) != int(expected.get("boundary", -1)):
		return _fail("boundary_mismatch")
	var organization_id: Variant = body.get("organization_id", null)
	var expected_org: Variant = expected.get("organization_id", null)
	if organization_id != expected_org:
		return _fail("organization_mismatch")
	if organization_id != null and not _is_token(str(organization_id)):
		return _fail("invalid_organization")
	var lane: Variant = body.get("lane", null)
	if lane != expected.get("lane", null):
		return _fail("lane_mismatch")
	if lane != null and str(lane) not in LANES:
		return _fail("invalid_lane")
	var availability := str(body.get("availability", ""))
	if availability not in ["complete", "partial", "unavailable"]:
		return _fail("invalid_availability")
	var reason: Variant = body.get("reason_code", null)
	var revision: Variant = body.get("revision", null)
	var rows: Variant = body.get("rows", [])
	var next_cursor: Variant = body.get("next_cursor", null)
	if typeof(rows) != TYPE_ARRAY or rows.size() > MAX_ROWS:
		return _fail("invalid_rows")
	if (
		next_cursor != null
		and (
			typeof(next_cursor) != TYPE_STRING
			or str(next_cursor).is_empty()
			or str(next_cursor).length() > 4096
		)
	):
		return _fail("invalid_continuation")
	if reason != null and (typeof(reason) != TYPE_STRING or str(reason).is_empty()):
		return _fail("invalid_reason")
	if availability == "unavailable":
		if revision != null or not rows.is_empty() or next_cursor != null:
			return _fail("unavailable_has_rows")
		if reason == null:
			return _fail("unavailable_requires_reason")
	else:
		if family != "boundaries":
			if not _is_revision(revision):
				return _fail("revision_required")
			var expected_revision: Variant = expected.get("revision", null)
			if expected_revision != null and revision != expected_revision:
				return _fail("revision_mismatch")
	var parsed_rows: Array = []
	var seen := {}
	for item in rows:
		var parsed := _row(item, family, str(organization_id) if organization_id != null else "")
		if not bool(parsed.get("ok", false)):
			return parsed
		var row: Dictionary = parsed["row"]
		var row_id := str(row["id"])
		if seen.has(row_id):
			return _fail("duplicate_row")
		seen[row_id] = true
		parsed_rows.append(row)
	return {
		"ok": true,
		"reason_code": "",
		"value":
		{
			"schema_version": SCHEMA,
			"run_id": str(body.get("run_id", "")),
			"family": family,
			"organization_id": organization_id,
			"boundary": int(body.get("boundary", -1)),
			"lane": lane,
			"revision": revision,
			"availability": availability,
			"reason_code": null if reason == null else str(reason),
			"rows": parsed_rows,
			"next_cursor": next_cursor,
		},
	}


static func _row(value: Variant, family: String, organization_id: String) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY:
		return _fail("invalid_row")
	if not _exact_keys(value, ROW_KEYS):
		return _fail("invalid_row_keys")
	var kind := str(value.get("kind", ""))
	if not DATA_KEYS.has(kind):
		return _fail("invalid_row_kind")
	var row_org := str(value.get("organization_id", ""))
	if family == "organizations" and row_org != str(value.get("id", "")):
		return _fail("candidate_scope")
	if family != "organizations" and family != "boundaries" and row_org != organization_id:
		return _fail("row_scope")
	if family == "boundaries" and kind != "boundary":
		return _fail("invalid_row_kind")
	if family == "organizations" and kind != "candidate":
		return _fail("invalid_row_kind")
	var data: Variant = value.get("data", null)
	if typeof(data) != TYPE_DICTIONARY or not _exact_keys(data, DATA_KEYS[kind]):
		return _fail("invalid_row_data")
	if not _is_token(str(value.get("id", ""))):
		return _fail("invalid_row_id")
	if (
		str(value.get("evidence_class", ""))
		not in [
			"objective_receipt",
			"owner_claim",
			"analytical",
		]
	):
		return _fail("invalid_evidence_class")
	if not _is_token(str(value.get("source", ""))):
		return _fail("invalid_source")
	for name in ["first_tick", "last_tick", "recorded_boundary"]:
		if not _nonneg_int(value.get(name, -1)):
			return _fail("invalid_tick")
	if int(value["last_tick"]) < int(value["first_tick"]):
		return _fail("invalid_span")
	if int(value["last_tick"]) > int(value["recorded_boundary"]):
		return _fail("future_evidence")
	var display: Variant = value.get("display_tick", null)
	if display != null and not _nonneg_int(display):
		return _fail("invalid_display_tick")
	var row_family: Variant = value.get("family", null)
	if row_family != null and str(row_family) not in LANES:
		return _fail("invalid_family")
	return {"ok": true, "reason_code": "", "row": value.duplicate(true)}


static func parse_occurrence(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, OCCURRENCE_KEYS):
		return _fail("unknown_field")
	if str(body.get("schema_version", "")) != OCCURRENCE_SCHEMA:
		return _fail("unsupported_protocol")
	for key in ["run_id", "organization_id", "row_id"]:
		if str(body.get(key, "")) != str(expected.get(key, "")):
			return _fail("%s_mismatch" % key)
	if not _nonneg_int(body.get("boundary", -1)):
		return _fail("invalid_boundary")
	if int(body["boundary"]) != int(expected.get("boundary", -1)):
		return _fail("boundary_mismatch")
	if not _is_revision(body.get("revision", null)):
		return _fail("revision_required")
	if str(body["revision"]) != str(expected.get("revision", "")):
		return _fail("revision_mismatch")
	var availability := str(body.get("availability", ""))
	if availability not in ["available", "unavailable"]:
		return _fail("invalid_availability")
	var target: Variant = body.get("target", null)
	var reason: Variant = body.get("reason_code", null)
	if availability == "unavailable":
		if target != null or reason == null:
			return _fail("invalid_target")
	elif typeof(target) != TYPE_DICTIONARY or not _exact_keys(target, TARGET_KEYS):
		return _fail("invalid_target")
	if availability == "available":
		for name in ["tick", "sequence", "after_boundary"]:
			if not _nonneg_int(target.get(name, -1)):
				return _fail("invalid_target")
		if int(target["after_boundary"]) != int(target["tick"]) + 1:
			return _fail("invalid_target")
		if int(target["tick"]) >= int(body["boundary"]):
			return _fail("invalid_target")
		if typeof(target.get("event_type", null)) != TYPE_STRING:
			return _fail("invalid_target")
	return {"ok": true, "reason_code": "", "value": body.duplicate(true)}


static func _exact_keys(value: Dictionary, keys: Array) -> bool:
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


static func _is_token(value: String) -> bool:
	if value.is_empty() or value.length() > 128:
		return false
	for index in range(value.length()):
		var code := value.unicode_at(index)
		if code < 0x21 or code > 0x7E:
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
