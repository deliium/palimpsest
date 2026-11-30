extends RefCounted

const Models := preload("res://scripts/protocol/v4_objective_models.gd")
const VersionClient := preload("res://scripts/net/version_client.gd")


func run() -> Array:
	var failures: Array = []
	_expect(failures, _valid_pages(), "valid_pages")
	_expect(failures, _cross_channel(), "cross_channel")
	_expect(failures, _unavailable(), "unavailable")
	_expect(failures, _bounds(), "bounds")
	_expect(failures, _discovery(), "discovery")
	return failures


func _expect(failures: Array, result: String, name: String) -> void:
	if not result.is_empty():
		failures.append("%s: %s" % [name, result])


func _page(family: String) -> Dictionary:
	return {
		"schema_version": "observer-v4-representations-v1",
		"run_id": "run-1",
		"channel": "OBJECTIVE",
		"family": family,
		"requested_cursor": {"tick": 4, "through_sequence": null},
		"resolved_cursor": {"tick": 4, "through_sequence": null},
		"coverage": {
			"status": "available",
			"reason": null,
			"basis": "objective_fold",
			"completeness": "complete",
			"evidence_from_tick": 4,
			"evidence_through_tick": 4,
		},
		"revision": "a".repeat(64),
		"publication_id": null,
		"next_after_key": null,
		"rows": [{"key": "asset-1"}],
	}


func _valid_pages() -> String:
	for family in Models.FAMILIES:
		var parsed := Models.parse_page(_page(family), family)
		if not bool(parsed.get("ok", false)):
			return "%s rejected: %s" % [family, parsed.get("reason_code", "")]
	var label := Models.row_label("infrastructure", {
		"key": "asset-1",
		"asset_id": "asset-1",
		"kind": "bridge",
		"status": "operational",
		"integrity": 0.5,
	})
	if not label.contains("asset-1") or not label.contains("bridge"):
		return "infrastructure label missing fields"
	return ""


func _cross_channel() -> String:
	var disease := _page("infrastructure")
	disease["family"] = "disease-researcher-state"
	if bool(Models.parse_page(disease, "infrastructure").get("ok", false)):
		return "disease family accepted as infrastructure"
	var subjective := _page("infrastructure")
	subjective["channel"] = "SUBJECTIVE"
	if bool(Models.parse_page(subjective, "infrastructure").get("ok", false)):
		return "subjective channel accepted"
	return ""


func _unavailable() -> String:
	var disabled := _page("infrastructure")
	disabled["coverage"] = {"status": "disabled", "reason": "feature_disabled"}
	disabled["revision"] = null
	disabled["rows"] = []
	if not bool(Models.parse_page(disabled, "infrastructure").get("ok", false)):
		return "disabled page rejected"
	disabled["rows"] = [{"key": "asset-1"}]
	if bool(Models.parse_page(disabled, "infrastructure").get("ok", false)):
		return "unavailable rows accepted"
	return ""


func _bounds() -> String:
	var page := _page("routes")
	page["rows"] = [{"key": "k".repeat(257)}]
	if bool(Models.parse_page(page, "routes").get("ok", false)):
		return "oversized key accepted"
	page = _page("routes")
	page["revision"] = "A".repeat(64)
	if bool(Models.parse_page(page, "routes").get("ok", false)):
		return "uppercase revision accepted"
	return ""


func _discovery() -> String:
	var body := {
		"application_version": "test",
		"protocol_version": "observer-protocol-v1",
		"export_engine": "4.7.2-stable",
		"revision": "abc",
		"supported_observer_protocols": ["observer-protocol-v1"],
		"observer_capabilities": ["structured_manifest", "v4_representations"],
		"observer_reserved_capabilities": [],
		"observer_representation_protocols": ["observer-v4-representations-v1"],
		"observer_layout_version": "observer-layout-v1",
	}
	var parsed := VersionClient.lines_from_body(body)
	if not bool(parsed.get("ok", false)):
		return "version body rejected"
	var protocols: Array = parsed["observer_representation_protocols"]
	if not protocols.has("observer-v4-representations-v1"):
		return "representation protocol missing"
	var legacy := VersionClient.local_lines()
	if not (legacy["observer_representation_protocols"] as Array).is_empty():
		return "local discovery enabled the extension"
	return ""
