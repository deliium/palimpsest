extends RefCounted

## Read-contract tests for the multiscale source and its pure adapters.

const SourceScript := preload("res://scripts/net/multiscale_source.gd")
const Models := preload("res://scripts/protocol/multiscale_models.gd")

const RUN := "run-multiscale"


func run() -> Array:
	var failures: Array = []
	_event_window_and_clip(failures)
	_event_lanes(failures)
	_agent_body_filter(failures)
	_event_tail_first(failures)
	_source_generations(failures)
	_optional_lane_gating(failures)
	_v4_and_claims_parsing(failures)
	_v4_continuation(failures)
	_claims_recheck(failures)
	_latest_wins(failures)
	_pending_scope_supersedes(failures)
	_credential_generation_isolation(failures)
	_layout_owner_and_claims_prefix(failures)
	_capture_off_lanes(failures)
	_frame_summary(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _source() -> Node:
	var source: Node = SourceScript.new()
	_root().add_child(source)
	source.configure("https://observer.example", func(_cap: String) -> String: return "token")
	source.set_context(RUN, 1, 1)
	source.set_credentials(true, true)
	source.set_capabilities(true)
	return source


func _intent(lens: String = "location", scope: Dictionary = {}) -> Dictionary:
	return {
		"run_id": RUN,
		"tick": 40,
		"through_sequence": null,
		"lens": lens,
		"scope": scope if not scope.is_empty() else {
			"scope_kind": "location",
			"scope_id": "loc-a",
			"anchors": {"location_id": "loc-a", "entity_id": "", "agent_id": "", "region_id": "region-north"},
		},
	}


func _event(tick: int, sequence: int, type_name: String = "AGENT_WAITED", origin: Variant = "loc-a") -> Dictionary:
	return {
		"protocol_version": "observer-protocol-v1",
		"type": type_name,
		"event_id": "ev-%d-%d" % [tick, sequence],
		"tick": tick,
		"sequence": sequence,
		"origin_location_id": origin,
	}


func _page(rows: Array, cursor: Variant, run_id: String = RUN) -> Dictionary:
	var payload := {"run_id": run_id, "count": rows.size(), "events": rows, "limit": 50}
	if cursor != null:
		payload["scan_cursor"] = cursor
	return payload


func _event_window_and_clip(failures: Array) -> void:
	var window := Models.event_window(40, 3)
	_expect(failures, int(window["lower_tick"]) == 9, "window starts 31 ticks before the boundary")
	var rows := [
		_event(8, 0),
		_event(9, 0),
		_event(40, 3),
		_event(40, 4),
		_event(41, 0),
	]
	var clipped := Models.clip_events(rows, window)
	_expect(failures, clipped["rows"].size() == 2, "clip keeps lower bound and sequence prefix")
	_expect(failures, int(clipped["rows"][0]["tick"]) == 40, "clip sorts descending")
	_expect(failures, int(clipped["dropped_below"]) == 1, "clip counts rows below the window")
	var duplicate := [ _event(40, 1), _event(40, 1) ]
	var deduped := Models.clip_events(duplicate, window)
	_expect(failures, deduped["rows"].size() == 1, "clip deduplicates equal keys")
	var conflict := [ _event(40, 1), _event(40, 1) ]
	conflict[1]["event_id"] = "other"
	_expect(failures, bool(Models.clip_events(conflict, window)["conflict"]), "conflicting duplicate is rejected")
	_expect(failures, not bool(Models.page_complete({"scan_cursor": {"after_tick": 40, "after_sequence": 2}}, window, 0)), "same-key cursor does not prove completion")


func _event_lanes(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent(), true)
	_expect(failures, calls.size() == 1, "first scope starts one lane")
	_expect(failures, str(calls[0]["lane"]) == "events", "objective events run first")
	_expect(failures, str(calls[0]["query"].get("include_scan_cursor", "")) == "true", "scan cursor is requested")
	_expect(failures, int(calls[0]["query"].get("limit", 0)) == 50, "objective page limit")
	_expect(failures, str(calls[0]["query"].get("location_id", "")) == "loc-a", "location lens filters by location")

	var prefix_intent := _intent()
	prefix_intent["through_sequence"] = 3
	source.request_scope(prefix_intent, true)
	source.deliver("events", 200, JSON.stringify(_page([
		_event(39, 0),
		_event(40, 2),
		_event(40, 5),
	], {"after_tick": 41, "after_sequence": 0})))
	var state: Dictionary = source.lanes.get("events", {})
	_expect(failures, str(state.get("status", "")) == "available", "crossed upper cursor proves completion")
	_expect(failures, int(state.get("row_count", 0)) == 2, "prefix clips the boundary sequence")
	var prefix_rows: Array = state.get("rows", [])
	var saw_prefix := false
	var saw_later := false
	for row in prefix_rows:
		if int(row.get("tick", -1)) == 40 and int(row.get("sequence", -1)) == 2:
			saw_prefix = true
		if int(row.get("tick", -1)) == 40 and int(row.get("sequence", -1)) == 5:
			saw_later = true
	_expect(failures, saw_prefix, "prefix keeps the last sequence at the boundary")
	_expect(failures, not saw_later, "prefix excludes a later same-tick event")
	_expect(failures, bool(source.lanes.has("events")), "events lane remains current")

	source.clear("test")
	source.set_research(false)
	source.set_claims(false)
	source.request_scope(_intent(), true)
	source.deliver("events", 200, JSON.stringify(_page([_event(39, 0)], null)))
	var legacy: Dictionary = source.lanes.get("events", {})
	_expect(failures, str(legacy.get("status", "")) == "partial", "legacy page without progress is partial")
	_expect(failures, str(legacy.get("reason_code", "")) == "legacy_scan_unproved", "legacy reason is explicit")

	source.clear("test")
	source.request_scope(_intent(), true)
	var many: Array = []
	for index in 120:
		many.append(_event(20 + (index % 20), index, "AGENT_WAITED"))
	source.deliver("events", 200, JSON.stringify(_page(many, {"after_tick": 41, "after_sequence": 0})))
	var capped: Dictionary = source.lanes.get("events", {})
	_expect(failures, capped.get("rows", []).size() <= Models.MAX_EVENT_ROWS, "objective display row cap")
	_expect(failures, bool(capped.get("truncated", false)), "display cap is labelled")

	source.clear("test")
	source.request_scope(_intent("region", {
		"scope_kind": "region",
		"scope_id": "region-north",
		"anchors": {"location_id": "", "entity_id": "", "agent_id": "", "region_id": "region-north"},
	}), true)
	var world := _world()
	source._intent["world"] = world
	source.deliver("events", 200, JSON.stringify(_page([
		_event(39, 0, "AGENT_WAITED", "loc-a"),
		_event(39, 1, "AGENT_WAITED", "loc-b"),
		_event(39, 2, "PROJECT_COMPLETED", "loc-a"),
	], {"after_tick": 41, "after_sequence": 0})))
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 37, "after_sequence": 0})))
	var region_rows: Array = source.lanes.get("events", {}).get("rows", [])
	_expect(failures, region_rows.size() == 1, "region lens keeps exact endpoint membership")
	_expect(failures, str(region_rows[0].get("type", "")) == "PROJECT_COMPLETED", "region keeps curated major events")
	source.free()


