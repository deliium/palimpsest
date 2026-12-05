extends Control

## Default-closed organization/institution explorer.

signal closed
signal boundary_selected(boundary: int)
signal organization_selected(organization_id: String)
signal tab_selected(tab: String)
signal jump_requested(tick: int, sequence: int)

const SourceScript := preload("res://scripts/net/institutions_source.gd")
const View := preload("res://scripts/presentation/institutions_view.gd")
const GraphScript := preload("res://scripts/ui/institutions_lineage_graph.gd")
const ObserverLog := preload("res://scripts/log.gd")

const TABS: Array[String] = [
	"Membership",
	"Roles",
	"Resources",
	"Procedures",
	"Decisions",
	"Lineage",
	"Disputes & rules",
	"Agreements",
	"Timeline",
]
const LANE_BY_TAB := {
	"Membership": "membership",
	"Roles": "roles",
	"Resources": "resources",
	"Procedures": "procedures",
	"Decisions": "decisions",
	"Lineage": "lineage",
	"Disputes & rules": "disputes_rules",
	"Agreements": "agreements",
	"Timeline": "timeline",
}

var _source: Node
var _directory: ItemList
var _organizations: ItemList
var _tabs: TabContainer
var _lists: Dictionary = {}
var _details: Dictionary = {}
var _inspect_buttons: Dictionary = {}
var _lineage_graph: Control
var _role_graph: Control
var _coverage: Label
var _pin: Label
var _jump: Button
var _next_tab: Button
var _timeline_lane: OptionButton
var _states: Dictionary = {}
var _run_id := ""
var _world_boundary := 0
var _accepted_partial := false
var _pin_boundary := -1
var _revision := ""
var _selected_org := ""
var _selected_target: Dictionary = {}
var _boundary_rows: Array = []
var _boundary_cursor := ""
var _boundary_pages := 0
var _boundary_exhausted := false


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_STOP
	z_index = 50
	visible = false
	_source = SourceScript.new()
	_source.name = "InstitutionsSource"
	add_child(_source)
	_source.state_changed.connect(_on_states)
	_source.busy_changed.connect(_on_busy)
	_build()


func configure(origin: String, token_resolver: Callable) -> void:
	_source.configure(origin, token_resolver)


func set_context(run_id: String, epoch: int, credential_generation: int) -> void:
	_run_id = run_id
	_source.set_context(run_id, epoch, credential_generation)
	_clear_selection()


func set_supported(supported: bool) -> void:
	_source.set_supported(supported)
	if not supported and visible:
		close_panel()


func set_credentials(debug_present: bool) -> void:
	_source.set_credentials(debug_present)


func set_perspective(active: bool, generation: int) -> void:
	_source.set_perspective(active, generation)
	if active:
		_clear_selection()
		if visible:
			close_panel()


func set_world_boundary(boundary: int, partial: bool) -> void:
	_world_boundary = boundary
	_accepted_partial = partial
	_update_pin()


func open_panel() -> void:
	if get_parent() != null:
		get_parent().move_child(self, get_parent().get_child_count() - 1)
	visible = true
	_source.set_enabled(true)
	if _run_id.is_empty():
		return
	_request_boundaries()


func close_panel() -> void:
	visible = false
	_source.set_enabled(false)
	_clear_selection()
	closed.emit()


func apply_states(states: Dictionary) -> void:
	_on_states(states)


