extends RefCounted

const TimelineModel := preload("res://scripts/ui/history_timeline_model.gd")


func run() -> Array:
	var failures: Array = []
	_check_inputs(failures)
	_check_zero_and_grid(failures)
	_check_visible_periods(failures)
	_check_named_periods(failures)
	_check_markers(failures)
	_check_selection_clearing(failures)
	return failures


func _check_inputs(failures: Array) -> void:
	for value in [true, false, -1, 1.5, "4", null, INF, NAN, 9007199254740992.0]:
		if bool(TimelineModel.tick_value(value).get("ok", false)):
			failures.append("invalid tick accepted: %s" % str(value))
	if int(TimelineModel.tick_value(3.0).get("value", -1)) != 3:
		failures.append("integral float tick should convert")
	var model := TimelineModel.new()
	if bool(model.set_head(-2).get("ok", false)):
		failures.append("negative head accepted")
	if bool(model.set_head(1.25).get("ok", false)):
		failures.append("fractional head accepted")
	if not bool(model.set_head(12).get("ok", false)):
		failures.append("valid head rejected")
	if bool(model.set_head(11).get("ok", false)):
		failures.append("regressing head accepted")


func _check_zero_and_grid(failures: Array) -> void:
	var model := TimelineModel.new()
	model.set_head(0)
	var periods: Array = model.default_periods()
	if periods.size() != 1 or int(periods[0]["start"]) != 0 or int(periods[0]["end"]) != 0:
		failures.append("zero-tick run must have one selectable period")
	if not model.in_range(0) or model.in_range(1):
		failures.append("zero-tick range boundaries wrong")
	model = TimelineModel.new()
	model.set_head(31)
	periods = model.default_periods()
	if periods.size() != 1 or int(periods[0]["end"]) != 31:
		failures.append("31 should close one inclusive period")
	model = TimelineModel.new()
	model.set_head(32)
	periods = model.default_periods()
	if periods.size() != 2 or int(periods[1]["start"]) != 32 or int(periods[1]["end"]) != 32:
		failures.append("32 should create a clipped terminal period")
	model = TimelineModel.new()
	model.set_head(33)
	periods = model.default_periods()
	if periods.size() != 2 or int(periods[1]["start"]) != 32 or int(periods[1]["end"]) != 33:
		failures.append("terminal period must include the pinned head")
	var period: Dictionary = model.period_at_tick(33)
	if int(period.get("index", -1)) != 1:
		failures.append("tick 33 should map to the second period")
	if not model.period_at_tick(34).is_empty():
		failures.append("tick beyond head must not map to a period")


func _check_visible_periods(failures: Array) -> void:
	var model := TimelineModel.new()
	model.set_head(100)
	model.selected_period = model.period_at_tick(10)
	var visible: Array = model.visible_periods()
	if visible.size() != 2 or int(visible[0]["index"]) != 0 or int(visible[1]["index"]) != 1:
		failures.append("first period should show itself and the next")
	model.select_default_period(1)
	visible = model.visible_periods()
	if visible.size() != 3 or int(visible[0]["index"]) != 0 or int(visible[2]["index"]) != 2:
		failures.append("middle period should show immediate neighbors")
	model.select_default_period(3)
	visible = model.visible_periods()
	if visible.size() != 2 or int(visible[1]["index"]) != 3:
		failures.append("terminal period should show itself and the previous")


func _check_named_periods(failures: Array) -> void:
	var model := TimelineModel.new()
	model.set_head(64)
	var added: Dictionary = model.add_named_period("  Boom  ", 3, 20)
	if not bool(added.get("ok", false)) or str((added.get("period", {}) as Dictionary).get("label", "")) != "Boom":
		failures.append("named period should trim its label")
	if bool(model.add_named_period("Boom", 1, 2).get("ok", false)):
		failures.append("duplicate period label accepted")
	if bool(model.add_named_period("", 1, 2).get("ok", false)):
		failures.append("empty period label accepted")
	if bool(model.add_named_period("Reverse", 9, 2).get("ok", false)):
		failures.append("reversed bounds accepted")
	if bool(model.add_named_period("Far", 2, 65).get("ok", false)):
		failures.append("period beyond head accepted")
	if bool(model.add_named_period("x".repeat(65), 2, 2).get("ok", false)):
		failures.append("overlong period label accepted")
	if not bool(model.add_named_period("Long", 2, 2).get("ok", false)):
		failures.append("two-byte label should be valid here")
	model.add_named_period("Overlap", 10, 30)
	if model.named_periods.size() != 3:
		failures.append("overlapping periods must be legal")
	var selected: Dictionary = model.select_named_period("Boom")
	if not bool(selected.get("ok", false)) or int(selected.get("tick", -1)) != 3:
		failures.append("named period should seek its first tick")
	var renamed: Dictionary = model.rename_named_period("Boom", "Boom II")
	if not bool(renamed.get("ok", false)):
		failures.append("period rename failed")
	if bool(model.rename_named_period("Boom II", "Overlap").get("ok", false)):
		failures.append("rename to a duplicate label accepted")
	var removed: Dictionary = model.remove_named_period("Boom II")
	if not bool(removed.get("ok", false)) or model.named_periods.size() != 2:
		failures.append("period removal failed")
	if not model.period_for_value(15).get("kind", "") == "named":
		failures.append("period lookup should prefer a containing named period")
	model.selected_period = model.period_at_tick(1)
	model.note_landed_tick(40)
	if str(model.selected_period.get("kind", "")) != "default":
		failures.append("global seek outside a named period should use the default grid")


