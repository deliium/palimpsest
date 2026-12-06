extends Node2D

const ObserverLog := preload("res://scripts/log.gd")
const Slots := preload("res://scripts/protocol/slots.gd")
const Scale := preload("res://scripts/presentation/scale.gd")
const Identity := preload("res://scripts/presentation/identity.gd")
const TokenScene := preload("res://scenes/layers/agent_token.tscn")
const MotionPath := preload("res://scripts/view/motion_path.gd")
const RenderLod := preload("res://scripts/presentation/render_lod.gd")

const PLAN_SLICE_ROWS := 256
const PLAN_SLICE_MSEC := 3

signal agent_selected(entity_id: String)
signal selection_cleared

var selected_entity_id := ""
var _tokens := {}
var _motions := 0
var _world: Variant = null
var _centers := {}
var _detail := "full"
var _positions: Dictionary = {}
var _clusters: Array = []
var _zoom := 1.0
var _viewport_size := Vector2(1280, 800)
var _plan_mode := "near"
var _pinned_ids: Array = []
var _activity: Dictionary = {}
var _build_active := false
var _build_generation := 0
var _build_agents: Array = []
var _build_agents_by_id := {}
var _build_grouped := {}
var _build_bucket_keys: Array = []
var _build_points := {}
var _build_cursor := 0
var _build_bucket_cursor := 0
var _build_bucket_agent_cursor := 0
var _build_phase := "rows"


func _ready() -> void:
	set_process(false)
	ObserverLog.debug("view", "scene_ready layer=%s" % name)


func show_world(world: Variant, zone_centers: Dictionary = {}, activity: Dictionary = {}) -> void:
	_world = world
	_centers = zone_centers
	_activity = activity
	_rebuild()


func _cancel_build() -> void:
	_build_generation += 1
	_build_active = false
	_build_agents = []
	_build_agents_by_id = {}
	_build_grouped = {}
	_build_bucket_keys = []
	_build_points = {}
	_build_cursor = 0
	_build_bucket_cursor = 0
	_build_bucket_agent_cursor = 0
	_build_phase = "rows"
	set_process(false)
	visible = true


func _rebuild() -> void:
	_cancel_build()
	for child in get_children():
		child.queue_free()
	_tokens = {}
	_motions = 0
	_positions = {}
	_clusters = []
	if _world == null:
		queue_redraw()
		return
	_build_agents = _world.agents
	_build_active = true
	_build_generation += 1
	# Hide stale tokens/clusters while the new presentation plan is assembled.
	visible = false
	set_process(true)
	if _build_agents.size() <= PLAN_SLICE_ROWS:
		_step_build(true)


func _process(_delta: float) -> void:
	_step_build(false)


func _step_build(force_sync: bool) -> void:
	if not _build_active:
		set_process(false)
		return
	var started := Time.get_ticks_msec()
	var processed := 0
	while _build_active:
		if _build_phase == "rows":
			while (
				_build_cursor < _build_agents.size()
				and (force_sync or (processed < PLAN_SLICE_ROWS and Time.get_ticks_msec() - started < PLAN_SLICE_MSEC))
			):
				var agent = _build_agents[_build_cursor]
				var location_id := str(agent.location_id)
				var bucket: Array = _build_grouped.get(location_id, [])
				bucket.append(agent)
				_build_grouped[location_id] = bucket
				_build_agents_by_id[str(agent.entity_id)] = agent
				_build_cursor += 1
				processed += 1
			if _build_cursor < _build_agents.size():
				return
			_build_bucket_keys = _build_grouped.keys()
			_build_bucket_keys.sort()
			_build_bucket_cursor = 0
			_build_bucket_agent_cursor = 0
			_build_phase = "points"
			continue
		if _build_phase == "points":
			while (
				_build_bucket_cursor < _build_bucket_keys.size()
				and (force_sync or (processed < PLAN_SLICE_ROWS and Time.get_ticks_msec() - started < PLAN_SLICE_MSEC))
			):
				var key := str(_build_bucket_keys[_build_bucket_cursor])
				var bucket: Array = _build_grouped[key]
				if _build_bucket_agent_cursor == 0:
					bucket.sort_custom(func(left, right) -> bool: return str(left.entity_id) < str(right.entity_id))
				var location = _location(key)
				var bounds = null if location == null or location.presentation == null else location.presentation.visual_bounds
				while (
					_build_bucket_agent_cursor < bucket.size()
					and (force_sync or (processed < PLAN_SLICE_ROWS and Time.get_ticks_msec() - started < PLAN_SLICE_MSEC))
				):
					var agent = bucket[_build_bucket_agent_cursor]
					var placed: Dictionary = Slots.display_position(agent.presentation_slot, bounds, _build_bucket_agent_cursor)
					_build_points[str(agent.entity_id)] = Scale.to_pixels(float(placed["x"]), float(placed["y"]))
					_build_bucket_agent_cursor += 1
					processed += 1
				if _build_bucket_agent_cursor >= bucket.size():
					_build_bucket_cursor += 1
					_build_bucket_agent_cursor = 0
			if _build_bucket_cursor < _build_bucket_keys.size():
				return
			_build_phase = "finish"
			continue
		_finish_build()
		return


