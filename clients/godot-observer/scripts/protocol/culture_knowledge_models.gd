extends RefCounted

## Strict parser for observer-culture-page-v1.
##
## The parser accepts only the closed envelope and row shapes. It never turns
## an unavailable sample into an empty one and never renders raw server text.

const SCHEMA := "observer-culture-page-v1"
const MAX_ROWS := 25
const MAX_BYTES := 256 * 1024
const MAX_SEQUENCE := 2147483647

const FAMILIES: Array[String] = [
	"technology_diffusion", "scientific_models", "cultural_narratives",
	"vocabulary", "ideology_like_clusters", "religion_like_clusters",
	"institutional_norms",
]
const VIEWS: Array[String] = ["objective", "researcher", "agent"]
const SECTIONS: Array[String] = ["boundaries", "traits", "distribution", "lineage"]
const EVIDENCE: Array[String] = ["OBJECTIVE", "SUBJECTIVE", "ANALYTICAL"]
const COVERAGES: Array[String] = ["complete", "partial", "unavailable"]
const REASONS: Array[String] = [
	"channel_disabled", "capture_missing", "capture_gap", "capture_cap",
	"source_unqualified", "owner_unavailable", "researcher_only",
	"trait_not_yet_observed",
]
const AXES: Array[String] = ["geographic", "social"]
const ANCHOR_KINDS: Array[String] = ["location", "region", "agent", "category"]
const DISTRIBUTION_RELATIONS: Array[String] = [
	"present", "observed_execution", "carrier", "author", "supporter",
	"witness", "recipient",
]
const LINEAGE_RELATIONS: Array[String] = [
	"origin", "revision", "transmission", "copy", "continuation", "split",
	"merge", "withdrawal", "loss", "rediscovery", "unknown_source",
]
const DESCRIPTORS: Array[String] = ["technology", "scientific_model", "vocabulary"]

const ENVELOPE_KEYS: Array[String] = [
	"schema", "run_id", "revision", "family", "view", "owner_id", "section",
	"boundary", "trait_id", "coverage", "reason", "rows", "next_cursor",
]
const ROW_KEYS := {
	"boundaries": [
		"id", "evidence_class", "boundary", "window_start", "coverage", "reason",
	],
	"traits": [
		"id", "evidence_class", "label", "first_boundary", "descriptor",
	],
	"distribution": [
		"id", "evidence_class", "trait_id", "axis", "anchor_kind", "anchor_id",
		"count", "eligible", "relation",
	],
	"lineage": [
		"id", "evidence_class", "trait_id", "source_id", "source_label",
		"target_id", "target_label", "relation", "observed_boundary",
		"window_start", "native_tick",
	],
}
const DESCRIPTOR_KEYS := {
	"technology": ["type", "process_code"],
	"scientific_model": ["type", "target_kind", "lifecycle"],
	"vocabulary": ["type", "lexeme"],
}