func _build() -> void:
	var root := VBoxContainer.new()
	root.name = "InstitutionsRoot"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(root)
	var header := HBoxContainer.new()
	root.add_child(header)
	var title := Label.new()
	title.text = "Institutions"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	header.add_child(title)
	var close := Button.new()
	close.name = "InstitutionsClose"
	close.text = "Close"
	close.pressed.connect(close_panel)
	header.add_child(close)
	_next_tab = Button.new()
	_next_tab.name = "InstitutionNextTab"
	_next_tab.text = "Next tab"
	_next_tab.pressed.connect(func() -> void: _cycle_tab(1))
	header.add_child(_next_tab)
	_pin = Label.new()
	_pin.name = "InstitutionsPin"
	_pin.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_pin)
	_coverage = Label.new()
	_coverage.name = "InstitutionsCoverage"
	_coverage.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	root.add_child(_coverage)
	var body := HBoxContainer.new()
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	root.add_child(body)
	var left := VBoxContainer.new()
	left.custom_minimum_size = Vector2(220, 0)
	body.add_child(left)
	var boundary_label := Label.new()
	boundary_label.text = "Retained boundaries"
	left.add_child(boundary_label)
	_directory = ItemList.new()
	_directory.name = "InstitutionBoundaries"
	_directory.custom_minimum_size = Vector2(0, 120)
	_directory.item_selected.connect(_on_boundary_selected)
	left.add_child(_directory)
	var org_label := Label.new()
	org_label.text = "Organizations"
	left.add_child(org_label)
	_organizations = ItemList.new()
	_organizations.name = "OrganizationList"
	_organizations.custom_minimum_size = Vector2(0, 160)
	_organizations.item_selected.connect(_on_organization_selected)
	left.add_child(_organizations)
	_tabs = TabContainer.new()
	_tabs.name = "InstitutionTabs"
	_tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tabs.tab_changed.connect(_on_tab_changed)
	body.add_child(_tabs)
	for tab in TABS:
		var page := VBoxContainer.new()
		page.name = tab.replace(" ", "")
		_tabs.add_child(page)
		if tab == "Timeline":
			_timeline_lane = OptionButton.new()
			_timeline_lane.name = "InstitutionTimelineLane"
			_timeline_lane.add_item("all")
			for lane in LANE_BY_TAB.values():
				if lane != "timeline":
					_timeline_lane.add_item(str(lane))
			_timeline_lane.item_selected.connect(
				func(_index: int) -> void:
					_request_lane(
						"timeline",
						(
							_timeline_lane.get_item_text(_timeline_lane.selected).replace(" ", "_")
							if _timeline_lane.selected > 0
							else ""
						)
					)
			)
			page.add_child(_timeline_lane)
		var list := ItemList.new()
		list.name = "InstitutionRows_%s" % tab.replace(" ", "")
		list.item_selected.connect(
			func(index: int) -> void:
				var metadata: Variant = list.get_item_metadata(index)
				if typeof(metadata) == TYPE_DICTIONARY:
					_show_detail(tab, metadata)
					_on_row_selected(metadata)
		)
		page.add_child(list)
		_lists[tab] = list
		var detail := Label.new()
		detail.name = "InstitutionDetail_%s" % tab.replace(" ", "")
		detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		detail.custom_minimum_size = Vector2(0, 48)
		page.add_child(detail)
		_details[tab] = detail
		var inspect := Button.new()
		inspect.name = "InstitutionInspect_%s" % tab.replace(" ", "")
		inspect.text = "Show first row"
		inspect.pressed.connect(func() -> void: _inspect_first(tab))
		page.add_child(inspect)
		_inspect_buttons[tab] = inspect
		if tab == "Lineage" or tab == "Roles":
			var graph: Control = GraphScript.new()
			graph.name = (
				"InstitutionLineageGraph"
				if tab == "Lineage"
				else "InstitutionRoleTracks"
			)
			graph.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			page.add_child(graph)
			if tab == "Lineage":
				_lineage_graph = graph
			else:
				_role_graph = graph
		if tab == "Timeline":
			_jump = Button.new()
			_jump.name = "InstitutionJump"
			_jump.text = "Jump to event"
			_jump.disabled = true
			_jump.pressed.connect(_on_jump)
			page.add_child(_jump)
	_update_pin()


func _request_boundaries(reset: bool = true) -> void:
	if reset:
		_boundary_rows = []
		_boundary_cursor = ""
		_boundary_pages = 0
		_boundary_exhausted = false
	(
		_source
		. request_page(
			{
				"family": "boundaries",
				"boundary": 0,
				"organization_id": null,
				"lane": null,
				"revision": null,
				"limit": 25,
				"cursor": _boundary_cursor,
			}
		)
	)


func _show_detail(tab: String, row: Dictionary) -> void:
	var label: Label = _details.get(tab, null)
	if label == null:
		return
	var data: Dictionary = row.get("data", {})
	var lines: Array = [
		"%s · %s · %s · ticks %s..%s · recorded %s"
		% [
			str(row.get("kind", "")),
			str(row.get("evidence_class", "")),
			str(row.get("source", "")),
			str(row.get("first_tick", 0)),
			str(row.get("last_tick", 0)),
			str(row.get("recorded_boundary", 0)),
		]
	]
	if row.get("display_tick", null) != null:
		lines.append("display_tick=%s family=%s" % [
			str(row.get("display_tick")),
			str(row.get("family")),
		])
	for key in data.keys():
		var value: Variant = data[key]
		if value == null:
			continue
		lines.append("%s=%s" % [str(key), _stringify_value(value)])
	label.text = "\n".join(lines)


