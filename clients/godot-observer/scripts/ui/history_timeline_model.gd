extends RefCounted

## Pure historical timeline state for the read-only observer.
##
## The model never talks to the API. It validates already-decoded values and
## stores only exact integer committed boundaries. A generation label exists
## only when the server returned an admitted-generation marker; no interval
## between markers is assigned an inferred generation.

const ObserverLog := preload("res://scripts/log.gd")

const GRID_BOUNDARY := 32
const MAX_NAMED_PERIODS := 64
const MAX_PERIOD_LABEL := 64
const MARKER_PAGE_LIMIT := 50

const MARKER_STATES := [
	"off",
	"loading",
	"available",
	"partial",
	"empty",
	"unavailable",
]

## Pinned run-local head (inclusive upper boundary). -1 means not yet pinned.
var head := -1
var head_pinned := false

## Admitted-generation markers by exact generation index.
var markers_by_index: Dictionary = {}
var marker_page: Array = []
var marker_next: Variant = null
var marker_state := "off"
var marker_reason := ""

## Named periods are session-local navigation ranges. They are never written to
## run metadata and never imply a shared epoch across runs.
var named_periods: Array = []
var selected_period: Dictionary = {}
var selected_generation: Variant = null


func reset() -> void:
	head = -1
	head_pinned = false
	markers_by_index.clear()
	marker_page = []
	marker_next = null
	marker_state = "off"
	marker_reason = ""
	named_periods = []
	selected_period = {}
	selected_generation = null


static func tick_value(value: Variant) -> Dictionary:
	## Accept an integral JSON/Godot number and return a plain int. Booleans,
	## fractional, negative, and non-finite values fail closed.
	if typeof(value) == TYPE_INT:
		if int(value) < 0:
			return {"ok": false, "reason": "negative_tick"}
		return {"ok": true, "value": int(value)}
	if typeof(value) == TYPE_FLOAT:
		var number := float(value)
		if not is_finite(number) or number != floor(number):
			return {"ok": false, "reason": "fractional_tick"}
		if number < 0.0:
			return {"ok": false, "reason": "negative_tick"}
		if number > 9007199254740991.0:
			return {"ok": false, "reason": "unsafe_tick"}
		return {"ok": true, "value": int(number)}
	return {"ok": false, "reason": "invalid_tick"}


func set_head(value: Variant) -> Dictionary:
	var parsed := tick_value(value)
	if not bool(parsed.get("ok", false)):
		ObserverLog.warn(
			"history",
			"head_rejected reason_code=%s" % str(parsed.get("reason", "invalid_tick")),
		)
		return {"ok": false, "reason": str(parsed.get("reason", "invalid_tick"))}
	var next_head := int(parsed["value"])
	if head_pinned and next_head < head:
		ObserverLog.debug("history", "head_ignored reason_code=regressed")
		return {"ok": false, "reason": "head_regressed"}
	var changed := not head_pinned or next_head != head
	head = next_head
	head_pinned = true
	if changed:
		_clear_marker_rows()
		selected_generation = null
		selected_period = period_at_tick(0)
		_prune_named_periods()
		ObserverLog.debug(
			"history",
			"head_pinned value=%s periods=%s" % [head, default_period_count()],
		)
	return {"ok": true, "head": head, "changed": changed}


func clear_head() -> void:
	head = -1
	head_pinned = false
	_clear_marker_rows()
	selected_generation = null
	selected_period = {}


func has_head() -> bool:
	return head_pinned and head >= 0


func in_range(value: Variant) -> bool:
	if not has_head():
		return false
	var parsed := tick_value(value)
	if not bool(parsed.get("ok", false)):
		return false
	return int(parsed["value"]) <= head


func default_period_count() -> int:
	if not has_head():
		return 0
	return (head / GRID_BOUNDARY) + 1


func default_period(index: int) -> Dictionary:
	if not has_head():
		return {}
	if index < 0 or index >= default_period_count():
		return {}
	var start := index * GRID_BOUNDARY
	var finish := mini(start + GRID_BOUNDARY - 1, head)
	return {
		"kind": "default",
		"index": index,
		"start": start,
		"end": finish,
		"label": "Ticks %d-%d" % [start, finish],
	}


func default_periods() -> Array:
	var rows: Array = []
	if not has_head():
		return rows
	for index in default_period_count():
		rows.append(default_period(index))
	return rows


func period_at_tick(value: Variant) -> Dictionary:
	if not has_head():
		return {}
	var parsed := tick_value(value)
	if not bool(parsed.get("ok", false)):
		return {}
	var tick := int(parsed["value"])
	if tick > head:
		return {}
	return default_period(tick / GRID_BOUNDARY)


