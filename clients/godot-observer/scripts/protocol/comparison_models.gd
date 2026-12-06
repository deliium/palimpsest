extends RefCounted

## Closed protocol models for observer-comparison-page-v1.

const SCHEMA := "observer-comparison-page-v1"
const CONTRACT := "observer-comparison-snapshot-v1"
const VIEWS: Array[String] = ["objective", "researcher"]
const FAMILIES: Array[String] = [
	"population", "institutions", "economy", "technology",
	"scientific_models", "culture", "resource_sustainability", "resilience",
]
const INDICATORS := {
	"population": ["living_bodies"],
	"institutions": ["owner_recognized_institution_concepts"],
	"economy": ["completed_exchanges"],
	"technology": ["living_owner_technique_pairs"],
	"scientific_models": ["issued_model_forecasts", "forecasts_with_observed_outcomes"],
	"culture": ["living_owner_cultural_trait_pairs"],
	"resource_sustainability": ["managed_stock_quantity", "managed_stock_effective_capacity"],
	"resilience": ["pre_shock_cohort_retained", "pre_shock_cohort_retention_milli"],
}
const MAX_BODY := 262144


static func parse_catalogue(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _error("invalid_response")
	var value: Dictionary = body
	if not _exact_keys(value, ["schema", "contract", "run_id", "view", "revision", "head_boundary", "scopes", "indicators", "strata", "shocks", "coverage", "observed", "expected", "sources"]):
		return _error("invalid_response")
	if str(value.get("schema", "")) != SCHEMA or str(value.get("contract", "")) != CONTRACT:
		return _error("invalid_response")
	if str(value.get("run_id", "")) != str(expected.get("run_id", "")):
		return _error("identity_mismatch")
	if str(value.get("view", "")) != str(expected.get("view", "")):
		return _error("identity_mismatch")
	var revision := str(value.get("revision", ""))
	if not _is_hex64(revision):
		return _error("invalid_response")
	var head: Variant = _safe_int(value.get("head_boundary"))
	if head == null or head < 0:
		return _error("invalid_response")
	if not _is_array(value.get("scopes")) or not _is_array(value.get("indicators")) or not _is_array(value.get("strata")) or not _is_array(value.get("shocks")) or not _is_array(value.get("sources")):
		return _error("invalid_response")
	for scope in value["scopes"]:
		if typeof(scope) != TYPE_DICTIONARY or not _exact_keys(scope, ["scope", "kind", "run_id", "candidate_id"]):
			return _error("invalid_response")
		if str(scope.get("kind", "")) not in ["run", "candidate"]:
			return _error("invalid_response")
		if str(scope.get("run_id", "")) != str(value.get("run_id", "")):
			return _error("identity_mismatch")
		if str(scope.get("kind", "")) == "candidate" and not str(scope.get("candidate_id", "")).begins_with("msoc-"):
			return _error("invalid_response")
	for indicator in value["indicators"]:
		if typeof(indicator) != TYPE_DICTIONARY:
			return _error("invalid_response")
		if str(indicator.get("family", "")) not in FAMILIES:
			return _error("invalid_response")
		if not _is_array(indicator.get("scope_kinds")):
			return _error("invalid_response")
	for source in value["sources"]:
		if typeof(source) != TYPE_DICTIONARY or not _exact_keys(source, ["name", "digest", "status"]):
			return _error("invalid_response")
		if not _is_hex64(str(source.get("digest", ""))):
			return _error("invalid_response")
	if str(value.get("coverage", "")) not in ["complete", "partial", "unavailable"]:
		return _error("invalid_response")
	if _safe_int(value.get("observed")) == null or _safe_int(value.get("expected")) == null:
		return _error("invalid_response")
	return {"ok": true, "page": value}


static func parse_page(body: Variant, expected: Dictionary) -> Dictionary:
	if typeof(body) != TYPE_DICTIONARY:
		return _error("invalid_response")
	var value: Dictionary = body
	if not _exact_keys(value, ["schema", "contract", "run_id", "view", "revision", "head_boundary", "scope", "family", "indicator", "unit", "stratum", "shock_id", "start", "end", "coverage", "reason", "rows", "next_cursor"]):
		return _error("invalid_response")
	if str(value.get("schema", "")) != SCHEMA or str(value.get("contract", "")) != CONTRACT:
		return _error("invalid_response")
	if str(value.get("run_id", "")) != str(expected.get("run_id", "")):
		return _error("identity_mismatch")
	if str(value.get("view", "")) != str(expected.get("view", "")):
		return _error("identity_mismatch")
	if str(value.get("revision", "")) != str(expected.get("revision", "")):
		return _error("identity_mismatch")
	for key in ["scope", "family", "indicator", "stratum", "shock_id", "start", "end"]:
		if value.get(key) != expected.get(key):
			return _error("identity_mismatch")
	if not _is_hex64(str(value.get("revision", ""))):
		return _error("invalid_response")
	var head: Variant = _safe_int(value.get("head_boundary"))
	var start: Variant = _safe_int(value.get("start"))
	var end: Variant = _safe_int(value.get("end"))
	if head == null or start == null or end == null:
		return _error("invalid_response")
	if start < 0 or end <= start:
		return _error("invalid_response")
	if str(value.get("family", "")) not in FAMILIES:
		return _error("invalid_response")
	if str(value.get("coverage", "")) not in ["complete", "partial", "unavailable"]:
		return _error("invalid_response")
	if value.get("reason") != null and typeof(value.get("reason")) != TYPE_STRING:
		return _error("invalid_response")
	if value.get("next_cursor") != null and typeof(value.get("next_cursor")) != TYPE_STRING:
		return _error("invalid_response")
	if not _is_array(value.get("rows")):
		return _error("invalid_response")
	var previous_key: int = -1
	for row in value["rows"]:
		if typeof(row) != TYPE_DICTIONARY:
			return _error("invalid_response")
		if not _exact_keys(row, ["basis_tick", "boundary", "interval_start", "interval_end", "shock_offset", "coverage", "reason", "evidence_class", "unit", "value", "denominator", "observed", "source_ref"]):
			return _error("invalid_response")
		var basis_value: Variant = _safe_int(row.get("basis_tick"))
		if basis_value == null or basis_value < previous_key:
			return _error("invalid_response")
		previous_key = int(basis_value)
		if str(row.get("coverage", "")) not in ["complete", "partial", "unavailable"]:
			return _error("invalid_response")
		if str(row.get("evidence_class", "")) not in ["objective", "subjective", "analytical"]:
			return _error("invalid_response")
		if row.get("value") != null and _safe_int(row.get("value")) == null:
			return _error("invalid_response")
	return {"ok": true, "page": value}


static func _exact_keys(value: Dictionary, keys: Array) -> bool:
	if value.size() != keys.size():
		return false
	for key in keys:
		if not value.has(key):
			return false
	return true


static func _is_array(value: Variant) -> bool:
	return typeof(value) == TYPE_ARRAY


static func _is_hex64(value: String) -> bool:
	if value.length() != 64:
		return false
	for character in value:
		if not "0123456789abcdef".contains(character):
			return false
	return true


static func _safe_int(value: Variant) -> Variant:
	if typeof(value) == TYPE_INT:
		if value < 0 or value > 9007199254740991:
			return null
		return value
	if typeof(value) == TYPE_FLOAT:
		if value != floor(value) or value < 0 or value > 9007199254740991:
			return null
		return int(value)
	return null


static func _error(code: String) -> Dictionary:
	return {"ok": false, "error": code}
