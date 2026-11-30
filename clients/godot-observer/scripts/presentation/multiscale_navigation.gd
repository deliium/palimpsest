extends RefCounted
class_name MultiscaleNavigation

## Presentation-only lens and scope model for the five researcher views.
##
## This model never reads a server aggregate, never seeks, and never mutates the
## accepted frame. It resolves the current frame into one typed scope per lens
## and keeps preferred IDs so a run/source replacement can clear them explicitly.
## It is intentionally log-free: main.gd owns the bounded debug trace.

const LENSES: Array[String] = ["agent", "location", "settlement", "region", "world"]
const DEFAULT_LENS := "location"
const UNASSIGNED := "__unassigned__"
const MAX_CHOICES := 200

var lens := DEFAULT_LENS
var entity_id := ""
var location_id := ""
var settlement_candidate_id := ""
var region_id: Variant = null

var _region_explicit := false


func set_lens(value: String) -> bool:
	if value not in LENSES:
		return false
	lens = value
	return true


func reset_selections() -> void:
	entity_id = ""
	location_id = ""
	settlement_candidate_id = ""
	region_id = null
	_region_explicit = false


func select_entity(value: String, frame_world: Variant = null) -> void:
	entity_id = value
	settlement_candidate_id = ""
	if value.is_empty():
		return
	var agent: Variant = _agent(frame_world, value)
	if agent == null:
		return
	location_id = str(_field(agent, "location_id", ""))
	_drop_inconsistent_region(frame_world, location_id)


func select_location(value: String, frame_world: Variant = null) -> void:
	location_id = value
	settlement_candidate_id = ""
	if entity_id != "":
		var agent: Variant = _agent(frame_world, entity_id)
		if agent != null and str(_field(agent, "location_id", "")) != value:
			entity_id = ""
	if value.is_empty():
		return
	_drop_inconsistent_region(frame_world, value)


func select_region(value: Variant, _frame_world: Variant = null) -> void:
	region_id = value
	_region_explicit = true
	settlement_candidate_id = ""
	location_id = ""
	entity_id = ""


func select_world() -> void:
	settlement_candidate_id = ""


func select_settlement_candidate(value: String) -> void:
	settlement_candidate_id = value


func resolve(frame_world: Variant, settlement_rows: Variant = []) -> Dictionary:
	var world: Variant = frame_world
	var locations := _location_map(world)
	var agents := _agent_map(world)
	var regions := _region_map(locations)
	var rows := _rows(settlement_rows)

	var chosen_agent: Variant = null
	if entity_id != "":
		chosen_agent = agents.get(entity_id, null)

	var chosen_location_id := ""
	if chosen_agent != null:
		chosen_location_id = str(_field(chosen_agent, "location_id", ""))
	if (
		(chosen_location_id == "" or not locations.has(chosen_location_id))
		and location_id != ""
		and locations.has(location_id)
	):
		chosen_location_id = location_id
	if chosen_location_id != "" and not locations.has(chosen_location_id):
		chosen_location_id = ""

	var location_region: Variant = null
	if chosen_location_id != "":
		location_region = _location_region_key(locations[chosen_location_id])

	if lens == "world":
		return _resolve_world(world, locations)
	if lens == "agent":
		return _resolve_agent(world, locations, regions, agents, chosen_agent, chosen_location_id, location_region)
	if lens == "location":
		return _resolve_location(locations, regions, chosen_location_id, location_region)
	if lens == "settlement":
		return _resolve_settlement(locations, regions, rows, chosen_location_id, location_region)
	return _resolve_region(locations, regions, chosen_location_id, location_region)