func _agent_body_filter(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	var agent_intent := _intent("agent", {
		"scope_kind": "agent",
		"scope_id": "body-a",
		"anchors": {
			"entity_id": "body-a",
			"agent_id": "registration-a",
			"location_id": "loc-a",
			"region_id": "region-north",
		},
	})
	source.request_scope(agent_intent, true)
	_expect(failures, calls.size() == 1, "agent scope starts one lane")
	_expect(
		failures,
		str(calls[0]["query"].get("agent_id", "")) == "body-a",
		"agent receipts filter by the displayed body entity_id",
	)
	source.clear("test")
	calls.clear()
	var null_registration := _intent("agent", {
		"scope_kind": "agent",
		"scope_id": "body-null",
		"anchors": {
			"entity_id": "body-null",
			"agent_id": "",
			"location_id": "loc-a",
			"region_id": "region-north",
		},
	})
	source.request_scope(null_registration, true)
	_expect(failures, calls.size() == 1, "agent scope without registration still reads by body")
	_expect(
		failures,
		str(calls[0]["query"].get("agent_id", "")) == "body-null",
		"null registration does not widen the agent feed",
	)
	source.free()


func _event_tail_first(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source.request_scope(_intent("agent", {
		"scope_kind": "agent",
		"scope_id": "body-a",
		"anchors": {"entity_id": "body-a", "agent_id": "a", "location_id": "loc-a", "region_id": "region-north"},
	}), true)
	_expect(failures, calls.size() == 1, "tail scan starts one request")
	_expect(failures, int(calls[0]["query"].get("after_tick", -1)) == 36, "tail starts four ticks before the boundary")
	_expect(failures, int(calls[0]["query"].get("after_sequence", -1)) == Models.MAX_SEQUENCE, "tail uses the exclusive fence")
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 2)], {"after_tick": 41, "after_sequence": 0})))
	_expect(failures, calls.size() == 2, "earlier span follows the completed tail")
	_expect(failures, int(calls[1]["query"].get("after_tick", -1)) == 8, "earlier span starts at the window lower bound")
	_expect(failures, int(calls[1]["query"].get("after_sequence", -1)) == Models.MAX_SEQUENCE, "earlier span uses the exclusive fence")
	source.deliver("events", 200, JSON.stringify(_page([_event(10, 0)], {"after_tick": 37, "after_sequence": 0})))
	var state: Dictionary = source.lanes.get("events", {})
	_expect(failures, str(state.get("status", "")) == "available", "both intervals can complete")
	_expect(failures, int(state.get("row_count", 0)) == 2, "tail and earlier receipts are merged")
	source.free()


