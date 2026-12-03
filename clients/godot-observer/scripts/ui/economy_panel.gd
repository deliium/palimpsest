extends Control

## Closed-by-default economy workspace panel.
##
## Presentation-only. It never seeks, changes playback or holds credentials.
## Every lane toggle is independent; changing a window or filter only asks the
## source for a new bounded read.

signal closed
signal filter_changed(enabled: Dictionary)
signal window_changed(selection: Dictionary)
signal selector_changed(selector_key: String)
signal retry_requested
signal more_requested(family: String)

const LANES: Array[String] = [
	"infrastructure", "route-quality", "trade", "resource-flows",
	"supply-dependencies", "production-chains", "market-locations",
	"credit-debt", "inequality",
]
const INITIAL_ON: Array[String] = ["infrastructure", "route-quality"]
const MAX_WINDOW_INDEX := 511

var _enabled := {}
var _toggles := {}
var _window_mode: OptionButton
var _window_spin: SpinBox
var _window_label: Label
var _coverage_label: Label
var _selector: OptionButton
var _more: Button
var _retry: Button
var _close: Button
var _tick := 0
var _latest_index := -1
var _manual_index := 0
var _selector_key := ""


func _ready() -> void:
	visible = false
	for lane in LANES:
		_enabled[lane] = lane in INITIAL_ON
	_build()


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "Root"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	var title := Label.new()
	title.text = "Economy"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(title)
	_close = Button.new()
	_close.name = "EconomyClose"
	_close.text = "Close"
	_close.pressed.connect(func() -> void:
		visible = false
		closed.emit()
	)
	header.add_child(_close)

	var lanes := VBoxContainer.new()
	root.add_child(lanes)
	for lane in LANES:
		var toggle := CheckBox.new()
		toggle.name = "EconomyLane_%s" % lane
		toggle.text = lane.replace("-", " ").capitalize()
		toggle.button_pressed = bool(_enabled[lane])
		toggle.toggled.connect(func(pressed: bool) -> void:
			_enabled[lane] = pressed
			filter_changed.emit(_enabled.duplicate(true))
		)
		_toggles[lane] = toggle
		lanes.add_child(toggle)

	var window_row := HBoxContainer.new()
	root.add_child(window_row)
	_window_mode = OptionButton.new()
	_window_mode.name = "EconomyWindowMode"
	_window_mode.add_item("Latest elapsed", 0)
	_window_mode.add_item("Previous", 1)
	_window_mode.add_item("Next", 2)
	_window_mode.add_item("Manual", 3)
	_window_mode.item_selected.connect(func(_index: int) -> void: _emit_window())
	window_row.add_child(_window_mode)
	_window_spin = SpinBox.new()
	_window_spin.name = "EconomyWindowIndex"
	_window_spin.min_value = 0
	_window_spin.max_value = MAX_WINDOW_INDEX
	_window_spin.step = 1
	_window_spin.value_changed.connect(func(_value: float) -> void:
		_manual_index = int(_value)
		_emit_window()
	)
	window_row.add_child(_window_spin)
	_window_label = Label.new()
	_window_label.name = "EconomyWindowLabel"
	window_row.add_child(_window_label)

	var selector_row := HBoxContainer.new()
	root.add_child(selector_row)
	_selector = OptionButton.new()
	_selector.name = "EconomySelector"
	_selector.add_item("All", 0)
	_selector.item_selected.connect(func(index: int) -> void:
		_selector_key = "" if index == 0 else str(_selector.get_item_metadata(index))
		selector_changed.emit(_selector_key)
	)
	selector_row.add_child(_selector)
	_more = Button.new()
	_more.name = "EconomyMore"
	_more.text = "More"
	_more.disabled = true
	_more.pressed.connect(func() -> void:
		more_requested.emit(_first_enabled_filterable())
	)
	selector_row.add_child(_more)
	_retry = Button.new()
	_retry.name = "EconomyRetry"
	_retry.text = "Retry"
	_retry.pressed.connect(func() -> void: retry_requested.emit())
	selector_row.add_child(_retry)

	_coverage_label = Label.new()
	_coverage_label.name = "EconomyCoverage"
	_coverage_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_coverage_label)


func set_scope_bounds(tick: int, latest_index: int) -> void:
	_tick = tick
	_latest_index = latest_index
	_window_spin.max_value = max(0, MAX_WINDOW_INDEX)
	_emit_window()


func window_selection() -> Dictionary:
	var mode := _window_mode.selected
	var index := _latest_index
	if mode == 1:
		index = _latest_index - 1
	elif mode == 2:
		index = _latest_index + 1
	elif mode == 3:
		index = _manual_index
	index = clampi(index, 0, MAX_WINDOW_INDEX)
	return {
		"mode": mode,
		"window_index": index,
		"latest_index": _latest_index,
		"tick": _tick,
	}


func apply_catalog(selectors: Array) -> void:
	var previous := _selector_key
	_selector.clear()
	_selector.add_item("All", 0)
	_selector.set_item_metadata(0, "")
	for selector in selectors:
		if typeof(selector) != TYPE_DICTIONARY:
			continue
		var key := str(selector.get("selector_key", ""))
		var label := str(selector.get("label", ""))
		if key == "":
			continue
		_selector.add_item(label, _selector.item_count)
		_selector.set_item_metadata(_selector.item_count - 1, key)
	if previous != "":
		for index in range(_selector.item_count):
			if str(_selector.get_item_metadata(index)) == previous:
				_selector.select(index)
				break


func apply_state(states: Dictionary, catalog: Dictionary = {}) -> void:
	var parts: Array[String] = []
	for family in states.keys():
		var state: Dictionary = states[family]
		var coverage := str(state.get("coverage", "unavailable"))
		parts.append("%s: %s (%d)" % [family, coverage, (state.get("rows", []) as Array).size()])
		var cursor: Variant = state.get("cursor", null)
		if cursor != null and str(cursor) != "":
			_more.disabled = false
	_coverage_label.text = "\n".join(parts) if not parts.is_empty() else "No economy evidence loaded."
	if not catalog.is_empty():
		apply_catalog(catalog.get("selectors", []))


func clear() -> void:
	_coverage_label.text = ""
	_more.disabled = true


func _emit_window() -> void:
	if _window_label != null:
		var selection := window_selection()
		_window_label.text = "window %d" % int(selection["window_index"])
	window_changed.emit(window_selection())


func _first_enabled_filterable() -> String:
	for family in ["resource-flows", "supply-dependencies", "production-chains"]:
		if bool(_enabled.get(family, false)):
			return family
	return ""