func _finish_build() -> void:
	var generation := _build_generation
	_positions = _build_points.duplicate()
	var pinned: Array = []
	if selected_entity_id != "":
		pinned.append(selected_entity_id)
	pinned.append_array(_pinned_ids)
	var plan: Dictionary = RenderLod.plan(
		_build_agents,
		_build_points,
		_zoom,
		_detail,
		pinned,
		_viewport_size,
		_plan_mode,
	)
	_plan_mode = str(plan.get("mode", "near"))
	_clusters = plan.get("clusters", [])
	for entity_id in plan.get("individual_ids", []):
		if generation != _build_generation or not _build_active:
			return
		var agent = _build_agents_by_id.get(str(entity_id), null)
		if agent == null:
			continue
		var point: Vector2 = _build_points[str(entity_id)]
		_positions[str(entity_id)] = point
		var token = TokenScene.instantiate()
		token.position = point
		token.setup(agent, Identity.label_for(agent))
		token.set_activity(str(_activity.get(str(entity_id), "")))
		if agent.journey != null:
			token.set_activity("Travel: %s (at origin)" % str(agent.journey.phase))
		add_child(token)
		_tokens[str(entity_id)] = token
	_apply_label_detail()
	queue_redraw()
	visible = true
	_build_active = false
	set_process(false)
	ObserverLog.debug(
		"agents",
		"tokens_built agent_count=%s rendered=%s clusters=%s mode=%s" % [
			_build_agents.size(), _tokens.size(), _clusters.size(), _plan_mode,
		],
	)
	call_deferred("_log_acceptance_tokens")


func set_camera_zoom(zoom: float, viewport_size: Vector2 = Vector2.ZERO) -> void:
	if viewport_size.x > 0.0 and viewport_size.y > 0.0:
		_viewport_size = viewport_size
	_zoom = zoom
	if _world == null:
		return
	var rebuild := false
	if _detail == "aggregate":
		rebuild = _plan_mode != "aggregate"
	elif _plan_mode == "aggregate":
		rebuild = zoom >= 0.80
	elif zoom <= 0.65:
		rebuild = true
	if rebuild:
		_rebuild()


func set_pinned_ids(ids: Array) -> void:
	if ids == _pinned_ids:
		return
	_pinned_ids = ids.duplicate()
	if _world != null:
		_rebuild()


func _draw() -> void:
	var font := ThemeDB.fallback_font
	for cluster in _clusters:
		var point: Vector2 = cluster.get("point", Vector2.ZERO)
		var count := int(cluster.get("count", 0))
		var radius := clampf(6.0 + log(1.0 + float(count)) * 3.0, 7.0, 22.0)
		draw_circle(point, radius, Color(0.32, 0.52, 0.58, 0.78))
		draw_arc(point, radius, 0.0, TAU, 20, Color(0.72, 0.86, 0.9), 1.2)
		draw_string(
			font, point + Vector2(-12, 4), str(count),
			HORIZONTAL_ALIGNMENT_LEFT, 24, 11, Color(0.94, 0.96, 0.94)
		)