func _source_generations(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, _path: String, _query: Dictionary) -> void:
		calls.append(lane)
	)
	source.request_scope(_intent(), true)
	source.deliver("events", 403, "{}")
	var restricted: Dictionary = source.lanes.get("events", {})
	_expect(failures, str(restricted.get("reason_code", "")) == "restricted", "403 is restricted")
	_expect(failures, bool(restricted.get("retry", false)), "restricted lane offers retry")

	source.request_scope(_intent(), true)
	source.deliver("events", 503, "{}")
	_expect(failures, str(source.lanes.get("events", {}).get("reason_code", "")) == "http_503", "503 is visible")

	source.request_scope(_intent(), true)
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 41, "after_sequence": 0})))
	var first_serial: Dictionary = source.lanes.get("events", {}).duplicate(true)
	source.deliver("events", 500, "{}")
	_expect(failures, source.lanes.get("events", {}) == first_serial, "superseded callback is ignored")

	source.request_scope(_intent(), true)
	source.set_credentials(false, false)
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 41, "after_sequence": 0})))
	_expect(failures, source.lanes.is_empty(), "credential change purges lanes")

	source.request_scope(_intent(), true)
	source._intent["run_id"] = RUN
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 41, "after_sequence": 0}, "other-run")))
	_expect(failures, str(source.lanes.get("events", {}).get("reason_code", "")) == "run_mismatch", "wrong run is rejected")

	source.free()


func _optional_lane_gating(failures: Array) -> void:
	var source := _source()
	source.set_research(false)
	var order: Array = source._lane_order(source._normalize_intent(_intent("settlement")))
	_expect(failures, order == ["events"], "optional lanes stay off by default")
	source.set_research(true)
	order = source._lane_order(source._normalize_intent(_intent("settlement")))
	_expect(failures, order == ["events", "settlements", "institutions"], "settlement lanes follow events")
	order = source._lane_order(source._normalize_intent(_intent("region")))
	_expect(failures, "trade" in order and "organizations" in order and "macro_society" in order, "region analytical pairs")
	source.set_claims(true)
	order = source._lane_order(source._normalize_intent(_intent("world")))
	_expect(failures, order[-1] == "claims", "claims run last")
	source.set_capabilities(false)
	source.set_claims(false)
	order = source._lane_order(source._normalize_intent(_intent("world")))
	_expect(failures, not ("trade" in order), "missing discovery suppresses analytical pairs")
	source.set_credentials(true, false)
	source.set_research(true)
	order = source._lane_order(source._normalize_intent(_intent("settlement")))
	_expect(failures, order == ["events"], "debug credential gates optional lanes")
	source.free()


