extends PanelContainer

## Historical-map controls. Presentation-only: every action is an intent that
## main.gd dispatches through Session. The panel never seeks on its own and
## never derives a boundary, generation, or period from displayed animation.

const ObserverLog := preload("res://scripts/log.gd")
const TimelineModel := preload("res://scripts/ui/history_timeline_model.gd")

signal range_requested
signal entry_requested
signal exit_requested
signal refresh_requested
signal tick_scrub_requested(tick: int)
signal tick_seek_requested(tick: int)
signal generation_seek_requested(generation_index: int)
signal generation_first_requested
signal generation_next_requested
signal generation_previous_requested
signal period_seek_requested(tick: int)
signal period_add_requested(label: String, start: int, end: int)
signal period_rename_requested(from_label: String, to_label: String)
signal period_remove_requested(label: String)
signal snapshot_changed(value: String)
signal owner_changed(owner_id: String)
signal marker_categories_changed(categories: Array)
signal marker_seek_requested(boundary: int)
signal marker_first_requested
signal marker_previous_requested
signal marker_next_requested
signal layers_changed(layers: Array)
signal pin_requested
signal unpin_requested

var _model: TimelineModel = null
var _updating := false

var _mode_button: Button
var _refresh: Button
var _runtime: Label
var _objective: Label
var _head_label: Label
var _status: Label
var _range: Button
var _tick: SpinBox
var _tick_text: LineEdit
var _tick_seek: Button
var _tick_seek_start: Button
var _tick_seek_mid: Button
var _tick_seek_head: Button
var _tick_seek_step: Button
var _generation: OptionButton
var _generation_first: Button
var _generation_next: Button
var _generation_previous: Button
var _generation_index: LineEdit
var _generation_seek: Button
var _generation_status: Label
var _period: OptionButton
var _period_seek: Button
var _period_label: LineEdit
var _period_start: SpinBox
var _period_end: SpinBox
var _period_add: Button
var _period_rename: Button
var _period_remove: Button
var _period_status: Label
var _snapshot: LineEdit
var _owner: LineEdit
var _marker_boxes: Dictionary = {}
var _marker_list: VBoxContainer
var _marker_status: Label
const HISTORY_LAYERS: Array[String] = [
	"settlements", "infrastructure", "migration", "population", "trade",
	"organizations", "institutions", "technology", "fragmentation",
]

var _layer_boxes: Dictionary = {}
var _render_status: Label
var _pin: Button
var _marker_rows: Array = []
var _marker_state: Dictionary = {}
var _mode_active := false


func _ready() -> void:
	z_index = 110
	_ensure_layout()
	set_mode(false)
	_render()
	call_deferred("_log_acceptance_controls")


func _log_acceptance_controls() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	await get_tree().process_frame
	_log_control_rects()


func _log_control_rects() -> void:
	if not is_inside_tree():
		return
	var controls := {
		"history_mode": _mode_button,
		"history_refresh": _refresh,
		"history_tick": _tick,
		"history_tick_text": _tick_text,
		"history_tick_spin_text": _tick.get_line_edit(),
		"history_seek_tick": _tick_seek,
		"history_seek_start": _tick_seek_start,
		"history_seek_mid": _tick_seek_mid,
		"history_seek_head": _tick_seek_head,
		"history_seek_step": _tick_seek_step,
		"history_generation": _generation,
		"history_generation_first": _generation_first,
		"history_generation_previous": _generation_previous,
		"history_generation_next": _generation_next,
		"history_generation_index": _generation_index,
		"history_generation_seek": _generation_seek,
		"history_period": _period,
		"history_seek_period": _period_seek,
		"history_pin": _pin,
	}
	for layer in _layer_boxes.keys():
		controls["history_layer_%s" % layer] = _layer_boxes[layer]
	for category in _marker_boxes.keys():
		controls["history_marker_%s" % category] = _marker_boxes[category]
	for key in controls.keys():
		var control = controls[key]
		if control == null:
			continue
		var rect: Rect2 = (control as Control).get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=%s x=%s y=%s w=%s h=%s" % [
				key, rect.position.x, rect.position.y, rect.size.x, rect.size.y,
			],
		)


