extends Control

## Default-closed researcher workspace for SCIENCE, EPIDEMIC and ECOLOGY.

const ObserverLog := preload("res://scripts/log.gd")
const ResearchUiLink := preload("res://scripts/protocol/research_ui_link.gd")

signal closed
signal research_mode_selected(mode: String)
signal research_more_requested(family: String)
signal research_jump_requested(row_id: String, tick: int)
signal research_history_play_requested
signal research_history_pause_requested
signal research_row_selected(row_id: String)

const MODES: Array[String] = ["SCIENCE", "EPIDEMIC", "ECOLOGY"]
const MODE_FAMILIES := {
	"SCIENCE": [
		"science_hypotheses", "science_models", "science_diffusion",
		"science_theories",
	],
	"EPIDEMIC": ["epidemic_infections", "epidemic_symptoms", "epidemic_spread"],
	"ECOLOGY": ["ecology_changes", "ecology_disasters"],
}

var _mode := ""
var _run_id := ""
var _tick := 0
var _window_start := 0
var _mode_buttons := {}
var _lane_labels := {}
var _more_buttons := {}
var _play: Button
var _pause: Button
var _close: Button
var _research: Button
var _coverage: Label
var _rows_list: ItemList
var _row_ticks: Dictionary = {}
var _states: Dictionary = {}


func _ready() -> void:
	visible = false
	_build()


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "ResearchModesRoot"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	var title := Label.new()
	title.text = "Research modes"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(title)
	_research = Button.new()
	_research.name = "ResearchModesOpenResearch"
	_research.text = "Research UI"
	_research.pressed.connect(_open_research)
	header.add_child(_research)
	_close = Button.new()
	_close.name = "ResearchModesClose"
	_close.text = "Close"
	_close.pressed.connect(func() -> void:
		visible = false
		closed.emit()
	)
	header.add_child(_close)
	var modes := HBoxContainer.new()
	root.add_child(modes)
	for mode in MODES:
		var button := Button.new()
		button.name = "ResearchMode_%s" % mode
		button.text = mode
		button.toggle_mode = true
		button.pressed.connect(func() -> void: _select_mode(mode))
		_mode_buttons[mode] = button
		modes.add_child(button)
	var history := HBoxContainer.new()
	root.add_child(history)
	_play = Button.new()
	_play.name = "ResearchHistoryPlay"
	_play.text = "Play history"
	_play.pressed.connect(func() -> void:
		ObserverLog.debug("ui", "research_history_play_clicked")
		research_history_play_requested.emit()
	)
	history.add_child(_play)
	_pause = Button.new()
	_pause.name = "ResearchHistoryPause"
	_pause.text = "Pause history"
	_pause.pressed.connect(func() -> void: research_history_pause_requested.emit())
	history.add_child(_pause)
	_coverage = Label.new()
	_coverage.name = "ResearchModesCoverage"
	_coverage.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_coverage)
	_rows_list = ItemList.new()
	_rows_list.name = "ResearchRows"
	_rows_list.custom_minimum_size = Vector2(0, 80)
	_rows_list.item_selected.connect(func(index: int) -> void:
		var row_id := str(_rows_list.get_item_metadata(index))
		if row_id != "":
			research_row_selected.emit(row_id)
	)
	_rows_list.item_activated.connect(func(index: int) -> void:
		var row_id := str(_rows_list.get_item_metadata(index))
		if _row_ticks.has(row_id):
			research_jump_requested.emit(row_id, int(_row_ticks[row_id]))
	)
	root.add_child(_rows_list)
	for mode in MODES:
		for family in MODE_FAMILIES[mode]:
			var row := HBoxContainer.new()
			root.add_child(row)
			var label := Label.new()
			label.name = "ResearchLane_%s" % family
			label.text = family.replace("_", " ").capitalize()
			label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			row.add_child(label)
			var more := Button.new()
			more.name = "ResearchMore_%s" % family
			more.text = "More"
			more.disabled = true
			more.pressed.connect(func() -> void:
				research_more_requested.emit(family)
			)
			_more_buttons[family] = more
			row.add_child(more)
			_lane_labels[family] = label


