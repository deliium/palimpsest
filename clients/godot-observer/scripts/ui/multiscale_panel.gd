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
signal research_toggled(enabled: bool)
signal claims_toggled(enabled: bool)
signal retry_requested
signal institution_owner_changed(owner_id: String)
signal row_activated(kind: String, row_id: String, tick: int, sequence: int)
signal diplomacy_conflict_toggled(enabled: bool)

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
var _research: CheckBox
var _claims: CheckBox
var _details: Button
var _diplomacy: Button
var _drill: Button
var _retry: Button
var _owner: LineEdit
var _lane_scroll: ScrollContainer
var _lanes: VBoxContainer
var _plan: Dictionary = {}


func _ready() -> void:
	_ensure_layout()
	_render()
	call_deferred("_log_acceptance_controls")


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
	_drill = Button.new()
	_drill.name = "Drill"
	_drill.text = "Drill"
	_drill.tooltip_text = "Open the first coarse target in this lens"
	_drill.pressed.connect(_on_drill_pressed)
	chooser_row.add_child(_drill)
	_retry = Button.new()
	_retry.name = "Retry"
	_retry.text = "Retry"
	_retry.tooltip_text = "Retry the unavailable evidence lane"
	_retry.visible = false
	_retry.pressed.connect(func() -> void:
		ObserverLog.debug("ui", "multiscale_intent action=retry")
		retry_requested.emit()
	)
	chooser_row.add_child(_retry)
	var evidence_row := HBoxContainer.new()
	evidence_row.name = "EvidenceRow"
	column.add_child(evidence_row)
	_research = CheckBox.new()
	_research.name = "ResearchEvidence"
	_research.text = "Research evidence"
	_research.tooltip_text = "Read optional analytical lanes with the debug credential"
	_research.toggled.connect(_on_research_toggled)
	evidence_row.add_child(_research)
	_claims = CheckBox.new()
	_claims.name = "PublishedClaims"
	_claims.text = "Published claims (not replay as-of)"
	_claims.tooltip_text = "Read published society claims with the debug credential"
	_claims.toggled.connect(_on_claims_toggled)
	evidence_row.add_child(_claims)
	_owner = LineEdit.new()
	_owner.name = "InstitutionOwner"
	_owner.placeholder_text = "Institution owner"
	_owner.tooltip_text = "Read SUBJECTIVE institutions for this explicit owner"
	_owner.custom_minimum_size = Vector2(140, 0)
	_owner.text_submitted.connect(func(_text: String) -> void: _emit_owner())
	_owner.focus_exited.connect(_emit_owner)
	evidence_row.add_child(_owner)
	_details = Button.new()
	_details.name = "Details"
	_details.text = "Details"
	_details.toggle_mode = true
	_details.tooltip_text = "Show or hide lens evidence rows"
	_details.toggled.connect(_on_details_toggled)
	evidence_row.add_child(_details)
	var diplomacy := Button.new()
	diplomacy.name = "DiplomacyConflict"
	diplomacy.text = "Diplomacy & conflict"
	diplomacy.toggle_mode = true
	diplomacy.tooltip_text = "Open claims, agreements, conflict and event lineage"
	diplomacy.toggled.connect(func(enabled: bool) -> void:
		ObserverLog.debug("ui", "diplomacy_button toggled=%s" % enabled)
		diplomacy_conflict_toggled.emit(enabled)
	)
	diplomacy.pressed.connect(func() -> void:
		ObserverLog.debug("ui", "diplomacy_button pressed=%s" % diplomacy.button_pressed)
	)
	evidence_row.add_child(diplomacy)
	evidence_row.move_child(diplomacy, 0)
	_diplomacy = diplomacy
	_lanes = VBoxContainer.new()
	_lanes.name = "LaneList"
	_lanes.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lanes.visible = false
	_lane_scroll = ScrollContainer.new()
	_lane_scroll.name = "LaneScroll"
	_lane_scroll.custom_minimum_size = Vector2(0, 96)
	_lane_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_lane_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_lane_scroll.visible = false
	_lane_scroll.add_child(_lanes)
	column.add_child(_lane_scroll)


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
	_research = get_node_or_null("Column/EvidenceRow/ResearchEvidence") as CheckBox
	if _research != null and not _research.toggled.is_connected(_on_research_toggled):
		_research.toggled.connect(_on_research_toggled)
	_claims = get_node_or_null("Column/EvidenceRow/PublishedClaims") as CheckBox
	if _claims != null and not _claims.toggled.is_connected(_on_claims_toggled):
		_claims.toggled.connect(_on_claims_toggled)
	_owner = get_node_or_null("Column/EvidenceRow/InstitutionOwner") as LineEdit
	if _owner != null:
		if not _owner.text_submitted.is_connected(func(_text: String) -> void: _emit_owner()):
			_owner.text_submitted.connect(func(_text: String) -> void: _emit_owner())
		if not _owner.focus_exited.is_connected(_emit_owner):
			_owner.focus_exited.connect(_emit_owner)
	_retry = get_node_or_null("Column/ChooserRow/Retry") as Button
	if _retry != null:
		_retry.visible = false
		if not _retry.pressed.is_connected(func() -> void: retry_requested.emit()):
			_retry.pressed.connect(func() -> void: retry_requested.emit())
	_details = get_node_or_null("Column/EvidenceRow/Details") as Button
	if _details != null and not _details.toggled.is_connected(_on_details_toggled):
		_details.toggled.connect(_on_details_toggled)
	_drill = get_node_or_null("Column/ChooserRow/Drill") as Button
	if _drill != null and not _drill.pressed.is_connected(_on_drill_pressed):
		_drill.pressed.connect(_on_drill_pressed)
	_lane_scroll = get_node_or_null("Column/LaneScroll") as ScrollContainer
	if _lane_scroll != null:
		_lane_scroll.visible = false
	_lanes = get_node_or_null("Column/LaneScroll/LaneList") as VBoxContainer
	if _lanes == null:
		_lanes = get_node_or_null("Column/LaneList") as VBoxContainer
	if _lanes != null:
		_lanes.visible = false
	if _details != null:
		_details.button_pressed = false


