extends RefCounted

const PanelScript := preload("res://scripts/ui/institutions_panel.gd")

const RUN := "run-v461"
const REV := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


func run() -> Array:
	var failures: Array = []
	_default_closed_and_pin(failures)
	_apply_states_builds_tabs(failures)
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


func _perspective_clears(failures: Array) -> void:
	var panel := _panel()
	panel.open_panel()
	panel.set_perspective(true, 2)
	_expect(failures, not panel.visible, "perspective closes")
	panel.queue_free()
