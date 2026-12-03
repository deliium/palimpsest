extends Node2D

## Retained canvas for researcher-mode evidence. Never captures input.

const MAX_LABELS := 64

var _glyphs: Array = []
var _labels: Array = []
var _selected := ""


func apply(layout: Dictionary) -> void:
	_glyphs = layout.get("glyphs", [])
	_labels = layout.get("labels", [])
	queue_redraw()


func clear() -> void:
	_glyphs = []
	_labels = []
	queue_redraw()


func set_selected(row_id: String) -> void:
	_selected = row_id
	queue_redraw()


func _draw() -> void:
	for glyph in _glyphs:
		var position: Vector2 = glyph["position"]
		var selected := bool(glyph.get("selected", false)) or str(glyph.get("row_id", "")) == _selected
		var color := _color(str(glyph.get("category", "")))
		if bool(glyph.get("hollow", false)):
			draw_arc(position, 5.0, 0.0, TAU, 20, color, 1.5)
		else:
			draw_circle(position, 5.0, color)
		if selected:
			draw_arc(position, 9.0, 0.0, TAU, 20, Color.WHITE, 1.5)
	for index in range(min(_labels.size(), MAX_LABELS)):
		var label: Dictionary = _labels[index]
		draw_string(
			ThemeDB.fallback_font,
			label.get("position", Vector2.ZERO) + Vector2(10, -8),
			str(label.get("label", "")),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			10,
			Color(0.90, 0.92, 0.95, 0.92)
		)


func _color(category: String) -> Color:
	if category.begins_with("infection_"):
		return Color(0.86, 0.42, 0.42)
	if category.begins_with("symptom_"):
		return Color(0.94, 0.66, 0.36)
	if category.begins_with("ecology_"):
		return Color(0.40, 0.76, 0.50)
	if category.begins_with("disaster_"):
		return Color(0.86, 0.34, 0.30)
	if category == "declared_context":
		return Color(0.72, 0.72, 0.86)
	if category == "experiment_origin":
		return Color(0.94, 0.84, 0.36)
	if category == "ecology_level":
		return Color(0.62, 0.74, 0.62)
	if category == "ecology_level_managed":
		return Color(0.36, 0.88, 0.58)
	return Color(0.78, 0.80, 0.84)
