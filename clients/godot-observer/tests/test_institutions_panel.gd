extends RefCounted

const PanelScript := preload("res://scripts/ui/institutions_panel.gd")

const RUN := "run-v461"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_default_closed_and_pin(failures)
	_apply_states_builds_tabs(failures)
	_disputed_membership_and_evidence(failures)
	_lineage_and_role_models(failures)
	_jump_requires_available_target(failures)
	_boundary_continuation_merges_pages(failures)
	_perspective_clears(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _root() -> Window:
	return (Engine.get_main_loop() as SceneTree).root


func _panel() -> Control:
	var panel: Control = PanelScript.new()
	_root().add_child(panel)
	panel.configure("https://observer.example", func(_cap: String) -> String: return "debug-token")
	panel.set_context(RUN, 1, 1)
	panel.set_credentials(true)
	panel.set_supported(true)
	panel.set_world_boundary(8, false)
	return panel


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


func _default_closed_and_pin(failures: Array) -> void:
	var panel := _panel()
	_expect(failures, not panel.visible, "default closed")
	var pin := panel.get_node_or_null("InstitutionsRoot/InstitutionsPin")
	_expect(failures, pin != null and str(pin.text).contains("boundary 8"), "world pin")
	panel.queue_free()


func _apply_states_builds_tabs(failures: Array) -> void:
	var panel := _panel()
	var states := {
		"boundaries|":
		{
			"availability": "complete",
			"revision": null,
			"reason_code": null,
			"next_cursor": null,
			"rows":
			[
				{
					"id": "boundary-0000000008",
					"kind": "boundary",
					"data": {"boundary": 8, "publication_revision": REV},
				}
			],
		},
		"organizations|":
		_page(
			"organizations",
			[
				{
					"id": "org-one",
					"organization_id": "org-one",
					"kind": "candidate",
					"data": {},
				}
			]
		),
		"membership|":
		_page(
			"membership",
			[
				{
					"id": "mem-one",
					"organization_id": "org-one",
					"kind": "membership",
					"data": {"status": "disputed"},
				}
			]
		),
	}
	panel.apply_states(states)
	panel._on_states(states)
	var orgs := panel.get_node_or_null(
		"InstitutionsRoot/HBoxContainer/VBoxContainer/OrganizationList"
	)
	if orgs == null:
		orgs = panel._organizations
	_expect(failures, orgs != null and orgs.item_count == 1, "organization row")
	var list = panel._lists.get("Membership")
	_expect(failures, list != null and list.item_count == 1, "membership tab row")
	panel.queue_free()


func _disputed_membership_and_evidence(failures: Array) -> void:
	var panel := _panel()
	var row := {
		"id": "mem-one",
		"organization_id": "org-one",
		"kind": "membership",
		"evidence_class": "owner_claim",
		"source": "organization",
		"first_tick": 2,
		"last_tick": 7,
		"recorded_boundary": 8,
		"data":
		{
			"member_token": "agent-b",
			"status": "disputed",
			"basis": "testimony",
			"temporal_scope": "ongoing",
			"support_count": 1,
			"contest_count": 2,
		},
	}
	panel._apply_rows("Membership", _page("membership", [row]))
	var list: ItemList = panel._lists["Membership"]
	_expect(failures, list.item_count == 1, "membership row")
	_expect(failures, list.get_item_text(0).contains("disputed"), "disputed visible")
	_expect(failures, list.get_item_text(0).contains("owner_claim"), "evidence class visible")
	panel._show_detail("Membership", row)
	var detail: Label = panel._details["Membership"]
	_expect(failures, detail.text.contains("status=disputed"), "detail status")
	_expect(failures, detail.text.contains("ticks 2..7"), "detail dates")
	panel.queue_free()


func _lineage_and_role_models(failures: Array) -> void:
	var panel := _panel()
	var lineage_row := {
		"id": "lin-one",
		"kind": "lineage",
		"data":
		{
			"transition_id": "trn-split",
			"transition_kind": "split",
			"provenance": "analytical",
			"predecessor_ids": ["org-one"],
			"successor_ids": ["org-two", "org-three"],
		},
	}
	var merge_row := {
		"id": "lin-two",
		"kind": "lineage",
		"data":
		{
			"transition_id": "trn-merge",
			"transition_kind": "merge",
			"provenance": "declaration",
			"predecessor_ids": ["org-two", "org-three"],
			"successor_ids": ["org-one"],
		},
	}
	panel._apply_rows("Lineage", _page("lineage", [lineage_row, merge_row]))
	_expect(failures, panel._lineage_graph != null, "lineage graph")
	var lineage_text := str(panel._lineage_graph.call("text_equivalent"))
	_expect(failures, lineage_text.contains("split trn-split"), "split text")
	_expect(failures, lineage_text.contains("merge trn-merge"), "merge text")
	var role_row := {
		"id": "role-one",
		"kind": "role",
		"last_tick": 4,
		"data":
		{
			"role_ref": "office-keeper",
			"record_kind": "occupant",
			"status": "contested",
			"occupant_token": "agent-b",
			"predecessor_ref": "agent-a",
		},
	}
	panel._apply_rows("Roles", _page("roles", [role_row]))
	_expect(failures, panel._role_graph != null, "role graph")
	_expect(
		failures,
		str(panel._role_graph.call("text_equivalent")).contains("office-keeper"),
		"role text equivalent",
	)
	panel.queue_free()


func _jump_requires_available_target(failures: Array) -> void:
	var panel := _panel()
	panel._pin_boundary = 8
	panel._selected_org = "org-one"
	var received: Array = []
	panel.jump_requested.connect(
		func(tick: int, sequence: int) -> void: received.append([tick, sequence])
	)
	panel._apply_occurrence(
		"occurrence:case-one",
		{"availability": "available", "target": {"tick": 5, "sequence": 2}},
	)
	_expect(failures, not panel._jump.disabled, "jump enabled")
	panel._on_jump()
	_expect(failures, received == [[5, 2]], "jump emits exact occurrence")
	panel._apply_occurrence(
		"occurrence:case-one",
		{"availability": "unavailable", "reason_code": "no_visible_occurrence"},
	)
	_expect(failures, panel._jump.disabled, "jump disabled for hidden occurrence")
	panel.queue_free()


func _boundary_continuation_merges_pages(failures: Array) -> void:
	var panel := _panel()
	panel.set_world_boundary(5, false)
	var first := _page(
		"boundaries",
		[
			{"id": "boundary-8", "kind": "boundary", "data": {"boundary": 8}},
			{"id": "boundary-7", "kind": "boundary", "data": {"boundary": 7}},
		]
	)
	first["next_cursor"] = "page-two"
	panel._apply_boundaries(first)
	_expect(failures, panel._directory.item_count == 2, "first boundary page")
	var second := _page(
		"boundaries",
		[{"id": "boundary-4", "kind": "boundary", "data": {"boundary": 4}}]
	)
	second["next_cursor"] = null
	panel._apply_boundaries(second)
	_expect(failures, panel._directory.item_count == 3, "continuation merged")
	_expect(failures, panel._directory.is_selected(2), "applicable boundary selected")
	panel.queue_free()


func _perspective_clears(failures: Array) -> void:
	var panel := _panel()
	panel.open_panel()
	panel.set_perspective(true, 2)
	_expect(failures, not panel.visible, "perspective closes")
	panel.queue_free()
