extends RefCounted

## Scale-specific render plan, draw budgets and lens visibility.

const Plan := preload("res://scripts/presentation/multiscale_plan.gd")
const Models := preload("res://scripts/protocol/multiscale_models.gd")
const Layer := preload("res://scripts/view/multiscale_layer.gd")
const PanelScript := preload("res://scripts/ui/multiscale_panel.gd")
const Navigation := preload("res://scripts/presentation/multiscale_navigation.gd")
const Protocol := preload("res://scripts/protocol/models.gd")


func run() -> Array:
	var failures: Array = []
	_section_order(failures)
	_budgets_and_selection(failures)
	_evidence_separation(failures)
	_lens_visibility(failures)
	_layer_hit_test(failures)
	_panel_plan(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _world() -> Dictionary:
	return {
		"world_id": "world-1",
		"tick": 40,
		"locations": [
			{"location_id": "loc-a", "name": "A", "display_name": "A", "region_id": "region-north", "region_label": "North"},
			{"location_id": "loc-b", "name": "B", "display_name": "B", "region_id": "region-south", "region_label": "South"},
		],
		"agents": [
			{"entity_id": "body-a", "agent_id": "a", "location_id": "loc-a", "life_status": "alive"},
		],
		"structures": [{"structure_id": "s1", "location_id": "loc-a"}],
	}


func _resolved(lens: String, scope_id: String = "", anchors: Dictionary = {}) -> Dictionary:
	return {
		"lens": lens,
		"scope_id": scope_id,
		"anchors": anchors,
		"has_scope": true,
		"availability": "available",
		"breadcrumbs": [],
	}


func _lanes(row_count: int = 3) -> Dictionary:
	var events: Array = []
	for index in row_count:
		events.append({
			"event_id": "ev-%d" % index,
			"type": "AGENT_WAITED",
			"tick": 39,
			"sequence": index,
			"origin_location_id": "loc-a" if index % 2 == 0 else "loc-b",
		})
	return {
		"events": {
			"status": "available",
			"rows": events,
			"row_count": events.size(),
			"coverage": {"state": "complete"},
			"history": "complete",
		},
		"trade": {
			"status": "available",
			"rows": [
				{"corridor_id": "c1", "window_index": 2, "origin_id": "loc-a", "destination_id": "loc-b", "transfer_count": 4},
			],
			"coverage": {"state": "complete"},
			"publication": {"publication_id": "pub", "digest": "d"},
		},
		"organizations": {
			"status": "available",
			"rows": [{"organization_id": "org-a", "status": "recognized", "first_tick": 2, "last_tick": 9}],
			"coverage": {"state": "complete"},
		},
		"macro_society": {
			"status": "available",
			"rows": [{"key": "m", "window_index": 1, "candidate_count": 2, "overlap_person_count": 1}],
			"coverage": {"state": "complete"},
		},
		"claims": {
			"status": "available",
			"rows": [{
				"claim_token": "claim-1", "owner_token": "owner", "domain_token": "domain",
				"status": "active", "location_tokens": ["loc-a"],
				"boundary_edge_tokens": ["edge-1"],
			}],
			"coverage": {"state": "available"},
			"replay_as_of": false,
		},
		"settlements": {
			"status": "available",
			"rows": [{"candidate_id": "settle-a", "location_id": "loc-a", "status": "active", "eligible_occupancy": 4}],
		},
		"institutions": {
			"status": "available",
			"rows": [
				{"institution_id": "inst-a", "status": "active", "basis": "office", "placed": true, "location_id": "loc-a"},
				{"institution_id": "inst-b", "status": "active", "basis": "concept", "placed": false, "location_id": ""},
			],
		},
	}


func _sections(lens: String, claims: bool = false) -> Array:
	var resolved := _resolved(lens, "scope", {"entity_id": "body-a", "location_id": "loc-a", "region_id": "region-north"})
	var summary := Models.summarize_frame(_world(), lens, resolved)
	var plan := Plan.build(resolved, _world(), _lanes(), summary, claims)
	var titles: Array = []
	for section in plan.get("sections", []):
		titles.append(str(section.get("title", "")))
	return titles


func _section_order(failures: Array) -> void:
	_expect(failures, _sections("agent") == ["Agent", "Individual events"], "agent lens order")
	_expect(failures, _sections("location") == ["Population", "Structures", "Recent activity"], "location lens order")
	_expect(failures, _sections("settlement") == ["Population", "Activity", "Structures", "Institutions"], "settlement priority order")
	var region := _sections("region", true)
	_expect(failures, region == [
		"Migration",
		"Trade",
		"Major organizations",
		"Society boundaries / claims",
		"Major events",
		"Macro-society aggregates",
	], "region priority order")
	_expect(failures, _sections("world", true) == region, "world priority order")
	_expect(failures, not ("Society boundaries / claims" in _sections("region", false)), "claims stay opt-in")


func _budgets_and_selection(failures: Array) -> void:
	var resolved := _resolved("location", "loc-a", {"location_id": "loc-a"})
	var summary := Models.summarize_frame(_world(), "location", resolved)
	var plan := Plan.build(resolved, _world(), _lanes(60), summary)
	var events_section: Dictionary = plan["sections"][2]
	_expect(failures, events_section["rows"].size() == 25, "section row cap")
	_expect(failures, bool(events_section["truncated"]), "display cap is labelled")
	_expect(failures, plan["glyphs"].size() <= 160, "glyph cap")
	_expect(failures, plan["links"].size() <= 80, "link cap")
	var agent_resolved := _resolved("agent", "body-a", {"entity_id": "body-a", "location_id": "loc-a"})
	var agent_plan := Plan.build(agent_resolved, _world(), _lanes(60), Models.summarize_frame(_world(), "agent", agent_resolved))
	_expect(failures, str(agent_plan["glyphs"][0]["id"]) == "body-a", "selected glyph is preserved first")
	var again := Plan.build(resolved, _world(), _lanes(60), summary)
	_expect(failures, JSON.stringify(plan) == JSON.stringify(again), "plan is deterministic")


func _evidence_separation(failures: Array) -> void:
	var resolved := _resolved("region", "region-north", {"region_id": "region-north"})
	var summary := Models.summarize_frame(_world(), "region", resolved)
	var plan := Plan.build(resolved, _world(), _lanes(), summary, true)
	var labels := {}
	for section in plan["sections"]:
		labels[str(section["title"])] = str(section["evidence_label"])
	_expect(failures, labels.get("Major events", "") == "objective", "events stay objective")
	_expect(failures, labels.get("Trade", "") == "analytical", "trade stays analytical")
	_expect(failures, labels.get("Society boundaries / claims", "") == "published claim", "claims are labelled")
	var org_section: Dictionary = {}
	for section in plan["sections"]:
		if str(section["title"]) == "Major organizations":
			org_section = section
	_expect(failures, int(org_section.get("unplaced", 0)) == 1, "organizations stay unplaced")
	var claim_section: Dictionary = {}
	for section in plan["sections"]:
		if str(section["title"]) == "Society boundaries / claims":
			claim_section = section
	var has_edge := false
	for row in claim_section.get("rows", []):
		if str(row.get("kind", "")) == "claim_edge":
			has_edge = true
	_expect(failures, has_edge, "claims keep described edge pairs")
	var settlement_resolved := _resolved("settlement", "loc-a", {"location_id": "loc-a"})
	var settlement_plan := Plan.build(
		settlement_resolved,
		_world(),
		_lanes(),
		Models.summarize_frame(_world(), "settlement", settlement_resolved),
	)
	var activity: Dictionary = settlement_plan["sections"][1]
	_expect(
		failures,
		str(activity.get("rows", [{}])[0].get("label", "")).begins_with("Unique visible events · 3"),
		"settlement shows unique activity count",
	)
	var institutions: Dictionary = settlement_plan["sections"][3]
	var placed := 0
	var unplaced := 0
	for row in institutions.get("rows", []):
		if bool(row.get("placed", false)):
			placed += 1
		else:
			unplaced += 1
	_expect(failures, placed == 1 and unplaced == 1, "institutions separate placed and unplaced rows")
	var flow_world := _world()
	flow_world["agents"] = [{
		"entity_id": "body-a",
		"agent_id": "a",
		"location_id": "loc-a",
		"life_status": "alive",
		"journey": {
			"origin_location_id": "loc-a",
			"destination_location_id": "loc-a",
			"phase": "active",
		},
	}]
	var world_resolved := _resolved("world", "world-1", {})
	var world_summary := Models.summarize_frame(flow_world, "world", world_resolved)
	var world_plan := Plan.build(world_resolved, flow_world, {}, world_summary)
	_expect(failures, world_plan.get("links", []).is_empty(), "same-bucket flow stays a list total")
	_expect(failures, int(world_summary.get("unplaced", 0)) == 0, "same-bucket flow is placed by region")


func _frame() -> Variant:
	var parsed = Protocol.parse_frame({
		"protocol_version": "observer-protocol-v1",
		"cursor": {"protocol_version": "observer-protocol-v1", "tick": 4, "mode": "replay"},
		"world": {
			"world_id": "world-camera",
			"tick": 4,
			"locations": [
				{"location_id": "loc-a", "name": "Alpha", "display_name": "Alpha", "presentation": {"screen_position": {"x": 0.0, "y": 0.0}}},
				{"location_id": "loc-b", "name": "Beta", "display_name": "Beta", "presentation": {"screen_position": {"x": 100.0, "y": 0.0}}},
			],
			"agents": [{"entity_id": "body-a", "agent_id": "a", "location_id": "loc-a", "life_status": "alive"}],
		},
	})
	if not parsed.ok:
		return null
	return parsed.value


func _lens_visibility(failures: Array) -> void:
	var frame: Variant = _frame()
	if frame == null:
		failures.append("visibility frame parse failed")
		return
	var packed: PackedScene = load("res://scenes/world_view.tscn")
	var view: Node = packed.instantiate()
	_root().add_child(view)
	view.show_world(frame.world)
	var before: String = view.semantic_digest()
	var fine_input := {
		"agents": view.get_node("AgentLayer").is_processing_unhandled_input(),
		"locations": view.get_node("LocationLayer").is_processing_unhandled_input(),
	}
	view.set_navigation_lens("region")
	_expect(failures, not view.get_node("AgentLayer").visible, "region hides individual bodies")
	_expect(failures, not view.get_node("ObjectLayer").visible, "region hides individual objects")
	_expect(failures, view.get_node("LocationLayer").visible, "region keeps the base geometry")
	_expect(failures, view.get_node("LocationLayer").is_coarse_masked(), "region masks uncapped legacy location paint")
	_expect(failures, not view.get_node("AgentLayer").is_processing_unhandled_input(), "region disables fine agent input")
	_expect(failures, not view.get_node("LocationLayer").is_processing_unhandled_input(), "region disables fine location input")
	view.set_navigation_lens("settlement")
	_expect(failures, not view.get_node("AgentLayer").visible, "settlement replaces crowd glyphs")
	_expect(failures, view.get_node("ObjectLayer").visible, "settlement keeps structures")
	view.set_navigation_lens("location")
	_expect(failures, view.get_node("AgentLayer").visible, "location restores fine glyphs")
	_expect(failures, view.get_node("ObjectLayer").visible, "location restores objects")
	_expect(failures, not view.get_node("LocationLayer").is_coarse_masked(), "location restores legacy paint")
	_expect(
		failures,
		view.get_node("AgentLayer").is_processing_unhandled_input() == bool(fine_input["agents"]),
		"location restores the prior agent input state",
	)
	_expect(
		failures,
		view.get_node("LocationLayer").is_processing_unhandled_input() == bool(fine_input["locations"]),
		"location restores the prior location input state",
	)
	view.apply_multiscale_plan(Plan.build(_resolved("location", "loc-a", {"location_id": "loc-a"}), frame.world, _lanes(), {}, false))
	_expect(failures, view.multiscale_plan().size() > 0, "coarse plan reaches the layer")
	_expect(failures, view.semantic_digest() == before, "render plan never changes the accepted semantic digest")
	view.free()


func _layer_hit_test(failures: Array) -> void:
	var layer: Node2D = Layer.new()
	_root().add_child(layer)
	layer.set_centers({"loc-a": Vector2(10, 10), "loc-b": Vector2(100, 100)})
	layer.apply_plan({
		"glyphs": [
			{"id": "b", "kind": "location", "label": "B", "location_id": "loc-a"},
			{"id": "a", "kind": "location", "label": "A", "location_id": "loc-a"},
		],
		"links": [{"id": "l", "origin": "loc-a", "destination": "loc-b", "evidence_class": "OBJECTIVE"}],
	})
	var hit: Dictionary = layer.hit_at(Vector2(12, 10))
	_expect(failures, str(hit.get("id", "")) == "a", "hit tie-breaks by stable id")
	_expect(failures, layer.hit_at(Vector2(60, 60)).is_empty(), "hit radius is bounded")
	_expect(failures, not layer.is_processing_unhandled_input(), "draw layer exposes hits but owns no input handler")
	layer.free()


func _panel_plan(failures: Array) -> void:
	var panel = PanelScript.new()
	_root().add_child(panel)
	var nav: RefCounted = Navigation.new()
	nav.select_location("loc-a", _world())
	nav.set_lens("location")
	panel.set_state(nav.resolve(_world(), []))
	var resolved := _resolved("location", "loc-a", {"location_id": "loc-a"})
	var plan := Plan.build(resolved, _world(), _lanes(), Models.summarize_frame(_world(), "location", resolved), false)
	panel.apply_plan(plan)
	_expect(failures, panel.lane_titles() == ["Population", "Structures", "Recent activity"], "panel section order")
	_expect(failures, panel.lane_row_texts().size() > 0, "panel renders bounded rows")
	var scroll = panel.get_node_or_null("Column/LaneScroll")
	_expect(failures, scroll != null, "panel keeps rows in a scroll container")
	if scroll != null:
		_expect(
			failures,
			(scroll as Control).get_combined_minimum_size().y <= 240.0,
			"scroll container bounds the panel height",
		)
	var region_resolved := _resolved("region", "region-north", {"region_id": "region-north"})
	var region_plan := Plan.build(
		region_resolved,
		_world(),
		{"trade": {
			"status": "unavailable",
			"reason_code": "http_503",
			"evidence_class": "ANALYTICAL",
			"rows": [],
			"truncated": false,
			"unplaced": 0,
		}},
		Models.summarize_frame(_world(), "region", region_resolved),
	)
	panel.apply_plan(region_plan)
	var retry = panel.get_node_or_null("Column/ChooserRow/Retry")
	_expect(failures, retry != null and bool((retry as Control).visible), "panel exposes manual retry")
	panel.free()
