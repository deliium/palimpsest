extends Node2D

## Presentation-only cluster glyphs for ordered receipt bursts. Clusters never
## replace or deduplicate accepted receipts; the event log remains exact.

const CATEGORY_COLORS := {
	"speech": Color(0.55, 0.72, 0.92),
	"movement": Color(0.62, 0.82, 0.72),
	"resource": Color(0.92, 0.78, 0.45),
	"conflict": Color(0.9, 0.45, 0.4),
	"other": Color(0.75, 0.75, 0.72),
}

var _clusters: Array = []


func set_clusters(clusters: Array) -> void:
	_clusters = clusters.duplicate(true)
	queue_redraw()


func clear() -> void:
	_clusters = []
	queue_redraw()


func cluster_count() -> int:
	return _clusters.size()


func _draw() -> void:
	var font := ThemeDB.fallback_font
	for cluster in _clusters:
		var point: Vector2 = cluster.get("point", Vector2.ZERO)
		var category := str(cluster.get("category", "other"))
		var color: Color = CATEGORY_COLORS.get(category, CATEGORY_COLORS["other"])
		var count := int(cluster.get("count", 0))
		var radius := clampf(4.0 + log(1.0 + float(count)) * 2.0, 5.0, 14.0)
		draw_circle(point, radius, Color(color.r, color.g, color.b, 0.35))
		draw_arc(point, radius, 0.0, TAU, 14, color, 1.0)
		if count > 1:
			draw_string(
				font, point + Vector2(radius + 2, 4), str(count),
				HORIZONTAL_ALIGNMENT_LEFT, 30, 9, color
			)
