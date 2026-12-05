extends Control

## Default-closed Culture & Knowledge workspace panel.
##
## Presentation-only: it emits explicit requests and never seeks or writes.

signal closed
signal family_changed(family: String)
signal view_changed(view: String, owner_id: String)
signal trait_selected(trait_id: String)
signal section_changed(section: String)
signal play_toggled(running: bool)
signal retry_requested

const ObserverLog := preload("res://scripts/log.gd")
const FAMILIES: Array[String] = [
	"technology_diffusion", "scientific_models", "cultural_narratives",
	"vocabulary", "ideology_like_clusters", "religion_like_clusters",
	"institutional_norms",
]
const VIEWS: Array[String] = ["objective", "researcher", "agent"]
const SECTIONS: Array[String] = ["boundaries", "traits", "distribution", "lineage"]

var _family: OptionButton
var _view: OptionButton
var _owner: LineEdit
var _section: OptionButton
var _traits: ItemList
var _detail: Label
var _coverage: Label
var _play: Button
var _lineage: Button
var _badge: Label
var _status: Label


func _ready() -> void:
	visible = false
	_build()


func open(init_view: String = "researcher", init_owner: String = "") -> void:
	visible = true
	_select_option(_view, init_view)
	_owner.set_block_signals(true)
	_owner.text = init_owner
	_owner.set_block_signals(false)
	_owner.editable = init_view == "agent"
	_status.text = ""
	call_deferred("_log_controls")


func close() -> void:
	visible = false
	clear()
	closed.emit()


func clear() -> void:
	_traits.clear()
	_detail.text = ""
	_coverage.text = ""
	_badge.text = ""


func apply_traits(rows: Array, coverage: String) -> void:
	_traits.clear()
	_coverage.text = coverage.capitalize()
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY:
			continue
		var row: Dictionary = row_value
		var badge := "ANALYTICAL" if str(row.get("evidence_class", "")) == "ANALYTICAL" else str(row.get("evidence_class", ""))
		var index := _traits.add_item("%s  [%s]" % [str(row.get("label", "")), badge])
		_traits.set_item_metadata(index, str(row.get("id", "")))
	if _traits.item_count > 0:
		call_deferred("_log_trait_control")


func apply_detail(text: String, badge: String) -> void:
	_detail.text = text
	_badge.text = badge
	ObserverLog.info(
		"acceptance",
		"culture_detail badge=%s" % (badge if badge != "" else "-"),
	)


func set_playing(running: bool) -> void:
	_play.text = "Pause" if running else "Play"


func select_family(value: String) -> void:
	_select_option(_family, value)


func set_status(text: String) -> void:
	_status.text = text
	ObserverLog.info(
		"acceptance",
		"culture_status code=%s" % (text.replace(" ", "_") if text != "" else "-"),
	)


func current_view() -> String:
	return str(_view.get_item_metadata(_view.selected))


func owner_text() -> String:
	return _owner.text.strip_edges()


func researcher_enabled() -> bool:
	for index in _view.item_count:
		if str(_view.get_item_metadata(index)) == "researcher":
			return not _view.is_item_disabled(index)
	return false