func _ensure_layout() -> void:
	if get_node_or_null("Column") != null:
		_bind_existing()
		return
	var column := VBoxContainer.new()
	column.name = "Column"
	add_child(column)
	var mode_row := HBoxContainer.new()
	mode_row.name = "ModeRow"
	column.add_child(mode_row)
	_mode_button = Button.new()
	_mode_button.name = "HistoryMode"
	_mode_button.text = "Enter history"
	_mode_button.tooltip_text = "Pin the run range and render exact replay frames"
	_mode_button.pressed.connect(_on_mode_pressed)
	mode_row.add_child(_mode_button)
	_refresh = Button.new()
	_refresh.name = "RefreshRange"
	_refresh.text = "Refresh range"
	_refresh.tooltip_text = "Read a fresh pinned run head; the displayed tick does not move"
	_refresh.pressed.connect(func() -> void: refresh_requested.emit())
	mode_row.add_child(_refresh)
	_runtime = Label.new()
	_runtime.name = "Runtime"
	_runtime.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_runtime)
	_objective = Label.new()
	_objective.name = "Objective"
	_objective.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_objective)
	_head_label = Label.new()
	_head_label.name = "Head"
	_head_label.text = "Range not loaded"
	column.add_child(_head_label)
	_status = Label.new()
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_status)
	_range = Button.new()
	_range.name = "LoadRange"
	_range.text = "Load range"
	_range.tooltip_text = "Read the pinned run head and admitted-generation markers"
	_range.pressed.connect(func() -> void: range_requested.emit())
	column.add_child(_range)

	var tick_row := HBoxContainer.new()
	tick_row.name = "TickRow"
	column.add_child(tick_row)
	_tick_text = LineEdit.new()
	_tick_text.name = "TickText"
	_tick_text.placeholder_text = "tick"
	_tick_text.tooltip_text = "Type an exact boundary tick"
	_tick_text.custom_minimum_size = Vector2(90, 0)
	_tick_text.text_submitted.connect(_on_tick_text_seek)
	tick_row.add_child(_tick_text)
	_tick = SpinBox.new()
	_tick.name = "Tick"
	_tick.min_value = 0.0
	_tick.max_value = 0.0
	_tick.step = 1.0
	_tick.rounded = true
	_tick.tooltip_text = "Exact committed boundary"
	_tick.value_changed.connect(_on_tick_scrub)
	_tick.get_line_edit().text_submitted.connect(func(_text: String) -> void: _on_tick_seek())
	_tick_row_fill(tick_row, _tick)
	_tick_seek = Button.new()
	_tick_seek.name = "SeekTick"
	_tick_seek.text = "Seek tick"
	_tick_seek.pressed.connect(_on_tick_seek)
	tick_row.add_child(_tick_seek)
	_tick_seek_start = Button.new()
	_tick_seek_start.name = "SeekStart"
	_tick_seek_start.text = "Start"
	_tick_seek_start.pressed.connect(func() -> void: _seek_preset(0))
	tick_row.add_child(_tick_seek_start)
	_tick_seek_mid = Button.new()
	_tick_seek_mid.name = "SeekMid"
	_tick_seek_mid.text = "Middle"
	_tick_seek_mid.pressed.connect(func() -> void: _seek_preset(0, true))
	tick_row.add_child(_tick_seek_mid)
	_tick_seek_head = Button.new()
	_tick_seek_head.name = "SeekHead"
	_tick_seek_head.text = "Head"
	_tick_seek_head.pressed.connect(func() -> void: _seek_preset(-1))
	tick_row.add_child(_tick_seek_head)
	_tick_seek_step = Button.new()
	_tick_seek_step.name = "SeekStep"
	_tick_seek_step.text = "Step"
	_tick_seek_step.pressed.connect(func() -> void: _seek_relative(1))
	tick_row.add_child(_tick_seek_step)

	var generation_row := HBoxContainer.new()
	generation_row.name = "GenerationRow"
	column.add_child(generation_row)
	_generation = OptionButton.new()
	_generation.name = "Generation"
	_generation.tooltip_text = "Admitted generations only"
	_generation.item_selected.connect(_on_generation_selected)
	_tick_row_fill(generation_row, _generation)
	_generation_first = Button.new()
	_generation_first.name = "GenerationFirst"
	_generation_first.text = "First"
	_generation_first.pressed.connect(func() -> void: generation_first_requested.emit())
	generation_row.add_child(_generation_first)
	_generation_previous = Button.new()
	_generation_previous.name = "GenerationPrevious"
	_generation_previous.text = "Previous"
	_generation_previous.pressed.connect(func() -> void: generation_previous_requested.emit())
	generation_row.add_child(_generation_previous)
	_generation_next = Button.new()
	_generation_next.name = "GenerationNext"
	_generation_next.text = "Next"
	_generation_next.pressed.connect(func() -> void: generation_next_requested.emit())
	generation_row.add_child(_generation_next)
	_generation_index = LineEdit.new()
	_generation_index.name = "GenerationIndex"
	_generation_index.placeholder_text = "generation"
	_generation_index.custom_minimum_size = Vector2(72, 0)
	_generation_index.text_submitted.connect(
		func(_value: String) -> void: _on_generation_text_seek()
	)
	generation_row.add_child(_generation_index)
	# Keep the expanding selector last so text entry and seek buttons stay in
	# the unobstructed left part of the panel.
	tick_row.move_child(_tick, tick_row.get_child_count() - 1)
	generation_row.move_child(_generation, generation_row.get_child_count() - 1)
	_generation_seek = Button.new()
	_generation_seek.name = "SeekGeneration"
	_generation_seek.text = "Seek gen"
	_generation_seek.pressed.connect(_on_generation_text_seek)
	generation_row.add_child(_generation_seek)
	_generation_status = Label.new()
	_generation_status.name = "GenerationStatus"
	_generation_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_generation_status)

	var period_row := HBoxContainer.new()
	period_row.name = "PeriodRow"
	column.add_child(period_row)
	_period = OptionButton.new()
	_period.name = "Period"
	_period.tooltip_text = "Default 32-boundary grid and session-local named periods"
	_period.item_selected.connect(_on_period_selected)
	_tick_row_fill(period_row, _period)
	_period_seek = Button.new()
	_period_seek.name = "SeekPeriod"
	_period_seek.text = "Seek start"
	_period_seek.pressed.connect(_on_period_seek)
	period_row.add_child(_period_seek)

	var named_row := HBoxContainer.new()
	named_row.name = "NamedRow"
	column.add_child(named_row)
	_period_label = LineEdit.new()
	_period_label.name = "PeriodLabel"
	_period_label.placeholder_text = "Period label"
	_period_label.custom_minimum_size = Vector2(120, 0)
	_tick_row_fill(named_row, _period_label)
	_period_start = SpinBox.new()
	_period_start.name = "PeriodStart"
	_period_start.min_value = 0.0
	_period_start.max_value = 0.0
	_period_start.step = 1.0
	_period_start.rounded = true
	_period_start.custom_minimum_size = Vector2(84, 0)
	named_row.add_child(_period_start)
	_period_end = SpinBox.new()
	_period_end.name = "PeriodEnd"
	_period_end.min_value = 0.0
	_period_end.max_value = 0.0
	_period_end.step = 1.0
	_period_end.rounded = true
	_period_end.custom_minimum_size = Vector2(84, 0)
	named_row.add_child(_period_end)
	_period_add = Button.new()
	_period_add.name = "AddPeriod"
	_period_add.text = "Add"
	_period_add.pressed.connect(_on_period_add)
	named_row.add_child(_period_add)
	_period_rename = Button.new()
	_period_rename.name = "RenamePeriod"
	_period_rename.text = "Rename"
	_period_rename.pressed.connect(_on_period_rename)
	named_row.add_child(_period_rename)
	_period_remove = Button.new()
	_period_remove.name = "RemovePeriod"
	_period_remove.text = "Remove"
	_period_remove.pressed.connect(_on_period_remove)
	named_row.add_child(_period_remove)
	_period_status = Label.new()
	_period_status.name = "PeriodStatus"
	_period_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_period_status)
	var snapshot_row := HBoxContainer.new()
	snapshot_row.name = "SnapshotRow"
	column.add_child(snapshot_row)
	var snapshot_label := Label.new()
	snapshot_label.text = "Snapshot"
	snapshot_row.add_child(snapshot_label)
	_snapshot = LineEdit.new()
	_snapshot.name = "Snapshot"
	_snapshot.placeholder_text = "64-hex civilization-analytics digest"
	_snapshot.tooltip_text = "Explicit digest for fragmentation windows; never auto-selected"
	_snapshot.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_snapshot.text_submitted.connect(func(value: String) -> void: snapshot_changed.emit(value))
	_snapshot.focus_exited.connect(func() -> void: snapshot_changed.emit(_snapshot.text))
	snapshot_row.add_child(_snapshot)
	_owner = LineEdit.new()
	_owner.name = "Owner"
	_owner.placeholder_text = "Institution owner"
	_owner.tooltip_text = "Read SUBJECTIVE institution markers for this exact owner"
	_owner.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_owner.text_submitted.connect(func(value: String) -> void: owner_changed.emit(value.strip_edges()))
	_owner.focus_exited.connect(func() -> void: owner_changed.emit(_owner.text.strip_edges()))
	snapshot_row.add_child(_owner)
	var marker_row := HBoxContainer.new()
	marker_row.name = "MarkerRow"
	column.add_child(marker_row)
	for category in ["population", "environment", "infrastructure", "movement"]:
		var box := CheckBox.new()
		box.name = "Marker%s" % category.capitalize()
		box.text = category.capitalize()
		box.button_pressed = category != "movement"
		box.toggled.connect(func(_enabled: bool) -> void: _emit_marker_categories())
		marker_row.add_child(box)
		_marker_boxes[category] = box
	var marker_first := Button.new()
	marker_first.name = "MarkerFirst"
	marker_first.text = "First"
	marker_first.pressed.connect(func() -> void: marker_first_requested.emit())
	marker_row.add_child(marker_first)
	var marker_previous := Button.new()
	marker_previous.name = "MarkerPrevious"
	marker_previous.text = "Previous"
	marker_previous.pressed.connect(func() -> void: marker_previous_requested.emit())
	marker_row.add_child(marker_previous)
	var marker_next := Button.new()
	marker_next.name = "MarkerNext"
	marker_next.text = "Next"
	marker_next.pressed.connect(func() -> void: marker_next_requested.emit())
	marker_row.add_child(marker_next)
	_marker_status = Label.new()
	_marker_status.name = "MarkerStatus"
	_marker_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_marker_status)
	var marker_scroll := ScrollContainer.new()
	marker_scroll.name = "MarkerScroll"
	marker_scroll.custom_minimum_size = Vector2(0, 120)
	marker_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	column.add_child(marker_scroll)
	_marker_list = VBoxContainer.new()
	_marker_list.name = "MarkerList"
	_marker_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	marker_scroll.add_child(_marker_list)
	var layer_row := GridContainer.new()
	layer_row.name = "LayerRow"
	layer_row.columns = 4
	column.add_child(layer_row)
	for layer in HISTORY_LAYERS:
		var box := CheckBox.new()
		box.name = "Layer%s" % layer.capitalize()
		box.text = layer
		box.button_pressed = layer in ["population", "infrastructure", "migration"]
		box.toggled.connect(func(_enabled: bool) -> void: _emit_layers())
		layer_row.add_child(box)
		_layer_boxes[layer] = box
	_pin = Button.new()
	_pin.name = "PinComparison"
	_pin.text = "Pin"
	_pin.tooltip_text = "Pin this exact occupancy map for a later signed comparison"
	_pin.pressed.connect(func() -> void: pin_requested.emit())
	layer_row.add_child(_pin)
	var unpin := Button.new()
	unpin.name = "UnpinComparison"
	unpin.text = "Unpin"
	unpin.pressed.connect(func() -> void: unpin_requested.emit())
	layer_row.add_child(unpin)
	_render_status = Label.new()
	_render_status.name = "RenderStatus"
	_render_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_render_status)


