extends PanelContainer

## Default-closed side-by-side comparison workspace. It never seeks the
## observer, mutates simulation state, or computes an analysis client-side.

signal closed()
signal sample_selected(pane: int, sample: Dictionary)

const Models := preload("res://scripts/protocol/comparison_models.gd")
const ComparisonView := preload("res://scripts/presentation/comparison_view.gd")
const ObserverLog := preload("res://scripts/log.gd")

const DEFAULT_START := 0
const DEFAULT_END := 4096
const BLOCK := 4096
const MAX_PAGES := 2

var _source: Node
var _run_id := ""
var _debug_present := false
var _inspection_present := false
var _family_ids: Array[String] = []
var _family_option: OptionButton
var _start_spin: SpinBox
var _end_spin: SpinBox
var _status: Label
var _detail: Label
var _refresh_button: Button
var _next_button: Button
var _close_button: Button
var _run_edits: Array[LineEdit] = []
var _scope_edits: Array[LineEdit] = []
var _view_options: Array[OptionButton] = []
var _charts: Array[Control] = []
var _catalogues: Dictionary = {}
var _requests: Dictionary = {}
var _pages: Dictionary = {0: 0, 1: 0}
var _page_state: Dictionary = {}


func _ready() -> void:
	visible = false
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	custom_minimum_size = Vector2(720, 420)
	_build()
	ObserverLog.debug("comparison", "panel_ready visible=%s" % visible)


func setup(source: Node) -> void:
	_source = source
	_source.pane_changed.connect(_on_pane_changed)
	_source.pane_failed.connect(_on_pane_failed)


func open(run_id: String, debug_present: bool, inspection_present: bool) -> void:
	_run_id = run_id
	_debug_present = debug_present
	_inspection_present = inspection_present
	visible = true
	mouse_filter = Control.MOUSE_FILTER_STOP
	move_to_front()
	for pane in [0, 1]:
		_run_edits[pane].text = run_id
		_scope_edits[pane].text = "run:%s" % run_id
		_view_options[pane].select(1 if pane == 1 and debug_present else 0)
		_charts[pane].clear()
		_catalogues.erase(pane)
		_requests.erase(pane)
		_pages[pane] = 0
		_page_state.erase(pane)
	_status.text = "Choose two subjects and refresh."
	_detail.text = ""
	call_deferred("_log_acceptance_controls")
	_refresh_pane(0)
	_refresh_pane(1)


func close() -> void:
	if not visible:
		return
	visible = false
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	if is_inside_tree():
		get_viewport().gui_release_focus()
	if _source != null:
		_source.clear("closed")
	closed.emit()


func is_open() -> bool:
	return visible


func set_perspective(active: bool, generation: int) -> void:
	if _source != null:
		_source.set_perspective(active, generation)
	if active and visible:
		close()


func set_credentials(debug_present: bool, inspection_present: bool) -> void:
	_debug_present = debug_present
	_inspection_present = inspection_present
	if _source != null:
		_source.set_credentials(debug_present, inspection_present)
	if visible and not inspection_present:
		close()


