extends RefCounted

const PanelScript := preload("res://scripts/ui/economy_panel.gd")


func run() -> Array:
	var failures: Array = []
	var panel: Control = PanelScript.new()
	(Engine.get_main_loop() as SceneTree).root.add_child(panel)
	_defaults(failures, panel)
	_windows(failures, panel)
	_catalog(failures, panel)
	panel.queue_free()
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _defaults(failures: Array, panel: Control) -> void:
	_expect(failures, not panel.visible, "panel must start closed")
	_expect(failures, bool(panel._enabled.get("infrastructure", false)), "infrastructure default on")
	_expect(failures, bool(panel._enabled.get("route-quality", false)), "route quality default on")
	_expect(failures, not bool(panel._enabled.get("trade", false)), "trade default off")
	_expect(failures, panel.find_child("EconomyClose", true, false) != null, "close control id")


func _windows(failures: Array, panel: Control) -> void:
	panel.set_scope_bounds(64, 1)
	var latest: Dictionary = panel.window_selection()
	_expect(failures, int(latest["window_index"]) == 1, "latest index")
	panel._window_mode.select(1)
	panel._emit_window()
	var previous: Dictionary = panel.window_selection()
	_expect(failures, int(previous["window_index"]) == 0, "previous index")
	panel._window_mode.select(2)
	panel._emit_window()
	var next: Dictionary = panel.window_selection()
	_expect(failures, int(next["window_index"]) == 2, "next index")
	panel._window_mode.select(3)
	panel._manual_index = 5
	panel._emit_window()
	_expect(failures, int(panel.window_selection()["window_index"]) == 5, "manual index")
	panel._window_mode.select(0)
	panel.set_scope_bounds(0, -1)
	_expect(failures, int(panel.window_selection()["window_index"]) == 0, "pre-elapsed clamps")


func _catalog(failures: Array, panel: Control) -> void:
	panel.apply_catalog([{
		"selector_key": "product:" + "a".repeat(64),
		"label": "bread",
	}])
	_expect(failures, panel.find_child("EconomySelector", true, false).item_count == 2, "catalog entry")
	panel.apply_state({
		"resource-flows": {"coverage": "partial", "rows": [], "cursor": "next"},
	})
	_expect(failures, not panel.find_child("EconomyMore", true, false).disabled, "more enabled")
