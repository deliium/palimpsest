extends Control

## Default-closed read-only collapse/recovery history workspace.
##
## The panel renders retained analytical report sections only. It never seeks
## the observer, infers collapse from fragmentation or applies a map frame.

signal closed

const ObserverLog := preload("res://scripts/log.gd")

const ANALYTICAL_LABEL := "ANALYTICAL · no score"

var _title: Label
var _coverage: Label
var _body: RichTextLabel
var _close: Button
var _revision := ""


func _ready() -> void:
	visible = false
	_build()


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "CollapseHistoryRoot"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	_title = Label.new()
	_title.name = "CollapseHistoryTitle"
	_title.text = "Collapse / recovery history · %s" % ANALYTICAL_LABEL
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(_title)
	_close = Button.new()
	_close.name = "CollapseHistoryClose"
	_close.text = "Close"
	_close.pressed.connect(func() -> void:
		visible = false
		closed.emit()
	)
	header.add_child(_close)
	_coverage = Label.new()
	_coverage.name = "CollapseHistoryCoverage"
	_coverage.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_coverage)
	_body = RichTextLabel.new()
	_body.name = "CollapseHistoryBody"
	_body.fit_content = true
	_body.scroll_active = true
	_body.custom_minimum_size = Vector2(0, 120)
	root.add_child(_body)


func open() -> void:
	visible = true


func current_revision() -> String:
	return _revision


func set_state(state: Dictionary) -> void:
	var sections: Variant = state.get("sections", [])
	if typeof(sections) != TYPE_ARRAY:
		clear()
		return
	var revision := str(state.get("revision", ""))
	if revision.length() != 64:
		clear()
		return
	_revision = revision
	var boundary := int(state.get("boundary", -1))
	var coverage: Variant = state.get("coverage_reason", null)
	_coverage.text = "Boundary %d · revision %s%s" % [
		boundary,
		revision.substr(0, 12),
		"" if coverage == null else " · coverage: %s" % str(coverage),
	]
	var lines: PackedStringArray = []
	for section in sections:
		if typeof(section) != TYPE_DICTIONARY:
			continue
		var section_id := str((section as Dictionary).get("section_id", ""))
		lines.append("[b]%s[/b]" % section_id)
		var rows: Variant = (section as Dictionary).get("rows", [])
		if typeof(rows) == TYPE_ARRAY:
			for row in rows:
				if typeof(row) != TYPE_DICTIONARY:
					continue
				lines.append("· %s" % str((row as Dictionary).get("label", "")))
	_body.text = "\n".join(lines)
	ObserverLog.debug("collapse_history", "panel_state boundary=%s sections=%s" % [boundary, sections.size()])


func clear() -> void:
	_revision = ""
	_body.text = ""
	_coverage.text = ""
	visible = false
