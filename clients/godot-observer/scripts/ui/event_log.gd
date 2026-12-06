extends PanelContainer

const ObserverLog := preload("res://scripts/log.gd")

const MAX_LINES := 200
const BODY_SUBJECTS: Array[String] = ["AGENT_DIED", "NEEDS_APPLIED", "EXPOSURE_APPLIED"]
const _FNV_OFFSET := 2166136261
const _FNV_PRIME := 16777619
const _FNV_MASK := 4294967295

signal seek_requested(tick: int, sequence: int)
signal explain_requested(tick: int, sequence: int, event_id: String)

var lines: Array = []
var visible_lines: Array = []

var _world: Variant = null
var _filter_agent := ""
var _filter_type := ""
var _filter_location := ""
var _highlighted_event_ids := {}
var _items: ItemList
var _selected_index := -1
var _agent_names: Dictionary = {}
var _location_names: Dictionary = {}
var appended_total := 0
var last_tick := -1
var last_sequence := -1
var accepted_digest := _FNV_OFFSET
var _render_pending := false
var _render_scheduled := false


func _ready() -> void:
	_items = $Column/Items
	_items.item_clicked.connect(_on_item_clicked)
	$Column/Filters/Agent.text_changed.connect(func(value: String) -> void: _set_filter("agent", value))
	$Column/Filters/Type.text_changed.connect(func(value: String) -> void: _set_filter("type", value))
	$Column/Filters/Location.text_changed.connect(func(value: String) -> void: _set_filter("location", value))
	var why := $Column/Filters.get_node_or_null("Why")
	if why == null:
		why = $Column/Filters.get_node_or_null("Explain")
	if why != null:
		why.pressed.connect(explain_selected)


func set_world(world: Variant) -> void:
	_world = world
	_build_name_indexes()
	var refreshed: Array = []
	for line in lines:
		refreshed.append(_record_from_line(line))
	lines = refreshed
	_render()


func _build_name_indexes() -> void:
	_agent_names.clear()
	_location_names.clear()
	if _world == null:
		return
	for agent in _world.agents:
		var label := ""
		if agent.agent_id != null:
			label = str(agent.agent_id)
		if label != "":
			_agent_names[str(agent.entity_id)] = label
	for location in _world.locations:
		var caption := str(location.display_name)
		if caption == "":
			caption = str(location.name)
		_location_names[str(location.location_id)] = caption
	ObserverLog.debug(
		"log_view",
		"name_index_built agents=%s locations=%s" % [
			_agent_names.size(), _location_names.size(),
		],
	)


func replace_window(events: Array, focus_tick: int, focus_sequence: int) -> void:
	lines = []
	var kept := 0
	for event in events:
		if kept >= MAX_LINES:
			break
		lines.append(_record(event))
		kept += 1
	_sort_lines()
	_render()
	_focus(focus_tick, focus_sequence)
	ObserverLog.debug(
		"log_view",
		"window_replaced count=%s tick=%s sequence=%s" % [lines.size(), focus_tick, focus_sequence],
	)


func append_event(event: Variant) -> void:
	append_events([event])


func append_events(events: Array) -> void:
	## Per-frame batch boundary: record every accepted event, redraw the list once.
	if events.is_empty():
		return
	for event in events:
		lines.append(_record(event))
		_digest_event(event)
	if lines.size() > MAX_LINES:
		lines = lines.slice(lines.size() - MAX_LINES, lines.size())
	_sort_lines()
	_schedule_render()


func _schedule_render() -> void:
	## Bounded UI tail: redraw at most every 100 ms while a burst is draining.
	_render_pending = true
	if _render_scheduled or not is_inside_tree():
		return
	_render_scheduled = true
	get_tree().create_timer(0.1).timeout.connect(_render_if_pending)


func _render_if_pending() -> void:
	_render_scheduled = false
	if not _render_pending:
		return
	_render_pending = false
	_render()


func _digest_event(event: Variant) -> void:
	var tick := int(event.tick)
	var sequence := int(event.sequence)
	last_tick = tick
	last_sequence = sequence
	appended_total += 1
	var text := "%s:%s:%s\n" % [tick, sequence, str(event.event_id) if "event_id" in event else ""]
	for index in text.length():
		accepted_digest = ((accepted_digest ^ text.unicode_at(index)) * _FNV_PRIME) & _FNV_MASK


func set_filters(agent: String, type_name: String, location: String) -> void:
	_filter_agent = agent.strip_edges()
	_filter_type = type_name.strip_edges()
	_filter_location = location.strip_edges()
	_render()
	ObserverLog.debug(
		"log_view",
		"filter_set agent=%s type=%s location=%s shown=%s" % [
			_filter_agent, _filter_type, _filter_location, visible_lines.size(),
		],
	)


func click_line(index: int) -> void:
	if index < 0 or index >= visible_lines.size():
		return
	_selected_index = index
	var line: Dictionary = visible_lines[index]
	ObserverLog.debug(
		"log_view",
		"seek_clicked tick=%s sequence=%s" % [int(line["tick"]), int(line["sequence"])],
	)
	seek_requested.emit(int(line["tick"]), int(line["sequence"]))