func _stringify_value(value: Variant) -> String:
	if typeof(value) == TYPE_ARRAY:
		var parts: Array = []
		for item in value:
			parts.append(str(item))
		return ",".join(parts)
	if typeof(value) == TYPE_DICTIONARY:
		return JSON.stringify(value, "", false)
	var text := str(value)
	return text.left(120)


func _on_boundary_selected(index: int) -> void:
	var boundary := int(_directory.get_item_metadata(index))
	_pin_boundary = boundary
	_selected_org = ""
	_revision = ""
	_organizations.clear()
	_clear_tabs()
	boundary_selected.emit(boundary)
	(
		_source
		. request_page(
			{
				"family": "organizations",
				"boundary": boundary,
				"organization_id": null,
				"lane": null,
				"revision": null,
				"limit": 25,
			}
		)
	)


func _on_organization_selected(index: int) -> void:
	if index < 0 or index >= _organizations.item_count:
		return
	var metadata: Variant = _organizations.get_item_metadata(index)
	if typeof(metadata) != TYPE_STRING or str(metadata) == "":
		return
	_selected_org = str(metadata)
	_selected_target = {}
	_jump.disabled = true
	organization_selected.emit(_selected_org)
	var state: Dictionary = _states.get("organizations|", {})
	_revision = str(state.get("revision", ""))
	_clear_tabs()
	for tab in TABS:
		_request_lane(LANE_BY_TAB[tab], "")


func _request_lane(lane: String, sub_lane: String) -> void:
	if _selected_org == "" or _selected_org == "<null>" or _pin_boundary < 0:
		return
	(
		_source
		. request_page(
			{
				"family": lane,
				"boundary": _pin_boundary,
				"organization_id": _selected_org,
				"lane": sub_lane if lane == "timeline" and sub_lane != "" else null,
				"revision": _revision,
				"limit": 25,
			}
		)
	)


func _on_tab_changed(index: int) -> void:
	var tab := _tabs.get_tab_title(index)
	tab_selected.emit(tab)
	call_deferred("_log_acceptance_controls")


func _inspect_first(tab: String) -> void:
	var list: ItemList = _lists.get(tab, null)
	if list == null or list.item_count == 0:
		return
	list.select(0)
	var metadata: Variant = list.get_item_metadata(0)
	if typeof(metadata) == TYPE_DICTIONARY:
		_show_detail(tab, metadata)
		_on_row_selected(metadata)


func _cycle_tab(delta: int) -> void:
	var count := _tabs.get_tab_count()
	if count == 0:
		return
	_tabs.current_tab = posmod(_tabs.current_tab + delta, count)


func _on_row_selected(row: Dictionary) -> void:
	if _pin_boundary < 0 or _selected_org == "":
		return
	var data: Dictionary = row.get("data", {})
	(
		ObserverLog
		. debug(
			"ui",
			(
				"institutions_selected kind=%s status=%s currentness=%s"
				% [
					str(row.get("kind", "")),
					str(data.get("status", "")),
					str(data.get("currentness", "")),
				]
			),
		)
	)
	if str(row.get("kind", "")) != "dispute_rule":
		_jump.disabled = true
		_jump.visible = false
		return
	_selected_target = {}
	_jump.disabled = true
	_jump.visible = false
	(
		_source
		. request_occurrence(
			{
				"boundary": _pin_boundary,
				"revision": str(_states.get("organizations|", {}).get("revision", _revision)),
				"organization_id": _selected_org,
				"row_id": str(row.get("id", "")),
			}
		)
	)


func _on_jump() -> void:
	if _selected_target.is_empty():
		return
	(
		jump_requested
		. emit(
			int(_selected_target.get("tick", 0)),
			int(_selected_target.get("sequence", 0)),
		)
	)


func _on_states(states: Dictionary) -> void:
	_states = states
	if states.has("boundaries|"):
		_apply_boundaries(states["boundaries|"])
	if states.has("organizations|"):
		_apply_organizations(states["organizations|"])
	for key in states.keys():
		if str(key).begins_with("occurrence:"):
			_apply_occurrence(str(key), states[key])
	for tab in TABS:
		var lane := str(LANE_BY_TAB[tab])
		var key := "%s|" % lane
		if states.has(key) and tab != "Timeline":
			_apply_rows(tab, states[key])
	var timeline_key := "timeline|"
	if states.has(timeline_key):
		_apply_rows("Timeline", states[timeline_key])
	_refresh_coverage()
	_log_acceptance_state()


