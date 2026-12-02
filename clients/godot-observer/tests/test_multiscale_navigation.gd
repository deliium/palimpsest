extends RefCounted

## Presentation-only multiscale navigation contract.
##
## Lenses resolve against the displayed frame, never against server aggregates.
## Camera math, interruption and the scale bar stay independent of playback and
## of the existing population-profile / rendering-LOD contract.

const Navigation := preload("res://scripts/presentation/multiscale_navigation.gd")
const CameraRig := preload("res://scripts/view/camera_rig.gd")
const MultiscalePanel := preload("res://scripts/ui/multiscale_panel.gd")
const Protocol := preload("res://scripts/protocol/models.gd")
const SessionScript := preload("res://scripts/net/session.gd")
const Log := preload("res://scripts/log.gd")

const UNASSIGNED := "__unassigned__"


func run() -> Array:
	var failures: Array = []
	_lens_contract(failures)
	_scope_resolution(failures)
	_candidate_resolution(failures)
	_stale_and_round_trip(failures)
	_camera_transition(failures)
	_camera_targets(failures)
	_panel_intents(failures)
	_session_untouched(failures)
	_composition_lifecycle(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _world() -> Dictionary:
	return {
		"world_id": "world-1",
		"tick": 12,
		"revision": 3,
		"locations": [
			{
				"location_id": "loc-a",
				"name": "Alpha",
				"display_name": "Alpha",
				"region_id": "region-north",
				"region_label": "North",
			},
			{
				"location_id": "loc-b",
				"name": "Beta",
				"display_name": "Beta",
				"region_id": "region-north",
				"region_label": "North",
			},
			{
				"location_id": "loc-c",
				"name": "Gamma",
				"display_name": "Gamma",
				"region_id": null,
			},
		],
		"agents": [
			{
				"entity_id": "body-a",
				"agent_id": "agent-a",
				"location_id": "loc-a",
				"life_status": "alive",
				"journey": {"destination_location_id": "loc-b"},
			},
			{
				"entity_id": "body-b",
				"agent_id": "agent-b",
				"location_id": "loc-b",
				"life_status": "dead",
			},
		],
	}


func _lens_contract(failures: Array) -> void:
	var model = Navigation.new()
	_expect(failures, model.lens == "location", "default lens should be location")
	for lens in Navigation.LENSES:
		_expect(failures, model.set_lens(lens), "lens %s should be accepted" % lens)
		_expect(failures, model.lens == lens, "lens %s should stick" % lens)
	_expect(failures, not model.set_lens("cohort"), "unknown lens must be rejected")
	_expect(failures, model.lens == "world", "rejected lens must not change state")
	_expect(failures, Navigation.LENSES.size() == 5, "five lenses required")

	var empty = Navigation.new()
	for lens in Navigation.LENSES:
		empty.set_lens(lens)
		var resolved: Dictionary = empty.resolve(null, [])
		_expect(failures, not bool(resolved.get("has_scope", true)), "empty world has no %s scope" % lens)
		_expect(failures, str(resolved.get("lens", "")) == lens, "empty resolve keeps lens %s" % lens)


func _scope_resolution(failures: Array) -> void:
	var world := _world()
	var model = Navigation.new()

	var start: Dictionary = model.resolve(world, [])
	_expect(failures, str(start.get("lens")) == "location", "start lens is location")
	_expect(failures, not bool(start.get("has_scope")), "location starts without an inferred scope")
	_expect(failures, bool(start.get("needs_chooser")), "location starts with a chooser")
	_expect(failures, int(start["chooser"]["count"]) == 3, "location chooser lists known locations")

	model.select_location("loc-a", world)
	var location: Dictionary = model.resolve(world, [])
	_expect(failures, str(location.get("scope_id")) == "loc-a", "selected location resolves")
	_expect(failures, str(location["anchors"]["region_id"]) == "region-north", "location anchors its region")
	_expect(failures, location["breadcrumbs"].size() == 3, "location breadcrumbs are world/region/location")
	_expect(failures, _labels(location) == ["World", "North", "Alpha"], "location breadcrumb labels")

	model.set_lens("region")
	var region: Dictionary = model.resolve(world, [])
	_expect(failures, str(region.get("scope_id")) == "region-north", "region anchors from the selected location")
	_expect(failures, _labels(region) == ["World", "North"], "region breadcrumbs")
	_expect(failures, not bool(region.get("needs_chooser")), "anchored region needs no chooser")

	model.set_lens("world")
	var whole: Dictionary = model.resolve(world, [])
	_expect(failures, str(whole.get("scope_id")) == "world-1", "world scope uses the frame world id")
	_expect(failures, _labels(whole) == ["World"], "world breadcrumb")

	model.set_lens("settlement")
	model.select_location("loc-a", world)
	var settlement: Dictionary = model.resolve(world, [])
	_expect(failures, not bool(settlement.get("has_scope")), "settlement without evidence has no candidate scope")
	_expect(failures, str(settlement.get("availability")) == "unavailable", "settlement coverage is explicit")
	_expect(failures, "Location context" in str(settlement.get("label", "")), "settlement keeps location context")
	_expect(failures, str(settlement["anchors"]["location_id"]) == "loc-a", "settlement anchors the location")

	model.set_lens("region")
	model.select_region(null, world)
	var unassigned: Dictionary = model.resolve(world, [])
	_expect(failures, str(unassigned.get("scope_id")) == UNASSIGNED, "unassigned region is selectable")
	_expect(failures, unassigned.get("anchors", {}).get("region_id", "x") == null, "unassigned has no region id")
	_expect(failures, _labels(unassigned) == ["World", "Unassigned"], "unassigned breadcrumb")

	var no_unassigned := _world()
	no_unassigned["locations"] = no_unassigned["locations"].slice(0, 2)
	var chooser_model = Navigation.new()
	chooser_model.set_lens("region")
	var chooser: Dictionary = chooser_model.resolve(no_unassigned, [])
	_expect(failures, not bool(chooser.get("has_scope")), "region does not pick the first region")
	for item in chooser["chooser"]["items"]:
		_expect(failures, str(item["id"]) != UNASSIGNED, "unassigned chooser needs a real unassigned location")

	model.set_lens("agent")
	model.select_entity("body-a", world)
	var agent: Dictionary = model.resolve(world, [])
	_expect(failures, str(agent.get("scope_id")) == "body-a", "agent resolves by body entity id")
	_expect(failures, str(agent["anchors"]["agent_id"]) == "agent-a", "agent exposes the frame agent id")
	_expect(failures, str(agent["anchors"]["location_id"]) == "loc-a", "pre-arrival body stays at origin")
	_expect(failures, bool(agent.get("draw_entity")), "present body may be drawn")
	_expect(failures, _labels(agent) == ["World", "North", "Alpha", "body-a"], "agent breadcrumbs")


func _candidate_resolution(failures: Array) -> void:
	var world := _world()
	var model = Navigation.new()
	model.set_lens("settlement")
	model.select_location("loc-a", world)
	var rows := [
		{"candidate_id": "settle-a", "location_id": "loc-a", "status": "active"},
	]
	var resolved: Dictionary = model.resolve(world, rows)
	_expect(failures, str(resolved.get("scope_id")) == "settle-a", "exact candidate resolves")
	_expect(failures, str(resolved.get("candidate_badge")) == "analytical", "candidate badge is analytical")
	_expect(failures, _labels(resolved) == ["World", "North", "Alpha", "Settlement · settle-a"], "settlement breadcrumbs")

	var wrong: Dictionary = model.resolve(world, [{"candidate_id": "settle-x", "location_id": "loc-b"}])
	_expect(failures, not bool(wrong.get("has_scope")), "candidate at another location is ignored")
	_expect(failures, str(wrong.get("reason_code")) == "candidate_unavailable", "wrong pin is unavailable")

	var ambiguous_rows := [
		{"candidate_id": "settle-b", "location_id": "loc-a"},
		{"candidate_id": "settle-a", "location_id": "loc-a"},
	]
	var ambiguous: Dictionary = model.resolve(world, ambiguous_rows)
	_expect(failures, not bool(ambiguous.get("has_scope")), "ambiguous candidates are not guessed")
	_expect(failures, str(ambiguous.get("reason_code")) == "candidate_ambiguous", "ambiguity is explicit")
	_expect(failures, int(ambiguous["chooser"]["count"]) == 2, "candidate chooser is bounded evidence")
	model.select_settlement_candidate("settle-b")
	var chosen: Dictionary = model.resolve(world, ambiguous_rows)
	_expect(failures, str(chosen.get("scope_id")) == "settle-b", "explicit candidate selection resolves")


func _stale_and_round_trip(failures: Array) -> void:
	var world := _world()
	var model = Navigation.new()
	model.set_lens("agent")
	model.select_location("loc-a", world)
	model.select_entity("body-missing", world)
	var stale: Dictionary = model.resolve(world, [])
	_expect(failures, not bool(stale.get("has_scope")), "absent body id does not resolve")
	_expect(failures, int(stale["chooser"]["count"]) == 1, "agent chooser stays at the selected location")

	model.set_lens("region")
	model.select_region("region-missing", world)
	var cross_run: Dictionary = model.resolve(world, [])
	_expect(failures, not bool(cross_run.get("has_scope")), "unknown region id does not resolve")
	_expect(failures, int(cross_run["chooser"]["count"]) == 2, "region chooser lists known regions")

	model.set_lens("world")
	_expect(failures, bool(model.resolve(world, []).get("has_scope")), "world resolves before drill-down")
	model.set_lens("agent")
	model.select_entity("body-b", _world())
	_expect(failures, str(model.resolve(world, []).get("scope_id")) == "body-b", "world to agent round trip")
	model.set_lens("world")
	_expect(failures, str(model.resolve(world, []).get("scope_id")) == "world-1", "agent back to world round trip")

	model.set_lens("region")
	model.select_region("region-north", world)
	model.select_location("loc-c", world)
	var refined: Dictionary = model.resolve(world, [])
	_expect(failures, str(refined.get("scope_id")) == UNASSIGNED, "new location clears an inconsistent region")
	model.reset_selections()
	_expect(failures, model.lens == "region", "reset keeps the chosen lens")
	_expect(failures, not bool(model.resolve(world, []).get("has_scope")), "reset clears selections")


func _labels(resolved: Dictionary) -> Array:
	var labels: Array = []
	for crumb in resolved.get("breadcrumbs", []):
		labels.append(str(crumb.get("label", "")))
	return labels


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _camera_transition(failures: Array) -> void:
	var camera: Camera2D = CameraRig.new()
	_root().add_child(camera)
	_expect(failures, camera.transition_to(Vector2(10, 20), 1.5, false), "instant transition applies")
	_expect(failures, camera.position == Vector2(10, 20), "instant transition sets center")
	_expect(failures, is_equal_approx(camera.zoom.x, 1.5), "instant transition sets zoom")
	_expect(failures, not camera.transition_to(Vector2(INF, 0), 1.0, false), "non-finite target rejected")
	_expect(failures, not camera.transition_to(Vector2.ZERO, 0.0, false), "zero zoom rejected")

	camera.zoom = Vector2(0.1, 0.1)
	camera.zoom_step(0.5)
	_expect(failures, camera.zoom.x >= 0.05 - 0.0001, "fit floor applies below normal zoom")
	camera.zoom_step(2.0)
	_expect(failures, camera.zoom.x > 0.05 and camera.zoom.x < 0.35, "wheel steps leave the fit range without snapping")

	camera.transition_to(Vector2(5, 5), 1.0, true)
	var first: Tween = camera._tween
	_expect(failures, camera.is_transitioning(), "animated transition starts")
	camera.transition_to(Vector2(30, 30), 0.6, true)
	_expect(failures, first != null and not first.is_valid(), "new transition cancels the previous tween")
	camera.cancel_transition()
	_expect(failures, not camera.is_transitioning(), "source/replacement cancellation stops the transition")
	camera.transition_to(Vector2(5, 5), 1.0, true)
	camera.focus_on(Vector2(2, 2))
	_expect(failures, not camera.is_transitioning(), "manual focus cancels the transition")
	camera.free()


func _frame_with_regions() -> Variant:
	var parsed = Protocol.parse_frame({
		"protocol_version": "observer-protocol-v1",
		"cursor": {"protocol_version": "observer-protocol-v1", "tick": 4, "mode": "replay"},
		"world": {
			"world_id": "world-camera",
			"tick": 4,
			"locations": [
				{
					"location_id": "loc-a",
					"name": "Alpha",
					"display_name": "Alpha",
					"region_id": "region-north",
					"region_label": "North",
					"presentation": {
						"screen_position": {"x": 0.0, "y": 0.0},
						"visual_bounds": {"x": -40.0, "y": -30.0, "width": 80.0, "height": 60.0},
					},
				},
				{
					"location_id": "loc-b",
					"name": "Beta",
					"display_name": "Beta",
					"region_id": "region-south",
					"region_label": "South",
					"presentation": {
						"screen_position": {"x": 200.0, "y": 120.0},
						"visual_bounds": {"x": 180.0, "y": 100.0, "width": 40.0, "height": 40.0},
					},
				},
				{
					"location_id": "loc-c",
					"name": "Gamma",
					"display_name": "Gamma",
					"presentation": {"screen_position": {"x": 0.0, "y": 300.0}},
				},
			],
			"agents": [
				{
					"entity_id": "body-a",
					"agent_id": "agent-a",
					"location_id": "loc-a",
					"life_status": "alive",
					"presentation_slot": {"slot_index": 0, "local_x": 0.0, "local_y": 0.0},
				},
			],
		},
	})
	if not parsed.ok:
		return null
	return parsed.value


func _camera_targets(failures: Array) -> void:
	var frame: Variant = _frame_with_regions()
	if frame == null:
		failures.append("camera frame parse failed")
		return
	var packed: PackedScene = load("res://scenes/world_view.tscn")
	var view: Node = packed.instantiate()
	_root().add_child(view)
	view.show_world(frame.world)

	var agent: Dictionary = view.camera_target_for("agent", {"anchors": {"entity_id": "body-a"}})
	_expect(failures, bool(agent.get("ok")), "agent camera target resolves a present body")
	_expect(failures, is_equal_approx(float(agent.get("zoom", 0.0)), 2.0), "agent target uses detail zoom")

	var missing: Dictionary = view.camera_target_for("agent", {"anchors": {"entity_id": "body-missing"}})
	_expect(failures, not bool(missing.get("ok")), "absent body has no camera target")

	var location: Dictionary = view.camera_target_for("location", {"anchors": {"location_id": "loc-a"}})
	_expect(failures, bool(location.get("ok")), "location camera target resolves")
	_expect(failures, float(location.get("zoom", 0.0)) <= 1.0, "location fit never magnifies past 1.0")

	var settlement: Dictionary = view.camera_target_for("settlement", {"anchors": {"location_id": "loc-a"}})
	_expect(failures, bool(settlement.get("ok")), "settlement frames its location context")

	var region: Dictionary = view.camera_target_for("region", {"anchors": {"region_id": "region-north"}})
	_expect(failures, bool(region.get("ok")), "region camera target resolves")
	var unknown_region: Dictionary = view.camera_target_for("region", {"anchors": {"region_id": "region-missing"}})
	_expect(failures, not bool(unknown_region.get("ok")), "unknown region has no camera target")

	var whole: Dictionary = view.camera_target_for("world", {})
	_expect(failures, bool(whole.get("ok")), "world camera target resolves")
	_expect(failures, float(whole.get("zoom", 0.0)) >= 0.05, "world fit respects the fit floor")

	view.clear_world()
	var cleared: Dictionary = view.camera_target_for("world", {})
	_expect(failures, not bool(cleared.get("ok")), "cleared world has no camera target")

	var camera: Camera2D = view.get_node("Camera2D")
	var selected: Array = []
	camera.coarse_glyph_selected.connect(func(kind: String, row_id: String) -> void:
		selected.append([kind, row_id])
	)
	camera.set_coarse_input(true, func(_point: Vector2) -> Dictionary:
		return {"kind": "location", "id": "loc-a"}
	)
	var press := InputEventMouseButton.new()
	press.button_index = MOUSE_BUTTON_LEFT
	press.pressed = true
	press.position = Vector2(10, 10)
	camera._unhandled_input(press)
	var release := InputEventMouseButton.new()
	release.button_index = MOUSE_BUTTON_LEFT
	release.pressed = false
	release.position = Vector2(12, 12)
	camera._unhandled_input(release)
	_expect(failures, selected == [["location", "loc-a"]], "camera owns the coarse click")
	selected.clear()
	camera._unhandled_input(press)
	var motion := InputEventMouseMotion.new()
	motion.position = Vector2(30, 10)
	motion.relative = Vector2(20, 0)
	camera._unhandled_input(motion)
	camera._unhandled_input(release)
	_expect(failures, selected.is_empty(), "coarse drag suppresses the click")
	view.free()


func _panel_intents(failures: Array) -> void:
	var panel = MultiscalePanel.new()
	_root().add_child(panel)
	var requested: Array = []
	var scoped: Array = []
	var reframed: Array = []
	panel.lens_requested.connect(func(lens: String) -> void: requested.append(lens))
	panel.scope_requested.connect(func(kind: String, scope_id: String) -> void:
		scoped.append([kind, scope_id])
	)
	panel.reframe_requested.connect(func() -> void: reframed.append(true))
	var resolved := Navigation.new()
	resolved.select_location("loc-a", _world())
	resolved.set_lens("location")
	panel.set_state(resolved.resolve(_world(), []))
	_expect(failures, panel.current_lens() == "location", "panel reflects the resolved lens")
	_expect(failures, panel.scope_text() == "Alpha", "panel shows the resolved scope label")
	_expect(failures, panel.breadcrumb_labels() == ["World", "North", "Alpha"], "panel renders breadcrumbs")
	panel.press_lens("region")
	_expect(failures, requested == ["region"], "panel emits one lens intent")
	_expect(failures, scoped.is_empty(), "lens intent does not emit a scope intent")
	panel.set_available(false, "missing_world")
	_expect(failures, "Map unavailable" in panel.availability_text(), "missing map disables scope actions")
	panel.set_available(true)
	panel.set_waiting_for_frame(true)
	_expect(failures, "Waiting" in panel.availability_text(), "live-ahead shows a waiting state")
	panel.set_waiting_for_frame(false)
	panel.set_state(resolved.resolve(_world(), []))
	_expect(failures, not panel._buttons["world"].disabled, "lens buttons stay reachable without optional data")
	panel._reframe.pressed.emit()
	_expect(failures, reframed.size() == 1, "reframe intent reaches the host")
	panel.free()


func _session_untouched(failures: Array) -> void:
	var session: Node = SessionScript.new()
	session.run_id = "run-untouched"
	session.transport.set_cursor(session.transport.MODE_REPLAY, 7, 2, 1.0, true)
	var before := {
		"mode": session.transport.mode,
		"tick": session.transport.tick,
		"sequence": session.transport.sequence,
		"paused": session.transport.paused,
		"requests": session.request_log.size(),
	}
	var model = Navigation.new()
	var world := _world()
	for lens in Navigation.LENSES:
		model.set_lens(lens)
		model.resolve(world, [])
	var after := {
		"mode": session.transport.mode,
		"tick": session.transport.tick,
		"sequence": session.transport.sequence,
		"paused": session.transport.paused,
		"requests": session.request_log.size(),
	}
	_expect(failures, before == after, "lens resolution never changes session transport or requests")
	session.free()


func _composition_lifecycle(failures: Array) -> void:
	var frame: Variant = _frame_with_regions()
	if frame == null:
		failures.append("composition frame parse failed")
		return
	var packed: PackedScene = load("res://scenes/main.tscn")
	var main: Node = packed.instantiate()
	_root().add_child(main)
	var view: Node = main.get_node("WorldView")
	var session: Node = main.get_node("Session")
	var ui: Node = main.get_node("UILayer")
	view.show_world(frame.world)
	main.call("_on_multiscale_world_applied", frame.world)
	var before := {
		"digest": view.semantic_digest(),
		"mode": session.transport.mode,
		"tick": session.transport.tick,
		"sequence": session.transport.sequence,
		"paused": session.transport.paused,
		"follow": session.follow_mode,
		"requests": session.request_log.size(),
		"detail": view.presentation_lod(),
		"population": ui.population_enabled(),
	}
	main.call("_on_multiscale_scope", "location", "loc-a")
	main.call("_on_multiscale_lens", "settlement")
	main.call("_on_multiscale_lens", "region")
	main.call("_on_multiscale_scope", "region", "region-north")
	main.call("_on_multiscale_lens", "world")
	main.call("_on_multiscale_scope", "location", "loc-a")
	main.call("_on_multiscale_scope", "agent", "body-a")
	main.call("_on_multiscale_lens", "location")
	main.call("_on_multiscale_lens", "agent")
	var after := {
		"digest": view.semantic_digest(),
		"mode": session.transport.mode,
		"tick": session.transport.tick,
		"sequence": session.transport.sequence,
		"paused": session.transport.paused,
		"follow": session.follow_mode,
		"requests": session.request_log.size(),
		"detail": view.presentation_lod(),
		"population": ui.population_enabled(),
	}
	_expect(failures, before == after, "five-lens round trip preserves accepted state and transport")
	_expect(failures, ui.multiscale_lens() == "agent", "composition ends on the agent lens")
	_expect(failures, int(main.get("_multiscale_transition")) >= 8, "each lens/scope move is a transition")
	main.call("_log_multiscale_rendered")
	var logged := "\n".join(Log.recent)
	_expect(failures, "lens_rendered" in logged, "lens rendered marker is emitted")
	_expect(failures, "lens=agent" in logged, "marker records lens only")
	_expect(failures, not ("body-a" in logged or "loc-a" in logged), "marker excludes subject identities")
	var panel_node: Node = ui.get_node("MultiscalePanel")
	_expect(failures, bool(panel_node.get("clip_contents")), "multiscale panel clips its content")
	_expect(
		failures,
		panel_node.get_node_or_null("Column/LaneScroll") != null,
		"multiscale rows scroll inside a bounded panel",
	)
	var panel_rect: Rect2 = (panel_node as Control).get_global_rect()
	var credentials_rect: Rect2 = (
		(ui.get_node("CredentialsPanel") as Control).get_global_rect()
	)
	_expect(
		failures,
		panel_rect.end.y <= credentials_rect.position.y + 1.0,
		"multiscale panel does not cover credentials panel=%s credentials=%s" % [
			panel_rect, credentials_rect,
		],
	)

	main.call("_on_multiscale_lens", "agent")
	main.call("_on_multiscale_claims", true)
	var scope_before: Dictionary = main.get("_navigation_scope")
	main.call("_on_multiscale_scope_changed", "run-a", 10, 2, 1)
	_expect(failures, not bool(main.get("_multiscale_claims")), "prefix clears published claims")
	var multiscale_panel: Node = ui.get_node("MultiscalePanel")
	_expect(failures, not multiscale_panel.claims_enabled(), "prefix clears the claims toggle")
	_expect(failures, scope_before.get("run_id", "") != "run-a", "prefix scope was applied")

	main.call("_play_fixture")
	var fixture_events: Dictionary = main.get("_multiscale_lanes").get("events", {})
	_expect(failures, int(fixture_events.get("row_count", 0)) > 0, "fixture playback exposes local event rows")
	_expect(failures, str(fixture_events.get("history", "")) == "partial", "fixture history is explicit")
	_expect(failures, bool(main.get("_navigation_offline")), "fixture playback stays offline")

	session.source_cleared.emit()
	_expect(failures, view.displayed_world() == null, "source replacement clears the displayed world")
	_expect(failures, ui.multiscale_lens() == "agent", "source replacement retains the chosen lens")
	main.queue_free()