func explain_selected() -> void:
	## Open causal debugger for the selected log line (server assembly only).
	if _selected_index < 0 or _selected_index >= visible_lines.size():
		ObserverLog.warn("log_view", "explain_ignored reason_code=no_selection")
		return
	var line: Dictionary = visible_lines[_selected_index]
	var tick := int(line["tick"])
	var sequence := int(line["sequence"])
	var event_id := str(line.get("event_id", ""))
	ObserverLog.info(
		"observer.debugger",
		"why_requested tick=%s sequence=%s event_id=%s" % [tick, sequence, event_id],
	)
	explain_requested.emit(tick, sequence, event_id)


func contains_type(type_name: String) -> bool:
	for line in lines:
		if str(line["type"]) == type_name:
			return true
	return false


func focus_event_ids(event_ids: Array) -> void:
	## Highlight opaque narrative-related event ids already in the loaded window.
	_highlighted_event_ids = {}
	for item in event_ids:
		var event_id := str(item)
		if event_id != "":
			_highlighted_event_ids[event_id] = true
	_render()
	var focused := 0
	if _items != null:
		for index in visible_lines.size():
			var line: Dictionary = visible_lines[index]
			if _highlighted_event_ids.has(str(line.get("event_id", ""))):
				if focused == 0:
					_selected_index = index
					_items.select(index)
					_items.ensure_current_is_visible()
				focused += 1
	ObserverLog.debug(
		"log_view",
		"narrative_event_focus count=%s highlighted=%s" % [
			focused,
			_highlighted_event_ids.size(),
		],
	)


func clear_event_focus() -> void:
	_highlighted_event_ids = {}
	_render()


func line_text(index: int) -> String:
	if index < 0 or index >= visible_lines.size():
		return ""
	return _format(visible_lines[index])


func _set_filter(kind: String, value: String) -> void:
	if kind == "agent":
		_filter_agent = value.strip_edges()
	elif kind == "type":
		_filter_type = value.strip_edges()
	else:
		_filter_location = value.strip_edges()
	_render()
	ObserverLog.debug(
		"log_view",
		"filter_set agent=%s type=%s location=%s shown=%s" % [
			_filter_agent, _filter_type, _filter_location, visible_lines.size(),
		],
	)


func _on_item_clicked(index: int, _at_position: Vector2, _mouse_button_index: int) -> void:
	click_line(index)


func _record(event: Variant) -> Dictionary:
	var type_name := str(event.type)
	var actor_id := "" if event.actor_id == null else str(event.actor_id)
	var target_id := "" if event.target_id == null else str(event.target_id)
	var origin_id := "" if event.origin_location_id == null else str(event.origin_location_id)
	var destination_id := "" if event.destination_location_id == null else str(event.destination_location_id)
	var actor := _agent_label(actor_id)
	var target := _agent_label(target_id)
	var origin := _location_name(origin_id)
	var destination := _location_name(destination_id)
	var subject := target if type_name in BODY_SUBJECTS else actor
	var event_id := ""
	if "event_id" in event:
		event_id = str(event.event_id)
	return {
		"tick": int(event.tick),
		"sequence": int(event.sequence),
		"event_id": event_id,
		"type": type_name,
		"actor": actor,
		"target": target,
		"actor_id": actor_id,
		"target_id": target_id,
		"origin": origin,
		"destination": destination,
		"origin_id": origin_id,
		"destination_id": destination_id,
		"description": _describe(type_name, subject, actor, target, origin, destination),
	}


func _record_from_line(line: Dictionary) -> Dictionary:
	var actor := _agent_label(str(line.get("actor_id", "")))
	var target := _agent_label(str(line.get("target_id", "")))
	var origin := _location_name(str(line.get("origin_id", "")))
	var destination := _location_name(str(line.get("destination_id", "")))
	var type_name := str(line.get("type", ""))
	var subject := target if type_name in BODY_SUBJECTS else actor
	line["actor"] = actor
	line["target"] = target
	line["origin"] = origin
	line["destination"] = destination
	line["description"] = _describe(type_name, subject, actor, target, origin, destination)
	return line


