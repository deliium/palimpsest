extends PanelContainer

## Default-closed panel for the three ordinary objective V4 families. It has no
## debug credential, no researcher parser and no connection to playback state.

const Source := preload("res://scripts/net/v4_objective_source.gd")
const Models := preload("res://scripts/protocol/v4_objective_models.gd")

var _source: Node
var _title: Label
var _family: OptionButton
var _coverage: Label
var _rows: ItemList
var _more: Button
var _supported := false
var _run_id := ""
var _tick := -1
var _through: Variant = null


func _ready() -> void:
	custom_minimum_size = Vector2(440, 260)
	visible = false
	var column := VBoxContainer.new()
	add_child(column)
	_title = Label.new()
	_title.text = "V4 objective facts"
	column.add_child(_title)
	_family = OptionButton.new()
	for family in Models.FAMILIES:
		_family.add_item(str(family))
	_family.item_selected.connect(_on_family_selected)
	column.add_child(_family)
	_coverage = Label.new()
	_coverage.text = "closed"
	column.add_child(_coverage)
	_rows = ItemList.new()
	_rows.custom_minimum_size = Vector2(420, 160)
	column.add_child(_rows)
	_more = Button.new()
	_more.text = "Load more"
	_more.disabled = true
	_more.pressed.connect(_on_load_more)
	column.add_child(_more)
	_source = Source.new()
	add_child(_source)
	_source.page_ready.connect(_on_page_ready)
	_source.load_failed.connect(_on_load_failed)
	_source.busy_changed.connect(_on_busy)


func set_credentials(origin: String, inspection_token: String) -> void:
	_source.configure(origin, inspection_token)


func set_supported(supported: bool) -> void:
	_supported = supported
	if not supported:
		clear()
	visible = supported
	_coverage.text = "supported" if supported else "closed"


func clear() -> void:
	_source.invalidate()
	_run_id = ""
	_tick = -1
	_through = null
	_rows.clear()
	_more.disabled = true
	_coverage.text = "closed" if not _supported else "waiting for cursor"


func apply_scope(run_id: String, tick: int, through_sequence: Variant) -> void:
	if not _supported or run_id.is_empty() or tick < 0:
		clear()
		return
	if run_id != _run_id:
		_rows.clear()
	_run_id = run_id
	_tick = tick
	_through = through_sequence
	_coverage.text = "OBJECTIVE tick %d%s" % [
		tick,
		"" if through_sequence == null else " seq %s" % str(int(through_sequence)),
	]
	_more.disabled = true
	_source.request_scope(_run_id, _tick, _through)


func _on_family_selected(index: int) -> void:
	var family := str(_family.get_item_text(index))
	if not _source.set_family(family):
		return
	_rows.clear()
	_more.disabled = true
	if _tick >= 0:
		_source.request_scope(_run_id, _tick, _through)


func _on_load_more() -> void:
	_source.load_more()


func _on_busy(busy: bool) -> void:
	_more.disabled = busy or _more.text != "Load more"


func _on_page_ready(page: Dictionary) -> void:
	if str(page.get("channel", "")) != "OBJECTIVE":
		_rows.clear()
		return
	if str(page.get("family", "")) != str(_family.get_item_text(_family.selected)):
		_rows.clear()
		return
	var coverage: Dictionary = page.get("coverage", {})
	var status := str(coverage.get("status", ""))
	_coverage.text = "OBJECTIVE %s tick %s" % [
		status, str((page.get("resolved_cursor", {}) as Dictionary).get("tick", "")),
	]
	_rows.clear()
	for row in page.get("rows", []):
		_rows.add_item(Models.row_label(str(page.get("family", "")), row))
	var next_key: Variant = page.get("next_after_key", null)
	_more.disabled = next_key == null
	_more.text = "Load more" if next_key != null else "End"


func _on_load_failed(reason_code: String) -> void:
	_more.disabled = true
	_coverage.text = "V4 read failed (%s)" % reason_code
