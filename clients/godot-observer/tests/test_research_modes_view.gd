extends RefCounted

const View := preload("res://scripts/presentation/research_modes_view.gd")


func run() -> Array:
	var failures: Array = []
	var centers := {"loc-a": Vector2(10, 10)}
	var hypothesis: Dictionary = View.place(
		"science_hypotheses",
		[{
			"row_kind": "science_hypothesis", "row_id": "hyp-a",
			"declared_location_id": "loc-a", "location_id": null,
		}],
		centers,
	)
	_expect(failures, hypothesis["glyphs"].size() == 1, "declared context placed")
	_expect(failures, bool(hypothesis["glyphs"][0]["hollow"]), "declared context hollow")
	var theory: Dictionary = View.place(
		"science_theories",
		[{"row_kind": "science_theory", "row_id": "theory-a"}],
		centers,
	)
	_expect(failures, theory["unplaced"] == 1, "theory stays off-map")
	var infection: Dictionary = View.place(
		"epidemic_infections",
		[{
			"row_kind": "epidemic_infection", "row_id": "body-a",
			"phase": "active", "location_id": "loc-a",
		}],
		centers,
	)
	_expect(failures, infection["glyphs"].size() == 1, "infection placed")
	_expect(failures, str(infection["glyphs"][0]["category"]) == "infection_active", "infection category")
	var experiment: Dictionary = View.place(
		"science_experiments",
		[{
			"row_kind": "science_experiment", "row_id": "evt-1",
			"location_id": "loc-a", "receipt_tick": 4,
		}],
		centers,
	)
	_expect(failures, experiment["glyphs"].size() == 1, "experiment placed")
	_expect(failures, str(experiment["glyphs"][0]["category"]) == "experiment_origin", "experiment category")
	var managed: Dictionary = View.place(
		"ecology_levels",
		[{
			"row_kind": "ecology_level", "row_id": "frame:res-water",
			"resource_id": "res-water", "location_id": "loc-a",
			"managed": true,
		}],
		centers,
	)
	_expect(failures, managed["glyphs"].size() == 1, "ecology level placed")
	_expect(failures, str(managed["glyphs"][0]["category"]) == "ecology_level_managed", "managed category")
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)
