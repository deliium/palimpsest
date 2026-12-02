extends RefCounted

const PanelScript := preload("res://scripts/ui/diplomacy_conflict_panel.gd")


func run() -> Array:
	var failures: Array = []
	var panel: Control = PanelScript.new()
	(Engine.get_main_loop() as SceneTree).root.add_child(panel)
	var selections: Array = []
	panel.selection_changed.connect(func(family: String, row_id: String) -> void:
		selections.append([family, row_id])
	)
	panel.apply_state({
		"territorial_claims": {
			"rows": [
				{"row_id": "claim-1", "kind": "claim", "status": "asserted"},
				{"row_id": "claim-2", "kind": "claim", "status": "asserted"},
			],
			"coverage": {"status": "available"},
			"revision": "a",
		},
		"treaties": {
			"rows": [{"row_id": "treaty-1", "kind": "treaty", "status": "active"}],
			"coverage": {"status": "available"},
			"revision": "a",
		},
	}, {
		"coverage": {"status": "available"},
		"links": [{
			"relation": "predecessor_version",
			"from_version_id": "ver-1",
			"to_version_id": "ver-2",
			"event": null,
		}],
		"unavailable_link_count": 0,
	})
	if selections.size() != 0:
		failures.append("applying state must not select or seek")
	panel._on_row_selected(0)
	if selections.size() != 1:
		failures.append("selection emits exactly one typed tuple")
	if selections[0][0] != "territorial_claims" or selections[0][1] != "claim-1":
		failures.append("selection keeps family and row id")
	if not panel.has_method("selected"):
		failures.append("panel exposes selected state")
	if panel.has_signal("seek_requested"):
		failures.append("panel must never own a seek signal")
	panel.clear()
	if str(panel.selected().get("row_id", "")) != "":
		failures.append("clear resets selection")
	panel.queue_free()
	return failures
