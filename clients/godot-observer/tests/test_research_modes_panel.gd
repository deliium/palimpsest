extends RefCounted

const PanelScene := preload("res://scenes/ui/research_modes_panel.tscn")


func run() -> Array:
	var failures: Array = []
	var panel: Control = PanelScene.instantiate()
	(Engine.get_main_loop() as SceneTree).root.add_child(panel)
	_expect(failures, not panel.visible, "default closed")
	var modes: Array = []
	panel.research_mode_selected.connect(func(mode: String) -> void:
		modes.append(mode)
	)
	var science := panel.find_child("ResearchMode_SCIENCE", true, false) as Button
	_expect(failures, science != null, "science control exists")
	if science != null:
		science.emit_signal("pressed")
		_expect(failures, modes == ["SCIENCE"], "mode emitted")
		_expect(failures, str(panel.current_mode()) == "SCIENCE", "mode retained")
	var hypothesis := panel.find_child("ResearchLane_science_hypotheses", true, false) as Label
	var infection := panel.find_child("ResearchLane_epidemic_infections", true, false) as Label
	_expect(failures, hypothesis != null and hypothesis.visible, "science lane visible")
	_expect(failures, infection != null and not infection.visible, "epidemic lane hidden")
	panel.apply_states({
		"science_hypotheses": {
			"availability": "available", "rows": [], "reason": null,
			"next_after_key": null,
		},
	})
	_expect(failures, str(hypothesis.text).contains("available"), "lane status rendered")
	panel.queue_free()
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)
