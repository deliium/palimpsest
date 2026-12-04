extends RefCounted

const View := preload("res://scripts/presentation/institutions_view.gd")


func run() -> Array:
	var failures: Array = []
	_split_and_role_tracks(failures)
	_text_equivalent(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _row(kind: String, data: Dictionary, tick: int) -> Dictionary:
	return {
		"kind": kind,
		"id": "row-%s-%d" % [kind, tick],
		"last_tick": tick,
		"data": data,
	}


func _split_and_role_tracks(failures: Array) -> void:
	var rows := [
		_row(
			"lineage",
			{
				"transition_id": "trn-a",
				"transition_kind": "split",
				"provenance": "analytical",
				"predecessor_ids": ["org-one"],
				"successor_ids": ["org-two", "org-three"],
			},
			5
		),
		_row(
			"role",
			{
				"role_ref": "office-keeper",
				"record_kind": "occupant",
				"status": "observed",
				"occupant_token": "agent-b",
				"predecessor_ref": "agent-a",
			},
			4
		),
	]
	var lineage := View.build_lineage(rows)
	_expect(failures, int((lineage.get("junctions", []) as Array).size()) == 1, "one junction")
	_expect(failures, int((lineage.get("links", []) as Array).size()) == 2, "two links")
	var tracks := View.build_role_tracks(rows)
	_expect(failures, int(tracks.get("count", 0)) == 1, "one role track")
	_expect(
		failures, int(((tracks["tracks"] as Array)[0]["points"] as Array).size()) == 1, "one point"
	)


func _text_equivalent(failures: Array) -> void:
	var model := {
		"junctions":
		[
			{
				"kind": "merge",
				"transition_id": "trn-m",
				"predecessors": ["org-a", "org-b"],
				"successors": ["org-c"],
			}
		],
	}
	_expect(failures, View.text_equivalent(model).contains("org-a,org-b"), "text fallback")