func visible_periods() -> Array:
	## Ordered default periods with the selected interval and its immediate
	## neighbors only. The full grid remains addressable for navigation.
	var rows := default_periods()
	if rows.is_empty():
		return rows
	var index := int(selected_period.get("index", 0))
	if str(selected_period.get("kind", "")) != "default":
		index = int(period_at_tick(0).get("index", 0))
	var first := maxi(index - 1, 0)
	var last := mini(index + 1, rows.size() - 1)
	return rows.slice(first, last + 1)


func add_named_period(label_value: Variant, start_value: Variant, end_value: Variant) -> Dictionary:
	if not has_head():
		return {"ok": false, "reason": "no_head"}
	var label := str(label_value).strip_edges()
	if not _valid_label(label):
		return {"ok": false, "reason": "invalid_label"}
	if named_periods.size() >= MAX_NAMED_PERIODS:
		return {"ok": false, "reason": "period_limit"}
	var start_parsed := tick_value(start_value)
	var end_parsed := tick_value(end_value)
	if not bool(start_parsed.get("ok", false)) or not bool(end_parsed.get("ok", false)):
		return {"ok": false, "reason": "invalid_bounds"}
	var start := int(start_parsed["value"])
	var finish := int(end_parsed["value"])
	if start > head or finish > head:
		return {"ok": false, "reason": "out_of_range"}
	if start > finish:
		return {"ok": false, "reason": "bounds_reversed"}
	for row in named_periods:
		if str(row.get("label", "")) == label:
			return {"ok": false, "reason": "duplicate_label"}
	var period := {
		"kind": "named",
		"label": label,
		"start": start,
		"end": finish,
		"index": -1,
	}
	named_periods.append(period)
	ObserverLog.debug(
		"history",
		"period_added bounds_check=true periods=%s" % named_periods.size(),
	)
	return {"ok": true, "period": period}


func rename_named_period(from_value: Variant, to_value: Variant) -> Dictionary:
	var from_label := str(from_value).strip_edges()
	var to_label := str(to_value).strip_edges()
	if not _valid_label(to_label):
		return {"ok": false, "reason": "invalid_label"}
	for row in named_periods:
		if str(row.get("label", "")) == from_label:
			for other in named_periods:
				if other != row and str(other.get("label", "")) == to_label:
					return {"ok": false, "reason": "duplicate_label"}
			row["label"] = to_label
			if str(selected_period.get("kind", "")) == "named" and str(selected_period.get("label", "")) == from_label:
				selected_period = row.duplicate(true)
			return {"ok": true, "period": row}
	return {"ok": false, "reason": "missing_period"}


func remove_named_period(label_value: Variant) -> Dictionary:
	var label := str(label_value).strip_edges()
	for index in named_periods.size():
		var row: Dictionary = named_periods[index]
		if str(row.get("label", "")) == label:
			named_periods.remove_at(index)
			if str(selected_period.get("kind", "")) == "named" and str(selected_period.get("label", "")) == label:
				selected_period = period_at_tick(0)
			ObserverLog.debug("history", "period_removed periods=%s" % named_periods.size())
			return {"ok": true}
	return {"ok": false, "reason": "missing_period"}


func select_named_period(label_value: Variant) -> Dictionary:
	var label := str(label_value).strip_edges()
	for row in named_periods:
		if str(row.get("label", "")) == label:
			selected_period = row.duplicate(true)
			return {"ok": true, "tick": int(row.get("start", 0)), "period": selected_period}
	return {"ok": false, "reason": "missing_period"}


func select_default_period(index: int) -> Dictionary:
	var row := default_period(index)
	if row.is_empty():
		return {"ok": false, "reason": "missing_period"}
	selected_period = row
	return {"ok": true, "tick": int(row.get("start", 0)), "period": selected_period}


func period_for_value(value: Variant) -> Dictionary:
	# Prefer a named period containing the tick; otherwise the default grid.
	var parsed := tick_value(value)
	if not bool(parsed.get("ok", false)):
		return {}
	var tick := int(parsed["value"])
	if has_head() and tick > head:
		return {}
	for row in named_periods:
		if int(row.get("start", 0)) <= tick and tick <= int(row.get("end", -1)):
			return row.duplicate(true)
	return period_at_tick(tick)


func note_landed_tick(value: Variant) -> Dictionary:
	## Called only after a seek is accepted. Keeps an explicit generation only
	## when the displayed tick equals that marker's server-provided seek target.
	var parsed := tick_value(value)
	if not bool(parsed.get("ok", false)):
		return {"generation_cleared": selected_generation != null}
	var tick := int(parsed["value"])
	if selected_generation != null:
		var row: Dictionary = markers_by_index.get(int(selected_generation), {})
		if row.is_empty() or int(row.get("seek_tick", -1)) != tick:
			selected_generation = null
	if selected_period.is_empty():
		selected_period = period_at_tick(tick)
	elif str(selected_period.get("kind", "")) == "named":
		if tick < int(selected_period.get("start", 0)) or tick > int(selected_period.get("end", -1)):
			selected_period = period_at_tick(tick)
	else:
		selected_period = period_at_tick(tick)
	return {
		"generation": selected_generation,
		"period": selected_period,
	}