func _display_point(agent: Variant) -> Vector2:
	var location = _location(str(agent.location_id))
	var bounds = null if location == null or location.presentation == null else location.presentation.visual_bounds
	var index := int(agent.presentation_slot) if agent.presentation_slot != null else 0
	var placed: Dictionary = Slots.display_position(agent.presentation_slot, bounds, index)
	return Scale.to_pixels(float(placed["x"]), float(placed["y"]))


func _agent_by_id(entity_id: String) -> Variant:
	if _world == null:
		return null
	for agent in _world.agents:
		if str(agent.entity_id) == entity_id:
			return agent
	return null


func _log_acceptance_tokens() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	await get_tree().process_frame
	var index := 0
	for token_key in _tokens.keys():
		var token = _tokens[token_key]
		if token == null or not token.is_inside_tree():
			continue
		var center: Vector2 = get_global_transform_with_canvas() * token.position
		ObserverLog.debug(
			"acceptance",
			"control id=agent_token_%d x=%s y=%s w=0 h=0" % [
				index,
				center.x,
				center.y,
			],
		)
		index += 1


func set_presentation_detail(lod: String) -> void:
	if lod == _detail:
		return
	_detail = lod
	if _world != null:
		_rebuild()
	else:
		_apply_label_detail()
	ObserverLog.debug("agents", "label_detail lod=%s" % _detail)


func _apply_label_detail() -> void:
	var show_individual := _detail != "aggregate"
	var budget := RenderLod.label_budget(_plan_mode, _tokens.size())
	var shown := 0
	var keys: Array = _tokens.keys()
	keys.sort()
	for token_id in keys:
		var token = _tokens[token_id]
		var selected := str(token_id) == selected_entity_id
		var visible := selected or (show_individual and shown < budget)
		if token.has_method("set_label_visible"):
			token.set_label_visible(visible)
		if visible:
			shown += 1


func active_motions() -> int:
	return _motions


func clear_motions() -> void:
	for entity_id in _tokens.keys():
		var token = _tokens[entity_id]
		if token.has_meta("motion"):
			var motion: Tween = token.get_meta("motion")
			if motion != null and motion.is_valid():
				motion.kill()
	_motions = 0


func clear_tokens() -> void:
	_cancel_build()
	clear_motions()
	for child in get_children():
		child.queue_free()
	_tokens = {}
	_positions = {}
	_clusters = []
	_world = null
	_centers = {}
	queue_redraw()
	if selected_entity_id != "":
		selected_entity_id = ""
		selection_cleared.emit()
	ObserverLog.debug("agents", "tokens_cleared")


func capture_positions() -> Dictionary:
	return _positions.duplicate()


func restore_position(entity_id: String, point: Vector2) -> void:
	_positions[entity_id] = point
	if _tokens.has(entity_id):
		_tokens[entity_id].position = point


static func selection_for(selected_id: String, agents: Array) -> Dictionary:
	for agent in agents:
		if str(agent.entity_id) == selected_id:
			return {"keep": true, "dead": str(agent.life_status) == "dead"}
	return {"keep": false, "dead": false}


func has_token(entity_id: String) -> bool:
	return _tokens.has(entity_id)


func token_position(entity_id: String) -> Variant:
	if entity_id.is_empty() or not _positions.has(entity_id):
		return null
	return _positions[entity_id]


func highlight(entity_id: String) -> bool:
	selected_entity_id = entity_id
	var found := _positions.has(entity_id)
	for token_id in _tokens.keys():
		var selected := str(token_id) == entity_id
		_tokens[token_id].set_selected(selected)
	if not found:
		selected_entity_id = ""
	_apply_label_detail()
	return found


func selected_position() -> Variant:
	if selected_entity_id == "" or not _positions.has(selected_entity_id):
		return null
	return _positions[selected_entity_id]


