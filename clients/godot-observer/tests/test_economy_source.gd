extends RefCounted

const SourceScript := preload("res://scripts/net/economy_source.gd")

const RUN := "run-v459"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const PRODUCT := "product:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


func run() -> Array:
	var failures: Array = []
	_root_checks(failures)
	_catalog_then_page(failures)
	_restricted_without_debug(failures)
	_stale_reply_ignored(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source(debug_present: bool = true) -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(cap: String) -> String:
		return "debug-token" if cap == "debug" else ""
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(debug_present)
	source.set_supported(true)
	source.set_enabled(true)
	return source


func _scope() -> Dictionary:
	return {"tick": 64, "publication_cutoff": 64, "window_index": 1, "selector": null}


func _expected_base(family: String) -> Dictionary:
	return {
		"protocol": "observer-economy-v1", "run_id": RUN, "family": family,
		"authority": "subjective" if family == "credit-debt" else "analytical",
		"coverage": "complete", "reason": "none",
		"tick": 64, "publication_cutoff": 64, "window_index": 1,
		"selector": null, "window_start": 32, "window_end": 64,
		"terminal_partial": false, "publication_boundary": 64,
		"revision": REV, "rows": [], "selectors": [], "next_cursor": null,
	}


func _root_checks(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_scope(), ["trade"], true)
	_expect(failures, calls.size() == 1, "one family starts one request")
	_expect(failures, str(calls[0]["path"]).contains("/observer/economy/trade"), "economy path")
	_expect(failures, int(calls[0]["query"].get("tick", -1)) == 64, "tick query")
	_expect(failures, int(calls[0]["query"].get("window_index", -1)) == 1, "window query")
	source.queue_free()


func _catalog_then_page(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_scope(), ["resource-flows"], true)
	_expect(failures, calls.size() == 1 and str(calls[0]["path"]).ends_with("/catalog"), "catalog first")
	var catalog := _expected_base("catalog")
	catalog["selectors"] = [{"selector_key": PRODUCT, "label": "bread"}]
	source.deliver("economy", 200, JSON.stringify(catalog))
	_expect(failures, source.catalog_snapshot().get("selectors", []).size() == 1, "catalog lands")
	_expect(failures, calls.size() == 2 and str(calls[1]["path"]).ends_with("/resource-flows"), "lane after catalog")
	var page := _expected_base("resource-flows")
	page["rows"] = [{
		"row_type": "resource_activity", "row_id": "eco-" + "c".repeat(64),
		"window_index": 1, "coverage": "complete",
		"selector_keys": [PRODUCT], "location_id": "loc-a",
		"activity": "harvested", "observed_item_count": 1,
	}]
	source.deliver("economy", 200, JSON.stringify(page))
	var states: Dictionary = source.states_snapshot()
	_expect(failures, states.has("resource-flows"), "lane page lands")
	_expect(failures, str(states.get("resource-flows", {}).get("revision", "")) == REV, "revision retained")
	source.queue_free()


func _restricted_without_debug(failures: Array) -> void:
	var source := _source(false)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_scope(), ["trade"], true)
	_expect(failures, calls.is_empty(), "missing debug dispatches nothing")
	_expect(failures, bool(source.states_snapshot().get("trade", {}).get("restricted", false)), "restricted state")
	source.queue_free()


func _stale_reply_ignored(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_scope(), ["trade"], true)
	source.request_scope({"tick": 65, "publication_cutoff": 65, "window_index": 2, "selector": null}, ["trade"], true)
	source.deliver("economy", 200, JSON.stringify(_expected_base("trade")), 1)
	_expect(failures, source.states_snapshot().is_empty(), "stale reply ignored")
	source.queue_free()