func _tick_row_fill(row: HBoxContainer, control: Control) -> void:
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)


func _bind_existing() -> void:
	_mode_button = get_node_or_null("Column/ModeRow/HistoryMode") as Button
	if _mode_button != null:
		_mode_button.pressed.connect(_on_mode_pressed)
	_refresh = get_node_or_null("Column/ModeRow/RefreshRange") as Button
	if _refresh != null:
		_refresh.pressed.connect(func() -> void: refresh_requested.emit())
	_runtime = get_node_or_null("Column/Runtime") as Label
	_objective = get_node_or_null("Column/Objective") as Label
	_head_label = get_node_or_null("Column/Head") as Label
	_status = get_node_or_null("Column/Status") as Label
	_range = get_node_or_null("Column/LoadRange") as Button
	if _range != null:
		_range.pressed.connect(func() -> void: range_requested.emit())
	_tick = get_node_or_null("Column/TickRow/Tick") as SpinBox
	if _tick != null and not _tick.value_changed.is_connected(_on_tick_scrub):
		_tick.value_changed.connect(_on_tick_scrub)
	_tick_seek = get_node_or_null("Column/TickRow/SeekTick") as Button
	if _tick_seek != null:
		_tick_seek.pressed.connect(_on_tick_seek)
	_generation = get_node_or_null("Column/GenerationRow/Generation") as OptionButton
	if _generation != null:
		_generation.item_selected.connect(_on_generation_selected)
	_generation_first = get_node_or_null("Column/GenerationRow/GenerationFirst") as Button
	if _generation_first != null:
		_generation_first.pressed.connect(func() -> void: generation_first_requested.emit())
	_generation_previous = get_node_or_null("Column/GenerationRow/GenerationPrevious") as Button
	if _generation_previous != null:
		_generation_previous.pressed.connect(func() -> void: generation_previous_requested.emit())
	_generation_next = get_node_or_null("Column/GenerationRow/GenerationNext") as Button
	if _generation_next != null:
		_generation_next.pressed.connect(func() -> void: generation_next_requested.emit())
	_generation_index = get_node_or_null("Column/GenerationRow/GenerationIndex") as LineEdit
	if _generation_index != null:
		_generation_index.text_submitted.connect(
			func(_value: String) -> void: _on_generation_text_seek()
		)
	_generation_seek = get_node_or_null("Column/GenerationRow/SeekGeneration") as Button
	if _generation_seek != null:
		_generation_seek.pressed.connect(_on_generation_text_seek)
	_generation_status = get_node_or_null("Column/GenerationStatus") as Label
	_period = get_node_or_null("Column/PeriodRow/Period") as OptionButton
	if _period != null:
		_period.item_selected.connect(_on_period_selected)
	_period_seek = get_node_or_null("Column/PeriodRow/SeekPeriod") as Button
	if _period_seek != null:
		_period_seek.pressed.connect(_on_period_seek)
	_period_label = get_node_or_null("Column/NamedRow/PeriodLabel") as LineEdit
	_period_start = get_node_or_null("Column/NamedRow/PeriodStart") as SpinBox
	_period_end = get_node_or_null("Column/NamedRow/PeriodEnd") as SpinBox
	_period_add = get_node_or_null("Column/NamedRow/AddPeriod") as Button
	if _period_add != null:
		_period_add.pressed.connect(_on_period_add)
	_period_rename = get_node_or_null("Column/NamedRow/RenamePeriod") as Button
	if _period_rename != null:
		_period_rename.pressed.connect(_on_period_rename)
	_period_remove = get_node_or_null("Column/NamedRow/RemovePeriod") as Button
	if _period_remove != null:
		_period_remove.pressed.connect(_on_period_remove)
	_period_status = get_node_or_null("Column/PeriodStatus") as Label
	_snapshot = get_node_or_null("Column/SnapshotRow/Snapshot") as LineEdit
	if _snapshot != null:
		_snapshot.text_submitted.connect(func(value: String) -> void: snapshot_changed.emit(value))
		_snapshot.focus_exited.connect(func() -> void: snapshot_changed.emit(_snapshot.text))
	_owner = get_node_or_null("Column/SnapshotRow/Owner") as LineEdit
	if _owner != null:
		_owner.text_submitted.connect(func(value: String) -> void: owner_changed.emit(value.strip_edges()))
		_owner.focus_exited.connect(func() -> void: owner_changed.emit(_owner.text.strip_edges()))