func apply_demographic_badges(rows_by_entity: Dictionary) -> void:
	for entity_id in _tokens.keys():
		var token = _tokens[entity_id]
		if rows_by_entity.has(str(entity_id)):
			token.set_demographic_badge(str(rows_by_entity[str(entity_id)]))
		else:
			token.set_demographic_badge("")


func clear_demographic_badges() -> void:
	for entity_id in _tokens.keys():
		_tokens[entity_id].set_demographic_badge("")


func set_activity(entity_id: String, text: String) -> void:
	if _tokens.has(entity_id):
		_tokens[entity_id].set_activity(text)


func set_dead(entity_id: String) -> void:
	if _tokens.has(entity_id):
		_tokens[entity_id].set_dead(true)


func move_token(entity_id: String, destination: Vector2, duration: float, skip: bool, speed: float, origin: String, dest_id: String, path: PackedVector2Array = PackedVector2Array()) -> void:
	_positions[entity_id] = destination
	if not _tokens.has(entity_id):
		return
	var token = _tokens[entity_id]
	if token.has_meta("motion"):
		var previous: Tween = token.get_meta("motion")
		if previous != null and previous.is_valid():
			previous.kill()
		_motions = maxi(_motions - 1, 0)
	if skip:
		token.position = destination
		ObserverLog.debug(
			"motion",
			"move_snapped entity_id=%s reason_code=playback_speed" % entity_id,
		)
		return
	var points: PackedVector2Array = path
	if points.size() < 2:
		points = MotionPath.straight(token.position, destination)
	var path_kind := "direct"
	if points.size() > 2:
		path_kind = "connection"
	_motions += 1
	ObserverLog.debug(
		"motion",
		"move_started entity_id=%s origin=%s destination=%s speed=%s" % [entity_id, origin, dest_id, speed],
	)
	ObserverLog.debug("motion", "move_path entity_id=%s path_kind=%s" % [entity_id, path_kind])
	token.set_meta("path", points)
	var tween := create_tween()
	token.set_meta("motion", tween)
	tween.tween_method(
		func(weight: float) -> void:
			var captured: PackedVector2Array = token.get_meta("path")
			token.position = MotionPath.sample(captured, weight),
		0.0,
		1.0,
		duration,
	)
	tween.finished.connect(func() -> void:
		_motions = maxi(_motions - 1, 0)
	)


func slot_for(entity_id: String) -> Vector2:
	if _positions.has(entity_id):
		return _positions[entity_id]
	if _world == null:
		return Vector2.ZERO
	var agent = _agent_by_id(entity_id)
	if agent == null:
		var fallback: Variant = token_position(entity_id)
		return Vector2.ZERO if fallback == null else fallback
	var occupants: Array = []
	for candidate in _world.agents:
		if str(candidate.location_id) == str(agent.location_id):
			occupants.append(candidate)
	occupants.sort_custom(func(left, right) -> bool: return str(left.entity_id) < str(right.entity_id))
	var index := 0
	for offset in occupants.size():
		if str(occupants[offset].entity_id) == entity_id:
			index = offset
			break
	var location = _location(str(agent.location_id))
	var bounds = null if location == null or location.presentation == null else location.presentation.visual_bounds
	var placed: Dictionary = Slots.display_position(agent.presentation_slot, bounds, index)
	return Scale.to_pixels(float(placed["x"]), float(placed["y"]))


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventMouseButton):
		return
	var mouse := event as InputEventMouseButton
	if not mouse.pressed or mouse.button_index != MOUSE_BUTTON_LEFT:
		return
	var world_position := get_global_mouse_position()
	for entity_id in _tokens.keys():
		var token = _tokens[entity_id]
		if token.global_position.distance_to(world_position) <= 16.0:
			selected_entity_id = str(entity_id)
			ObserverLog.debug("agents", "selected entity_id=%s" % selected_entity_id)
			agent_selected.emit(selected_entity_id)
			get_viewport().set_input_as_handled()
			return
	if selected_entity_id != "":
		selected_entity_id = ""
		selection_cleared.emit()


func _location(location_id: String) -> Variant:
	if _world == null:
		return null
	for location in _world.locations:
		if str(location.location_id) == location_id:
			return location
	return null