func _on_reframe_pressed() -> void:
	ObserverLog.debug("ui", "multiscale_intent action=reframe")
	reframe_requested.emit()


func _on_drill_pressed() -> void:
	ObserverLog.debug("acceptance", "coarse_drill code=pressed")
	for glyph in _plan.get("glyphs", []):
		var kind := str(glyph.get("kind", ""))
		var row_id := str(glyph.get("id", ""))
		if kind in ["agent", "location", "settlement", "region"] and row_id != "":
			ObserverLog.debug("acceptance", "coarse_drill kind=%s" % kind)
			scope_requested.emit(kind, row_id)
			return
	ObserverLog.debug("acceptance", "coarse_drill code=missing")


func _on_details_toggled(enabled: bool) -> void:
	if _lane_scroll != null:
		_lane_scroll.visible = enabled
	if _lanes != null:
		_lanes.visible = enabled
	for label in [_scope_label, _availability, _breadcrumbs]:
		if label != null:
			label.visible = not enabled
	var target_height := 420.0 if enabled else 232.0
	custom_minimum_size = Vector2(custom_minimum_size.x, target_height)
	offset_bottom = offset_top + target_height
	_refresh_availability()
	call_deferred("_log_acceptance_controls")
	call_deferred("_log_acceptance_rows")
	ObserverLog.debug("ui", "multiscale_intent action=details enabled=%s" % enabled)


func set_details_visible(enabled: bool) -> void:
	if _details == null:
		return
	if _details.button_pressed != enabled:
		_details.button_pressed = enabled
	_on_details_toggled(enabled)


func _on_research_toggled(enabled: bool) -> void:
	if _updating:
		return
	ObserverLog.debug("ui", "multiscale_intent action=research enabled=%s" % enabled)
	research_toggled.emit(enabled)


func _on_claims_toggled(enabled: bool) -> void:
	if _updating:
		return
	ObserverLog.debug("ui", "multiscale_intent action=claims enabled=%s" % enabled)
	claims_toggled.emit(enabled)


func _emit_owner() -> void:
	if _updating or _owner == null:
		return
	var owner_id := _owner.text.strip_edges()
	ObserverLog.debug(
		"ui",
		"multiscale_intent action=institution_owner mode=%s" % ("selected" if owner_id != "" else "analytical"),
	)
	institution_owner_changed.emit(owner_id)


func research_enabled() -> bool:
	return _research != null and _research.button_pressed


func claims_enabled() -> bool:
	return _claims != null and _claims.button_pressed


func set_claims_enabled(enabled: bool) -> void:
	if _claims == null:
		return
	_updating = true
	_claims.button_pressed = enabled
	_updating = false


func set_institution_owner(owner_id: String) -> void:
	if _owner == null:
		return
	_updating = true
	_owner.text = owner_id
	_updating = false


func institution_owner() -> String:
	return "" if _owner == null else _owner.text.strip_edges()


func apply_plan(plan: Dictionary) -> void:
	_plan = plan.duplicate(true)
	_render_plan()


func lane_titles() -> Array:
	var titles: Array = []
	for section in _plan.get("sections", []):
		titles.append(str(section.get("title", "")))
	return titles


func lane_row_texts() -> Array:
	var rows: Array = []
	if _lanes == null:
		return rows
	for child in _lanes.get_children():
		if child is Button:
			rows.append(str((child as Button).text))
	return rows