func bind_model(model: TimelineModel) -> void:
	_model = model
	_render()


func apply_model(model: TimelineModel) -> void:
	bind_model(model)


func set_status(text: String) -> void:
	if _status != null:
		_status.text = text


func set_mode(active: bool) -> void:
	_mode_active = active
	offset_bottom = 715.0 if active else 44.0
	var column := get_node_or_null("Column") as VBoxContainer
	if column != null:
		for child in column.get_children():
			if child is Control:
				(child as Control).visible = active or child.name == "ModeRow"
	if _mode_button != null:
		_mode_button.text = "Exit history" if active else "Enter history"
	if _refresh != null:
		_refresh.disabled = not active


func apply_runtime(runtime: Dictionary) -> void:
	set_mode(str(runtime.get("mode", "off")) == "history")
	var requested := int(runtime.get("requested_tick", -1))
	var displayed := int(runtime.get("displayed_tick", -1))
	var head := int(runtime.get("head", -1))
	var parts: Array[String] = []
	if head >= 0:
		parts.append("Head tick %d" % head)
	if displayed >= 0:
		parts.append("Displayed tick %d" % displayed)
	if requested >= 0 and requested != displayed:
		parts.append("Requested tick %d" % requested)
	if _runtime != null:
		_runtime.text = " · ".join(parts) if not parts.is_empty() else "No historical boundary"
	var state := str(runtime.get("state", "off"))
	var reason := str(runtime.get("reason_code", ""))
	match state:
		"loading_head":
			set_status("Loading pinned range")
		"loading":
			set_status(
				"Loading exact boundary"
				if requested < 0
				else "Loading exact boundary at tick %d" % requested
			)
		"ready":
			set_status("Exact replay boundary displayed")
		"unavailable":
			set_status("History unavailable (%s)" % (reason if reason != "" else "unavailable"))
		_:
			pass
	if _mode_active:
		_log_control_rects()


