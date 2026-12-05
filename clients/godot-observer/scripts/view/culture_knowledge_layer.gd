extends Node2D

## Scoped culture markers. Only accepted full-frame coordinates are drawn.

const COLOR_ANALYTICAL := Color(0.86, 0.62, 0.20, 0.85)
const COLOR_SUBJECTIVE := Color(0.32, 0.70, 0.86, 0.85)
const COLOR_OBJECTIVE := Color(0.55, 0.82, 0.46, 0.85)

var _run_id := ""
var _layout_id := ""
var _boundary := -1
var _scope := {}
var _placed: Array = []
var _unplaced := 0


func set_frame(run_id: String, layout_id: String, boundary: int) -> void:
	if run_id != _run_id or layout_id != _layout_id or boundary != _boundary:
		clear("frame_changed")
	_run_id = run_id
	_layout_id = layout_id
	_boundary = boundary


func set_scope(scope: Dictionary) -> void:
	if scope != _scope:
		clear("scope_changed")
		_scope = scope.duplicate(true)


func set_data(placed: Array, unplaced: int) -> void:
	_placed = placed.duplicate(true)
	_unplaced = unplaced
	queue_redraw()


func unplaced_count() -> int:
	return _unplaced


func clear(_reason: String = "") -> void:
	_placed = []
	_unplaced = 0
	queue_redraw()


func _draw() -> void:
	for row_value in _placed:
		if typeof(row_value) != TYPE_DICTIONARY:
			continue
		var row: Dictionary = row_value
		var position_value: Variant = row.get("position", null)
		if typeof(position_value) != TYPE_VECTOR2:
			continue
		var color := COLOR_SUBJECTIVE
		if str(row.get("badge", "")) == "ANALYTICAL":
			color = COLOR_ANALYTICAL
		elif str(row.get("badge", "")) == "OBJECTIVE":
			color = COLOR_OBJECTIVE
		var radius := clampf(2.0 + sqrt(float(row.get("count", 1))), 2.0, 9.0)
		draw_circle(position_value, radius, color)