func _build() -> void:
	var box := VBoxContainer.new()
	box.name = "Body"
	add_child(box)
	var title := Label.new()
	title.text = "Compare civilization histories — native units, explicit gaps"
	box.add_child(title)
	var subjects := HBoxContainer.new()
	box.add_child(subjects)
	for pane in [0, 1]:
		subjects.add_child(_subject_box(pane))
	var controls := HBoxContainer.new()
	box.add_child(controls)
	_family_option = OptionButton.new()
	for family in Models.FAMILIES:
		_family_ids.append(family)
		_family_option.add_item(family.replace("_", " "))
	_family_option.item_selected.connect(func(_index: int) -> void: _refresh_all())
	controls.add_child(_family_option)
	_start_spin = SpinBox.new()
	_start_spin.min_value = 0
	_start_spin.max_value = 2147483647
	_start_spin.step = 1
	_start_spin.value = DEFAULT_START
	_start_spin.value_changed.connect(func(_value: float) -> void: _refresh_all())
	controls.add_child(_start_spin)
	_end_spin = SpinBox.new()
	_end_spin.min_value = 1
	_end_spin.max_value = 4294967295
	_end_spin.step = 1
	_end_spin.value = DEFAULT_END
	_end_spin.value_changed.connect(func(_value: float) -> void: _refresh_all())
	controls.add_child(_end_spin)
	var refresh := Button.new()
	refresh.text = "Refresh"
	refresh.pressed.connect(_refresh_all)
	controls.add_child(refresh)
	_refresh_button = refresh
	var next_block := Button.new()
	next_block.text = "Next block"
	next_block.pressed.connect(_next_block)
	controls.add_child(next_block)
	_next_button = next_block
	var close_button := Button.new()
	close_button.text = "Close"
	close_button.pressed.connect(close)
	controls.add_child(close_button)
	_close_button = close_button
	var charts := HBoxContainer.new()
	charts.size_flags_vertical = Control.SIZE_EXPAND_FILL
	box.add_child(charts)
	for pane in [0, 1]:
		var chart := ComparisonView.new()
		chart.custom_minimum_size = Vector2(320, 220)
		chart.gui_input.connect(_on_chart_input.bind(pane, chart))
		charts.add_child(chart)
		_charts.append(chart)
	_status = Label.new()
	box.add_child(_status)
	_detail = Label.new()
	_detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(_detail)


func _subject_box(pane: int) -> Control:
	var box := VBoxContainer.new()
	var label := Label.new()
	label.text = "A" if pane == 0 else "B"
	box.add_child(label)
	var run_edit := LineEdit.new()
	run_edit.placeholder_text = "run id"
	box.add_child(run_edit)
	_run_edits.append(run_edit)
	var scope_edit := LineEdit.new()
	scope_edit.placeholder_text = "scope (run:... or candidate:run:msoc-...)"
	box.add_child(scope_edit)
	_scope_edits.append(scope_edit)
	var view := OptionButton.new()
	view.add_item("objective")
	view.add_item("researcher")
	box.add_child(view)
	_view_options.append(view)
	return box


func _refresh_all() -> void:
	if not visible:
		return
	_refresh_pane(0)
	_refresh_pane(1)


func _refresh_pane(pane: int) -> void:
	if _source == null or _run_id.is_empty():
		return
	ObserverLog.debug(
		"acceptance",
		"comparison_refresh pane=%s run=%s scope=%s view=%s" % [
			pane,
			_run_edits[pane].text.strip_edges(),
			_scope_edits[pane].text.strip_edges(),
			_view_text(pane),
		],
	)
	_catalogues.erase(pane)
	_pages[pane] = 0
	_page_state.erase(pane)
	_pages[pane] = 0
	_source.request_catalogue(pane, {
		"run_id": _run_edits[pane].text.strip_edges(),
		"view": _view_text(pane),
	})


func _view_text(pane: int) -> String:
	return "objective" if _view_options[pane].selected == 0 else "researcher"


func _on_pane_changed(pane: int, state: Dictionary, kind: String) -> void:
	if not visible:
		return
	if kind == "catalogue":
		_catalogues[pane] = state.duplicate(true)
		if _scope_edits[pane].text.strip_edges().is_empty():
			_scope_edits[pane].text = "run:%s" % _run_edits[pane].text.strip_edges()
		_pages[pane] = 0
		_page_state.erase(pane)
		_request_series(pane, "")
		return
	var page := state.duplicate(true)
	ObserverLog.debug(
		"comparison",
		"state pane=%s kind=%s revision=%s coverage=%s rows=%s" % [
			pane, kind, str(page.get("revision", "")).substr(0, 12),
			str(page.get("coverage", "")), int(page.get("rows", []).size()),
		],
	)
	var previous: Dictionary = _page_state.get(pane, {})
	if not previous.is_empty() and _pages[pane] > 0:
		var rows: Array = previous.get("rows", [])
		rows.append_array(page.get("rows", []))
		page["rows"] = rows
	_page_state[pane] = page
	_charts[pane].set_page(page)
	_charts[pane].set_title("%s · %s" % [
		"A" if pane == 0 else "B", str(page.get("indicator", ""))
	])
	_status.text = "A/B share ticks %s–%s · %s · %s" % [
		str(_spin_int(_start_spin)), str(_spin_int(_end_spin)),
		str(page.get("coverage", "")), str(page.get("revision", "")).substr(0, 12),
	]
	if page.get("next_cursor") != null and _pages[pane] + 1 < MAX_PAGES:
		_pages[pane] += 1
		_request_series(pane, str(page["next_cursor"]))
	elif page.get("next_cursor") != null:
		_status.text += " · partial block (paging cap)"