func apply_history_plan(plan: Dictionary) -> void:
	if _objective == null:
		return
	if plan.is_empty() or not bool(plan.get("ok", false)):
		_objective.text = "No accepted objective frame"
		return
	var suffix: Array[String] = []
	if int(plan.get("unplaced_living", 0)) > 0:
		suffix.append("unplaced living %d" % int(plan.get("unplaced_living", 0)))
	if int(plan.get("unplaced_journeys", 0)) > 0:
		suffix.append("unplaced journeys %d" % int(plan.get("unplaced_journeys", 0)))
	_objective.text = "Tick %d · living %d · locations %d · structures %d · journeys %d%s" % [
		int(plan.get("tick", -1)),
		int(plan.get("living_total", 0)),
		int(plan.get("location_count", 0)),
		int(plan.get("structure_total", 0)),
		int(plan.get("journey_total", 0)),
		(" · " + " · ".join(suffix)) if not suffix.is_empty() else "",
	]
	_log_control_rects()


func _emit_marker_categories() -> void:
	var categories: Array = []
	for category in _marker_boxes.keys():
		var box: CheckBox = _marker_boxes[category]
		if box.button_pressed:
			categories.append(category)
	marker_categories_changed.emit(categories)
	if not _marker_state.is_empty():
		apply_history_markers(_marker_rows, _marker_state)