func _check_markers(failures: Array) -> void:
	var model := TimelineModel.new()
	model.set_head(40)
	var page: Array = [
		{"generation_index": 5, "first_entry_tick": 12, "seek_tick": 13, "admitted_count": 2, "label_code": "generation_first_admission"},
		{"generation_index": 2, "first_entry_tick": 4, "seek_tick": 5, "admitted_count": 1, "label_code": "generation_first_admission"},
	]
	var applied: Dictionary = model.apply_marker_page(page, 5, "partial")
	if not bool(applied.get("ok", false)) or model.marker_count() != 2:
		failures.append("sparse marker page failed")
	if not model.has_next_marker_page() or model.marker_state != "partial":
		failures.append("marker continuation should stay visible")
	if int(model.marker_page[0]["generation_index"]) != 2:
		failures.append("marker page should order by exact generation index")
	var selection: Dictionary = model.select_generation(5)
	if not bool(selection.get("ok", false)) or int(selection.get("tick", -1)) != 13:
		failures.append("later generation should use server seek_tick")
	var end_page: Array = [
		{"generation_index": 6, "first_entry_tick": 40, "seek_tick": 41, "admitted_count": 1, "label_code": "generation_first_admission"},
	]
	applied = model.apply_marker_page(end_page, null, "available")
	if not bool(applied.get("ok", false)) or model.marker_state != "available":
		failures.append("admission at the pinned end should accept seek_tick head+1")
	var empty = TimelineModel.new()
	empty.set_head(10)
	empty.apply_marker_page([], null, "available")
	if empty.marker_state != "empty":
		failures.append("complete empty marker page should be explicit")
	var unavailable = TimelineModel.new()
	unavailable.set_head(10)
	unavailable.set_marker_error("lifecycle_disabled")
	if unavailable.marker_state != "unavailable" or unavailable.marker_page.size() != 0:
		failures.append("marker request failure must stay distinct from empty")
	var bad = TimelineModel.new()
	bad.set_head(10)
	var rejected: Dictionary = bad.apply_marker_page([
		{"generation_index": 1, "first_entry_tick": 20, "seek_tick": 21, "admitted_count": 1, "label_code": "generation_first_admission"},
	], null, "available")
	if bool(rejected.get("ok", false)):
		failures.append("marker admitted after the pinned head accepted")
	var founder = TimelineModel.new()
	founder.set_head(0)
	founder.apply_marker_page([
		{"generation_index": 0, "first_entry_tick": 0, "seek_tick": 0, "admitted_count": 5, "label_code": "founders"},
	], null, "available")
	if founder.marker_seek_tick(0) != 0:
		failures.append("founder marker should seek zero")


func _check_selection_clearing(failures: Array) -> void:
	var model := TimelineModel.new()
	model.set_head(20)
	model.apply_marker_page([
		{"generation_index": 1, "first_entry_tick": 4, "seek_tick": 5, "admitted_count": 1, "label_code": "generation_first_admission"},
	], null, "available")
	model.select_generation(1)
	model.note_landed_tick(5)
	if model.selected_generation == null:
		failures.append("landed seek should retain its exact generation")
	model.note_landed_tick(6)
	if model.selected_generation != null:
		failures.append("independent tick seek should clear an unrelated generation")
	model.select_generation(1)
	model.select_default_period(0)
	model.note_landed_tick(5)
	if int(model.selected_period.get("start", -1)) != 0:
		failures.append("landed tick should keep the default period that contains it")
