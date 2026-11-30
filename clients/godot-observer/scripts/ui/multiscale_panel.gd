extends PanelContainer

## Scale bar, scope breadcrumbs and chooser for the five presentation lenses.
##
## The panel is presentation-only: it emits intents and never touches Session,
## transport, playback or the accepted cursor. main.gd owns dispatch.

const ObserverLog := preload("res://scripts/log.gd")

const LENSES: Array[String] = ["agent", "location", "settlement", "region", "world"]
const LENS_TEXT := {
	"agent": "Agent",
	"location": "Location",
	"settlement": "Settlement",
	"region": "Region",
	"world": "World",
}

signal lens_requested(lens: String)
signal scope_requested(kind: String, scope_id: String)
signal reframe_requested

var _updating := false
var _lens := "location"
var _waiting := false
var _available := true
var _available_reason := ""
var _resolved: Dictionary = {}
var _buttons: Dictionary = {}
var _breadcrumbs: HBoxContainer
var _scope_label: Label
var _availability: Label
var _chooser: OptionButton
var _reframe: Button


func _ready() -> void:
	_ensure_layout()
	_render()


func _ensure_layout() -> void:
	if get_node_or_null("Column") != null:
		_bind_existing()
		return
	var column := VBoxContainer.new()
	column.name = "Column"
	add_child(column)
	var bar := HBoxContainer.new()
	bar.name = "ScaleBar"
	column.add_child(bar)
	_buttons.clear()
	for lens in LENSES:
		var button := Button.new()
		button.name = "Lens%s" % lens.capitalize()
		button.text = LENS_TEXT[lens]
		button.tooltip_text = "Show the %s view" % LENS_TEXT[lens].to_lower()
		button.focus_mode = Control.FOCUS_ALL
		button.toggle_mode = true
		button.pressed.connect(func() -> void: _on_lens_pressed(lens))
		bar.add_child(button)
		_buttons[lens] = button
	_scope_label = Label.new()
	_scope_label.name = "ScopeLabel"
	column.add_child(_scope_label)
	_availability = Label.new()
	_availability.name = "Availability"
	_availability.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	column.add_child(_availability)
	_breadcrumbs = HBoxContainer.new()
	_breadcrumbs.name = "Breadcrumbs"
	column.add_child(_breadcrumbs)
	var chooser_row := HBoxContainer.new()
	chooser_row.name = "ChooserRow"
	column.add_child(chooser_row)
	_chooser = OptionButton.new()
	_chooser.name = "Chooser"
	_chooser.tooltip_text = "Choose a known scope"
	_chooser.item_selected.connect(_on_choice_selected)
	chooser_row.add_child(_chooser)
	_reframe = Button.new()
	_reframe.name = "Reframe"
	_reframe.text = "Reframe"
	_reframe.tooltip_text = "Reframe the current scope"
	_reframe.pressed.connect(func() -> void:
		ObserverLog.debug("ui", "multiscale_intent action=reframe")
		reframe_requested.emit()
	)
	chooser_row.add_child(_reframe)


func _bind_existing() -> void:
	var bar := get_node_or_null("Column/ScaleBar")
	_buttons.clear()
	if bar != null:
		for lens in LENSES:
			var button := bar.get_node_or_null("Lens%s" % lens.capitalize()) as Button
			if button != null:
				button.pressed.connect(func() -> void: _on_lens_pressed(lens))
				_buttons[lens] = button
	_scope_label = get_node_or_null("Column/ScopeLabel") as Label
	_availability = get_node_or_null("Column/Availability") as Label
	_breadcrumbs = get_node_or_null("Column/Breadcrumbs") as HBoxContainer
	_chooser = get_node_or_null("Column/ChooserRow/Chooser") as OptionButton
	if _chooser != null and not _chooser.item_selected.is_connected(_on_choice_selected):
		_chooser.item_selected.connect(_on_choice_selected)
	_reframe = get_node_or_null("Column/ChooserRow/Reframe") as Button
	if _reframe != null and not _reframe.pressed.is_connected(_on_reframe_pressed):
		_reframe.pressed.connect(_on_reframe_pressed)


func _on_reframe_pressed() -> void:
	ObserverLog.debug("ui", "multiscale_intent action=reframe")
	reframe_requested.emit()


func _on_lens_pressed(lens: String) -> void:
	if _updating:
		return
	ObserverLog.debug("ui", "multiscale_intent action=lens lens=%s" % lens)
	lens_requested.emit(lens)