func marker_categories() -> Array:
	var categories: Array = []
	for category in _marker_boxes.keys():
		if (_marker_boxes[category] as CheckBox).button_pressed:
			categories.append(category)
	return categories


func set_marker_category(category: String, enabled: bool) -> void:
	if not _marker_boxes.has(category):
		return
	(_marker_boxes[category] as CheckBox).button_pressed = enabled
	_emit_marker_categories()


func apply_history_markers(rows: Array, state: Dictionary) -> void:
	if _marker_list == null:
		return
	_marker_rows = rows.duplicate(true)
	_marker_state = state.duplicate(true)
	var enabled := marker_categories()
	for child in _marker_list.get_children():
		_marker_list.remove_child(child)
		child.queue_free()
	var status := str(state.get("status", "off"))
	var visible: Array = []
	for row in _marker_rows:
		if str(row.get("category", "")) in enabled:
			visible.append(row)
	if _marker_status != null:
		var reason := str(state.get("reason_code", ""))
		_marker_status.text = (
			"No matching markers on this page"
			if status in ["available", "empty"] and visible.is_empty()
			else "Markers %s%s" % [status, (" (%s)" % reason) if reason != "" else ""]
		)
	for row in visible:
		var button := Button.new()
		button.flat = true
		button.text = "%s  %s  T%d" % [
			str(row.get("category", "")),
			str(row.get("type", "")),
			int(row.get("tick", 0)),
		]
		button.tooltip_text = "Seek the proved post-event boundary"
		var boundary := int(row.get("boundary", -1))
		button.pressed.connect(func() -> void: _on_marker_row_pressed(boundary))
		_marker_list.add_child(button)
	var logged: Array[String] = []
	for row in visible:
		logged.append("%s|%s|%d|%d|%s" % [
			str(row.get("category", "")),
			str(row.get("type", "")),
			int(row.get("tick", 0)),
			int(row.get("boundary", -1)),
			str(row.get("event_id", "")),
		])
	ObserverLog.debug("acceptance", "history_markers_visible count=%d rows=%s" % [
		visible.size(), ";".join(logged),
	])
	for index in _marker_list.get_child_count():
		var child := _marker_list.get_child(index) as Button
		call_deferred("_log_marker_control", index, visible[index], child)


func _on_marker_row_pressed(boundary: int) -> void:
	ObserverLog.debug(
		"acceptance", "history_marker_seek boundary=%d" % boundary
	)
	marker_seek_requested.emit(boundary)


func _log_marker_control(index: int, row: Variant, button: Button) -> void:
	await get_tree().process_frame
	if button == null or not button.is_inside_tree():
		return
	if typeof(row) != TYPE_DICTIONARY:
		return
	var rect: Rect2 = button.get_global_rect()
	ObserverLog.debug(
		"acceptance",
		(
			"control id=history_marker_row_%d x=%s y=%s w=%s h=%s "
			+ "tick=%s boundary=%s type=%s event=%s"
		) % [
			index, rect.position.x, rect.position.y, rect.size.x, rect.size.y,
			int(row.get("tick", 0)), int(row.get("boundary", -1)),
			str(row.get("type", "")), str(row.get("event_id", "")),
		],
	)


func _emit_layers() -> void:
	var layers: Array = []
	for layer in _layer_boxes.keys():
		if (_layer_boxes[layer] as CheckBox).button_pressed:
			layers.append(layer)
	layers_changed.emit(layers)


func enabled_layers() -> Array:
	var layers: Array = []
	for layer in _layer_boxes.keys():
		if (_layer_boxes[layer] as CheckBox).button_pressed:
			layers.append(layer)
	return layers


func set_layer_enabled(layer: String, enabled: bool) -> void:
	if not _layer_boxes.has(layer):
		return
	(_layer_boxes[layer] as CheckBox).button_pressed = enabled
	_emit_layers()


func apply_history_render(model: Dictionary) -> void:
	if _render_status == null:
		return
	if model.is_empty() or not bool(model.get("ok", false)):
		_render_status.text = "No exact historical render"
		return
	var lines: Array[String] = [
		"Tick %d · glyphs %d/%d · links %d/%d" % [
			int(model.get("tick", -1)),
			int(model.get("drawn_glyphs", 0)),
			int(model.get("total_glyphs", 0)),
			int(model.get("drawn_links", 0)),
			int(model.get("total_links", 0)),
		],
	]
	for lane in (model.get("lane_counts", {}) as Dictionary).keys():
		var state: Dictionary = model["lane_counts"][lane]
		lines.append("%s: %s%s" % [
			lane,
			state.get("status", "off"),
			(" · %s" % state.get("reason_code", "")) if str(state.get("reason_code", "")) != "" else "",
		])
	if int(model.get("total_unplaced", 0)) > 0:
		lines.append("Unplaced evidence: %d" % int(model.get("total_unplaced", 0)))
	for row in model.get("unplaced", []):
		lines.append("  %s: %s (%s)" % [
			row.get("lane", ""), row.get("label", ""), row.get("reason", ""),
		])
	if not (model.get("comparison", []) as Array).is_empty():
		lines.append("Occupancy change:")
		for row in model.get("comparison", []):
			lines.append("  %s: %+d" % [row.get("location_id", ""), int(row.get("change", 0))])
	_render_status.text = "\n".join(lines)