func _select_mode(mode: String) -> void:
	_mode = mode
	for key in _mode_buttons.keys():
		(_mode_buttons[key] as Button).button_pressed = key == mode
	for family in _lane_labels.keys():
		var visible_family: bool = family in MODE_FAMILIES[mode]
		(_lane_labels[family] as Label).visible = visible_family
		(_more_buttons[family] as Button).visible = visible_family
	research_mode_selected.emit(mode)
	call_deferred("log_acceptance_controls")


func set_run_id(value: String) -> void:
	_run_id = value.strip_edges()


func set_scope(tick: int, window_start: int) -> void:
	_tick = tick
	_window_start = window_start
	_coverage.text = "Boundary %d · window from %d" % [tick, window_start]
	call_deferred("log_acceptance_controls")


func current_mode() -> String:
	return _mode


func apply_states(states: Dictionary) -> void:
	_states = states
	if _rows_list != null:
		_rows_list.clear()
	_row_ticks.clear()
	if _mode == "":
		return
	var parts: Array = []
	for family in MODE_FAMILIES[_mode]:
		var state: Dictionary = states.get(family, {})
		var availability := str(state.get("availability", "not_loaded"))
		var count := (state.get("rows", []) as Array).size()
		var reason := str(state.get("reason", ""))
		var label := "%s: %s (%d)" % [family, availability, count]
		if reason != "" and reason != "<null>":
			label += " · %s" % reason
		(_lane_labels[family] as Label).text = label
		(_more_buttons[family] as Button).disabled = state.get("next_after_key", null) == null
		for row in state.get("rows", []):
			if typeof(row) != TYPE_DICTIONARY:
				continue
			var row_id := str(row.get("row_id", ""))
			if row_id == "":
				continue
			_rows_list.add_item("%s · %s" % [str(row.get("row_kind", family)), row_id])
			_rows_list.set_item_metadata(_rows_list.item_count - 1, row_id)
			if row.has("receipt_tick"):
				_row_ticks[row_id] = int(row.get("receipt_tick", -1))
		parts.append(label)
	_coverage.text = " · ".join(parts)
	call_deferred("log_acceptance_controls")


func _open_research() -> void:
	var view := "scientific-hypotheses"
	if _mode == "EPIDEMIC":
		view = "epidemics"
	elif _mode == "ECOLOGY":
		view = "ecology"
	ResearchUiLink.open(_run_id, _tick, "", null, "", view)


func set_busy(busy: bool) -> void:
	ObserverLog.debug("ui", "research_modes_busy busy=%s" % busy)


func set_history_active(active: bool) -> void:
	if _play != null:
		_play.disabled = active
	if _pause != null:
		_pause.disabled = not active
	call_deferred("log_acceptance_controls")


func log_acceptance_controls() -> void:
	if not visible:
		return
	var controls: Array = []
	for mode in MODES:
		controls.append(["research_mode_%s" % mode, _mode_buttons.get(mode)])
	for family in _lane_labels.keys():
		controls.append(["research_lane_%s" % family, _lane_labels[family]])
		controls.append(["research_more_%s" % family, _more_buttons.get(family)])
	controls.append(["research_history_play", _play])
	controls.append(["research_history_pause", _pause])
	controls.append(["research_close", _close])
	controls.append(["research_rows", _rows_list])
	for entry in controls:
		var control: Variant = entry[1]
		if control == null or not (control is Control) or not control.visible:
			continue
		var rect: Rect2 = control.get_global_rect()
		ObserverLog.debug(
			"ui",
			"control id=%s x=%s y=%s w=%s h=%s" % [
				entry[0], rect.position.x, rect.position.y,
				rect.size.x, rect.size.y,
			],
		)
	var summary: Array = []
	for family in MODE_FAMILIES.get(_mode, []):
		var state: Dictionary = _states.get(family, {})
		summary.append(
			"%s=%s/%d" % [
				family,
				str(state.get("availability", "not_loaded")),
				(state.get("rows", []) as Array).size(),
			],
		)
	ObserverLog.debug(
		"ui",
		"research_modes_state mode=%s boundary=%s rows=%d lanes=%s" % [
			_mode if _mode != "" else "-", _tick,
			_rows_list.item_count if _rows_list != null else 0,
			",".join(summary) if not summary.is_empty() else "-",
		],
	)