func _on_pane_failed(pane: int, code: String) -> void:
	if not visible:
		return
	_charts[pane].clear()
	_charts[pane].set_title("%s · unavailable" % ("A" if pane == 0 else "B"))
	_status.text = "Pane %s: %s" % ["A" if pane == 0 else "B", code]


func _spin_int(spin: SpinBox) -> int:
	var line := spin.get_line_edit()
	if line != null:
		var text := line.text.strip_edges()
		if text.is_valid_int():
			return int(text)
	return int(spin.value)


func _request_series(pane: int, cursor: String) -> void:
	var catalogue: Dictionary = _catalogues.get(pane, {})
	if catalogue.is_empty():
		return
	var family: String = _family_ids[_family_option.selected]
	var indicator: String = str(Models.INDICATORS[family][0])
	var intent := {
		"run_id": _run_edits[pane].text.strip_edges(),
		"view": _view_text(pane),
		"revision": str(catalogue.get("revision", "")),
		"scope": _scope_edits[pane].text.strip_edges(),
		"family": family,
		"indicator": indicator,
		"start": _spin_int(_start_spin),
		"end": _spin_int(_end_spin),
	}
	if cursor != "":
		intent["cursor"] = cursor
	if family == "resource_sustainability":
		var strata: Array = catalogue.get("strata", [])
		if not strata.is_empty():
			intent["stratum"] = str(strata[0].get("key", ""))
	if family == "resilience":
		var shocks: Array = catalogue.get("shocks", [])
		if not shocks.is_empty():
			intent["shock"] = str(shocks[0].get("shock_id", ""))
	_requests[pane] = intent.duplicate(true)
	_source.request_series(pane, intent)


func _next_block() -> void:
	var start := int(_end_spin.value)
	_start_spin.set_value_no_signal(start)
	_end_spin.set_value_no_signal(start + BLOCK)
	for pane in [0, 1]:
		_pages[pane] = 0
		_page_state.erase(pane)
		_request_series(pane, "")


func _on_chart_input(event: InputEvent, pane: int, chart: Control) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		var sample: Dictionary = chart.sample_at(event.position)
		if not sample.is_empty():
			_detail.text = _sample_text(pane, sample)
			sample_selected.emit(pane, sample.duplicate(true))


func _sample_text(pane: int, sample: Dictionary) -> String:
	return "%s · tick %s · %s %s · %s/%s · %s" % [
		"A" if pane == 0 else "B",
		str(sample.get("basis_tick", "")),
		str(sample.get("value", "—")), str(sample.get("unit", "")),
		str(sample.get("observed", "—")), str(sample.get("denominator", "—")),
		str(sample.get("reason", "")),
	]


func _log_acceptance_controls() -> void:
	await get_tree().process_frame
	await get_tree().process_frame
	var entries: Array = [
		["comparison_run_a", _run_edits[0]],
		["comparison_scope_a", _scope_edits[0]],
		["comparison_view_a", _view_options[0]],
		["comparison_run_b", _run_edits[1]],
		["comparison_scope_b", _scope_edits[1]],
		["comparison_view_b", _view_options[1]],
		["comparison_family", _family_option],
		["comparison_start", _start_spin],
		["comparison_start_text", _start_spin.get_line_edit()],
		["comparison_end", _end_spin],
		["comparison_end_text", _end_spin.get_line_edit()],
		["comparison_refresh", _refresh_button],
		["comparison_next_block", _next_button],
		["comparison_close", _close_button],
	]
	for entry in entries:
		var rect := (entry[1] as Control).get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=%s x=%s y=%s w=%s h=%s" % [
				entry[0], rect.position.x, rect.position.y, rect.size.x, rect.size.y,
			],
		)