func _on_mode_pressed() -> void:
	if _mode_active:
		ObserverLog.debug("ui", "history_intent action=exit")
		exit_requested.emit()
	else:
		ObserverLog.debug("ui", "history_intent action=entry")
		entry_requested.emit()


func _on_tick_scrub(value: float) -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var tick := int(value)
	if not _model.in_range(tick):
		return
	ObserverLog.debug("ui", "history_intent action=scrub tick=%s" % tick)
	tick_scrub_requested.emit(tick)


func _render() -> void:
	_updating = true
	var has_head := _model != null and _model.has_head()
	var head := -1 if _model == null else _model.head
	_range.disabled = _model == null
	if _head_label != null:
		_head_label.text = (
			"Range not loaded"
			if not has_head
			else "Pinned head: tick %d" % head
		)
	if _tick != null:
		_tick.max_value = float(head) if has_head else 0.0
		_tick.editable = has_head
		if not has_head:
			_tick.value = 0.0
		_tick.step = 1.0
	if _tick_seek != null:
		_tick_seek.disabled = not has_head
	if _generation != null:
		_generation.clear()
		_generation.disabled = not has_head or _model == null or _model.marker_count() == 0
		if _model != null:
			for row in _model.marker_page:
				var index := int(row.get("generation_index", 0))
				var label := "Gen %d @ %d" % [
					index, int(row.get("seek_tick", 0)),
				]
				_generation.add_item(label)
				_generation.set_item_metadata(_generation.item_count - 1, index)
			if _model.selected_generation != null:
				for item in _generation.item_count:
					if int(_generation.get_item_metadata(item)) == int(_model.selected_generation):
						_generation.select(item)
						break
	if _generation_first != null:
		_generation_first.disabled = not has_head
	if _generation_previous != null:
		_generation_previous.disabled = not has_head
	if _generation_next != null:
		_generation_next.disabled = not has_head or _model == null or not _model.has_next_marker_page()
	if _generation_index != null:
		_generation_index.editable = has_head
	if _generation_seek != null:
		_generation_seek.disabled = not has_head
	if _generation_status != null:
		_generation_status.text = _generation_text()
	if _period != null:
		_period.clear()
		_period.disabled = not has_head
		if _model != null and has_head:
			var selected := _model.selected_period
			for row in _model.visible_periods():
				var label := str(row.get("label", ""))
				if _is_selected_period(row, selected):
					label = "* %s" % label
				_period.add_item(label)
				_period.set_item_metadata(_period.item_count - 1, row)
			for row in _model.named_periods:
				var label := str(row.get("label", ""))
				if _is_selected_period(row, selected):
					label = "* %s" % label
				_period.add_item(label)
				_period.set_item_metadata(_period.item_count - 1, row)
	if _period_seek != null:
		_period_seek.disabled = not has_head
	for control in [_period_label, _period_start, _period_end, _period_add, _period_rename, _period_remove]:
		if control != null:
			control.visible = has_head
	if _period_start != null:
		_period_start.max_value = float(head) if has_head else 0.0
	if _period_end != null:
		_period_end.max_value = float(head) if has_head else 0.0
	if _period_status != null:
		_period_status.text = _period_text()
	_updating = false


func _is_selected_period(row: Dictionary, selected: Dictionary) -> bool:
	if row.is_empty() or selected.is_empty():
		return false
	return (
		str(row.get("kind", "")) == str(selected.get("kind", ""))
		and str(row.get("label", "")) == str(selected.get("label", ""))
		and int(row.get("start", -1)) == int(selected.get("start", -2))
		and int(row.get("end", -1)) == int(selected.get("end", -2))
	)


func _generation_text() -> String:
	if _model == null or not _model.has_head():
		return "Generation unavailable"
	match _model.marker_state:
		"empty":
			return "No admitted-generation markers in this range"
		"unavailable":
			return "Generation markers unavailable (%s)" % (
				_model.marker_reason if _model.marker_reason != "" else "unavailable"
			)
		"partial":
			return "Partial page; Next is available"
		"off":
			return "Generation markers not loaded"
		"loading":
			return "Loading generation markers"
		_:
			if _model.marker_count() == 0:
				return "No admitted-generation markers in this range"
			return "Admitted generations: %d" % _model.marker_count()


