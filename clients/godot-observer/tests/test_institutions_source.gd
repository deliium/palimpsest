extends RefCounted

const SourceScript := preload("res://scripts/net/institutions_source.gd")

const RUN := "run-v461"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_page_request_shape(failures)
	_restricted_without_debug(failures)
	_stale_reply_ignored(failures)
	_perspective_clears_and_rejects(failures)
	_occurrence_shape(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source(debug_present: bool = true) -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure(
		"https://observer.example",
		func(_cap: String) -> String: return "debug-token" if debug_present else ""
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(debug_present)
	source.set_supported(true)
	source.set_enabled(true)
	return source


func _page(family: String, rows: Array = []) -> Dictionary:
	return {
		"schema_version": "observer-institutions-page-v1",
		"run_id": RUN,
		"family": family,
		"organization_id": null,
		"boundary": 8,
		"lane": null,
		"revision": REV,
		"availability": "complete",
		"reason_code": null,
		"rows": rows,
		"next_cursor": null,
	}


func _intent() -> Dictionary:
	return {
		"family": "organizations",
		"boundary": 8,
		"organization_id": null,
		"lane": null,
		"revision": null,
		"limit": 25,
	}


func _page_request_shape(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(
		func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
			calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_page(_intent())
	_expect(failures, calls.size() == 1, "one page starts one request")
	_expect(
		failures, str(calls[0]["path"]).ends_with("/observer/institutions"), "institutions path"
	)
	_expect(failures, int(calls[0]["query"].get("boundary", -1)) == 8, "boundary query")
	_expect(failures, not calls[0]["query"].has("organization_id"), "no organization")
	source.queue_free()


func _restricted_without_debug(failures: Array) -> void:
	var source := _source(false)
	var calls: Array = []
	source.set_transport(
		func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void:
			calls.append(true)
	)
	source.request_page(_intent())
	_expect(failures, calls.is_empty(), "missing debug dispatches nothing")
	_expect(
		failures,
		bool(source.states_snapshot().get("organizations|", {}).get("restricted", false)),
		"restricted state"
	)
	source.queue_free()


func _stale_reply_ignored(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(
		func(_lane: String, _path: String, query: Dictionary, serial: int) -> void:
			calls.append({"serial": serial, "query": query})
	)
	source.request_page(_intent())
	source.request_page(_intent())
	source.deliver(
		"institutions", 200, JSON.stringify(_page("organizations")), int(calls[0]["serial"])
	)
	_expect(failures, source.states_snapshot().is_empty(), "stale reply ignored")
	source.queue_free()


func _perspective_clears_and_rejects(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(
		func(_lane: String, _path: String, query: Dictionary, serial: int) -> void:
			calls.append({"serial": serial, "query": query})
	)
	source.request_page(_intent())
	source.set_perspective(true, 2)
	source.deliver(
		"institutions", 200, JSON.stringify(_page("organizations")), int(calls[0]["serial"])
	)
	_expect(failures, source.states_snapshot().is_empty(), "late result ignored")
	source.request_page(_intent())
	_expect(failures, calls.size() == 1, "perspective blocks dispatch")
	source.queue_free()


func _occurrence_shape(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(
		func(_lane: String, path: String, query: Dictionary, _serial: int) -> void:
			calls.append({"path": path, "query": query})
	)
	(
		source
		. request_occurrence(
			{
				"boundary": 8,
				"revision": REV,
				"organization_id": "org-one",
				"row_id": "case-one",
			}
		)
	)
	_expect(failures, calls.size() == 1, "occurrence dispatches")
	_expect(failures, str(calls[0]["path"]).ends_with("/occurrences/case-one"), "occurrence path")
	_expect(failures, str(calls[0]["query"].get("revision", "")) == REV, "occurrence revision")
	source.queue_free()