func _on_choice_selected(index: int) -> void:
	if _updating or _chooser == null or index < 0:
		return
	var metadata: Variant = _chooser.get_item_metadata(index)
	var kind := ""
	var scope_id := ""
	if typeof(metadata) == TYPE_DICTIONARY:
		kind = str(metadata.get("kind", ""))
		scope_id = str(metadata.get("id", ""))
	if kind == "" or scope_id == "":
		return
	ObserverLog.debug("ui", "multiscale_intent action=scope kind=%s" % kind)
	scope_requested.emit(kind, scope_id)


func set_state(resolved: Dictionary) -> void:
	_resolved = resolved.duplicate(true)
	_lens = str(resolved.get("lens", _lens))
	_render(resolved)


func set_available(available: bool, reason_code: String = "") -> void:
	_available = available
	_available_reason = reason_code
	for lens in _buttons.keys():
		var button: Button = _buttons[lens]
		button.disabled = not available
	if _reframe != null:
		_reframe.disabled = not available
	_refresh_availability()


func set_waiting_for_frame(waiting: bool) -> void:
	_waiting = waiting
	_refresh_availability()


func current_lens() -> String:
	return _lens


func lens_selected(lens: String) -> bool:
	var button: Button = _buttons.get(lens, null)
	return button != null and button.button_pressed


func press_lens(lens: String) -> void:
	if _updating:
		return
	var button: Button = _buttons.get(lens, null)
	if button == null:
		return
	button.button_pressed = true
	_on_lens_pressed(lens)


func scope_text() -> String:
	return "" if _scope_label == null else _scope_label.text


func availability_text() -> String:
	return "" if _availability == null else _availability.text


func breadcrumb_labels() -> Array:
	var labels: Array = []
	if _breadcrumbs == null:
		return labels
	for child in _breadcrumbs.get_children():
		if child is Button:
			labels.append(str((child as Button).text))
	return labels


func chooser_count() -> int:
	return 0 if _chooser == null else _chooser.item_count


func _render(resolved: Dictionary = {}) -> void:
	_updating = true
	for lens in _buttons.keys():
		var button: Button = _buttons[lens]
		button.button_pressed = lens == _lens
	if _scope_label != null:
		var label := str(resolved.get("label", ""))
		_scope_label.text = label if label != "" else "Location view"
	_refresh_availability()
	if _breadcrumbs != null:
		for child in _breadcrumbs.get_children():
			_breadcrumbs.remove_child(child)
			child.queue_free()
		for crumb in resolved.get("breadcrumbs", []):
			var button := Button.new()
			button.text = str(crumb.get("label", ""))
			button.flat = true
			button.focus_mode = Control.FOCUS_ALL
			button.tooltip_text = "Open the %s view" % str(crumb.get("lens", "scope"))
			var kind := str(crumb.get("lens", ""))
			var scope_id := str(crumb.get("scope_id", ""))
			button.pressed.connect(func() -> void:
				ObserverLog.debug("ui", "multiscale_intent action=crumb kind=%s" % kind)
				scope_requested.emit(kind, scope_id)
			)
			_breadcrumbs.add_child(button)
	if _chooser != null:
		_chooser.clear()
		var chooser: Dictionary = resolved.get("chooser", {})
		for item in chooser.get("items", []):
			var label := str(item.get("label", item.get("id", "")))
			_chooser.add_item(label)
			_chooser.set_item_metadata(_chooser.item_count - 1, item)
		_chooser.disabled = _chooser.item_count == 0
	_updating = false


func _refresh_availability() -> void:
	if _availability == null:
		return
	if not _available:
		_availability.text = "Map unavailable (%s)" % (
			_available_reason if _available_reason != "" else "missing_world"
		)
		return
	if _waiting:
		_availability.text = "Waiting for a full frame"
		return
	_availability.text = _availability_line(_resolved)


func _availability_line(resolved: Dictionary) -> String:
	if resolved.is_empty():
		return "No map loaded"
	if not bool(resolved.get("has_scope", false)):
		var chooser: Dictionary = resolved.get("chooser", {})
		if bool(resolved.get("needs_chooser", false)) and int(chooser.get("count", 0)) > 0:
			var suffix := " (truncated)" if bool(chooser.get("truncated", false)) else ""
			return "Choose a known %s%s" % [str(resolved.get("scope_kind", "scope")), suffix]
		return "No known scope"
	var availability := str(resolved.get("availability", "available"))
	if availability == "available":
		return "Evidence available"
	if availability == "unavailable":
		return "Candidate evidence unavailable"
	return availability.capitalize()
