extends Control

## Bounded read-only time-series chart. It draws only accepted samples and
## never performs analysis, seek, or observer mutation.

const ObserverLog := preload("res://scripts/log.gd")

const PADDING := Vector2(44, 28)
const MAX_POINTS := 64
const COLOR_COMPLETE := Color(0.62, 0.82, 0.72)
const COLOR_PARTIAL := Color(0.86, 0.74, 0.46)
const COLOR_AXIS := Color(0.38, 0.42, 0.4)
const COLOR_TEXT := Color(0.86, 0.88, 0.84)

var _page: Dictionary = {}
var _title := ""
var _empty_text := "No selected series"


func _ready() -> void:
	custom_minimum_size = Vector2(260, 180)
	focus_mode = Control.FOCUS_ALL
	mouse_filter = Control.MOUSE_FILTER_STOP


func set_page(page: Dictionary) -> void:
	_page = page.duplicate(true)
	queue_redraw()


func clear() -> void:
	_page = {}
	queue_redraw()


func page() -> Dictionary:
	return _page.duplicate(true)


func set_title(value: String) -> void:
	_title = value
	queue_redraw()


func sample_at(local_position: Vector2) -> Dictionary:
	var rows: Array = _page.get("rows", [])
	if rows.is_empty():
		return {}
	var rect := _plot_rect()
	if not rect.has_point(local_position):
		return {}
	var count := int(rows.size())
	var index := clampi(int((local_position.x - rect.position.x) / maxf(rect.size.x, 1.0) * float(count)), 0, count - 1)
	var row: Variant = rows[index]
	return row if typeof(row) == TYPE_DICTIONARY else {}


func _draw() -> void:
	draw_rect(Rect2(Vector2.ZERO, size), Color(0.12, 0.14, 0.13))
	var font := ThemeDB.fallback_font
	var title := _title
	if title.is_empty():
		title = str(_page.get("family", "Comparison"))
	draw_string(font, Vector2(6, 16), title, HORIZONTAL_ALIGNMENT_LEFT, size.x - 12, 12, COLOR_TEXT)
	if _page.is_empty():
		draw_string(font, Vector2(8, 48), _empty_text, HORIZONTAL_ALIGNMENT_LEFT, size.x - 16, 11, Color(0.66, 0.68, 0.64))
		return
	var rows: Array = _page.get("rows", [])
	var unit := str(_page.get("unit", ""))
	if rows.is_empty():
		var reason := str(_page.get("reason", "no_interval_evidence"))
		draw_string(font, Vector2(8, 48), "No samples in this block (%s)" % reason, HORIZONTAL_ALIGNMENT_LEFT, size.x - 16, 11, Color(0.86, 0.74, 0.46))
		return
	var rect := _plot_rect()
	draw_line(rect.position, Vector2(rect.position.x, rect.end.y), COLOR_AXIS, 1.0)
	draw_line(Vector2(rect.position.x, rect.end.y), rect.end, COLOR_AXIS, 1.0)
	var values: Array = []
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY:
			continue
		var row: Dictionary = row_value
		if str(row.get("coverage", "")) == "complete" and row.get("value") != null:
			values.append(float(row["value"]))
	var minimum := 0.0
	var maximum := 1.0
	if not values.is_empty():
		minimum = float(values[0])
		maximum = float(values[0])
		for value in values:
			minimum = minf(minimum, float(value))
			maximum = maxf(maximum, float(value))
		if maximum <= minimum:
			maximum = minimum + 1.0
	var count := int(rows.size())
	var previous: Variant = null
	for index in count:
		var row_value: Variant = rows[index]
		if typeof(row_value) != TYPE_DICTIONARY:
			previous = null
			continue
		var row: Dictionary = row_value
		var x := rect.position.x + (float(index) + 0.5) / maxf(float(count), 1.0) * rect.size.x
		var complete := str(row.get("coverage", "")) == "complete" and row.get("value") != null
		if complete:
			var value := float(row["value"])
			var y := rect.end.y - (value - minimum) / (maximum - minimum) * rect.size.y
			var point := Vector2(x, y)
			draw_circle(point, 2.4, COLOR_COMPLETE)
			if previous != null:
				draw_line(previous, point, COLOR_COMPLETE, 1.8)
			previous = point
		else:
			previous = null
			draw_line(Vector2(x, rect.end.y - 3), Vector2(x, rect.end.y + 3), COLOR_PARTIAL, 1.0)
	var coverage := str(_page.get("coverage", "partial"))
	var revision := str(_page.get("revision", ""))
	draw_string(font, Vector2(6, size.y - 8), "%s  %s  %s" % [unit, coverage, revision.substr(0, 12)], HORIZONTAL_ALIGNMENT_LEFT, size.x - 12, 9, Color(0.68, 0.72, 0.68))


func _plot_rect() -> Rect2:
	return Rect2(PADDING, size - PADDING - Vector2(4, 20))
