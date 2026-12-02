extends Node2D

## Non-interactive canvas for diplomacy/conflict presentation.
##
## Draws only validated glyphs and links. It captures no input and never
## changes world topology, routes, collisions or the accepted frame.

const MAX_LABELS := 48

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
		draw_line(from, to, Color(0.45, 0.62, 0.85, 0.7), 1.0)
	for glyph in _glyphs:
		var position: Vector2 = glyph["position"]
		var style := str(glyph["style"])
		var selected := bool(glyph["selected"]) or str(glyph["row_id"]) == _selected
		var color := _color(str(glyph["category"]))
		match style:
			"dashed_ring":
				draw_arc(position, 9.0, 0.0, TAU, 24, color, 2.0)
				if selected:
					draw_arc(position, 13.0, 0.0, TAU, 24, Color.WHITE, 1.0)
			"double_outline":
				draw_arc(position, 9.0, 0.0, TAU, 24, color, 2.0)
				draw_arc(position, 12.0, 0.0, TAU, 24, color, 1.0)
			"solid_outline":
				draw_arc(position, 8.0, 0.0, TAU, 24, color, 2.0)
				draw_circle(position, 3.0, color)
			"dotted_hollow":
				draw_arc(position, 10.0, 0.0, TAU, 16, color, 1.0)
			"cross":
				draw_line(position + Vector2(-7, -7), position + Vector2(7, 7), color, 2.0)
				draw_line(position + Vector2(-7, 7), position + Vector2(7, -7), color, 2.0)
			"crossbar":
				draw_line(position + Vector2(-9, 0), position + Vector2(9, 0), color, 3.0)
			"endpoint":
				draw_circle(position, 4.0, color)
			_:
				draw_circle(position, 5.0, color)
		if selected:
			draw_arc(position, 15.0, 0.0, TAU, 24, Color.WHITE, 1.0)
	for index in range(min(_labels.size(), MAX_LABELS)):
		var label: Dictionary = _labels[index]
		draw_string(
			ThemeDB.fallback_font,
			label["position"] + Vector2(10, -8),
			str(label["text"]),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			10,
			Color(0.9, 0.92, 0.95, 0.9)
		)


func _color(category: String) -> Color:
	match category:
		"claim":
			return Color(0.92, 0.78, 0.32)
		"agreement":
			return Color(0.36, 0.76, 0.52)
		"physical_control":
			return Color(0.74, 0.45, 0.30)
		"analytical_society_boundary":
			return Color(0.58, 0.54, 0.86)
		"conflict":
			return Color(0.92, 0.38, 0.38)
		"route":
			return Color(0.88, 0.30, 0.30)
		"movement":
			return Color(0.42, 0.72, 0.86)
		_:
			return Color(0.78, 0.80, 0.84)