func _describe(
	type_name: String,
	subject: String,
	actor: String,
	target: String,
	origin: String,
	destination: String,
) -> String:
	match type_name:
		"AGENT_MOVED":
			return "%s moved %s -> %s" % [subject, origin, destination]
		"AGENT_SEARCHED":
			return "%s searched %s" % [subject, origin]
		"AGENT_TOOK_ITEM":
			return "%s took" % subject
		"AGENT_DROPPED_ITEM":
			return "%s dropped" % subject
		"AGENT_GAVE_ITEM":
			return "%s gave" % subject
		"AGENT_ATE_ITEM":
			return "%s ate" % subject
		"AGENT_DRANK":
			return "%s drank" % subject
		"AGENT_SLEPT":
			return "%s slept" % subject
		"AGENT_TALKED":
			return "%s talked" % subject
		"AGENT_ASKED":
			return "%s asked" % subject
		"AGENT_TOLD":
			return "%s told" % subject
		"AGENT_HELPED":
			return "%s helped %s" % [actor, target]
		"AGENT_FED":
			return "%s fed %s" % [actor, target]
		"AGENT_TRANSPORTED":
			return "%s transported %s" % [actor, target]
		"AGENT_ATTACKED":
			return "%s attacked %s" % [actor, target]
		"AGENT_FLED":
			return "%s fled" % subject
		"AGENT_WAITED":
			return "%s waited" % subject
		"WEATHER_CHANGED":
			return "weather changed at %s" % (origin if origin != "" else "location")
		"SEASON_CHANGED":
			return "season changed"
		"TEMPERATURE_BAND_CHANGED":
			return "temperature band changed at %s" % (origin if origin != "" else "location")
		"RESOURCE_NODE_DEPLETED":
			return "resource depleted at %s" % (origin if origin != "" else "location")
		"RESOURCE_NODE_RECOVERED":
			return "resource recovered at %s" % (origin if origin != "" else "location")
		"ENVIRONMENTAL_HAZARD_STARTED":
			return "hazard started at %s" % (origin if origin != "" else "location")
		"ENVIRONMENTAL_HAZARD_ENDED":
			return "hazard ended at %s" % (origin if origin != "" else "location")
		"RESOURCE_REGENERATED":
			return "resource regenerated"
		"ARTIFACT_CREATED":
			return "%s created artifact at %s" % [subject, origin if origin != "" else "location"]
		"ARTIFACT_MODIFIED":
			return "%s amended artifact" % subject
		"ARTIFACT_MOVED":
			return "%s moved artifact %s -> %s" % [subject, origin, destination]
		"ARTIFACT_DESTROYED":
			return "%s erased artifact" % subject
		"AGENT_CREATED":
			return "%s created" % subject
		"AGENT_ENTERED_WORLD":
			return "%s entered %s" % [subject, origin if origin != "" else "world"]
		"AGENT_INITIALIZED":
			return "%s initialized" % subject
		"LIFECYCLE_STAGE_CHANGED":
			return "%s lifecycle stage changed" % subject
		"KINSHIP_EDGE_RECORDED":
			return "kinship edge recorded"
		"RESOURCE_HARVESTED":
			return "%s harvested at %s" % [subject, origin if origin != "" else "location"]
		"CRAFT_STARTED":
			return "%s began craft" % subject
		"ITEM_CRAFTED":
			return "%s crafted" % subject
		"STRUCTURE_BUILT":
			return "%s built structure at %s" % [subject, origin if origin != "" else "location"]
		"STRUCTURE_REPAIRED":
			return "%s repaired structure" % subject
		"ITEM_STORED":
			return "%s stored item" % subject
		"NEEDS_APPLIED":
			return "%s needs" % subject
		"EXPOSURE_APPLIED":
			return "%s exposure" % subject
		"AGENT_DIED":
			return "%s died" % subject
		_:
			return type_name


func _agent_label(entity_id: String) -> String:
	if entity_id == "":
		return ""
	return str(_agent_names.get(entity_id, entity_id))


func _location_name(location_id: String) -> String:
	if location_id == "":
		return location_id
	return str(_location_names.get(location_id, location_id))


func _matches(line: Dictionary) -> bool:
	if _filter_type != "" and str(line["type"]) != _filter_type:
		return false
	if _filter_agent != "":
		var needle := _filter_agent.to_lower()
		var hay := "%s %s %s %s" % [line["actor"], line["target"], line["actor_id"], line["target_id"]]
		if needle not in hay.to_lower():
			return false
	if _filter_location != "":
		var place := _filter_location.to_lower()
		var where := "%s %s %s %s" % [
			line["origin"], line["destination"], line["origin_id"], line["destination_id"],
		]
		if place not in where.to_lower():
			return false
	return true


func _sort_lines() -> void:
	lines.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		if int(left["tick"]) == int(right["tick"]):
			return int(left["sequence"]) < int(right["sequence"])
		return int(left["tick"]) < int(right["tick"])
	)


func _render() -> void:
	visible_lines = []
	for line in lines:
		if _matches(line):
			visible_lines.append(line)
	if _items == null:
		return
	_items.clear()
	for line in visible_lines:
		_items.add_item(_format(line))


func _focus(event_tick: int, event_sequence: int) -> void:
	if _items == null:
		return
	for index in visible_lines.size():
		var line: Dictionary = visible_lines[index]
		if int(line["tick"]) == event_tick and int(line["sequence"]) == event_sequence:
			_selected_index = index
			_items.select(index)
			_items.ensure_current_is_visible()
			return


func _format(line: Dictionary) -> String:
	var prefix := ""
	if _highlighted_event_ids.has(str(line.get("event_id", ""))):
		prefix = "* "
	return "%s%s:%s %s %s %s %s" % [
		prefix,
		line["tick"],
		line["sequence"],
		line["type"],
		line["actor"],
		line["target"],
		line["description"],
	]
