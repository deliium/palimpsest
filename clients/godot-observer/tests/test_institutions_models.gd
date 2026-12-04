extends RefCounted

const Models := preload("res://scripts/protocol/institutions_models.gd")

const RUN := "run-v461"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_valid_page(failures)
	_rejects_unknown_field(failures)
	_rejects_revision_mismatch(failures)
	_rejects_duplicate_rows(failures)
	_valid_occurrence(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _row(id: String = "org-one") -> Dictionary:
	return {
		"id": id,
		"organization_id": id,
		"kind": "candidate",
		"evidence_class": "analytical",
		"source": "organization",
		"first_tick": 1,
		"last_tick": 7,
		"recorded_boundary": 8,
		"data":
		{
			"status": "recognized",
			"evidence_span_start": 1,
			"evidence_span_end": 7,
		},
		"display_tick": null,
		"family": null,
	}


func _page(rows: Array = []) -> Dictionary:
	return {
		"schema_version": "observer-institutions-page-v1",
		"run_id": RUN,
		"family": "organizations",
		"organization_id": null,
		"boundary": 8,
		"lane": null,
		"revision": REV,
		"availability": "complete",
		"reason_code": null,
		"rows": rows,
		"next_cursor": null,
	}


func _expected() -> Dictionary:
	return {
		"run_id": RUN,
		"family": "organizations",
		"boundary": 8,
		"organization_id": null,
		"lane": null,
		"revision": null,
	}


func _valid_page(failures: Array) -> void:
	var parsed := Models.parse_page(_page([_row()]), _expected())
	_expect(failures, bool(parsed.get("ok", false)), "valid page")
	var value: Dictionary = parsed.get("value", {})
	_expect(failures, (value.get("rows", []) as Array).size() == 1, "row kept")


func _rejects_unknown_field(failures: Array) -> void:
	var body := _page([_row()])
	body["sneaky"] = true
	_expect(
		failures, not bool(Models.parse_page(body, _expected()).get("ok", false)), "unknown field"
	)


func _rejects_revision_mismatch(failures: Array) -> void:
	var expected := _expected()
	expected["revision"] = "b" + REV.substr(1)
	_expect(
		failures,
		not bool(Models.parse_page(_page([_row()]), expected).get("ok", false)),
		"revision mismatch"
	)


func _rejects_duplicate_rows(failures: Array) -> void:
	_expect(
		failures,
		not bool(Models.parse_page(_page([_row(), _row()]), _expected()).get("ok", false)),
		"duplicate rows"
	)


func _valid_occurrence(failures: Array) -> void:
	var body := {
		"schema_version": "observer-institutions-occurrence-v1",
		"run_id": RUN,
		"organization_id": "org-one",
		"row_id": "case-one",
		"boundary": 8,
		"revision": REV,
		"availability": "available",
		"reason_code": null,
		"target":
		{
			"tick": 5,
			"sequence": 2,
			"event_type": "Talked",
			"after_boundary": 6,
		},
	}
	var expected := {
		"run_id": RUN,
		"organization_id": "org-one",
		"row_id": "case-one",
		"boundary": 8,
		"revision": REV,
	}
	_expect(
		failures, bool(Models.parse_occurrence(body, expected).get("ok", false)), "valid occurrence"
	)
	body["target"]["after_boundary"] = 9
	_expect(
		failures,
		not bool(Models.parse_occurrence(body, expected).get("ok", false)),
		"invalid target"
	)