func _resolve_world(world: Variant, locations: Dictionary) -> Dictionary:
	if world == null or locations.is_empty():
		return _result(
			"world",
			"",
			"World",
			{"has_scope": false, "needs_chooser": false, "availability": "empty", "reason_code": "missing_world"},
			{},
			[],
			{},
			"",
			false,
		)
	var world_id := str(_field(world, "world_id", "world"))
	if world_id.is_empty():
		world_id = "world"
	var anchors := {
		"world_id": world_id,
		"entity_id": "",
		"agent_id": "",
		"location_id": "",
		"settlement_candidate_id": "",
		"region_id": null,
	}
	return _result(
		"world",
		world_id,
		"World",
		{"has_scope": true, "needs_chooser": false, "availability": "available", "reason_code": ""},
		anchors,
		[_crumb("world", world_id, "World")],
		_empty_chooser(),
		"",
		false,
	)


func _resolve_agent(
	world: Variant,
	locations: Dictionary,
	regions: Dictionary,
	agents: Dictionary,
	chosen_agent: Variant,
	chosen_location_id: String,
	location_region: Variant,
) -> Dictionary:
	if chosen_agent == null:
		var items := _agent_choices(agents, locations, chosen_location_id)
		var anchors := _anchors("", "", chosen_location_id, "", location_region)
		return _result(
			"agent",
			"",
			"Agent view",
			{
				"has_scope": false,
				"needs_chooser": true,
				"availability": "available" if not items.is_empty() else "empty",
				"reason_code": "" if not items.is_empty() else "no_agents",
			},
			anchors,
			_breadcrumbs(locations, regions, chosen_location_id, "", "", "location"),
			_chooser(items),
			"",
			false,
		)
	var scope_id := str(_field(chosen_agent, "entity_id", entity_id))
	var agent_id := _nullable_text(_field(chosen_agent, "agent_id", null))
	var label := agent_id if agent_id != "" else scope_id
	if label.is_empty():
		label = "Agent"
	var anchors := _anchors(scope_id, agent_id, chosen_location_id, "", location_region)
	return _result(
		"agent",
		scope_id,
		label,
		{"has_scope": true, "needs_chooser": false, "availability": "available", "reason_code": ""},
		anchors,
		_breadcrumbs(locations, regions, chosen_location_id, "", scope_id, "agent"),
		_empty_chooser(),
		"",
		true,
	)


func _resolve_location(
	locations: Dictionary,
	regions: Dictionary,
	chosen_location_id: String,
	location_region: Variant,
) -> Dictionary:
	if chosen_location_id == "" or not locations.has(chosen_location_id):
		var items := _location_choices(locations)
		return _result(
			"location",
			"",
			"Location view",
			{
				"has_scope": false,
				"needs_chooser": true,
				"availability": "available" if not items.is_empty() else "empty",
				"reason_code": "" if not items.is_empty() else "no_locations",
			},
			_anchors("", "", "", "", null),
			_breadcrumbs(locations, regions, "", "", "", "world"),
			_chooser(items),
			"",
			false,
		)
	var label := _location_label(locations[chosen_location_id])
	var anchors := _anchors("", "", chosen_location_id, "", location_region)
	return _result(
		"location",
		chosen_location_id,
		label,
		{"has_scope": true, "needs_chooser": false, "availability": "available", "reason_code": ""},
		anchors,
		_breadcrumbs(locations, regions, chosen_location_id, "", "", "location"),
		_empty_chooser(),
		"",
		false,
	)


