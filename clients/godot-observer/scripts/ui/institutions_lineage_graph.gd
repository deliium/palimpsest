extends Control

## Bounded, read-only lineage and role-track drawing for the Institutions panel.
## The panel also renders a keyboard-selectable text equivalent; this Control
## never mutates data or performs navigation.

const View := preload("res://scripts/presentation/institutions_view.gd")

const NODE_W := 210.0
const ROW_H := 22.0
const TRACK_H := 30.0

var _lineage: Dictionary = {}
var _tracks: Dictionary = {}


func set_models(lineage: Dictionary, tracks: Dictionary) -> void:
	_lineage = lineage
	_tracks = tracks
	var rows := maxi(1, (_lineage.get("nodes", []) as Array).size())
	var tracks_count := int(_tracks.get("count", 0))
	custom_minimum_size = Vector2(0, 44.0 + rows * ROW_H + tracks_count * TRACK_H)
	queue_redraw()


func _draw() -> void:
	var font := ThemeDB.fallback_font
	var font_size := ThemeDB.fallback_font_size
	var y := 18.0
	draw_string(
		font,
		Vector2(8, y),
		"Lineage (solid=declared, dashed=analytical)",
		HORIZONTAL_ALIGNMENT_LEFT,
		-1,
		font_size,
		Color(0.85, 0.85, 0.85),
	)
	y += ROW_H
	var positions: Dictionary = {}
	for node in _lineage.get("nodes", []):
		var node_id := str(node.get("id", ""))
		draw_rect(Rect2(8, y - 14, NODE_W, ROW_H - 4), Color(0.20, 0.24, 0.30), true)
		draw_rect(Rect2(8, y - 14, NODE_W, ROW_H - 4), Color(0.55, 0.60, 0.66), false)
		draw_string(
			font,
			Vector2(12, y + 2),
			node_id.left(40),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			font_size,
			Color(0.92, 0.92, 0.92),
		)
		positions[node_id] = Vector2(NODE_W + 16, y)
		y += ROW_H
	y += 6.0
	for junction in _lineage.get("junctions", []):
		var kind := str(junction.get("kind", "lineage"))
		var provenance := str(junction.get("provenance", ""))
		var label := "%s %s" % [kind, str(junction.get("transition_id", ""))]
		draw_string(
			font,
			Vector2(8, y),
			label.left(80),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			font_size,
			Color(0.72, 0.80, 0.92),
		)
		var start_x := 260.0
		var successors: Array = junction.get("successors", [])
		for index in range(successors.size()):
			var target := str(successors[index])
			var target_pos: Variant = positions.get(target, Vector2(start_x + index * 90.0, y))
			_draw_link(Vector2(start_x, y - 4), target_pos, provenance)
		y += ROW_H
	y += 8.0
	draw_string(
		font,
		Vector2(8, y),
		"Role tracks",
		HORIZONTAL_ALIGNMENT_LEFT,
		-1,
		font_size,
		Color(0.85, 0.85, 0.85),
	)
	y += ROW_H
	for track in _tracks.get("tracks", []):
		var role_ref := str(track.get("role_ref", ""))
		draw_string(
			font,
			Vector2(8, y),
			role_ref.left(36),
			HORIZONTAL_ALIGNMENT_LEFT,
			-1,
			font_size,
			Color(0.90, 0.90, 0.90),
		)
		var points: Array = track.get("points", [])
		var x := 150.0
		# Observed assignment sequences are markers only. No connecting line is
		# drawn because that would imply an unevidenced handover.
		for point in points:
			var contested := str(point.get("status", "")) in ["contested", "disputed", "vacant"]
			var color := Color(0.95, 0.65, 0.35) if contested else Color(0.45, 0.85, 0.55)
			draw_circle(Vector2(x, y - 4), 4.0, color)
			var occupant := str(point.get("occupant", ""))
			var marker := "%d %s" % [int(point.get("tick", 0)), str(point.get("record_kind", ""))]
			if occupant != "<null>" and occupant != "":
				marker += " " + occupant.left(14)
			draw_string(
				font,
				Vector2(x - 12, y + 12),
				marker.left(42),
				HORIZONTAL_ALIGNMENT_LEFT,
				-1,
				maxi(10, font_size - 2),
				color,
			)
			x += 70.0
		y += TRACK_H


func _draw_link(from: Vector2, to: Vector2, provenance: String) -> void:
	var color := Color(0.55, 0.68, 0.88) if provenance == "declaration" else Color(0.55, 0.55, 0.55)
	if provenance == "declaration":
		draw_line(from, to, color, 2.0)
		return
	var steps := 8
	for index in range(steps):
		var first := from.lerp(to, float(index) / float(steps))
		var second := from.lerp(to, float(index + 1) / float(steps))
		if index % 2 == 0:
			draw_line(first, second, color, 2.0)


func text_equivalent() -> String:
	if (_lineage.get("junctions", []) as Array).is_empty():
		return View.text_equivalent_roles(_tracks)
	return View.text_equivalent(_lineage)
