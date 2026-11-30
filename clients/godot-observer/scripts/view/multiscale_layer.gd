extends Node2D

## Coarse, presentation-only glyph and link layer drawn above the same map.
## It never mutates the accepted world and never intercepts a drag.

signal glyph_selected(kind: String, row_id: String)

const HIT_RADIUS := 18.0
const MAX_LABELS := 48
const GLYPH_RADIUS := 9.0

var _plan: Dictionary = {}
var _centers: Dictionary = {}
var _press_position: Variant = null


func set_centers(centers: Dictionary) -> void:
	_centers = centers.duplicate(true)


func apply_plan(plan: Dictionary) -> void:
	_plan = plan.duplicate(true)
	queue_redraw()


func clear_plan() -> void:
	_plan = {}
	queue_redraw()


func glyph_plan() -> Array:
	return _plan.get("glyphs", []).duplicate(true)


func link_plan() -> Array:
	return _plan.get("links", []).duplicate(true)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index != MOUSE_BUTTON_LEFT:
			return
		if button.pressed:
			_press_position = button.position
			return
		if _press_position == null:
			return
		var start: Vector2 = _press_position
		_press_position = null
		if start.distance_to(button.position) > 4.0:
			return
		var point := get_global_mouse_position()
		var glyph := _hit(point)
		if glyph.is_empty():
			return
		glyph_selected.emit(str(glyph.get("kind", "")), str(glyph.get("id", "")))
		get_viewport().set_input_as_handled()


func _hit(point: Vector2) -> Dictionary:
	var best: Dictionary = {}
	var best_distance := HIT_RADIUS
	for glyph in _plan.get("glyphs", []):
		var location_id := str(glyph.get("location_id", ""))
		if not _centers.has(location_id):
			continue
		var center: Vector2 = _centers[location_id]
		var distance := center.distance_to(point)
		if distance > best_distance:
			continue
		if distance == best_distance and not best.is_empty():
			if str(glyph.get("id", "")) >= str(best.get("id", "")):
				continue
		best = glyph
		best_distance = distance
	return best


func _draw() -> void:
	var links: Array = _plan.get("links", [])
	for link in links:
		var origin := str(link.get("origin", ""))
		var destination := str(link.get("destination", ""))
		if not _centers.has(origin) or not _centers.has(destination):
			continue
		var color := _evidence_color(str(link.get("evidence_class", "")))
		draw_line(_centers[origin], _centers[destination], color, 1.5)
	var glyphs: Array = _plan.get("glyphs", [])
	var labels := 0
	var font := ThemeDB.fallback_font
	for glyph in glyphs:
		var location_id := str(glyph.get("location_id", ""))
		if not _centers.has(location_id):
			continue
		var center: Vector2 = _centers[location_id]
		var color := _evidence_color("OBJECTIVE")
		draw_circle(center, GLYPH_RADIUS, color)
		if labels >= MAX_LABELS:
			continue
		labels += 1
		draw_string(
			font,
			center + Vector2(GLYPH_RADIUS, 4.0),
			str(glyph.get("label", "")),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			ThemeDB.fallback_font_size,
			Color(0.95, 0.95, 0.92),
		)


func _evidence_color(evidence: String) -> Color:
	match evidence:
		"OBJECTIVE":
			return Color(0.85, 0.92, 1.0, 0.9)
		"ANALYTICAL":
			return Color(1.0, 0.82, 0.45, 0.85)
		"CLAIM":
			return Color(0.95, 0.6, 0.95, 0.85)
		_:
			return Color(0.9, 0.9, 0.9, 0.7)