func _apply_boundaries(state: Dictionary) -> void:
	var next := str(state.get("next_cursor", ""))
	if next == "<null>":
		next = ""
	var incoming: Array = state.get("rows", [])
	if _boundary_pages == 0 or next != _boundary_cursor:
		_boundary_rows.append_array(incoming)
		_boundary_pages += 1
		_boundary_cursor = next
	_boundary_exhausted = _boundary_cursor == ""
	var selected := _pin_boundary
	_directory.clear()
	for row in _boundary_rows:
		var data: Dictionary = row.get("data", {})
		var boundary := int(data.get("boundary", 0))
		_directory.add_item("Boundary %d" % boundary)
		_directory.set_item_metadata(_directory.item_count - 1, boundary)
		var partial := int(boundary) > _world_boundary or _accepted_partial
		if boundary <= _world_boundary and not partial and selected < 0:
			_directory.select(_directory.item_count - 1)
			call_deferred("_on_boundary_selected", _directory.item_count - 1)
			return
	if selected < 0 and not _boundary_exhausted and _boundary_cursor != "":
		if _boundary_pages < 2:
			_request_boundaries(false)


func _apply_organizations(state: Dictionary) -> void:
	_organizations.clear()
	for row in state.get("rows", []):
		var id := str(row.get("id", ""))
		_organizations.add_item(id)
		_organizations.set_item_metadata(_organizations.item_count - 1, id)
	_revision = str(state.get("revision", ""))
	if _organizations.item_count > 0 and _selected_org == "":
		_organizations.select(0)
		call_deferred("_on_organization_selected", 0)


func _apply_rows(tab: String, state: Dictionary) -> void:
	var list: ItemList = _lists[tab]
	list.clear()
	for row in state.get("rows", []):
		var label := _format_row(row)
		list.add_item(label)
		list.set_item_metadata(list.item_count - 1, row)
	var lineage := View.build_lineage(state.get("rows", []))
	var tracks := View.build_role_tracks(state.get("rows", []))
	if tab == "Lineage" and _lineage_graph != null:
		_lineage_graph.set_models(lineage, tracks)
		if not lineage.get("junctions", []).is_empty():
			list.add_item(View.text_equivalent(lineage))
	if tab == "Roles" and _role_graph != null:
		_role_graph.set_models(lineage, tracks)
		if int(tracks.get("count", 0)) > 0:
			list.add_item(View.text_equivalent_roles(tracks))


func _format_row(row: Dictionary) -> String:
	var kind := str(row.get("kind", ""))
	var family: Variant = row.get("family", null)
	var label := kind if family == null else "%s/%s" % [str(family), kind]
	label += (
		" · %s · %s · %s..%s"
		% [
			str(row.get("evidence_class", "")),
			str(row.get("source", "")),
			str(row.get("first_tick", 0)),
			str(row.get("last_tick", 0)),
		]
	)
	if row.get("display_tick", null) != null:
		label += " · window %s" % str(row.get("display_tick"))
	var data: Dictionary = row.get("data", {})
	var parts: Array = []
	for key in data.keys():
		var value: Variant = data[key]
		if value == null:
			continue
		parts.append("%s=%s" % [str(key), _stringify_value(value)])
	if not parts.is_empty():
		label += " · " + ", ".join(parts)
	return label.left(360)


func _apply_occurrence(key: String, state: Dictionary) -> void:
	if str(state.get("availability", "")) != "available":
		_jump.disabled = true
		_jump.visible = false
		ObserverLog.debug("ui", "institutions_jump enabled=false")
		return
	_selected_target = state.get("target", {})
	_jump.disabled = _selected_target.is_empty()
	_jump.visible = not _selected_target.is_empty()
	(
		ObserverLog
		. debug(
			"ui",
			(
				"institutions_occurrence row=%s available=%s"
				% [
					key,
					str(not _selected_target.is_empty()),
				]
			),
		)
	)
	ObserverLog.debug("ui", "institutions_jump enabled=%s" % str(not _jump.disabled))


func _clear_tabs() -> void:
	for list in _lists.values():
		list.clear()
	for label in _details.values():
		label.text = ""
	if _lineage_graph != null:
		_lineage_graph.set_models({}, {})
	if _role_graph != null:
		_role_graph.set_models({}, {})
	_selected_target = {}
	if _jump != null:
		_jump.disabled = true
		_jump.visible = false


