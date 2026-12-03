extends Node2D

## Retained canvas for economy presentation.
##
## Draws only validated layout links/glyphs. Width and alpha come from the
## layout's fixed analytical count function and never alter the accepted frame,
## route state or simulation. It captures no input.

const MAX_LABELS := 64

var _glyphs: Array = []
var _links: Array = []
var _labels: Array = []
var _selected := ""


func apply(layout: Dictionary) -> void:
	_glyphs = layout.get("glyphs", [])
	_links = layout.get("links", [])
	_labels = layout.get("labels", [])
	queue_redraw()


func clear() -> void:
	_glyphs = []
	_links = []
	_labels = []
	queue_redraw()


func set_selected(row_id: String) -> void:
	_selected = row_id
	queue_redraw()


func _draw() -> void:
	for link in _links:
		var from: Vector2 = link["from"]
		var to: Vector2 = link["to"]
		var width := float(link.get("width", 0.0))
		if width <= 0.0:
			continue
		var alpha := float(link.get("alpha", 0.0))
		var color := _color(str(link.get("category", "")))
		color.a = alpha
		draw_line(from, to, color, width)
		var direction := (to - from).normalized()
		var normal := direction.orthogonal()
		var arrow := to - direction * (6.0 + width)
		draw_line(to, arrow + normal * 4.0, color, width)
		draw_line(to, arrow - normal * 4.0, color, width)
		if bool(link.get("selected", false)) or str(link.get("row_id", "")) == _selected:
			color.a = minf(1.0, alpha + 0.3)
			draw_line(from, to, Color.WHITE, width + 1.0)
	for glyph in _glyphs:
		var position: Vector2 = glyph["position"]
		var selected := bool(glyph.get("selected", false)) or str(glyph.get("row_id", "")) == _selected
		var color := _color(str(glyph.get("category", "")))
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
	match category:
		"trade":
			return Color(0.42, 0.72, 0.90)
		"named":
			return Color(0.90, 0.72, 0.30)
		"supply":
			return Color(0.58, 0.54, 0.86)
		"chain":
			return Color(0.82, 0.52, 0.80)
		"production":
			return Color(0.70, 0.62, 0.42)
		"market":
			return Color(0.36, 0.76, 0.52)
		"activity":
			return Color(0.90, 0.60, 0.34)
		_:
			return Color(0.78, 0.80, 0.84)
