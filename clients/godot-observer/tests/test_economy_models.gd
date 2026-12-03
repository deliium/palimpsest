extends RefCounted

const Models := preload("res://scripts/protocol/economy_models.gd")


func run() -> Array:
	var failures: Array = []
	_expect(failures, _valid_trade(), "valid trade")
	_expect(failures, _valid_catalog(), "valid catalog")
	_expect(failures, _rejections(), "rejections")
	return failures


func _base() -> Dictionary:
	return {
		"protocol": "observer-economy-v1",
		"run_id": "run-1",
		"family": "trade",
		"authority": "analytical",
		"coverage": "complete",
		"reason": "none",
		"tick": 32,
		"publication_cutoff": 32,
		"window_index": 0,
		"selector": null,
		"window_start": 0,
		"window_end": 32,
		"terminal_partial": false,
		"publication_boundary": 32,
		"revision": "a".repeat(64),
		"rows": [],
		"selectors": [],
		"next_cursor": null,
	}


func _expected() -> Dictionary:
	return {
		"run_id": "run-1", "family": "trade", "authority": "analytical",
		"tick": 32, "cutoff": 32, "window_index": 0, "selector": null,
	}


func _valid_trade() -> String:
	var payload := _base()
	payload["rows"] = [{
		"row_type": "trade_corridor", "row_id": "eco-" + "b".repeat(64),
		"window_index": 0, "coverage": "complete",
		"from_location_id": "a", "to_location_id": "b",
		"corridor_id": "corr", "transfer_count": 1,
		"flow_counts": [["food", 1]],
	}]
	var parsed: Dictionary = Models.parse_page(payload, _expected())
	if not bool(parsed.get("ok", false)):
		return "valid trade rejected: %s" % parsed.get("reason_code", "")
	if parsed["value"]["rows"].size() != 1:
		return "trade row missing"
	return ""


func _valid_catalog() -> String:
	var payload := _base()
	payload["family"] = "catalog"
	payload["selectors"] = [{
		"selector_key": "product:" + "c".repeat(64), "label": "bread",
	}]
	var expected := _expected()
	expected["family"] = "catalog"
	var parsed: Dictionary = Models.parse_catalog(payload, expected)
	if not bool(parsed.get("ok", false)):
		return "catalog rejected: %s" % parsed.get("reason_code", "")
	if parsed["value"]["selectors"].size() != 1:
		return "catalog selector missing"
	return ""


func _rejections() -> String:
	var bad_revision := _base()
	bad_revision["revision"] = "x"
	var expected := _expected()
	if bool(Models.parse_page(bad_revision, expected).get("ok", false)):
		return "bad revision accepted"
	var unknown := _base()
	unknown["extra"] = true
	if bool(Models.parse_page(unknown, expected).get("ok", false)):
		return "unknown field accepted"
	var mismatch := _base()
	mismatch["tick"] = 31
	if bool(Models.parse_page(mismatch, expected).get("ok", false)):
		return "tick mismatch accepted"
	var duplicate := _base()
	var row := {
		"row_type": "trade_corridor", "row_id": "eco-" + "d".repeat(64),
		"window_index": 0, "coverage": "complete",
	}
	duplicate["rows"] = [row, row]
	if bool(Models.parse_page(duplicate, expected).get("ok", false)):
		return "duplicate row accepted"
	var unproved := _base()
	unproved["coverage"] = "not_captured"
	unproved["reason"] = "source_missing"
	unproved["revision"] = null
	unproved["window_index"] = null
	unproved["window_start"] = null
	unproved["window_end"] = null
	unproved["terminal_partial"] = null
	unproved["publication_boundary"] = null
	if not bool(Models.parse_page(unproved, expected).get("ok", false)):
		return "unproved reply rejected"
	unproved["rows"] = [row]
	if bool(Models.parse_page(unproved, expected).get("ok", false)):
		return "unproved rows accepted"
	return ""


func _expect(failures: Array, message: String, label: String) -> void:
	if message != "":
		failures.append("%s: %s" % [label, message])