func _v4_payload(family: String) -> Dictionary:
	var rows: Array = []
	if family == "trade":
		rows = [
			{"key": "a", "corridor_id": "c1", "window_index": 2, "origin_id": "loc-a", "destination_id": "loc-b", "transfer_count": 4},
			{"key": "b", "corridor_id": "c2", "window_index": 2, "origin_id": "loc-a", "destination_id": "loc-c", "transfer_count": 4},
			{"key": "c", "corridor_id": "c0", "window_index": 1, "origin_id": "loc-a", "destination_id": "loc-b", "transfer_count": 9},
		]
	elif family == "organizations":
		rows = [
			{"key": "o1", "organization_id": "org-b", "status": "disputed", "first_tick": 1, "last_tick": 5},
			{"key": "o2", "organization_id": "org-a", "status": "recognized", "first_tick": 2, "last_tick": 9},
		]
	else:
		rows = [{"key": "m1", "window_index": 1, "tick_start": 0, "tick_end": 10, "candidate_count": 2, "overlap_person_count": 1, "known_person_count": 6}]
	return {
		"schema_version": "observer-v4-representation-v1",
		"run_id": RUN,
		"channel": "ANALYTICAL",
		"family": family,
		"requested_cursor": {"tick": 10},
		"resolved_cursor": {"tick": 10},
		"coverage": {"status": "available", "basis": "retained_publication", "completeness": "complete", "evidence_from_tick": 10, "evidence_through_tick": 10},
		"revision": "a" if family == "organizations" else "b",
		"publication_id": "pub" if family != "organizations" else null,
		"rows": rows,
		"next_after_key": null,
	}


func _v4_and_claims_parsing(failures: Array) -> void:
	var expected := {"run_id": RUN, "family": "trade", "tick": 10, "through_sequence": null, "revision": "b"}
	var parsed := Models.parse_v4_page(_v4_payload("trade"), expected)
	_expect(failures, bool(parsed.get("ok", false)), "trade page parses")
	var ranked := Models.rank_trade(parsed["rows"])
	_expect(failures, int(ranked["window_index"]) == 2, "highest loaded window is selected")
	_expect(failures, str(ranked["rows"][0]["corridor_id"]) == "c1", "trade ties break by stable id")
	_expect(failures, ranked["rows"].size() == 2, "older windows are not mixed")

	var wrong_revision := Models.parse_v4_page(_v4_payload("trade"), {
		"run_id": RUN, "family": "trade", "tick": 10, "through_sequence": null, "revision": "c",
	})
	_expect(failures, str(wrong_revision.get("reason_code", "")) == "revision_mismatch", "changed revision is rejected")
	var wrong_family := Models.parse_v4_page(_v4_payload("trade"), {
		"run_id": RUN, "family": "organizations", "tick": 10, "through_sequence": null,
	})
	_expect(failures, str(wrong_family.get("reason_code", "")) == "family_mismatch", "wrong family is rejected")
	var orgs := Models.parse_v4_page(_v4_payload("organizations"), {
		"run_id": RUN, "family": "organizations", "tick": 10, "through_sequence": null,
	})
	_expect(failures, bool(orgs.get("ok", false)), "organization page accepts absent publication id")
	var ranked_orgs := Models.rank_organizations(orgs["rows"])
	_expect(failures, str(ranked_orgs[0]["organization_id"]) == "org-a", "recognized organizations rank first")
	var macro := Models.parse_v4_page(_v4_payload("macro-society-analytics"), {
		"run_id": RUN, "family": "macro-society-analytics", "tick": 10, "through_sequence": null,
	})
	_expect(failures, bool(macro.get("ok", false)), "macro page parses")

	var world := _world()
	var filtered := Models.filter_trade_endpoints(parsed["rows"], world, "region-north")
	_expect(failures, filtered.is_empty(), "region trade drops cross-region endpoints")

	var summary := Models.parse_claims_summary({
		"run_id": RUN, "publication_id": "pub-1", "digest": "d", "coverage": "available", "claim_count": 1,
	}, RUN)
	_expect(failures, bool(summary.get("ok", false)), "claims summary parses")
	var claims := Models.parse_claims_page({
		"items": [{
			"claim_token": "claim-1",
			"owner_token": "owner-1",
			"domain_token": "domain-1",
			"status": "active",
			"strength": 0.5,
			"location_tokens": ["loc-a", "loc-z"],
			"boundary_edge_tokens": [["loc-a", "loc-z"]],
		}],
		"next_cursor": null,
	})
	_expect(failures, bool(claims.get("ok", false)), "claims page parses")
	_expect(failures, Models.claim_rows_for_location(claims["items"], "loc-a").size() == 1, "claim token matching")
	_expect(failures, Models.claim_rows_for_location(claims["items"], "loc-b").is_empty(), "unmatched claim stays unplaced")


