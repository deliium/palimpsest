extends RefCounted

const SourceScript := preload("res://scripts/net/diplomacy_conflict_source.gd")
const Models := preload("res://scripts/protocol/diplomacy_conflict_models.gd")

const RUN := "run-v458"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_root_checks(failures)
	_page_and_lineage(failures)
	_restricted_without_debug(failures)
	_stale_reply_ignored(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source() -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(cap: String) -> String:
		return "debug-token" if cap == "debug" else "inspect-token"
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	source.set_supported(true)
	source.set_enabled(true)
	return source


func _page(family: String, authority: String, rows: Array) -> Dictionary:
	return {
		"schema_version": Models.SCHEMA,
		"run_id": RUN,
		"family": family,
		"authority": authority,
		"tick": 5,
		"through_sequence": null,
		"publication_boundary": 5,
		"revision": REV,
		"coverage": {
			"status": "available", "reason": null, "completeness": "complete",
			"publication_boundary": 5,
		},
		"items": rows,
		"next_cursor": null,
	}


func _row(row_id: String) -> Dictionary:
	return {
		"row_id": row_id, "kind": "claim", "status": "asserted",
		"start_tick": null, "end_tick": null, "attribution": [],
		"anchors": [], "truncated": false,
	}


func _root_checks(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope({"tick": 5, "through_sequence": null, "families": ["territorial_claims"]}, true)
	_expect(failures, calls.size() == 1, "one family starts one request")
	_expect(failures, str(calls[0]["path"]).contains("/observer/diplomacy-conflict"), "sidecar path")
	_expect(failures, str(calls[0]["query"].get("family", "")) == "territorial_claims", "family query")
	source.queue_free()


func _page_and_lineage(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope({"tick": 5, "through_sequence": null, "families": ["treaties"]}, true)
	source.deliver("diplomacy_conflict", 200, JSON.stringify(_page("treaties", "SUBJECTIVE", [
		{"row_id": "treaty-1", "kind": "treaty", "status": "active",
		 "start_tick": 1, "end_tick": 5, "attribution": ["owner-1"],
		 "anchors": [], "truncated": false},
	])))
	var states: Dictionary = source.states_snapshot()
	_expect(failures, states.has("treaties"), "valid page lands")
	_expect(failures, str(states.get("treaties", {}).get("revision", "")) == REV, "revision retained")
	source.request_lineage("treaties", "treaty-1")
	_expect(failures, calls.size() == 2, "lineage starts one request")
	_expect(failures, str(calls[1]["path"]).contains("/treaties/treaty-1/lineage"), "lineage path")
	var lineage := {
		"schema_version": Models.SCHEMA, "run_id": RUN, "family": "treaties",
		"authority": "SUBJECTIVE", "tick": 5, "through_sequence": null,
		"publication_boundary": 5, "revision": REV,
		"coverage": {"status": "available", "reason": null, "completeness": "complete", "publication_boundary": 5},
		"items": [], "next_cursor": null, "row_id": "treaty-1",
		"links": [{"relation": "predecessor_version", "from_version_id": "ver-1",
			"to_version_id": "ver-2", "episode_id": null, "event": null}],
		"unavailable_link_count": 0,
	}
	source.deliver("diplomacy_conflict", 200, JSON.stringify(lineage))
	_expect(failures, source.lineage_snapshot().get("links", []).size() == 1, "lineage lands")
	source.queue_free()


func _restricted_without_debug(failures: Array) -> void:
	var source := _source()
	source.set_credentials(true, false)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append(path)
	)
	source.request_scope({"tick": 5, "through_sequence": null, "families": ["territorial_claims"]}, true)
	_expect(failures, calls.is_empty(), "debug lane sends no request without a debug credential")
	var states: Dictionary = source.states_snapshot()
	_expect(failures, bool(states.get("territorial_claims", {}).get("restricted", false)), "restricted lane is explicit")
	source.queue_free()


func _stale_reply_ignored(failures: Array) -> void:
	var source := _source()
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary, _serial: int) -> void: pass)
	source.request_scope({"tick": 5, "through_sequence": null, "families": ["treaties"]}, true)
	source.deliver("diplomacy_conflict", 200, JSON.stringify(_page("treaties", "SUBJECTIVE", [_row("a")])), 0)
	_expect(failures, source.states_snapshot().is_empty(), "stale serial cannot repaint")
	source.queue_free()
