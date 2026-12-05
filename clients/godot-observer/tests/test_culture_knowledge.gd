extends RefCounted

const Models := preload("res://scripts/protocol/culture_knowledge_models.gd")
const Source := preload("res://scripts/net/culture_knowledge_source.gd")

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
	var first := source.state_snapshot()
	source.set_scope({"view": "researcher", "family": "vocabulary", "owner_id": null, "revision": REV})
	_expect(failures, first.is_empty() and source.state_snapshot().is_empty(), "scope clear")
	source.free()