func _v4_continuation(failures: Array) -> void:
	var source := _source()
	source.set_research(true)
	source.set_capabilities(true)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source._intent = source._normalize_intent(_intent("world"))
	source._queue = ["trade"]
	source._start_next()
	_expect(failures, calls.size() == 1, "trade lane starts once")
	var first := _v4_payload("trade")
	first["rows"] = [first["rows"][0]]
	first["revision"] = "r1"
	first["next_after_key"] = "k2"
	first["requested_cursor"] = {"tick": 40}
	first["resolved_cursor"] = {"tick": 40}
	source.deliver("trade", 200, JSON.stringify(first))
	_expect(
		failures,
		calls.size() == 2,
		"continuation requests the next page (%s)" % str(source.lanes.get("trade", {})),
	)
	_expect(failures, str(calls[1]["query"].get("revision", "")) == "r1", "continuation pins the revision")
	_expect(failures, str(calls[1]["query"].get("after_key", "")) == "k2", "continuation sends the after key")
	var second := _v4_payload("trade")
	second["rows"] = [second["rows"][1]]
	second["revision"] = "r1"
	second["next_after_key"] = null
	second["requested_cursor"] = {"tick": 40}
	second["resolved_cursor"] = {"tick": 40}
	source.deliver("trade", 200, JSON.stringify(second))
	var lane_state: Dictionary = source.lanes.get("trade", {})
	_expect(failures, int(lane_state.get("row_count", 0)) >= 1, "continuation rows are published")
	_expect(failures, calls.size() == 2, "continuation stops at the lane page cap")
	source.free()


func _claims_recheck(failures: Array) -> void:
	var source := _source()
	source.set_research(true)
	source.set_claims(true)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	source._intent = source._normalize_intent(_intent("world"))
	source._queue = ["claims"]
	source._start_next()
	_expect(failures, calls.size() == 1 and str(calls[0]["path"]).ends_with("/borders"), "claims starts with the summary")
	var summary := {
		"run_id": RUN,
		"publication_id": "pub-1",
		"digest": "digest-1",
		"coverage": "available",
		"claim_count": 1,
	}
	source.deliver("claims", 200, JSON.stringify(summary))
	_expect(failures, calls.size() == 2 and str(calls[1]["path"]).ends_with("/borders/claims"), "claims pages follow the summary")
	source.deliver("claims", 200, JSON.stringify({
		"items": [{
			"claim_token": "claim-1",
			"owner_token": "owner-1",
			"domain_token": "domain-1",
			"status": "active",
			"strength": 0.5,
			"location_tokens": ["loc-a"],
			"boundary_edge_tokens": [],
		}],
		"next_cursor": null,
	}))
	_expect(failures, calls.size() == 3 and str(calls[2]["path"]).ends_with("/borders"), "claims rechecks the publication")
	source.deliver("claims", 200, JSON.stringify(summary))
	var lane_state: Dictionary = source.lanes.get("claims", {})
	_expect(failures, int(lane_state.get("row_count", 0)) == 1, "matching publication publishes claims")
	source.clear("test")
	calls.clear()
	source._intent = source._normalize_intent(_intent("world"))
	source._queue = ["claims"]
	source._start_next()
	source.deliver("claims", 200, JSON.stringify(summary))
	source.deliver("claims", 200, JSON.stringify({"items": [], "next_cursor": null}))
	var changed := summary.duplicate(true)
	changed["digest"] = "digest-2"
	source.deliver("claims", 200, JSON.stringify(changed))
	var rejected: Dictionary = source.lanes.get("claims", {})
	_expect(failures, str(rejected.get("reason_code", "")) == "claims_publication_changed", "changed publication discards claims")
	source.free()


