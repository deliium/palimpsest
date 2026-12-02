extends RefCounted

const Models := preload("res://scripts/protocol/diplomacy_conflict_models.gd")

const RUN := "run-v458"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_check_valid_page(failures)
	_check_unavailable_page(failures)
	_check_mismatches(failures)
	_check_lineage(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _row(row_id: String = "claim-1") -> Dictionary:
	return {
		"row_id": row_id,
		"kind": "claim",
		"status": "asserted",
		"start_tick": null,
		"end_tick": null,
		"attribution": ["owner-1"],
		"anchors": [{
			"anchor_type": "border_location_token",
			"location_id": null,
			"token": "bloc-1",
			"route_key": null,
			"origin_id": null,
			"destination_id": null,
		}],
		"truncated": false,
	}


func _page(rows: Array, revision: Variant = REV) -> Dictionary:
	return {
		"schema_version": Models.SCHEMA,
		"run_id": RUN,
		"family": "territorial_claims",
		"authority": "SUBJECTIVE",
		"tick": 5,
		"through_sequence": null,
		"publication_boundary": 5,
		"revision": revision,
		"coverage": {
			"status": "available" if revision != null else "not_captured",
			"reason": null if revision != null else "source_missing",
			"completeness": "complete" if revision != null else null,
			"publication_boundary": 5,
		},
		"items": rows,
		"next_cursor": null,
	}


func _expected() -> Dictionary:
	return {
		"run_id": RUN,
		"family": "territorial_claims",
		"authority": "SUBJECTIVE",
		"tick": 5,
		"through_sequence": null,
	}


func _check_valid_page(failures: Array) -> void:
	var parsed := Models.parse_page(_page([_row()]), _expected())
	_expect(failures, bool(parsed.get("ok", false)), "valid page must parse")
	_expect(failures, parsed.get("items", []).size() == 1, "row retained")
	_expect(failures, parsed.get("revision", "") == REV, "revision retained")


func _check_unavailable_page(failures: Array) -> void:
	var parsed := Models.parse_page(_page([], null), _expected())
	_expect(failures, bool(parsed.get("ok", false)), "unavailable page may have null revision")
	var with_row := _page([_row()], null)
	with_row["coverage"]["status"] = "not_captured"
	with_row["coverage"]["reason"] = "source_missing"
	with_row["coverage"]["completeness"] = null
	_expect(failures, not bool(Models.parse_page(with_row, _expected()).get("ok", false)), "unavailable page rejects rows")


func _check_mismatches(failures: Array) -> void:
	var unknown := _page([_row()])
	unknown["extra"] = true
	_expect(failures, not bool(Models.parse_page(unknown, _expected()).get("ok", false)), "unknown field rejected")
	var mixed := _page([_row()])
	mixed["authority"] = "OBJECTIVE"
	_expect(failures, not bool(Models.parse_page(mixed, _expected()).get("ok", false)), "mixed authority rejected")
	var wrong_run := _page([_row()])
	wrong_run["run_id"] = "other"
	_expect(failures, not bool(Models.parse_page(wrong_run, _expected()).get("ok", false)), "wrong run rejected")
	var duplicate := _page([_row("claim-1"), _row("claim-1")])
	_expect(failures, not bool(Models.parse_page(duplicate, _expected()).get("ok", false)), "duplicate row rejected")
	var future := _page([_row()])
	future["tick"] = 6
	_expect(failures, not bool(Models.parse_page(future, _expected()).get("ok", false)), "wrong boundary rejected")


func _check_lineage(failures: Array) -> void:
	var body := _page([])
	body["family"] = "treaties"
	body["row_id"] = "treaty-1"
	body["links"] = [{
		"relation": "predecessor_version",
		"from_version_id": "ver-1",
		"to_version_id": "ver-2",
		"episode_id": null,
		"event": null,
	}]
	body["unavailable_link_count"] = 0
	var expected := _expected()
	expected["family"] = "treaties"
	expected["row_id"] = "treaty-1"
	expected["revision"] = REV
	var parsed := Models.parse_lineage(body, expected)
	_expect(failures, bool(parsed.get("ok", false)), "lineage must parse")
	_expect(failures, parsed.get("links", []).size() == 1, "version link retained")
	body["links"][0]["event"] = {
		"tick": 4, "sequence": 1, "event_type": "told", "display_code": "told",
	}
	body["links"][0]["relation"] = "declared"
	_expect(failures, bool(Models.parse_lineage(body, expected).get("ok", false)), "event link retained")
