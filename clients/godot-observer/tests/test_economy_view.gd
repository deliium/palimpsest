extends RefCounted

const View := preload("res://scripts/presentation/economy_view.gd")


func run() -> Array:
	var failures: Array = []
	_expect(failures, _intensity(), "intensity")
	_expect(failures, _directions(), "directions")
	_expect(failures, _unplaced(), "unplaced")
	_expect(failures, _supply_and_chain(), "supply and chain")
	return failures


func _expect(failures: Array, message: String, label: String) -> void:
	if message != "":
		failures.append("%s: %s" % [label, message])


func _centers() -> Dictionary:
	return {"loc-a": Vector2(10, 10), "loc-b": Vector2(110, 10)}


func _intensity() -> String:
	if View.trade_width(0) != 0.0 or View.trade_alpha(0) != 0.0:
		return "zero count draws"
	if View.trade_width(1) >= View.trade_width(64):
		return "width not monotone"
	if not is_equal_approx(View.trade_width(64), 6.5):
		return "width cap"
	if not is_equal_approx(View.trade_alpha(64), 0.90):
		return "alpha cap"
	if View.trade_width(64) != View.trade_width(1000):
		return "width not fixed at cap"
	return ""


func _directions() -> String:
	var rows := [
		{"row_type": "trade_corridor", "row_id": "eco-" + "a".repeat(64),
		 "from_location_id": "loc-a", "to_location_id": "loc-b", "transfer_count": 2},
		{"row_type": "trade_corridor", "row_id": "eco-" + "b".repeat(64),
		 "from_location_id": "loc-b", "to_location_id": "loc-a", "transfer_count": 2},
	]
	var placed := View.place("trade", rows, _centers())
	if placed["links"].size() != 2:
		return "reverse links missing"
	if placed["links"][0]["from"] == placed["links"][1]["from"]:
		return "reverse arrows share an origin"
	if not placed["links"][0]["from"].is_equal_approx(placed["links"][1]["to"]):
		return "reverse offsets unstable"
	return ""


func _unplaced() -> String:
	var rows := [
		{"row_type": "credit_relationship", "row_id": "eco-" + "c".repeat(64),
		 "owner_token": "o", "counterparty_token": "p"},
		{"row_type": "inequality_dimension", "row_id": "eco-" + "d".repeat(64),
		 "gini_milli": null},
		{"row_type": "market_venue", "row_id": "eco-" + "e".repeat(64),
		 "location_id": "loc-missing"},
	]
	var placed := View.place("credit-debt", rows, _centers())
	if placed["unplaced"] != 3:
		return "non-map rows placed"
	if not placed["glyphs"].is_empty() or not placed["links"].is_empty():
		return "non-map geometry created"
	return ""


func _supply_and_chain() -> String:
	var rows := [
		{"row_type": "supply_dependency", "row_id": "eco-" + "f".repeat(64),
		 "from_kind": "location", "from_token": "loc-a",
		 "to_kind": "location", "to_token": "loc-b", "observed_count": 1},
		{"row_type": "supply_dependency", "row_id": "eco-" + "1".repeat(64),
		 "from_kind": "resource", "from_token": "res-a",
		 "to_kind": "location", "to_token": "loc-b", "observed_count": 1},
		{"row_type": "production_chain", "row_id": "eco-" + "2".repeat(64),
		 "completed_count": 1,
		 "edges": [{"from_kind": "location", "from_token": "loc-a",
			"to_kind": "location", "to_token": "loc-b"}]},
	]
	var placed := View.place("supply-dependencies", rows, _centers())
	if placed["links"].size() != 2:
		return "location supply link missing"
	if placed["unplaced"] != 1:
		return "abstract endpoint should be unplaced"
	return ""