func _render_plan() -> void:
	if _lanes == null:
		return
	for child in _lanes.get_children():
		_lanes.remove_child(child)
		child.queue_free()
	for section in _plan.get("sections", []):
		var header := Label.new()
		header.text = "%s · %s" % [
			str(section.get("title", "")),
			str(section.get("evidence_label", "")),
		]
		_lanes.add_child(header)
		for row in section.get("rows", []):
			var button := Button.new()
			button.flat = true
			button.text = str(row.get("label", ""))
			button.tooltip_text = "%s (%s)" % [
				str(row.get("label", "")),
				str(section.get("evidence_label", "")),
			]
			var kind := str(row.get("kind", ""))
			var row_id := str(row.get("id", ""))
			var tick := int(row.get("tick", -1))
			var sequence := int(row.get("sequence", -1))
			button.set_meta("row_kind", kind)
			button.set_meta("row_id", row_id)
			button.set_meta("row_tick", tick)
			button.set_meta("row_sequence", sequence)
			button.pressed.connect(func() -> void:
				row_activated.emit(kind, row_id, tick, sequence)
			)
			_lanes.add_child(button)
		var footer := Label.new()
		var coverage := str(section.get("coverage", ""))
		var suffix: Array[String] = []
		if coverage != "":
			suffix.append(coverage)
		if bool(section.get("truncated", false)):
			suffix.append("display capped")
		if int(section.get("unplaced", 0)) > 0:
			suffix.append("unplaced %d" % int(section.get("unplaced", 0)))
		footer.text = " · ".join(suffix)
		_lanes.add_child(footer)
	if _retry != null:
		var retryable := false
		for section in _plan.get("sections", []):
			if str(section.get("status", "")) == "unavailable" and str(section.get("reason_code", "")) != "":
				retryable = true
				break
		_retry.visible = retryable
	call_deferred("_log_acceptance_rows")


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
	call_deferred("_log_acceptance_controls")


func set_available(available: bool, reason_code: String = "") -> void:
	_available = available
	_available_reason = reason_code
	for lens in _buttons.keys():
		var button: Button = _buttons[lens]
		button.disabled = not available
	if _reframe != null:
		_reframe.disabled = not available
	if not available and _retry != null:
		_retry.visible = false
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


func _log_acceptance_controls() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	await get_tree().process_frame
	ObserverLog.debug(
		"acceptance",
		"multiscale_panel rect=%s lanes=%s scroll=%s" % [
			(self as Control).get_global_rect(),
			"visible" if (_lanes != null and _lanes.visible) else "hidden",
			"visible" if (_lane_scroll != null and _lane_scroll.visible) else "hidden",
		],
	)
	for lens in _buttons.keys():
		var button: Button = _buttons[lens]
		var rect := button.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_lens_%s x=%s y=%s w=%s h=%s" % [
				lens, rect.position.x, rect.position.y, rect.size.x, rect.size.y,
			],
		)
	if _reframe != null:
		var reframe_rect := _reframe.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_reframe x=%s y=%s w=%s h=%s" % [
				reframe_rect.position.x, reframe_rect.position.y, reframe_rect.size.x, reframe_rect.size.y,
			],
		)
	if _research != null:
		var research_rect := _research.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_research x=%s y=%s w=%s h=%s" % [
				research_rect.position.x, research_rect.position.y, research_rect.size.x, research_rect.size.y,
			],
		)
	if _claims != null:
		var claims_rect := _claims.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_claims x=%s y=%s w=%s h=%s" % [
				claims_rect.position.x, claims_rect.position.y, claims_rect.size.x, claims_rect.size.y,
			],
		)
	if _details != null:
		var details_rect := _details.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_details x=%s y=%s w=%s h=%s" % [
				details_rect.position.x, details_rect.position.y, details_rect.size.x, details_rect.size.y,
			],
		)
	if _diplomacy != null:
		var diplomacy_rect := _diplomacy.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=diplomacy_conflict x=%s y=%s w=%s h=%s" % [
				diplomacy_rect.position.x, diplomacy_rect.position.y,
				diplomacy_rect.size.x, diplomacy_rect.size.y,
			],
		)
	if _drill != null:
		var drill_rect := _drill.get_global_rect()
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_drill x=%s y=%s w=%s h=%s" % [
				drill_rect.position.x, drill_rect.position.y, drill_rect.size.x, drill_rect.size.y,
			],
		)


func _log_acceptance_rows() -> void:
	if not is_inside_tree() or _lanes == null:
		return
	await get_tree().process_frame
	await get_tree().process_frame
	var index := 0
	for child in _lanes.get_children():
		if not (child is Button) or not child.has_meta("row_kind"):
			continue
		var button := child as Button
		var rect := button.get_global_rect()
		var kind := str(button.get_meta("row_kind", ""))
		ObserverLog.debug(
			"acceptance",
			"control id=multiscale_row_%s_%d x=%s y=%s w=%s h=%s kind=%s tick=%s sequence=%s" % [
				kind,
				index,
				rect.position.x,
				rect.position.y,
				rect.size.x,
				rect.size.y,
				kind,
				int(button.get_meta("row_tick", -1)),
				int(button.get_meta("row_sequence", -1)),
			],
		)
		index += 1