func _resolve_settlement(
	locations: Dictionary,
	regions: Dictionary,
	rows: Array,
	chosen_location_id: String,
	location_region: Variant,
) -> Dictionary:
	if chosen_location_id == "" or not locations.has(chosen_location_id):
		var items := _location_choices(locations)
		return _result(
			"settlement",
			"",
			"Settlement view",
			{
				"has_scope": false,
				"needs_chooser": true,
				"availability": "available" if not items.is_empty() else "empty",
				"reason_code": "" if not items.is_empty() else "no_locations",
			},
			_anchors("", "", "", "", null),
			_breadcrumbs(locations, regions, "", "", "", "world"),
			_chooser(items),
			"",
			false,
		)
	var candidates := _candidates_at(rows, chosen_location_id)
	var chosen := _preferred_candidate(candidates)
	var location_label := _location_label(locations[chosen_location_id])
	if chosen == "":
		var availability := "unavailable"
		var reason := "candidate_unavailable"
		if candidates.size() > 1:
			reason = "candidate_ambiguous"
		var anchors := _anchors("", "", chosen_location_id, "", location_region)
		var chooser := _empty_chooser()
		if candidates.size() > 1:
			chooser = _chooser(_candidate_choices(candidates))
		return _result(
			"settlement",
			"",
			"Settlement view · Location context",
			{"has_scope": false, "needs_chooser": candidates.size() > 1, "availability": availability, "reason_code": reason},
			anchors,
			_breadcrumbs(locations, regions, chosen_location_id, "", "", "location"),
			chooser,
			"",
			false,
		)
	var anchors := _anchors("", "", chosen_location_id, chosen, location_region)
	return _result(
		"settlement",
		chosen,
		"%s · %s" % [location_label, chosen],
		{"has_scope": true, "needs_chooser": false, "availability": "available", "reason_code": ""},
		anchors,
		_breadcrumbs(locations, regions, chosen_location_id, chosen, "", "settlement"),
		_empty_chooser(),
		"analytical",
		false,
	)


func _resolve_region(
	locations: Dictionary,
	regions: Dictionary,
	chosen_location_id: String,
	location_region: Variant,
) -> Dictionary:
	if locations.is_empty():
		return _result(
			"region",
			"",
			"Region view",
			{"has_scope": false, "needs_chooser": false, "availability": "empty", "reason_code": "no_locations"},
			_anchors("", "", "", "", null),
			[],
			_empty_chooser(),
			"",
			false,
		)
	var key: Variant = null
	if _region_explicit:
		var explicit_key: Variant = UNASSIGNED if region_id == null or str(region_id) == "" else str(region_id)
		if regions.has(explicit_key):
			key = explicit_key
	if key == null and location_region != null:
		key = location_region
	if key == null:
		var items := _region_choices(regions)
		return _result(
			"region",
			"",
			"Region view",
			{
				"has_scope": false,
				"needs_chooser": true,
				"availability": "available",
				"reason_code": "",
			},
			_anchors("", "", "", "", null),
			_breadcrumbs(locations, regions, "", "", "", "world"),
			_chooser(items),
			"",
			false,
		)
	var region: Dictionary = regions.get(key, _empty_region(key))
	var scope_id := str(region.get("region_id", UNASSIGNED)) if key != UNASSIGNED else UNASSIGNED
	var label := str(region.get("label", "Unassigned"))
	var anchors := _anchors("", "", "", "", null if key == UNASSIGNED else scope_id)
	var crumbs: Array = []
	if not locations.is_empty():
		crumbs.append(_crumb("world", "world", "World"))
	crumbs.append(_crumb("region", scope_id, label))
	return _result(
		"region",
		scope_id,
		label,
		{"has_scope": true, "needs_chooser": false, "availability": "available", "reason_code": ""},
		anchors,
		crumbs,
		_empty_chooser(),
		"",
		false,
	)


func _result(
	scope_kind: String,
	scope_id: String,
	label: String,
	state: Dictionary,
	anchors: Dictionary,
	breadcrumbs: Array,
	chooser: Dictionary,
	candidate_badge: String,
	draw_entity: bool,
) -> Dictionary:
	return {
		"lens": lens,
		"scope_kind": scope_kind,
		"scope_id": scope_id,
		"label": label,
		"has_scope": bool(state.get("has_scope", false)),
		"needs_chooser": bool(state.get("needs_chooser", false)),
		"availability": str(state.get("availability", "available")),
		"reason_code": str(state.get("reason_code", "")),
		"anchors": anchors.duplicate(true),
		"breadcrumbs": breadcrumbs.duplicate(true),
		"chooser": chooser.duplicate(true),
		"candidate_badge": candidate_badge,
		"draw_entity": draw_entity,
	}