static func parse_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _fail("invalid_json")
	if not _exact_keys(body, ENVELOPE_KEYS):
		return _fail("unknown_field")
	if str(body.get("schema", "")) != SCHEMA:
		return _fail("unsupported_protocol")
	var scope := _scope(expected)
	if not scope["ok"]:
		return scope
	var run_id := str(body.get("run_id", ""))
	var section := str(body.get("section", ""))
	var family := str(body.get("family", ""))
	var view := str(body.get("view", ""))
	var owner_id: Variant = body.get("owner_id", null)
	if run_id != str(expected.get("run_id", "")) or section != str(expected.get("section", "")):
		return _fail("scope_mismatch")
	if family != str(expected.get("family", "")) or family not in FAMILIES:
		return _fail("family_mismatch")
	if view != str(expected.get("view", "")) or view not in VIEWS:
		return _fail("view_mismatch")
	if (view == "agent") != (owner_id != null):
		return _fail("owner_mismatch")
	if view == "agent" and str(owner_id) != str(expected.get("owner_id", "")):
		return _fail("owner_mismatch")
	if not _is_revision(body.get("revision", null)):
		return _fail("revision_required")
	if expected.get("revision", null) != null and str(body.get("revision", "")) != str(expected.get("revision", "")):
		return _fail("revision_mismatch")
	var boundary: Variant = body.get("boundary", null)
	var trait_id: Variant = body.get("trait_id", null)
	if section == "boundaries":
		if boundary != null or trait_id != null:
			return _fail("boundary_mismatch")
	else:
		if not _nonneg_int(boundary):
			return _fail("invalid_boundary")
		if int(boundary) != int(expected.get("boundary", -1)):
			return _fail("boundary_mismatch")
		if section == "traits":
			if trait_id != null:
				return _fail("trait_mismatch")
		else:
			if not _is_trait_id(trait_id) or str(trait_id) != str(expected.get("trait_id", "")):
				return _fail("trait_mismatch")
	var coverage := str(body.get("coverage", ""))
	if coverage not in COVERAGES:
		return _fail("invalid_coverage")
	var reason: Variant = body.get("reason", null)
	if coverage == "complete":
		if reason != null:
			return _fail("unexpected_reason")
	elif reason == null or str(reason) not in REASONS:
		return _fail("reason_required")
	var rows: Variant = body.get("rows", [])
	if typeof(rows) != TYPE_ARRAY or rows.size() > MAX_ROWS:
		return _fail("invalid_rows")
	if coverage == "unavailable" and (not rows.is_empty() or body.get("next_cursor", null) != null):
		return _fail("unavailable_has_rows")
	var next_cursor: Variant = body.get("next_cursor", null)
	if next_cursor != null and (
		typeof(next_cursor) != TYPE_STRING or str(next_cursor).is_empty()
		or str(next_cursor).length() > 4096
	):
		return _fail("invalid_continuation")
	var parsed_rows: Array = []
	var seen := {}
	for item in rows:
		var parsed := _row(item, section, family, view)
		if not parsed["ok"]:
			return parsed
		var row: Dictionary = parsed["row"]
		if seen.has(row["id"]):
			return _fail("duplicate_row")
		seen[row["id"]] = true
		parsed_rows.append(row)
	return {
		"ok": true,
		"error": "",
		"page": {
			"schema": SCHEMA,
			"run_id": run_id,
			"revision": str(body["revision"]),
			"family": family,
			"view": view,
			"owner_id": owner_id,
			"section": section,
			"boundary": boundary,
			"trait_id": trait_id,
			"coverage": coverage,
			"reason": reason,
			"rows": parsed_rows,
			"next_cursor": next_cursor,
		},
	}


static func _row(item: Variant, section: String, family: String, view: String) -> Dictionary:
	if typeof(item) != TYPE_DICTIONARY:
		return _fail("invalid_row")
	if not _exact_keys(item, ROW_KEYS[section]):
		return _fail("unknown_row_field")
	var row_id := str(item.get("id", ""))
	if not _is_row_id(row_id, section):
		return _fail("invalid_row_id")
	var evidence := str(item.get("evidence_class", ""))
	if evidence not in EVIDENCE:
		return _fail("invalid_evidence_class")
	if view == "objective" and evidence != "OBJECTIVE":
		return _fail("evidence_mismatch")
	if view == "agent" and evidence != "SUBJECTIVE":
		return _fail("evidence_mismatch")
	if family in ["ideology_like_clusters", "religion_like_clusters"]:
		if evidence != "ANALYTICAL":
			return _fail("evidence_mismatch")
	if section == "boundaries":
		if not _nonneg_int(item.get("boundary", -1)):
			return _fail("invalid_boundary")
		var window_start: Variant = item.get("window_start", null)
		if window_start != null and (
			not _nonneg_int(window_start)
			or int(window_start) >= int(item.get("boundary", 0))
		):
			return _fail("invalid_window_start")
		var row_coverage := str(item.get("coverage", ""))
		if row_coverage not in COVERAGES:
			return _fail("invalid_coverage")
		var row_reason: Variant = item.get("reason", null)
		if row_coverage == "complete":
			if row_reason != null:
				return _fail("unexpected_reason")
		elif row_reason == null or str(row_reason) not in REASONS:
			return _fail("reason_required")
	elif section == "traits":
		if not _bounded_label(item.get("label", null)):
			return _fail("invalid_label")
		if not _nonneg_int(item.get("first_boundary", -1)):
			return _fail("invalid_boundary")
		var descriptor: Variant = item.get("descriptor", null)
		if descriptor != null and not _descriptor(descriptor, family):
			return _fail("invalid_descriptor")
	elif section == "distribution":
		if not _is_trait_id(item.get("trait_id", null)):
			return _fail("invalid_trait")
		var axis := str(item.get("axis", ""))
		if axis not in AXES:
			return _fail("invalid_axis")
		var anchor_kind: Variant = item.get("anchor_kind", null)
		var anchor_id: Variant = item.get("anchor_id", null)
		if (anchor_kind == null) != (anchor_id == null):
			return _fail("invalid_anchor")
		if anchor_kind != null:
			if str(anchor_kind) not in ANCHOR_KINDS:
				return _fail("invalid_anchor")
			if not _token(anchor_id):
				return _fail("invalid_anchor")
		if not _nonneg_int(item.get("count", -1)):
			return _fail("invalid_count")
		var eligible: Variant = item.get("eligible", null)
		if eligible != null and (
			not _nonneg_int(eligible) or int(item["count"]) > int(eligible)
		):
			return _fail("invalid_eligible")
		if str(item.get("relation", "")) not in DISTRIBUTION_RELATIONS:
			return _fail("invalid_relation")
	elif section == "lineage":
		if not _is_trait_id(item.get("trait_id", null)):
			return _fail("invalid_trait")
		if not _is_trait_id(item.get("target_id", null)):
			return _fail("invalid_target")
		var source_id: Variant = item.get("source_id", null)
		var source_label: Variant = item.get("source_label", null)
		if (source_id == null) != (source_label == null):
			return _fail("invalid_source")
		if source_id != null and not _is_trait_id(source_id):
			return _fail("invalid_source")
		if not _bounded_label(item.get("target_label", null)):
			return _fail("invalid_label")
		if str(item.get("relation", "")) not in LINEAGE_RELATIONS:
			return _fail("invalid_relation")
		if not _nonneg_int(item.get("observed_boundary", -1)):
			return _fail("invalid_boundary")
		var native_tick: Variant = item.get("native_tick", null)
		if native_tick != null and (
			not _nonneg_int(native_tick)
			or int(native_tick) >= int(item["observed_boundary"])
		):
			return _fail("future_native_tick")
	return {"ok": true, "error": "", "row": item}


