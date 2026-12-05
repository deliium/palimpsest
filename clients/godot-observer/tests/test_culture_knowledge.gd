extends RefCounted

const Models := preload("res://scripts/protocol/culture_knowledge_models.gd")
const Source := preload("res://scripts/net/culture_knowledge_source.gd")
const ViewModel := preload("res://scripts/presentation/culture_knowledge_view.gd")
const CulturePanel := preload("res://scripts/ui/culture_knowledge_panel.gd")
const Layer := preload("res://scripts/view/culture_knowledge_layer.gd")
const Controller := preload("res://scripts/presentation/culture_history_controller.gd")

const RUN := "run-v462"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const TRAIT := "trait:technology_diffusion:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


func run() -> Array:
	var failures: Array = []
	_valid_boundaries(failures)
	_valid_trait(failures)
	_rejects_unknown_field(failures)
	_rejects_future_trait(failures)
	_rejects_bad_macro_class(failures)
	_source_clears_on_scope_change(failures)
	_view_badges_and_unplaced(failures)
	_panel_opens_and_applies(failures)
	_panel_perspective_forces_agent(failures)
	_source_perspective_clears(failures)
	_source_perspective_filters(failures)
	_controller_requests_and_advances(failures)
	_layer_keeps_unplaced(failures)
	_layer_clears_on_frame_change(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _boundary_row() -> Dictionary:
	return {
		"id": "boundary:technology_diffusion:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
		"evidence_class": "ANALYTICAL",
		"boundary": 32,
		"window_start": null,
		"coverage": "complete",
		"reason": null,
	}


func _trait_row() -> Dictionary:
	return {
		"id": TRAIT,
		"evidence_class": "SUBJECTIVE",
		"label": "grain milling",
		"first_boundary": 32,
		"descriptor": {"type": "technology", "process_code": "mill_grain"},
	}


func _page(section: String, rows: Array) -> Dictionary:
	return {
		"schema": "observer-culture-page-v1",
		"run_id": RUN,
		"revision": REV,
		"family": "technology_diffusion",
		"view": "researcher",
		"owner_id": null,
		"section": section,
		"boundary": null if section == "boundaries" else 32,
		"trait_id": null if section in ["boundaries", "traits"] else TRAIT,
		"coverage": "complete",
		"reason": null,
		"rows": rows,
		"next_cursor": null,
	}


func _expected(section: String) -> Dictionary:
	return {
		"run_id": RUN,
		"revision": REV,
		"family": "technology_diffusion",
		"view": "researcher",
		"owner_id": null,
		"section": section,
		"boundary": null if section == "boundaries" else 32,
		"trait_id": null if section in ["boundaries", "traits"] else TRAIT,
	}


func _valid_boundaries(failures: Array) -> void:
	var parsed := Models.parse_page(_page("boundaries", [_boundary_row()]), _expected("boundaries"))
	_expect(failures, bool(parsed.get("ok", false)), "valid boundaries")


func _valid_trait(failures: Array) -> void:
	var parsed := Models.parse_page(_page("traits", [_trait_row()]), _expected("traits"))
	_expect(failures, bool(parsed.get("ok", false)), "valid traits")


func _rejects_unknown_field(failures: Array) -> void:
	var body := _page("boundaries", [_boundary_row()])
	body["sneaky"] = true
	_expect(failures, not bool(Models.parse_page(body, _expected("boundaries")).get("ok", false)), "unknown envelope field")


func _rejects_future_trait(failures: Array) -> void:
	var body := _page("traits", [_trait_row()])
	body["coverage"] = "unavailable"
	body["reason"] = "trait_not_yet_observed"
	body["rows"] = []
	_expect(failures, bool(Models.parse_page(body, _expected("traits")).get("ok", false)), "unknown trait empty")
	body["rows"] = [_trait_row()]
	_expect(failures, not bool(Models.parse_page(body, _expected("traits")).get("ok", false)), "future rows rejected")


func _rejects_bad_macro_class(failures: Array) -> void:
	var body := _page("traits", [_trait_row()])
	body["family"] = "ideology_like_clusters"
	body["rows"] = [_trait_row()]
	_expect(failures, not bool(Models.parse_page(body, {
		"run_id": RUN, "revision": REV, "family": "ideology_like_clusters",
		"view": "researcher", "owner_id": null, "section": "traits",
		"boundary": 32, "trait_id": null,
	}).get("ok", false)), "macro class")


func _source_clears_on_scope_change(failures: Array) -> void:
	var source: Node = Source.new()
	source.set_enabled(true)
	source.set_supported(true)
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	source.set_scope({"view": "researcher", "family": "technology_diffusion", "owner_id": null, "revision": REV})
	var first: Dictionary = source.state_snapshot()
	source.set_scope({"view": "researcher", "family": "vocabulary", "owner_id": null, "revision": REV})
	_expect(failures, first.is_empty() and source.state_snapshot().is_empty(), "scope clear")
	source.free()


func _view_badges_and_unplaced(failures: Array) -> void:
	var view: RefCounted = ViewModel.new()
	view.apply_page({
		"family": "technology_diffusion", "view": "researcher",
		"boundary": 32, "revision": REV, "section": "distribution",
		"coverage": "complete", "trait_id": TRAIT,
		"rows": [{
			"id": "distribution:technology_diffusion:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
			"evidence_class": "ANALYTICAL", "axis": "geographic",
			"anchor_kind": "location", "anchor_id": "loc-a", "count": 2,
			"relation": "present", "trait_id": TRAIT,
		}],
	})
	var placed: Dictionary = view.place({"loc-a": Vector2(10, 20)})
	_expect(failures, (placed["placed"] as Array).size() == 1, "placed culture marker")
	_expect(failures, int(placed["unplaced"]) == 0, "no unplaced")
	view.select_family("ideology_like_clusters")
	view.apply_page({
		"family": "ideology_like_clusters", "view": "researcher",
		"boundary": 32, "revision": REV, "section": "traits",
		"coverage": "complete", "trait_id": null,
		"rows": [{"id": TRAIT, "evidence_class": "ANALYTICAL", "label": "cluster", "first_boundary": 32, "descriptor": null}],
	})
	var row: Dictionary = (view.rows() as Array)[0]
	_expect(failures, view.badge(row) == "ANALYTICAL", "macro badge")
	view.select_family("technology_diffusion")
	view.apply_page({
		"family": "technology_diffusion", "view": "researcher",
		"boundary": 32, "revision": REV, "section": "distribution",
		"coverage": "complete", "trait_id": TRAIT,
		"rows": [{
			"id": "distribution:technology_diffusion:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
			"evidence_class": "ANALYTICAL", "axis": "geographic",
			"anchor_kind": null, "anchor_id": null, "count": 3,
			"relation": "present", "trait_id": TRAIT,
		}],
	})
	_expect(failures, int(view.place({})["unplaced"]) == 3, "unplaced preserved")


func _panel_opens_and_applies(failures: Array) -> void:
	var panel: Control = CulturePanel.new()
	panel._ready()
	panel.open("researcher", "")
	panel.apply_traits([{"id": TRAIT, "label": "grain", "evidence_class": "ANALYTICAL"}], "complete")
	panel.apply_detail("grain", "ANALYTICAL")
	_expect(failures, panel.visible, "panel opens")
	panel.clear()
	_expect(failures, panel.visible, "clear keeps panel open")
	panel.free()


func _panel_perspective_forces_agent(failures: Array) -> void:
	var panel: Control = CulturePanel.new()
	panel._ready()
	panel.open("researcher", "")
	panel.set_perspective(true, "agent-a")
	_expect(failures, panel.current_view() == "agent", "perspective forces agent")
	_expect(failures, panel.owner_text() == "agent-a", "perspective forces owner")
	_expect(failures, not panel.researcher_enabled(), "perspective disables researcher")
	panel.set_perspective(false, "")
	_expect(failures, panel.current_view() == "researcher", "perspective exit restores researcher")
	_expect(failures, panel.researcher_enabled(), "perspective exit enables researcher")
	panel.free()


func _source_perspective_clears(failures: Array) -> void:
	var source: Node = Source.new()
	source.set_enabled(true)
	source.set_supported(true)
	source.set_context(RUN, 1, 1)
	source.set_scope({"view": "researcher", "family": "technology_diffusion", "owner_id": null, "revision": REV})
	source.set_perspective(true, 2)
	_expect(failures, source.state_snapshot().is_empty(), "perspective clears source")
	source.free()


func _source_perspective_filters(failures: Array) -> void:
	var source: Node = Source.new()
	source.configure("http://test", func(_capability: String) -> String: return "token")
	source.set_enabled(true)
	source.set_supported(true)
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	var sent: Array = []
	source.set_transport(func(_route: String, _path: String, _query: Dictionary, _serial: int) -> void:
		sent.append(true)
	)
	source.set_scope({"view": "agent", "family": "technology_diffusion", "owner_id": "agent-a", "revision": REV})
	source.set_perspective(true, 1)
	source.request_page({
		"section": "traits", "family": "technology_diffusion", "view": "agent",
		"owner_id": "agent-b", "revision": REV, "boundary": 32, "limit": 25,
		"perspective_owner_id": "agent-a",
	})
	_expect(failures, sent.is_empty(), "wrong owner blocked while scoped")
	source.request_page({
		"section": "traits", "family": "technology_diffusion", "view": "agent",
		"owner_id": "agent-a", "revision": REV, "boundary": 32, "limit": 25,
		"perspective_owner_id": "agent-a",
	})
	_expect(failures, sent.size() == 1, "matching owner allowed while scoped")
	source.free()


func _controller_requests_and_advances(failures: Array) -> void:
	var controller: RefCounted = Controller.new()
	var requested: Array = []
	controller.step_requested.connect(func(boundary: int, _id: int) -> void: requested.append(boundary))
	controller.configure(32, [32, 64, 96], REV)
	controller.start()
	_expect(failures, requested == [32], "first sample requested")
	controller.acknowledge(1, true)
	_expect(failures, requested == [32], "acknowledgment waits for dwell")
	controller.advance()
	_expect(failures, requested == [32, 64], "second sample requested")
	controller.acknowledge(2, true)
	controller.advance()
	_expect(failures, requested == [32, 64, 96], "terminal sample requested")
	controller.acknowledge(3, true)
	controller.advance()
	_expect(failures, requested == [32, 64, 96], "no loop after final sample")
	_expect(failures, not controller.is_running(), "playback ends")
	controller.pause()
	controller.configure(32, [32, 64], REV)
	controller.start()
	controller.acknowledge(1, true)
	controller.pause()
	_expect(failures, requested.size() == 4, "pause stops requests")
	controller.resume()
	_expect(failures, requested.size() == 5, "resume requests stopped slot")
	controller.cancel()


func _layer_keeps_unplaced(failures: Array) -> void:
	var layer: Node2D = Layer.new()
	layer.set_frame(RUN, "layout", 32)
	layer.set_data([{"position": Vector2(4, 5), "count": 1, "badge": "ANALYTICAL"}], 2)
	_expect(failures, layer.unplaced_count() == 2, "layer unplaced")
	layer.clear()
	layer.free()


func _layer_clears_on_frame_change(failures: Array) -> void:
	var layer: Node2D = Layer.new()
	layer.set_frame(RUN, "layout", 32)
	layer.set_data([{"position": Vector2(4, 5), "count": 1, "badge": "ANALYTICAL"}], 2)
	layer.set_frame(RUN, "layout", 64)
	_expect(failures, layer.unplaced_count() == 0, "frame change clears layer")
	layer.free()
