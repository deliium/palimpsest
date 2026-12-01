extends Node2D

## Coarse, presentation-only glyph and link layer drawn above the same map.
## It never mutates the accepted world and never intercepts a drag.

signal glyph_selected(kind: String, row_id: String)

const ObserverLog := preload("res://scripts/log.gd")
const HIT_RADIUS := 18.0
const MAX_LABELS := 48
const MAX_CONTROLS := 32
const GLYPH_RADIUS := 9.0

var _plan: Dictionary = {}
var _centers: Dictionary = {}


func set_centers(centers: Dictionary) -> void:
	_centers = centers.duplicate(true)


func apply_plan(plan: Dictionary) -> void:
	_plan = plan.duplicate(true)
	queue_redraw()
	call_deferred("_log_acceptance_controls")


func clear_plan() -> void:
	_plan = {}
	queue_redraw()


func glyph_plan() -> Array:
	return _plan.get("glyphs", []).duplicate(true)


func link_plan() -> Array:
	return _plan.get("links", []).duplicate(true)


func hit_at(point: Vector2) -> Dictionary:
	return _hit(point)


func _log_acceptance_controls() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	await get_tree().process_frame
	var kind_counts := {}
	for glyph in _plan.get("glyphs", []):
		var glyph_kind := str(glyph.get("kind", ""))
		kind_counts[glyph_kind] = int(kind_counts.get(glyph_kind, 0)) + 1
	ObserverLog.debug(
		"acceptance",
		"glyph_plan kinds=%s centers=%s" % [
			kind_counts, _centers.size()
		],
	)
	var count := 0
	for glyph in _plan.get("glyphs", []):
		if count >= MAX_CONTROLS:
			return
		var location_id := str(glyph.get("location_id", ""))
		if not _centers.has(location_id):
			continue
		var center: Vector2 = get_global_transform_with_canvas() * Vector2(_centers[location_id])
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_glyph_%s x=%s y=%s w=0 h=0 kind=%s" % [
				str(glyph.get("id", "")).replace(" ", "_"),
				center.x,
				center.y,
				str(glyph.get("kind", "")),
			],
		)
		count += 1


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
