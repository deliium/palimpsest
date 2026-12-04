extends RefCounted

const SourceScript := preload("res://scripts/net/research_modes_source.gd")

const RUN := "run-v460"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_query_shape(failures)
	_restricted_without_debug(failures)
	_ecology_uses_inspection(failures)
	_stale_reply_ignored(failures)
	_concurrent_families(failures)
	_perspective_clears_and_rejects(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source(debug_present: bool = true, inspection_present: bool = true) -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(cap: String) -> String:
		if cap == "debug" and debug_present:
			return "debug-token"
		if cap == "inspection" and inspection_present:
			return "inspection-token"
		return ""
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(debug_present, inspection_present)
	source.set_supported(true)
	source.set_enabled(true)
	source.set_mode("SCIENCE")
	return source


func _intent(family: String = "science_hypotheses") -> Dictionary:
	var intent := {"family": family, "boundary": 64, "limit": 25}
	if family in ["epidemic_symptoms", "epidemic_spread", "ecology_changes", "ecology_disasters"]:
		intent["window_start"] = 32
	return intent


func _page(family: String, rows: Array = []) -> Dictionary:
	var history := family in ["epidemic_symptoms", "epidemic_spread", "ecology_changes", "ecology_disasters"]
	return {
		"schema_version": "observer-research-mode-v1",
		"family": family,
		"run_id": RUN,
		"boundary": 64,
		"window_start": 32 if history else null,
		"evidence_class": (
			"objective"
			if family in ["ecology_changes", "ecology_disasters"]
			else "subjective_evidence"
		),
		"availability": "available",
		"reason": null,
		"revision": REV,
		"publication_id": null,
		"rows": rows,
		"next_after_key": null,
	}


func _query_shape(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent(), true)
	_expect(failures, calls.size() == 1, "one scope starts one request")
	_expect(failures, str(calls[0]["path"]).ends_with("/observer/research-modes"), "research path")
	_expect(failures, int(calls[0]["query"].get("boundary", -1)) == 64, "boundary query")
	_expect(failures, not calls[0]["query"].has("window_start"), "snapshot has no window")
	source.deliver("research_modes", 200, JSON.stringify(_page("science_hypotheses", [{
		"row_kind": "science_hypothesis",
		"row_id": "hyp-a",
		"hypothesis_token": "hyp-a",
		"status": "active",
		"window_index": 1,
		"declared_location_id": "loc-a",
		"coverage": "complete",
	}])))
	var states: Dictionary = source.states_snapshot()
	_expect(failures, states.has("science_hypotheses"), "lane page lands")
	_expect(failures, str(states.get("science_hypotheses", {}).get("revision", "")) == REV, "revision retained")
	source.queue_free()


func _restricted_without_debug(failures: Array) -> void:
	var source := _source(false, true)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent(), true)
	_expect(failures, calls.is_empty(), "missing debug dispatches nothing")
	_expect(failures, bool(source.states_snapshot().get("science_hypotheses", {}).get("restricted", false)), "restricted state")
	source.queue_free()


func _ecology_uses_inspection(failures: Array) -> void:
	var source := _source(false, true)
	source.set_mode("ECOLOGY")
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent("ecology_changes"), true)
	_expect(failures, calls.size() == 1, "inspection alone dispatches ecology")
	source.queue_free()


func _stale_reply_ignored(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent(), true)
	source.request_scope(_intent(), true)
	source.deliver("research_modes", 200, JSON.stringify(_page("science_hypotheses")), 1)
	_expect(failures, source.states_snapshot().is_empty(), "stale reply ignored")
	source.queue_free()


func _concurrent_families(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query, "serial": serial})
	)
	source.request_scope(_intent(), true)
	source.request_scope(_intent("science_models"), true)
	_expect(failures, calls.size() == 2, "two families dispatch independently")
	for call in calls:
		var family := str((call["query"] as Dictionary).get("family", ""))
		source.deliver("research_modes", 200, JSON.stringify(_page(family)), int(call["serial"]))
	var states: Dictionary = source.states_snapshot()
	_expect(failures, states.has("science_hypotheses"), "first family lands")
	_expect(failures, states.has("science_models"), "second family lands")
	source.queue_free()


func _perspective_clears_and_rejects(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent(), true)
	source.set_perspective(true, 2)
	source.deliver("research_modes", 200, JSON.stringify(_page("science_hypotheses")), 1)
	_expect(failures, source.states_snapshot().is_empty(), "late result after perspective ignored")
	var before := calls.size()
	source.request_scope(_intent(), true)
	_expect(failures, calls.size() == before, "perspective blocks dispatch")
	source.queue_free()
