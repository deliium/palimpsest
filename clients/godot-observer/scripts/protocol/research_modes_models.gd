extends RefCounted

## Strict parser for the observer-research-modes-v1 envelope.
##
## The parser accepts only the closed wire shape, checks the exact family and
## accepted boundary, and never turns an unavailable lane into an empty one.

const PROTOCOL := "observer-research-modes-v1"
const SCHEMA := "observer-research-mode-v1"
const MAX_ROWS := 25
const MAX_BYTES := 256 * 1024
const MAX_SEQUENCE := 2147483647

const FAMILIES: Array[String] = [
	"science_hypotheses", "science_models", "science_diffusion",
	"science_theories", "epidemic_infections", "epidemic_symptoms",
	"epidemic_spread", "ecology_changes", "ecology_disasters",
]
const HISTORY_FAMILIES: Array[String] = [
	"epidemic_symptoms", "epidemic_spread", "ecology_changes",
	"ecology_disasters",
]
const EVIDENCE: Array[String] = [
	"objective", "subjective_evidence", "analytical", "restricted_objective",
]
const AVAILABILITY: Array[String] = [
	"available", "partial", "disabled", "not_captured", "boundary_unavailable",
]
const ROW_KEYS := {
	"science_hypothesis": [
		"row_kind", "row_id", "hypothesis_token", "status", "window_index",
		"declared_location_id", "coverage",
	],
	"science_model": [
		"row_kind", "row_id", "owner_token", "model_token", "lifecycle",
	],
	"science_diffusion": [
		"row_kind", "row_id", "source_ref", "target_ref", "stage",
		"transformation", "confirmation_boundary", "coverage",
	],
	"science_theory": [
		"row_kind", "row_id", "theory_ref", "support_type", "stance",
		"supporter_ref", "window_start", "window_end", "coverage",
	],
	"epidemic_infection": [
		"row_kind", "row_id", "body_id", "phase", "location_id",
	],
	"epidemic_symptom": [
		"row_kind", "row_id", "body_id", "transition", "receipt_tick",
		"location_id",
	],
	"epidemic_spread": [
		"row_kind", "row_id", "receipt_tick", "new_latent_count",
		"activation_count", "immunity_count",
	],
	"ecology_change": [
		"row_kind", "row_id", "receipt_tick", "resource_id", "location_id",
		"change_kind", "resulting_quantity", "before_damage_tenths",
		"after_damage_tenths", "start_tenths", "post_action_tenths",
		"regenerated_tenths",
	],
	"ecology_disaster": [
		"row_kind", "row_id", "receipt_tick", "disaster_kind", "outcome",
		"target_kind", "location_id", "resource_id", "infrastructure_kind",
		"asset_id", "quantity_before_tenths", "quantity_after_tenths",
		"damage_before_tenths", "damage_after_tenths",
	],
}
const ENVELOPE_KEYS: Array[String] = [
	"schema_version", "family", "run_id", "boundary", "window_start",
	"evidence_class", "availability", "reason", "revision", "publication_id",
	"rows", "next_after_key",
]
const FAMILY_ROW_KIND := {
	"science_hypotheses": "science_hypothesis",
	"science_models": "science_model",
	"science_diffusion": "science_diffusion",
	"science_theories": "science_theory",
	"epidemic_infections": "epidemic_infection",
	"epidemic_symptoms": "epidemic_symptom",
	"epidemic_spread": "epidemic_spread",
	"ecology_changes": "ecology_change",
	"ecology_disasters": "ecology_disaster",
}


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
	var window_start: Variant = body.get("window_start", null)
	if family in HISTORY_FAMILIES:
		if not _nonneg_int(window_start):
			return _fail("invalid_window_start")
		if int(window_start) != int(expected.get("window_start", -1)):
			return _fail("window_start_mismatch")
		if int(window_start) > int(body.get("boundary", -1)):
			return _fail("invalid_window_start")
	elif window_start != null:
		return _fail("unexpected_window_start")
	if str(body.get("evidence_class", "")) != str(expected.get("evidence_class", "")):
		return _fail("evidence_class_mismatch")
	if str(body.get("evidence_class", "")) not in EVIDENCE:
		return _fail("invalid_evidence_class")
	var availability := str(body.get("availability", ""))
	if availability not in AVAILABILITY:
		return _fail("invalid_availability")
	var reason: Variant = body.get("reason", null)
	var revision: Variant = body.get("revision", null)
	var publication_id: Variant = body.get("publication_id", null)
	var rows: Variant = body.get("rows", [])
	var next_after_key: Variant = body.get("next_after_key", null)
	if typeof(rows) != TYPE_ARRAY or rows.size() > MAX_ROWS:
		return _fail("invalid_rows")
	if next_after_key != null and (typeof(next_after_key) != TYPE_STRING or str(next_after_key).is_empty()):
		return _fail("invalid_continuation")
	if availability in ["disabled", "not_captured", "boundary_unavailable"]:
		if revision != null or publication_id != null:
			return _fail("unavailable_has_revision")
		if not rows.is_empty() or next_after_key != null:
			return _fail("unavailable_has_rows")
		if reason == null or str(reason).is_empty():
			return _fail("unavailable_requires_reason")
	else:
		if not _is_revision(revision):
			return _fail("revision_required")
		if expected.get("revision", null) != null and revision != expected.get("revision"):
			return _fail("revision_mismatch")
		if availability == "partial" and (reason == null or str(reason).is_empty()):
			return _fail("partial_requires_reason")
		if publication_id != null and not _is_token(str(publication_id), 256):
			return _fail("invalid_publication")
	var parsed_rows: Array = []
	var seen := {}
	var previous := ""
	var kind := str(FAMILY_ROW_KIND[family])
	for item in rows:
		var parsed := _row(item, kind)
		if not bool(parsed.get("ok", false)):
			return parsed
		var row: Dictionary = parsed["row"]
		var row_id := str(row["row_id"])
		if seen.has(row_id):
			return _fail("duplicate_row")
		if previous != "" and row_id < previous:
			return _fail("row_order")
		previous = row_id
		seen[row_id] = true
		parsed_rows.append(row)
	if next_after_key != null and (parsed_rows.is_empty() or str(next_after_key) != str(parsed_rows[-1]["row_id"])):
		return _fail("continuation_not_last")
	return {
		"ok": true,
		"reason_code": "",
		"value": {
			"schema_version": SCHEMA,
			"family": family,
			"run_id": str(body.get("run_id", "")),
			"boundary": int(body.get("boundary", -1)),
			"window_start": window_start,
			"evidence_class": str(body.get("evidence_class", "")),
			"availability": availability,
			"reason": null if reason == null else str(reason),
			"revision": revision,
			"publication_id": publication_id,
			"rows": parsed_rows,
			"next_after_key": next_after_key,
		},
	}


static func _row(value: Variant, kind: String) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY:
		return _fail("invalid_row")
	var keys: Array = ROW_KEYS[kind]
	if not _exact_keys(value, keys):
		return _fail("invalid_row_keys")
	if str(value.get("row_kind", "")) != kind:
		return _fail("invalid_row_kind")
	if not _is_token(str(value.get("row_id", "")), 256):
		return _fail("invalid_row_id")
	return {"ok": true, "reason_code": "", "row": value.duplicate(true)}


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


static func _is_token(value: String, maximum: int) -> bool:
	if value.is_empty() or value.length() > maximum:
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
