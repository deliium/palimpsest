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


func apply_detail(text: String, badge: String) -> void:
	_detail.text = text
	_badge.text = badge


func set_playing(running: bool) -> void:
	_play.text = "Pause" if running else "Play"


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


func _select_option(option: OptionButton, value: String) -> void:
	for index in option.item_count:
		if str(option.get_item_metadata(index)) == value:
			option.select(index)
			return
