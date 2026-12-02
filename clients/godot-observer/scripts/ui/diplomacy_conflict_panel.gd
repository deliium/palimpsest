extends Control

## Closed-by-default diplomacy/conflict panel.
##
## The panel renders typed copy only. It owns no credential, replay cursor or
## camera state and never seeks on selection.

signal closed
signal filter_changed(enabled: Dictionary)
signal selection_changed(family: String, row_id: String)
signal retry_requested
signal more_requested(family: String)

const CATEGORIES: Array[String] = [
	"claim", "agreement", "physical_control", "analytical_society_boundary",
]
const FAMILIES: Array[String] = [
	"territorial_claims", "disputed_claims", "border_agreements",
	"diplomatic_agreements", "treaties", "ceasefires", "physical_control",
	"analytical_society_boundary", "representatives", "diplomatic_communication",
	"organized_conflict", "movement_groups", "route_blockages",
]
const FAMILY_CATEGORY := {
	"territorial_claims": "claim",
	"disputed_claims": "claim",
	"border_agreements": "agreement",
	"diplomatic_agreements": "agreement",
	"treaties": "agreement",
	"ceasefires": "agreement",
	"physical_control": "physical_control",
	"analytical_society_boundary": "analytical_society_boundary",
}

var _enabled := {
	"claim": false, "agreement": false, "physical_control": false,
	"analytical_society_boundary": false,
	"representatives": false, "diplomatic_communication": false,
	"organized_conflict": false, "movement_groups": false, "route_blockages": false,
}
var _rows: Array = []
var _family_rows := {}
var _selected_family := ""
var _selected_row := ""
var _list: ItemList
var _coverage: Label
var _lineage: RichTextLabel
var _more: Button
var _retry: Button
var _close: Button


func _ready() -> void:
	visible = false
	set_process_input(true)
	_build()


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "Root"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	var title := Label.new()
	title.text = "Diplomacy & conflict"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(title)
	_close = Button.new()
	_close.text = "Close"
	_close.pressed.connect(func() -> void: closed.emit())
	header.add_child(_close)
	for category in CATEGORIES:
		var toggle := CheckBox.new()
		toggle.text = category.capitalize()
		toggle.button_pressed = false
		toggle.toggled.connect(_on_category_toggled.bind(category))
		root.add_child(toggle)
	for family in FAMILIES:
		if FAMILY_CATEGORY.has(family):
			continue
		var family_toggle := CheckBox.new()
		family_toggle.text = family.capitalize()
		family_toggle.button_pressed = false
		family_toggle.toggled.connect(_on_family_toggled.bind(family))
		root.add_child(family_toggle)
	_coverage = Label.new()
	_coverage.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_coverage)
	_list = ItemList.new()
	_list.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_list.item_selected.connect(_on_row_selected)
	root.add_child(_list)
	var actions := HBoxContainer.new()
	root.add_child(actions)
	_more = Button.new()
	_more.text = "More"
	_more.pressed.connect(_on_more)
	actions.add_child(_more)
	_retry = Button.new()
	_retry.text = "Retry"
	_retry.pressed.connect(func() -> void: retry_requested.emit())
	actions.add_child(_retry)
	_lineage = RichTextLabel.new()
	_lineage.fit_content = true
	_lineage.scroll_active = true
	_lineage.custom_minimum_size = Vector2(0, 120)
	root.add_child(_lineage)


func _on_category_toggled(value: bool, category: String) -> void:
	_enabled[category] = value
	_apply_filter()
	filter_changed.emit(_enabled.duplicate(true))


func _on_family_toggled(value: bool, family: String) -> void:
	_enabled[family] = value
	_apply_filter()
	filter_changed.emit(_enabled.duplicate(true))


func _on_row_selected(index: int) -> void:
	if index < 0 or index >= _rows.size():
		return
	var row: Dictionary = _rows[index]
	_selected_family = str(row.get("family", ""))
	_selected_row = str(row.get("row_id", ""))
	_lineage.text = "Select an agreement or conflict to view event lineage."
	selection_changed.emit(_selected_family, _selected_row)


func _on_more() -> void:
	if _selected_family != "":
		more_requested.emit(_selected_family)


func apply_state(states: Dictionary, lineage: Dictionary = {}) -> void:
	_family_rows = states
	_rows = []
	_list.clear()
	for family in states.keys():
		var state: Dictionary = states[family]
		var rows: Array = state.get("rows", [])
		for row in rows:
			_rows.append({"family": str(family), "row_id": str(row.get("row_id", "")), "row": row})
			_list.add_item("%s · %s · %s" % [
				str(family), str(row.get("kind", "")), str(row.get("status", "")),
			])
	_coverage.text = _coverage_text(states)
	_more.disabled = _rows.is_empty()
	_retry.visible = _rows.is_empty()
	if not lineage.is_empty():
		_render_lineage(lineage)
	_apply_filter()


func clear() -> void:
	_family_rows = {}
	_rows = []
	_selected_family = ""
	_selected_row = ""
	_list.clear()
	_lineage.text = ""
	_coverage.text = ""


func _render_lineage(lineage: Dictionary) -> void:
	var lines: Array[String] = []
	var coverage: Dictionary = lineage.get("coverage", {})
	var status := str(coverage.get("status", ""))
	if status == "not_captured":
		_lineage.text = "Event lineage not captured."
		return
	for link in lineage.get("links", []):
		var relation := str(link.get("relation", ""))
		var text := relation.replace("_", " ")
		if link.get("event") != null:
			var event: Dictionary = link["event"]
			text += " · tick %s · sequence %s · %s" % [
				str(event.get("tick", "")), str(event.get("sequence", "")),
				str(event.get("display_code", "")),
			]
		elif link.get("from_version_id") != null:
			text += " · %s → %s" % [
				str(link.get("from_version_id", "")), str(link.get("to_version_id", "")),
			]
		lines.append(text)
	var unavailable := int(lineage.get("unavailable_link_count", 0))
	if unavailable > 0:
		lines.append("%s unreachable event link(s)" % str(unavailable))
	_lineage.text = "\n".join(lines)


func _coverage_text(states: Dictionary) -> String:
	var parts: Array[String] = []
	for family in states.keys():
		var state: Dictionary = states[family]
		var coverage: Dictionary = state.get("coverage", {})
		parts.append("%s: %s" % [str(family), str(coverage.get("status", "unknown"))])
	return "\n".join(parts)


func _family_enabled(family: String) -> bool:
	if FAMILY_CATEGORY.has(family):
		return bool(_enabled.get(str(FAMILY_CATEGORY[family]), false))
	return bool(_enabled.get(family, false))


func _apply_filter() -> void:
	var index := 0
	for row in _rows:
		var visible := _family_enabled(str(row.get("family", "")))
		_list.set_item_disabled(index, not visible)
		index += 1


func selected() -> Dictionary:
	return {"family": _selected_family, "row_id": _selected_row}
