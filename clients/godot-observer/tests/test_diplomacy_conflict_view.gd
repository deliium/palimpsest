extends RefCounted

const View := preload("res://scripts/presentation/diplomacy_conflict_view.gd")

const CENTERS := {
	"loc-1": Vector2(100, 100),
	"loc-2": Vector2(200, 100),
	"bloc-1": Vector2(100, 100),
	"bloc-2": Vector2(200, 100),
}


func run() -> Array:
	var failures: Array = []
	_check_token_parity(failures)
	_check_categories(failures)
	_check_coincident_markers(failures)
	_check_unplaced_and_cap(failures)
	_check_no_society_edge(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _row(row_id: String, token: String = "") -> Dictionary:
	var resolved := token if token != "" else View.border_token("loc-1")
	return {
		"row_id": row_id,
		"kind": "claim",
		"status": "asserted",
		"anchors": [{"anchor_type": "border_location_token", "token": resolved}],
	}


func _check_token_parity(failures: Array) -> void:
	_expect(failures, View.border_token("loc-1") == "bloc-60cc93409234d557", "border token parity")
	_expect(failures, View.migration_token("loc-1") == "mdl-4d6c75b8373fbfc0", "migration token parity")


func _check_categories(failures: Array) -> void:
	_expect(failures, View.category_for_family("territorial_claims") == "claim", "claim category")
	_expect(failures, View.category_for_family("treaties") == "agreement", "agreement category")
	_expect(failures, View.category_for_family("physical_control") == "physical_control", "physical category")
	_expect(failures, View.category_for_family("analytical_society_boundary") == "analytical_society_boundary", "analytical category")
	_expect(failures, View.style_for_category("claim") != View.style_for_category("agreement"), "styles differ")
	_expect(failures, View.style_for_category("physical_control") != View.style_for_category("analytical_society_boundary"), "control and analytical differ")


func _check_coincident_markers(failures: Array) -> void:
	var placed := View.place_rows(
		"territorial_claims",
		[_row("claim-1"), _row("claim-2")],
		CENTERS,
		"claim-1"
	)
	var glyphs: Array = placed["glyphs"]
	_expect(failures, glyphs.size() == 2, "two coincident rows retained")
	_expect(failures, glyphs[0]["position"] != glyphs[1]["position"], "coincident rows get deterministic offsets")
	_expect(failures, bool(glyphs[0]["selected"]), "selection highlight")


func _check_unplaced_and_cap(failures: Array) -> void:
	var unplaced := View.place_rows("territorial_claims", [_row("claim-x", "bloc-unknown")], CENTERS)
	_expect(failures, int(unplaced["unplaced"]) == 1, "unknown geometry stays unplaced")
	var rows: Array = []
	for index in 200:
		rows.append(_row("claim-%03d" % index))
	var capped := View.place_rows("territorial_claims", rows, {"loc-1": Vector2(10, 10)})
	_expect(failures, capped["glyphs"].size() <= View.MAX_GLYPHS, "glyph cap")
	_expect(failures, int(capped["omitted"]) > 0, "omitted count retained")


func _check_no_society_edge(failures: Array) -> void:
	var placement := View.place_rows(
		"analytical_society_boundary",
		[{
			"row_id": "pattern-1",
			"kind": "analytical_society_boundary",
			"status": "claim_dominant",
			"anchors": [
				{"anchor_type": "border_location_token", "token": "bloc-1"},
				{"anchor_type": "border_location_token", "token": "bloc-2"},
			],
		}],
		CENTERS
	)
	_expect(failures, placement["links"].is_empty(), "analytical witnesses never become a claimed edge")