func set_perspective(active: bool, owner_id: String) -> void:
	for index in _view.item_count:
		if str(_view.get_item_metadata(index)) == "researcher":
			_view.set_item_disabled(index, active)
	if active:
		_select_option(_view, "agent")
		_owner.set_block_signals(true)
		_owner.text = owner_id
		_owner.set_block_signals(false)
		_owner.editable = false
	else:
		_select_option(_view, "researcher")
		_owner.text = ""
		_owner.editable = false


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "Root"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	var title := Label.new()
	title.text = "Culture & Knowledge"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(title)
	var close_button := Button.new()
	close_button.name = "CultureClose"
	close_button.text = "Close"
	close_button.pressed.connect(close)
	header.add_child(close_button)

	var selectors := HBoxContainer.new()
	root.add_child(selectors)
	_family = OptionButton.new()
	_family.name = "CultureFamily"
	for index in FAMILIES.size():
		_family.add_item(FAMILIES[index].replace("_", " ").capitalize(), index)
		_family.set_item_metadata(index, FAMILIES[index])
	_family.item_selected.connect(func(index: int) -> void:
		family_changed.emit(str(_family.get_item_metadata(index)))
	)
	selectors.add_child(_family)
	_view = OptionButton.new()
	_view.name = "CultureView"
	for index in VIEWS.size():
		_view.add_item(VIEWS[index].capitalize(), index)
		_view.set_item_metadata(index, VIEWS[index])
	_view.item_selected.connect(func(_index: int) -> void: _emit_view())
	selectors.add_child(_view)
	_owner = LineEdit.new()
	_owner.name = "CultureOwner"
	_owner.placeholder_text = "owner"
	_owner.text_changed.connect(func(_text: String) -> void: _emit_view())
	selectors.add_child(_owner)

	var sections := HBoxContainer.new()
	root.add_child(sections)
	_section = OptionButton.new()
	_section.name = "CultureSection"
	for index in SECTIONS.size():
		_section.add_item(SECTIONS[index].capitalize(), index)
		_section.set_item_metadata(index, SECTIONS[index])
	_section.item_selected.connect(func(index: int) -> void:
		section_changed.emit(str(_section.get_item_metadata(index)))
	)
	sections.add_child(_section)
	_play = Button.new()
	_play.name = "CulturePlay"
	_play.text = "Play"
	_play.pressed.connect(func() -> void:
		play_toggled.emit(_play.text == "Play")
	)
	sections.add_child(_play)
	_lineage = Button.new()
	_lineage.name = "CultureLineage"
	_lineage.text = "Lineage"
	_lineage.pressed.connect(func() -> void: section_changed.emit("lineage"))
	sections.add_child(_lineage)
	var retry := Button.new()
	retry.name = "CultureRetry"
	retry.text = "Retry"
	retry.pressed.connect(func() -> void: retry_requested.emit())
	sections.add_child(retry)

	_traits = ItemList.new()
	_traits.name = "CultureTraits"
	_traits.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_traits.item_selected.connect(func(index: int) -> void:
		trait_selected.emit(str(_traits.get_item_metadata(index)))
	)
	root.add_child(_traits)
	_badge = Label.new()
	_badge.name = "CultureBadge"
	root.add_child(_badge)
	_detail = Label.new()
	_detail.name = "CultureDetail"
	_detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_detail)
	_coverage = Label.new()
	_coverage.name = "CultureCoverage"
	root.add_child(_coverage)
	_status = Label.new()
	_status.name = "CultureStatus"
	root.add_child(_status)


func _emit_view() -> void:
	var index := _view.selected
	view_changed.emit(str(_view.get_item_metadata(index)), _owner.text.strip_edges())


func _log_trait_control() -> void:
	if _traits.item_count == 0:
		return
	var item_rect := _traits.get_item_rect(0)
	var base := _traits.get_global_rect().position
	_log_control(
		"culture_trait_0",
		Rect2(
			base + item_rect.position,
			Vector2(item_rect.size.x, maxf(item_rect.size.y, 24.0)),
		),
	)


func _log_controls() -> void:
	for pair in [
		["culture_play", _play],
		["culture_lineage", _lineage],
	]:
		_log_control(str(pair[0]), (pair[1] as Control).get_global_rect())


func _log_control(control_id: String, rect: Rect2) -> void:
	ObserverLog.info(
		"acceptance",
		"control id=%s x=%s y=%s w=%s h=%s" % [
			control_id,
			rect.position.x,
			rect.position.y,
			rect.size.x,
			rect.size.y,
		],
	)


func _select_option(option: OptionButton, value: String) -> void:
	for index in option.item_count:
		if str(option.get_item_metadata(index)) == value:
			option.select(index)
			return
