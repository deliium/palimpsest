extends Node2D

## Exact accepted-frame historical draw layer. Geometry changes only when a new
## render model is applied; camera pan/zoom never mutates the rows.

const ObserverLog := preload("res://scripts/log.gd")

var _model: Dictionary = {}
var _centers: Dictionary = {}


func set_centers(centers: Dictionary) -> void:
	_centers = centers
	if not _model.is_empty():
		queue_redraw()


func set_model(model: Dictionary, centers: Dictionary = {}) -> void:
	_model = model.duplicate(true) if not model.is_empty() else {}
	if not centers.is_empty():
		_centers = centers
	queue_redraw()


func clear() -> void:
	_model = {}
	queue_redraw()


func model_snapshot() -> Dictionary:
	return _model.duplicate(true)


func _draw() -> void:
	if _model.is_empty():
		return
	for link in _model.get("links", []):
		var origin: Variant = _centers.get(str(link.get("origin_id", "")), null)
		var destination: Variant = _centers.get(str(link.get("destination_id", "")), null)
		if origin == null or destination == null:
			continue
		var color := Color(0.35, 0.75, 1.0, 0.65) if str(link.get("kind", "")) == "trade" else Color(0.95, 0.75, 0.35, 0.65)
		draw_line(origin, destination, color, 2.0)
	for glyph in _model.get("glyphs", []):
		var center: Variant = _centers.get(str(glyph.get("location_id", "")), null)
		if center == null:
			continue
		var kind := str(glyph.get("kind", ""))
		var radius := 6.0
		var color := Color(0.9, 0.9, 0.9, 0.8)
		match kind:
			"population":
				radius = 4.0 + minf(float(int(glyph.get("count", 0))), 24.0)
				color = Color(0.55, 0.9, 0.65, 0.8)
			"settlements":
				color = Color(0.95, 0.85, 0.4, 0.85)
			"infrastructure":
				color = Color(0.55, 0.75, 1.0, 0.85)
			"institutions":
				color = Color(0.9, 0.6, 0.95, 0.85)
			"technology":
				color = Color(0.45, 0.95, 0.9, 0.85)
		draw_circle(center, radius, color)
		draw_arc(center, radius + 2.0, 0.0, TAU, 24, Color(0, 0, 0, 0.35), 1.0)