func _anchors(
	entity: String,
	agent: String,
	location: String,
	candidate: String,
	region: Variant,
) -> Dictionary:
	return {
		"entity_id": entity,
		"agent_id": agent,
		"location_id": location,
		"settlement_candidate_id": candidate,
		"region_id": region,
	}


func _breadcrumbs(
	locations: Dictionary,
	regions: Dictionary,
	location: String,
	candidate: String,
	entity: String,
	level: String,
) -> Array:
	var levels := ["world", "region", "location", "settlement", "agent"]
	var stop := levels.find(level)
	if stop < 0:
		stop = 0
	var crumbs: Array = []
	if not locations.is_empty():
		crumbs.append(_crumb("world", "world", "World"))
	if stop >= 1:
		var key: Variant = null
		if location != "" and locations.has(location):
			key = _location_region_key(locations[location])
		if key != null:
			var region: Dictionary = regions.get(key, _empty_region(key))
			var scope_id := UNASSIGNED if key == UNASSIGNED else str(region.get("region_id", UNASSIGNED))
			crumbs.append(_crumb("region", scope_id, str(region.get("label", "Unassigned"))))
			stop = maxi(stop, 1)
	if stop >= 2 and location != "" and locations.has(location):
		crumbs.append(_crumb("location", location, _location_label(locations[location])))
	if stop >= 3 and candidate != "":
		crumbs.append(_crumb("settlement", candidate, "Settlement · %s" % candidate))
	if stop >= 4 and entity != "":
		crumbs.append(_crumb("agent", entity, entity))
	return crumbs


func _crumb(kind: String, scope_id: String, label: String) -> Dictionary:
	return {"lens": kind, "scope_id": scope_id, "label": label}


func _empty_chooser() -> Dictionary:
	return {"available": false, "items": [], "truncated": false, "count": 0}


func _chooser(items: Array) -> Dictionary:
	var total := items.size()
	var bounded := items.slice(0, MAX_CHOICES)
	return {
		"available": not bounded.is_empty(),
		"items": bounded,
		"truncated": total > bounded.size(),
		"count": total,
	}


func _location_map(world: Variant) -> Dictionary:
	var result := {}
	for location in _array(_field(world, "locations", [])):
		var location_key := str(_field(location, "location_id", ""))
		if location_key != "":
			result[location_key] = location
	return result


func _agent_map(world: Variant) -> Dictionary:
	var result := {}
	for agent in _array(_field(world, "agents", [])):
		var entity_key := str(_field(agent, "entity_id", ""))
		if entity_key != "":
			result[entity_key] = agent
	return result


func _region_map(locations: Dictionary) -> Dictionary:
	var result := {}
	var keys: Array = locations.keys()
	keys.sort()
	for location_key in keys:
		var region_key: Variant = _location_region_key(locations[location_key])
		if region_key == null:
			continue
		if not result.has(region_key):
			var label := "Unassigned"
			if region_key != UNASSIGNED:
				label = str(_field(locations[location_key], "region_label", ""))
				if label.is_empty():
					label = str(region_key)
			result[region_key] = {
				"region_id": null if region_key == UNASSIGNED else str(region_key),
				"label": label,
				"location_ids": [],
			}
		result[region_key]["location_ids"].append(str(location_key))
	return result


func _empty_region(key: Variant) -> Dictionary:
	return {
		"region_id": null if key == UNASSIGNED else str(key),
		"label": "Unassigned" if key == UNASSIGNED else str(key),
		"location_ids": [],
	}


func _location_region_key(location: Variant) -> Variant:
	if location == null:
		return null
	var value: Variant = _field(location, "region_id", null)
	if value == null:
		return UNASSIGNED
	var text := str(value)
	return UNASSIGNED if text.is_empty() else text


func _region_key(value: Variant) -> Variant:
	if value == null:
		return null
	var text := str(value)
	return UNASSIGNED if text.is_empty() else text


func _region_exists(regions: Dictionary, value: Variant) -> bool:
	var key: Variant = _region_key(value)
	return key != null and regions.has(key)