func _latest_wins(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	var first := _intent("location", {
		"scope_kind": "location",
		"scope_id": "loc-a",
		"anchors": {"location_id": "loc-a", "entity_id": "", "agent_id": "", "region_id": "region-north"},
	})
	source.request_scope(first, true)
	var first_serial := int(source._request_meta.get("serial", -1))
	var second := _intent("location", {
		"scope_kind": "location",
		"scope_id": "loc-b",
		"anchors": {"location_id": "loc-b", "entity_id": "", "agent_id": "", "region_id": "region-south"},
	})
	source.request_scope(second, true)
	_expect(failures, int(source._request_meta.get("serial", -1)) > first_serial, "replacement advances the request serial")
	_expect(failures, source._inflight == "events", "one request remains in flight")
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 0, "AGENT_WAITED", "loc-a")], {"after_tick": 41, "after_sequence": 0})), first_serial)
	_expect(failures, source.lanes.is_empty(), "late reply for the superseded scope is ignored")
	_expect(failures, source._inflight == "events", "late reply does not release the newest slot")
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 1, "AGENT_WAITED", "loc-b")], {"after_tick": 41, "after_sequence": 0})))
	var rows: Array = source.lanes.get("events", {}).get("rows", [])
	_expect(failures, rows.size() == 1 and str(rows[0].get("origin_location_id", "")) == "loc-b", "newest scope owns the final rows")
	source.free()


func _pending_scope_supersedes(failures: Array) -> void:
	var source := _source()
	var calls: Array = []
	source.set_transport(func(lane: String, _path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "query": query})
	)
	source.request_scope(_intent("location", {
		"scope_kind": "location",
		"scope_id": "loc-a",
		"anchors": {"location_id": "loc-a", "entity_id": "", "agent_id": "", "region_id": "region-north"},
	}), true)
	var first_serial := int(source._request_meta.get("serial", -1))
	var second := _intent("location", {
		"scope_kind": "location",
		"scope_id": "loc-b",
		"anchors": {"location_id": "loc-b", "entity_id": "", "agent_id": "", "region_id": "region-south"},
	})
	source.request_scope(second, false)
	_expect(failures, source._inflight == "", "non-immediate supersession releases the old slot")
	_expect(failures, not source._pending_intent.is_empty(), "newest non-immediate scope stays pending")
	source._start_pending()
	_expect(failures, source._inflight == "events", "newest scope starts after supersession")
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 0, "AGENT_WAITED", "loc-a")], {"after_tick": 41, "after_sequence": 0})), first_serial)
	_expect(failures, source.lanes.is_empty(), "old queued scope cannot publish after replacement")
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 1, "AGENT_WAITED", "loc-b")], {"after_tick": 41, "after_sequence": 0})))
	var rows: Array = source.lanes.get("events", {}).get("rows", [])
	_expect(failures, rows.size() == 1 and str(rows[0].get("origin_location_id", "")) == "loc-b", "newest non-immediate scope owns final rows")
	source.free()


func _credential_generation_isolation(failures: Array) -> void:
	var source := _source()
	source.set_transport(func(_lane: String, _path: String, _query: Dictionary) -> void: pass)
	source.request_scope(_intent(), true)
	var old_serial := int(source._request_meta.get("serial", -1))
	source.set_context(RUN, 1, 2)
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 0)], {"after_tick": 41, "after_sequence": 0})), old_serial)
	_expect(failures, source.lanes.is_empty(), "credential generation change purges old responses")
	source.request_scope(_intent(), true)
	var analytical_serial := int(source._request_meta.get("serial", -1))
	source.set_credentials(true, false)
	source.deliver("events", 200, JSON.stringify(_page([_event(40, 1)], {"after_tick": 41, "after_sequence": 0})), analytical_serial)
	_expect(failures, source.lanes.is_empty(), "debug revocation purges in-flight rows")
	source.free()


