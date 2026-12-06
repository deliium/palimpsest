extends RefCounted

const Models := preload("res://scripts/protocol/comparison_models.gd")
const SourceScript := preload("res://scripts/net/comparison_source.gd")
const PanelScript := preload("res://scripts/ui/comparison_panel.gd")

const RUN := "run-v463"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const DIGEST := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


func run() -> Array:
	var failures: Array = []
	_models(failures)
	_source(failures)
	_panel(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _catalogue(view: String = "objective") -> Dictionary:
	return {
		"schema": "observer-comparison-page-v1",
		"contract": "observer-comparison-snapshot-v1",
		"run_id": RUN,
		"view": view,
		"revision": REV,
		"head_boundary": 64,
		"scopes": [
			{"scope": "run:" + RUN, "kind": "run", "run_id": RUN, "candidate_id": null},
		],
		"indicators": [
			{
				"indicator_id": "living_bodies", "family": "population",
				"unit": "bodies", "evidence_class": "objective",
				"temporal_basis": "boundary", "scope_kinds": ["run", "candidate"],
				"requires_stratum": false, "requires_shock": false,
			},
		],
		"strata": [],
		"shocks": [],
		"coverage": "complete",
		"observed": 2,
		"expected": 2,
		"sources": [{"name": "journal", "digest": DIGEST, "status": "complete"}],
	}


func _page(view: String = "objective", next_cursor: Variant = null, end_tick: int = 128) -> Dictionary:
	return {
		"schema": "observer-comparison-page-v1",
		"contract": "observer-comparison-snapshot-v1",
		"run_id": RUN,
		"view": view,
		"revision": REV,
		"head_boundary": 64,
		"scope": "run:" + RUN,
		"family": "population",
		"indicator": "living_bodies",
		"unit": "bodies",
		"stratum": null,
		"shock_id": null,
		"start": 0,
		"end": end_tick,
		"coverage": "complete",
		"reason": null,
		"rows": [
			{
				"basis_tick": 32, "boundary": 32, "interval_start": null,
				"interval_end": null, "shock_offset": null, "coverage": "complete",
				"reason": "observed", "evidence_class": "objective", "unit": "bodies",
				"value": 4, "denominator": null, "observed": null, "source_ref": DIGEST,
			},
			{
				"basis_tick": 64, "boundary": 64, "interval_start": null,
				"interval_end": null, "shock_offset": null, "coverage": "complete",
				"reason": "observed", "evidence_class": "objective", "unit": "bodies",
				"value": 0, "denominator": null, "observed": null, "source_ref": DIGEST,
			},
		],
		"next_cursor": next_cursor,
	}


func _models(failures: Array) -> void:
	var parsed := Models.parse_catalogue(_catalogue(), {"run_id": RUN, "view": "objective"})
	_expect(failures, bool(parsed.get("ok", false)), "catalogue parses")
	var page := Models.parse_page(_page(), {
		"run_id": RUN, "view": "objective", "revision": REV, "scope": "run:" + RUN,
		"family": "population", "indicator": "living_bodies", "stratum": null,
		"shock_id": null, "start": 0, "end": 128,
	})
	_expect(failures, bool(page.get("ok", false)), "page parses")
	var zero: Dictionary = page["page"]["rows"][1]
	_expect(failures, int(zero.get("value", -1)) == 0, "complete zero preserved")
	var bad := _page()
	bad["rows"][0]["value"] = 9.5
	_expect(failures, not bool(Models.parse_page(bad, {"run_id": RUN, "view": "objective", "revision": REV, "scope": "run:" + RUN, "family": "population", "indicator": "living_bodies", "stratum": null, "shock_id": null, "start": 0, "end": 128}).get("ok", false)), "non-integer rejected")
	var wrong := _page()
	wrong["view"] = "researcher"
	_expect(failures, not bool(Models.parse_page(wrong, {"run_id": RUN, "view": "objective", "revision": REV, "scope": "run:" + RUN, "family": "population", "indicator": "living_bodies", "stratum": null, "shock_id": null, "start": 0, "end": 128}).get("ok", false)), "view identity checked")


func _source(failures: Array) -> void:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	var calls: Array = []
	source.configure("https://observer.example", func(cap: String) -> String:
		return "debug-token" if cap == "debug" else "inspection-token"
	)
	source.set_transport(func(route: String, path: String, query: Dictionary, serial: int) -> void:
		calls.append({"route": route, "path": path, "query": query, "serial": serial})
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	source.set_supported(true)
	source.set_enabled(true)
	source.request_catalogue(0, {"run_id": RUN, "view": "objective"})
	source.request_catalogue(1, {"run_id": RUN, "view": "researcher"})
	_expect(failures, calls.size() == 2, "two pane requests")
	_expect(failures, str(calls[0]["path"]).contains("/observer/comparison"), "comparison path")
	source.deliver("comparison", 200, _catalogue("objective"), int(calls[0]["serial"]))
	_expect(failures, str(source.catalogue_snapshot(0).get("revision", "")) == REV, "pane A catalogue")
	_expect(failures, source.catalogue_snapshot(1).is_empty(), "pane B independent")
	source.deliver("comparison", 200, _catalogue("researcher"), int(calls[1]["serial"]))
	source.request_series(0, {
		"run_id": RUN, "view": "objective", "revision": REV,
		"scope": "run:" + RUN, "family": "population", "indicator": "living_bodies",
		"start": 0, "end": 128,
	})
	var series_serial := int(calls[-1]["serial"])
	source.request_series(0, {
		"run_id": RUN, "view": "objective", "revision": REV,
		"scope": "run:" + RUN, "family": "population", "indicator": "living_bodies",
		"start": 0, "end": 128,
	})
	source.deliver("comparison", 200, _page(), series_serial)
	_expect(failures, source.pane_snapshot(0).is_empty(), "superseded reply ignored")
	source.deliver("comparison", 200, _page(), int(calls[-1]["serial"]))
	_expect(failures, int(source.pane_snapshot(0).get("rows", []).size()) == 2, "active page lands")
	source.set_perspective(true, 2)
	calls.clear()
	source.request_catalogue(0, {"run_id": RUN, "view": "objective"})
	_expect(failures, calls.is_empty(), "perspective blocks requests")
	source.set_perspective(false, 3)
	source.request_catalogue(0, {"run_id": RUN, "view": "objective"})
	_expect(failures, calls.size() == 1, "perspective exit reopens requests")
	source.queue_free()


func _panel(failures: Array) -> void:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	var calls: Array = []
	source.configure("https://observer.example", func(_cap: String) -> String: return "token")
	source.set_transport(func(_route: String, _path: String, query: Dictionary, serial: int) -> void:
		calls.append({"query": query, "serial": serial})
	)
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	source.set_supported(true)
	source.set_enabled(true)
	var panel: Control = PanelScript.new()
	_root().add_child(panel)
	panel.setup(source)
	panel.open(RUN, true, true)
	_expect(failures, panel.is_open(), "panel opens")
	_expect(failures, calls.size() == 2, "panel requests both catalogues")
	source.deliver("comparison", 200, _catalogue("objective"), int(calls[0]["serial"]))
	_expect(failures, calls.size() == 3, "catalogue requests series")
	source.deliver("comparison", 200, _page("objective", null, 4096), int(calls[2]["serial"]))
	_expect(failures, panel._charts[0].page().get("rows", []).size() == 2, "chart adopts page")
	_expect(failures, int(panel._start_spin.value) == 0, "shared default start")
	panel.close()
	_expect(failures, not panel.is_open(), "panel closes without seek")
	panel.queue_free()
	source.queue_free()
