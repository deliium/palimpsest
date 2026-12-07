extends RefCounted

const SourceScript := preload("res://scripts/net/agent_symptom_source.gd")
const CollapseSourceScript := preload("res://scripts/net/collapse_history_source.gd")
const CollapsePanel := preload("res://scripts/ui/collapse_history_panel.gd")

const RUN := "run-v467"
const AGENT := "agent-1"
const BODY := "body-1"


func run() -> Array:
	var failures: Array = []
	_query_and_cue(failures)
	_null_cue_is_covered_absence(failures)
	_identity_mismatch_rejected(failures)
	_stale_tick_rejected(failures)
	_restricted_and_clear(failures)
	_hidden_state_not_read(failures)
	_collapse_request_and_sections(failures)
	_collapse_identity_and_perspective(failures)
	_collapse_panel(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source(agent_visible: bool = true) -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(cap: String) -> String:
		return "agent-token" if cap == "agent_visible" and agent_visible else ""
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(agent_visible)
	source.set_supported(true)
	source.set_enabled(true)
	source.set_target(AGENT, 12)
	return source


func _page(cue: Variant = "unwell", tick: int = 12, agent: String = AGENT) -> Dictionary:
	return {
		"run_id": RUN,
		"tick": tick,
		"agent_id": agent,
		"entity_id": BODY,
		"surface": "agent_visible",
		"availability": "available",
		"symptom_cue": cue,
		"reason_code": null,
	}


func _query_and_cue(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request()
	var serial: int = source.last_serial()
	_expect(failures, calls.size() == 1, "one request")
	_expect(failures, str(calls[0]["path"]).ends_with("/observation/symptom-cue"), "symptom path")
	_expect(failures, int(calls[0]["query"].get("tick", -1)) == 12, "tick query")
	source.deliver("symptom_cue", 200, _page("unwell"), serial)
	_expect(failures, str(source.state_snapshot().get("cue", "")) == "unwell", "unwell cue")
	_expect(failures, str(source.state_snapshot().get("availability", "")) == "available", "available")
	source.queue_free()


func _null_cue_is_covered_absence(failures: Array) -> void:
	var source := _source()
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		pass
	)
	source.request()
	var serial: int = source.last_serial()
	source.deliver("symptom_cue", 200, _page(null), serial)
	_expect(failures, source.state_snapshot().get("cue", "missing") == null, "null cue retained")
	_expect(failures, str(source.state_snapshot().get("availability", "")) == "available", "null is available")
	source.queue_free()


func _identity_mismatch_rejected(failures: Array) -> void:
	var source := _source()
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		pass
	)
	source.request()
	var serial: int = source.last_serial()
	source.deliver("symptom_cue", 200, _page("unwell", 12, "agent-2"), serial)
	_expect(failures, source.state_snapshot().get("cue", "missing") == null, "mismatch has no cue")
	_expect(failures, str(source.state_snapshot().get("reason", "")) == "identity_mismatch", "mismatch reason")
	source.queue_free()


func _stale_tick_rejected(failures: Array) -> void:
	var source := _source()
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		pass
	)
	source.request()
	var serial: int = source.last_serial()
	source.deliver("symptom_cue", 200, _page("unwell", 11), serial)
	_expect(failures, source.state_snapshot().get("cue", "missing") == null, "stale has no cue")
	_expect(failures, str(source.state_snapshot().get("reason", "")) == "identity_mismatch", "stale reason")
	source.queue_free()


func _restricted_and_clear(failures: Array) -> void:
	var source := _source(false)
	var calls: Array = []
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		calls.append(1)
	)
	source.request()
	_expect(failures, calls.is_empty(), "missing credential dispatches nothing")
	_expect(failures, str(source.state_snapshot().get("reason", "")) == "restricted", "restricted state")
	source.set_target("agent-2", 13)
	_expect(failures, source.state_snapshot().get("cue", "missing") == null, "target change clears")
	source.queue_free()


func _hidden_state_not_read(failures: Array) -> void:
	var source := _source()
	var page := _page("unwell")
	page["infected"] = true
	page["disease_state"] = "active"
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		pass
	)
	source.request()
	var serial: int = source.last_serial()
	source.deliver("symptom_cue", 200, page, serial)
	var state: Dictionary = source.state_snapshot()
	_expect(failures, not state.has("infected"), "infected not surfaced")
	_expect(failures, not state.has("disease_state"), "disease state not surfaced")
	_expect(failures, str(state.get("cue", "")) == "unwell", "only cue surfaced")
	source.queue_free()


func _collapse_source(debug_present: bool = true) -> Node:
	var source: Node = CollapseSourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(cap: String) -> String:
		return "debug-token" if cap == "debug" and debug_present else ""
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(debug_present)
	source.set_supported(true)
	source.set_enabled(true)
	source.set_perspective(false, 1)
	return source


func _collapse_page() -> Dictionary:
	return {
		"family": "collapse-recovery",
		"run_id": RUN,
		"revision": "a".repeat(64),
		"boundary": 64,
		"coverage_reason": null,
		"sections": [
			{"section_id": "collapse-recovery-axes", "rows": []},
			{"section_id": "collapse-recovery-episodes", "rows": []},
			{"section_id": "collapse-recovery-lineage", "rows": []},
		],
	}


func _collapse_request_and_sections(failures: Array) -> void:
	var source := _collapse_source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request()
	_expect(failures, calls.size() == 1, "collapse request")
	_expect(failures, str(calls[0]["path"]).ends_with("/research/reports/collapse-recovery"), "collapse path")
	_expect(failures, int(calls[0]["query"].get("limit", -1)) == 25, "collapse limit")
	source.deliver("collapse_history", 200, _collapse_page(), source.last_serial())
	var state: Dictionary = source.state_snapshot()
	_expect(failures, int(state.get("sections", []).size()) == 3, "three sections")
	_expect(failures, str(state.get("revision", "")).length() == 64, "revision pinned")
	source.queue_free()


func _collapse_identity_and_perspective(failures: Array) -> void:
	var restricted := _collapse_source(false)
	var calls: Array = []
	restricted.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		calls.append(1)
	)
	restricted.request()
	_expect(failures, calls.is_empty(), "collapse restricted without debug")
	restricted.set_perspective(true, 2)
	calls.clear()
	restricted.request()
	_expect(failures, calls.is_empty(), "collapse suppressed in perspective")
	restricted.queue_free()

	var source := _collapse_source(true)
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
		pass
	)
	source.request()
	var page := _collapse_page()
	page["run_id"] = "other-run"
	source.deliver("collapse_history", 200, page, source.last_serial())
	_expect(failures, str(source.state_snapshot().get("reason", "")) == "identity_mismatch", "collapse identity mismatch")
	source.queue_free()


func _collapse_panel(failures: Array) -> void:
	var panel: Control = CollapsePanel.new()
	_root().add_child(panel)
	panel.open()
	panel.set_state({
		"revision": "b".repeat(64),
		"boundary": 64,
		"coverage_reason": null,
		"sections": [
			{"section_id": "collapse-recovery-axes", "rows": [{"label": "run:population"}]},
			{"section_id": "collapse-recovery-episodes", "rows": []},
			{"section_id": "collapse-recovery-lineage", "rows": []},
		],
	})
	_expect(failures, panel.current_revision().length() == 64, "panel revision")
	_expect(failures, panel.visible, "panel opens")
	panel.set_state({"revision": "short", "sections": []})
	_expect(failures, not panel.visible, "invalid revision clears panel")
	_expect(failures, panel.current_revision() == "", "invalid revision cleared")
	panel.queue_free()