func _layout_owner_and_claims_prefix(failures: Array) -> void:
	var source := _source()
	source.set_research(true)
	var calls: Array = []
	source.set_transport(func(lane: String, path: String, query: Dictionary) -> void:
		calls.append({"lane": lane, "path": path, "query": query})
	)
	var agent_intent := _intent("agent", {
		"scope_kind": "agent",
		"scope_id": "body-a",
		"anchors": {"location_id": "loc-a", "entity_id": "body-a", "agent_id": "", "region_id": "region-north"},
	})
	agent_intent["layout_id"] = "custom-layout"
	source.request_scope(agent_intent, true)
	_expect(failures, str(calls[0]["query"].get("layout_id", "")) == "custom-layout", "event query keeps the active layout")
	source.clear("test")
	calls.clear()
	var owner_intent := _intent("settlement", {
		"scope_kind": "settlement",
		"scope_id": "settle-a",
		"anchors": {"location_id": "loc-a", "entity_id": "", "agent_id": "", "region_id": "region-north"},
	})
	owner_intent["institution_owner_id"] = "agent-owner"
	source._intent = source._normalize_intent(owner_intent)
	source._queue = ["institutions"]
	source._start_next()
	_expect(failures, calls.size() == 1, "institution owner starts one lane")
	var query: Dictionary = calls[0]["query"]
	_expect(failures, str(query.get("evidence_class", "")) == "SUBJECTIVE", "institution owner reads subjective evidence")
	_expect(failures, str(query.get("owner_id", "")) == "agent-owner", "institution owner is explicit")
	_expect(failures, str(query.get("location_id", "")) == "loc-a", "institution join uses exact location")
	source.clear("test")
	var prefix := _intent("world")
	prefix["through_sequence"] = 3
	source.set_claims(true)
	var order: Array = source._lane_order(source._normalize_intent(prefix))
	_expect(failures, not ("claims" in order), "claims stay hidden on partial prefixes")
	source.free()


func _capture_off_lanes(failures: Array) -> void:
	var source := _source()
	source.set_research(true)
	source.set_claims(true)
	source.set_credentials(true, false)
	var calls: Array = []
	source.set_transport(func(lane: String, _path: String, _query: Dictionary) -> void:
		calls.append(lane)
	)
	source.request_scope(_intent("world"), true)
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 41, "after_sequence": 0})))
	source.deliver("events", 200, JSON.stringify(_page([], {"after_tick": 37, "after_sequence": 0})))
	var only_events := true
	for lane in calls:
		if str(lane) != "events":
			only_events = false
	_expect(failures, calls.size() == 2 and only_events, "capture-off requests objective events only")
	source._queue = ["trade"]
	source._inflight = ""
	source._start_next()
	var gated: Dictionary = source.lanes.get("trade", {})
	_expect(failures, str(gated.get("status", "")) == "unavailable", "capture-off reports analytical lanes unavailable")
	_expect(failures, str(gated.get("reason_code", "")) == "restricted", "capture-off reason is truthful")
	source.free()


func _world() -> Dictionary:
	return {
		"world_id": "world-1",
		"tick": 40,
		"locations": [
			{"location_id": "loc-a", "name": "A", "display_name": "A", "region_id": "region-north", "region_label": "North"},
			{"location_id": "loc-b", "name": "B", "display_name": "B", "region_id": "region-south", "region_label": "South"},
			{"location_id": "loc-c", "name": "C", "display_name": "C", "region_id": null},
		],
		"agents": [
			{"entity_id": "body-a", "agent_id": "a", "location_id": "loc-a", "life_status": "alive"},
			{"entity_id": "body-b", "agent_id": "b", "location_id": "loc-b", "life_status": "alive"},
		],
		"structures": [{"structure_id": "s1", "location_id": "loc-a"}],
	}


func _frame_summary(failures: Array) -> void:
	var world := _world()
	world["agents"][0]["journey"] = {
		"journey_id": "j1",
		"origin_location_id": "loc-a",
		"destination_location_id": "loc-b",
		"phase": "preparing",
	}
	var summary := Models.summarize_frame(world, "region", {
		"anchors": {"region_id": "region-north", "location_id": ""},
	})
	_expect(failures, bool(summary.get("ok", false)), "frame summary builds")
	_expect(failures, int(summary["living_count"]) == 1, "region living count is exact")
	_expect(failures, summary["flows"].size() == 1, "region flow uses exact endpoints")
	_expect(failures, str(summary["flows"][0]["kind"]) == "outbound", "region flow direction")
	var world_summary := Models.summarize_frame(world, "world", {"anchors": {}})
	_expect(failures, world_summary["flows"].size() >= 1, "world rolls flows up by region bucket")
	var partial := Models.summarize_frame(world, "location", {"anchors": {"location_id": "loc-a"}})
	_expect(failures, int(partial["living_count"]) == 1, "body stays at origin before arrival")
	_expect(failures, int(partial["structures"]) == 1, "structure count is exact")