static func _descriptor(value: Variant, family: String) -> bool:
	if typeof(value) != TYPE_DICTIONARY:
		return false
	var kind := str(value.get("type", ""))
	if kind not in DESCRIPTORS:
		return false
	if not _exact_keys(value, DESCRIPTOR_KEYS[kind]):
		return false
	if kind == "technology" and family != "technology_diffusion":
		return false
	if kind == "scientific_model" and family != "scientific_models":
		return false
	if kind == "vocabulary" and family != "vocabulary":
		return false
	for key in DESCRIPTOR_KEYS[kind]:
		if key == "type":
			continue
		if not _token(value.get(key, null)):
			return false
	return true


static func _scope(expected: Dictionary) -> Dictionary:
	if typeof(expected) != TYPE_DICTIONARY:
		return _fail("invalid_scope")
	var revision: Variant = expected.get("revision", null)
	if revision != null and not _is_revision(revision):
		return _fail("invalid_scope")
	return {"ok": true, "error": ""}


static func _exact_keys(value: Dictionary, keys: Array) -> bool:
	if value.size() != keys.size():
		return false
	for key in keys:
		if not value.has(key):
			return false
	return true


static func _nonneg_int(value: Variant) -> bool:
	if typeof(value) == TYPE_INT:
		return int(value) >= 0 and int(value) <= MAX_SEQUENCE
	if typeof(value) == TYPE_FLOAT:
		return is_finite(value) and value >= 0.0 and value <= float(MAX_SEQUENCE) and value == floor(value)
	return false


static func _token(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING:
		return false
	var text := str(value)
	if text.is_empty() or text.length() > 512 or text != text.strip_edges():
		return false
	for index in text.length():
		if text.unicode_at(index) < 32:
			return false
	return true


static func _bounded_label(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING:
		return false
	var text := str(value)
	return not text.is_empty() and text == text.strip_edges() and text.to_utf8_buffer().size() <= 96


static func _is_revision(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING:
		return false
	var text := str(value)
	if text.length() != 64:
		return false
	for index in text.length():
		if text.unicode_at(index) not in _HEX_CODES:
			return false
	return true


static func _is_trait_id(value: Variant) -> bool:
	if typeof(value) != TYPE_STRING:
		return false
	var text := str(value)
	if not text.begins_with("trait:") or text.length() < 80:
		return false
	return _is_row_id(text, "traits")


static func _is_row_id(value: String, section: String) -> bool:
	var prefix: String = str({
		"boundaries": "boundary:", "traits": "trait:",
		"distribution": "distribution:", "lineage": "lineage:",
	}[section])
	if not value.begins_with(prefix):
		return false
	var parts := value.split(":")
	return parts.size() == 3 and parts[2].length() == 64


static func _fail(code: String) -> Dictionary:
	return {"ok": false, "error": code, "page": null}


const _HEX_CODES: Array[int] = [
	48, 49, 50, 51, 52, 53, 54, 55, 56, 57,
	97, 98, 99, 100, 101, 102,
]