func _location_label(location: Variant) -> String:
	var label := str(_field(location, "display_name", ""))
	if label.is_empty():
		label = str(_field(location, "name", ""))
	if label.is_empty():
		label = str(_field(location, "location_id", "Location"))
	return label


func _agent(frame_world: Variant, value: String) -> Variant:
	if frame_world == null or value.is_empty():
		return null
	for agent in _array(_field(frame_world, "agents", [])):
		if str(_field(agent, "entity_id", "")) == value:
			return agent
	return null


func _agent_choices(agents: Dictionary, locations: Dictionary, location_id: String) -> Array:
	var items: Array = []
	var keys: Array = agents.keys()
	keys.sort()
	for key in keys:
		var agent: Variant = agents[key]
		if location_id != "" and str(_field(agent, "location_id", "")) != location_id:
			continue
		var label := _nullable_text(_field(agent, "agent_id", null))
		if label.is_empty():
			label = str(key)
		var location_label := ""
		if locations.has(str(_field(agent, "location_id", ""))):
			location_label = _location_label(locations[str(_field(agent, "location_id", ""))])
		if location_label != "":
			label = "%s · %s" % [label, location_label]
		items.append({"kind": "agent", "id": str(key), "label": label})
	return items


func _location_choices(locations: Dictionary) -> Array:
	var items: Array = []
	var keys: Array = locations.keys()
	keys.sort()
	for key in keys:
		items.append({"kind": "location", "id": str(key), "label": _location_label(locations[key])})
	return items


func _region_choices(regions: Dictionary) -> Array:
	var items: Array = []
	var keys: Array = regions.keys()
	keys.sort()
	for key in keys:
		var region: Dictionary = regions[key]
		var scope_id := UNASSIGNED if key == UNASSIGNED else str(region.get("region_id", UNASSIGNED))
		items.append({"kind": "region", "id": scope_id, "label": str(region.get("label", "Unassigned"))})
	return items


func _rows(value: Variant) -> Array:
	if value == null or typeof(value) != TYPE_ARRAY:
		return []
	return value


func _candidates_at(rows: Array, location_id: String) -> Array:
	var result: Array = []
	for row in rows:
		var row_location := str(_field(row, "location_id", ""))
		var candidate := str(_field(row, "candidate_id", ""))
		if candidate.is_empty() or row_location != location_id:
			continue
		result.append({"candidate_id": candidate, "location_id": row_location})
	return result


func _preferred_candidate(candidates: Array) -> String:
	if candidates.is_empty():
		return ""
	if settlement_candidate_id != "":
		for candidate in candidates:
			if str(candidate.get("candidate_id", "")) == settlement_candidate_id:
				return settlement_candidate_id
	if candidates.size() == 1:
		return str(candidates[0].get("candidate_id", ""))
	return ""


func _candidate_choices(candidates: Array) -> Array:
	var items: Array = []
	for candidate in candidates:
		items.append({
			"kind": "settlement",
			"id": str(candidate.get("candidate_id", "")),
			"label": str(candidate.get("candidate_id", "")),
		})
	items.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return str(left["label"]) < str(right["label"])
	)
	return items


func _drop_inconsistent_region(frame_world: Variant, location: String) -> void:
	if not _region_explicit or frame_world == null or location.is_empty():
		return
	var locations := _location_map(frame_world)
	if not locations.has(location):
		return
	if _location_region_key(locations[location]) != _region_key(region_id):
		region_id = null
		_region_explicit = false


func _field(source: Variant, key: String, fallback: Variant = null) -> Variant:
	if source == null:
		return fallback
	if typeof(source) == TYPE_DICTIONARY:
		return source.get(key, fallback)
	if source is Object:
		var value: Variant = source.get(key)
		return fallback if value == null else value
	return fallback


func _array(value: Variant) -> Array:
	if value == null or typeof(value) != TYPE_ARRAY:
		return []
	return value


func _nullable_text(value: Variant) -> String:
	if value == null:
		return ""
	return str(value)