func select_generation(index_value: Variant) -> Dictionary:
	var parsed := tick_value(index_value)
	if not bool(parsed.get("ok", false)):
		return {"ok": false, "reason": "invalid_generation"}
	var index := int(parsed["value"])
	var row: Dictionary = markers_by_index.get(index, {})
	if row.is_empty():
		return {"ok": false, "reason": "generation_not_loaded"}
	selected_generation = index
	return {"ok": true, "tick": int(row.get("seek_tick", 0)), "marker": row}


func clear_generation_selection() -> void:
	selected_generation = null


func apply_marker_page(
	rows_value: Variant,
	next_value: Variant,
	state_value: String = "available",
	reason_value: String = "",
) -> Dictionary:
	if not has_head():
		return {"ok": false, "reason": "no_head"}
	if typeof(rows_value) != TYPE_ARRAY:
		return {"ok": false, "reason": "markers_invalid"}
	if state_value not in MARKER_STATES:
		state_value = "unavailable"
	var rows: Array = []
	for raw in rows_value:
		var row := _validated_marker(raw)
		if row.is_empty():
			ObserverLog.warn("history", "marker_page_rejected reason_code=markers_invalid")
			return {"ok": false, "reason": "markers_invalid"}
		rows.append(row)
	rows.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return int(left.get("generation_index", 0)) < int(right.get("generation_index", 0))
	)
	marker_page = rows
	for row in rows:
		var index := int(row["generation_index"])
		markers_by_index[index] = row
	var next_parsed: Variant = null
	if next_value != null:
		var parsed := tick_value(next_value)
		if not bool(parsed.get("ok", false)):
			return {"ok": false, "reason": "markers_invalid"}
		next_parsed = int(parsed["value"])
	marker_next = next_parsed
	marker_reason = reason_value
	marker_state = state_value
	if rows.is_empty() and next_parsed == null and state_value in ["available", "partial"]:
		marker_state = "empty"
	ObserverLog.debug(
		"history",
		"marker_page state=%s rows=%s continuation=%s" % [
			marker_state, rows.size(), 1 if next_parsed != null else 0,
		],
	)
	return {"ok": true, "state": marker_state}


func set_marker_error(reason_value: String) -> void:
	marker_page = []
	marker_next = null
	marker_reason = reason_value
	marker_state = "unavailable"


func marker_seek_tick(index_value: Variant) -> int:
	var parsed := tick_value(index_value)
	if not bool(parsed.get("ok", false)):
		return -1
	var row: Dictionary = markers_by_index.get(int(parsed["value"]), {})
	if row.is_empty():
		return -1
	return int(row.get("seek_tick", -1))


func marker_count() -> int:
	return markers_by_index.size()


func has_next_marker_page() -> bool:
	return marker_next != null


func _clear_marker_rows() -> void:
	markers_by_index.clear()
	marker_page = []
	marker_next = null
	marker_state = "off"
	marker_reason = ""


func _prune_named_periods() -> void:
	if not has_head():
		named_periods = []
		return
	var kept: Array = []
	for row in named_periods:
		if int(row.get("end", -1)) <= head and int(row.get("start", -1)) >= 0:
			kept.append(row)
	named_periods = kept


func _validated_marker(value: Variant) -> Dictionary:
	if typeof(value) != TYPE_DICTIONARY:
		return {}
	for key in ["generation_index", "first_entry_tick", "seek_tick", "admitted_count"]:
		if not _is_nonneg_int(value.get(key)):
			return {}
	if int(value["first_entry_tick"]) > head:
		return {}
	# A marker admitted at the pinned end seeks the next full boundary.
	if int(value["seek_tick"]) > head + 1:
		return {}
	if typeof(value.get("label_code")) != TYPE_STRING:
		return {}
	var label_code := str(value["label_code"])
	if label_code not in ["founders", "generation_first_admission"]:
		return {}
	return {
		"generation_index": int(value["generation_index"]),
		"first_entry_tick": int(value["first_entry_tick"]),
		"seek_tick": int(value["seek_tick"]),
		"admitted_count": int(value["admitted_count"]),
		"label_code": label_code,
	}


static func _is_nonneg_int(value: Variant) -> bool:
	if typeof(value) == TYPE_INT:
		return int(value) >= 0
	if typeof(value) == TYPE_FLOAT:
		return is_finite(value) and float(value) == floor(float(value)) and float(value) >= 0.0
	return false


func _valid_label(label: String) -> bool:
	return label.length() >= 1 and label.length() <= MAX_PERIOD_LABEL