func _period_text() -> String:
	if _model == null or not _model.has_head():
		return "Periods unavailable"
	var selected := _model.selected_period
	if selected.is_empty():
		return "Default 32-tick grid"
	return "%s: ticks %d-%d" % [
		str(selected.get("label", "Period")),
		int(selected.get("start", 0)),
		int(selected.get("end", 0)),
	]


func _on_tick_seek() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var tick := int(_tick.value)
	if not _model.in_range(tick):
		set_status("Tick outside the pinned range")
		return
	ObserverLog.debug("ui", "history_intent action=tick tick=%s" % tick)
	tick_seek_requested.emit(tick)


func _on_tick_text_seek(value: String) -> void:
	var text := value.strip_edges()
	if not text.is_valid_int():
		set_status("Enter an exact boundary tick")
		return
	_tick.value = float(int(text))
	_on_tick_seek()


func _seek_relative(delta: int) -> void:
	if _model == null or not _model.has_head():
		return
	var tick := int(_tick.value) + delta
	if _model.in_range(tick):
		_tick.value = float(tick)
		ObserverLog.debug("ui", "history_intent action=tick tick=%s" % tick)
		tick_seek_requested.emit(tick)


func _seek_preset(offset: int, middle: bool = false) -> void:
	if _model == null or not _model.has_head():
		return
	var tick := _model.head
	if middle:
		tick = int(_model.head / 2)
	elif offset >= 0:
		tick = offset
	if _model.in_range(tick):
		_tick.value = float(tick)
		ObserverLog.debug("ui", "history_intent action=tick tick=%s" % tick)
		tick_seek_requested.emit(tick)


func _on_generation_selected(index: int) -> void:
	if _updating or _generation == null or index < 0:
		return
	var metadata: Variant = _generation.get_item_metadata(index)
	if metadata == null:
		return
	ObserverLog.debug("ui", "history_intent action=generation")
	generation_seek_requested.emit(int(metadata))


func _on_generation_text_seek() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var text := ""
	if _generation_index != null:
		text = _generation_index.text.strip_edges()
	if text == "" or not text.is_valid_int():
		set_status("Enter an admitted generation index")
		return
	var index := int(text)
	if index < 0:
		set_status("Enter an admitted generation index")
		return
	ObserverLog.debug("ui", "history_intent action=generation index=%s" % index)
	generation_seek_requested.emit(index)


func _on_period_selected(index: int) -> void:
	if _updating or _period == null or index < 0:
		return
	var metadata: Variant = _period.get_item_metadata(index)
	if typeof(metadata) != TYPE_DICTIONARY:
		return
	ObserverLog.debug("ui", "history_intent action=period")
	period_seek_requested.emit(int((metadata as Dictionary).get("start", 0)))


func _on_period_seek() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	period_seek_requested.emit(int(_model.selected_period.get("start", 0)))


func _on_period_add() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var label := _period_label.text.strip_edges()
	period_add_requested.emit(label, int(_period_start.value), int(_period_end.value))


func _on_period_rename() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var selected := _model.selected_period
	var from_label := str(selected.get("label", "")) if str(selected.get("kind", "")) == "named" else ""
	period_rename_requested.emit(from_label, _period_label.text.strip_edges())


func _on_period_remove() -> void:
	if _updating or _model == null or not _model.has_head():
		return
	var selected := _model.selected_period
	if str(selected.get("kind", "")) != "named":
		return
	period_remove_requested.emit(str(selected.get("label", "")))


func select_tick_control(tick: int) -> void:
	if _tick != null:
		_tick.value = float(tick)


func tick_control_value() -> int:
	return 0 if _tick == null else int(_tick.value)


func press_tick_seek() -> void:
	_on_tick_seek()


func prompt_generation(index: int) -> void:
	_on_generation_selected(index)


func select_period_row(index: int) -> void:
	_on_period_selected(index)


func set_named_inputs(label: String, start: int, finish: int) -> void:
	if _period_label != null:
		_period_label.text = label
	if _period_start != null:
		_period_start.value = float(start)
	if _period_end != null:
		_period_end.value = float(finish)


func press_period_add() -> void:
	_on_period_add()


func press_period_rename() -> void:
	_on_period_rename()


func press_period_remove() -> void:
	_on_period_remove()


func status_text() -> String:
	return "" if _status == null else _status.text


func head_text() -> String:
	return "" if _head_label == null else _head_label.text


func period_count() -> int:
	return 0 if _period == null else _period.item_count


func generation_count() -> int:
	return 0 if _generation == null else _generation.item_count


func generation_next_enabled() -> bool:
	return _generation_next != null and not _generation_next.disabled