func _clear_selection() -> void:
	_pin_boundary = -1
	_selected_org = ""
	_revision = ""
	_boundary_rows = []
	_boundary_cursor = ""
	_boundary_pages = 0
	_boundary_exhausted = false
	_directory.clear()
	_organizations.clear()
	_clear_tabs()
	_states = {}
	_update_pin()


func _refresh_coverage() -> void:
	var parts: Array = []
	for tab in TABS:
		var key := "%s|" % str(LANE_BY_TAB[tab])
		if not _states.has(key):
			continue
		var state: Dictionary = _states[key]
		(
			parts
			. append(
				(
					"%s=%s/%d"
					% [
						str(LANE_BY_TAB[tab]),
						str(state.get("availability", "unavailable")),
						(state.get("rows", []) as Array).size(),
					]
				)
			)
		)
	_coverage.text = ", ".join(parts)
	_update_pin()


func _update_pin() -> void:
	if _pin == null:
		return
	if _pin_boundary >= 0:
		_pin.text = (
			"Evidence at boundary %d · World at boundary %d"
			% [
				_pin_boundary,
				_world_boundary,
			]
		)
	else:
		_pin.text = "No retained boundary · World at boundary %d" % _world_boundary


func _on_busy(busy: bool) -> void:
	ObserverLog.debug("ui", "institutions_busy busy=%s" % busy)


func _log_acceptance_state() -> void:
	var total := 0
	var lanes := 0
	var restricted := false
	var availability := "unavailable"
	var reasons: Array = []
	for key in _states.keys():
		var state: Dictionary = _states[key]
		var count := (state.get("rows", []) as Array).size()
		total += count
		lanes += 1
		restricted = restricted or bool(state.get("restricted", false))
		availability = str(state.get("availability", availability))
		var reason := str(state.get("reason_code", ""))
		if reason != "" and reason != "<null>":
			reasons.append(reason)
	var detail := (
		"institutions_state boundary=%d rows=%d lanes=%d availability=%s reasons=%s"
		% [
			_pin_boundary,
			total,
			lanes,
			availability,
			",".join(reasons) if not reasons.is_empty() else "-",
		]
	)
	ObserverLog.debug("ui", detail)
	if restricted:
		ObserverLog.debug("ui", "institutions_restricted")
	call_deferred("_log_acceptance_controls")


func _log_acceptance_controls() -> void:
	if not visible:
		return
	var controls: Array = [
		["institutions_boundaries", _directory],
		["institutions_organizations", _organizations],
		["institutions_tabs", _tabs],
		["institutions_jump", _jump],
		["institutions_next_tab", _next_tab],
		["institutions_inspect", _inspect_buttons.get(_tabs.get_tab_title(_tabs.current_tab), null)],
		["institutions_lineage_graph", _lineage_graph],
		["institutions_role_tracks", _role_graph],
	]
	for entry in controls:
		var control: Variant = entry[1]
		if control == null or not (control is Control) or not control.visible:
			continue
		var rect: Rect2 = control.get_global_rect()
		_log_control_rect(str(entry[0]), rect)
	var tab_index := _tabs.current_tab
	var tab_x := 0.0
	for index in range(_tabs.get_tab_count()):
		var tab_rect: Rect2 = _tabs.get_tab_bar().get_tab_rect(index)
		_log_control_rect(
			"institutions_tab_%s" % str(index),
			Rect2(
				_tabs.get_tab_bar().get_global_rect().position
				+ Vector2(tab_x, tab_rect.position.y),
				tab_rect.size,
			),
		)
		tab_x += tab_rect.size.x
	var current := _tabs.get_tab_title(tab_index)
	var list: ItemList = _lists.get(current, null)
	if list != null:
		for index in range(mini(list.item_count, 8)):
			if list.get_item_metadata(index) == null:
				continue
			var item_rect: Rect2 = list.get_item_rect(index)
			_log_control_rect(
				"institutions_row_%s_%s" % [current.replace(" ", ""), str(index)],
				Rect2(list.get_global_rect().position + item_rect.position, item_rect.size),
			)
	ObserverLog.debug("ui", "institutions_jump enabled=%s" % str(not _jump.disabled))


func _log_control_rect(control_id: String, rect: Rect2) -> void:
	(
		ObserverLog
		. debug(
			"ui",
			(
				"control id=%s x=%s y=%s w=%s h=%s"
				% [
					control_id,
					rect.position.x,
					rect.position.y,
					rect.size.x,
					rect.size.y,
				]
			),
		)
	)
