extends RefCounted

const TimelineModel := preload("res://scripts/ui/history_timeline_model.gd")
const HistoryPanel := preload("res://scripts/ui/history_map_panel.gd")
const SessionScript := preload("res://scripts/net/session.gd")
const HistorySource := preload("res://scripts/net/history_map_source.gd")

const ORIGIN := "https://observer.example"


class Mark:
	var tick: int
	var revision: int = 1


func _frame_body(tick: int, run_id: String = "run-1") -> Dictionary:
	return {
		"protocol_version": "observer-protocol-v1",
		"cursor": {
			"run_id": run_id,
			"mode": "replay",
			"tick": tick,
			"protocol_version": "observer-protocol-v1",
			"after_tick": null,
			"after_sequence": null,
		},
		"world": {
			"tick": tick,
			"revision": 1,
			"locations": [],
			"agents": [],
			"items": [],
			"resources": [],
			"weather": [],
		},
		"events": [],
	}


func _head_body(tick: int) -> Dictionary:
	return {"tick": tick, "latest_tick": tick, "latest_sequence": 0}


func _session_with_history(tick: int = 5) -> SessionScript:
	var session: SessionScript = SessionScript.new()
	session.run_id = "run-1"
	session.origin = ORIGIN
	session._layout_id = "layout-1"
	var world := Mark.new()
	world.tick = tick
	session.world = world
	session._opened = true
	session.transport.set_cursor(session.transport.MODE_LIVE, tick, 0, 1.0, false)
	session.history = HistorySource.new()
	session.history.set_request_sink(Callable(session, "_request_path"))
	session.history.changed.connect(session._on_history_source_changed)
	session.history.set_context("run-1", 0, 0)
	return session


func _deliver_head(session: SessionScript, head: int) -> void:
	var source = session.history
	var meta := {
		"kind": "history_head",
		"epoch": source._epoch,
		"credential_generation": source._credential_generation,
		"serial": int(source._pending.get("history_head", -1)),
		"head_intent": source.head_intent,
	}
	source.handle_response(meta, _head_body(head), "", 200)


func _deliver_history_frame(session: SessionScript, tick: int, body_override: Dictionary = {}) -> void:
	if session._history_intent.is_empty():
		return
	var body: Dictionary = body_override if not body_override.is_empty() else _frame_body(tick)
	var request_id := "history-test-%d" % session._seek_serial
	session._pending[request_id] = {
		"kind": "state_tick",
		"seek_id": session._seek_serial,
		"epoch": session._http_epoch,
		"history_intent": str(session._history_intent.get("id", "")),
		"history_epoch": session._history_epoch,
		"history_layout": session._layout_id,
		"history_tick": tick,
	}
	session._on_http(request_id, 200, body, "")


func run() -> Array:
	var failures: Array = []
	var panel = HistoryPanel.new()
	panel._ready()
	var model := TimelineModel.new()
	model.set_head(64)
	model.apply_marker_page([
		{"generation_index": 1, "first_entry_tick": 4, "seek_tick": 5, "admitted_count": 1, "label_code": "generation_first_admission"},
		{"generation_index": 4, "first_entry_tick": 20, "seek_tick": 21, "admitted_count": 1, "label_code": "generation_first_admission"},
	], 9, "partial")
	panel.bind_model(model)

	var events: Array = []
	panel.tick_seek_requested.connect(func(tick: int) -> void:
		events.append({"kind": "tick", "tick": tick})
	)
	panel.generation_seek_requested.connect(func(index: int) -> void:
		events.append({"kind": "generation", "index": index})
	)
	panel.period_seek_requested.connect(func(tick: int) -> void:
		events.append({"kind": "period", "tick": tick})
	)
	panel.period_add_requested.connect(func(label: String, start: int, finish: int) -> void:
		events.append({"kind": "add", "label": label, "start": start, "end": finish})
	)
	panel.period_rename_requested.connect(func(from_label: String, to_label: String) -> void:
		events.append({"kind": "rename", "from": from_label, "to": to_label})
	)
	panel.period_remove_requested.connect(func(label: String) -> void:
		events.append({"kind": "remove", "label": label})
	)

	if panel.head_text() != "Pinned head: tick 64":
		failures.append("head label should name the pinned tick")
	if panel.period_count() == 0:
		failures.append("period selector should list visible periods")
	if panel.generation_count() != 2:
		failures.append("generation selector should show one page of markers")
	if not panel.generation_next_enabled():
		failures.append("partial marker page should enable Next")

	panel.select_tick_control(12)
	panel.press_tick_seek()
	if events.is_empty() or int(events[0].get("tick", -1)) != 12 or str(events[0].get("kind", "")) != "tick":
		failures.append("tick control should emit the exact boundary")
	if model.in_range(65):
		failures.append("model should reject a tick above head")

	panel.prompt_generation(0)
	if events.size() != 2 or int(events[1].get("index", -1)) != 1:
		failures.append("generation selection should emit the exact index")
	panel.select_period_row(0)
	if events.size() != 3 or str(events[2].get("kind", "")) != "period" or int(events[2].get("tick", -1)) != 0:
		failures.append("period selection should seek the interval start")

	panel.set_named_inputs("Boom", 8, 16)
	panel.press_period_add()
	if events.size() != 4 or str(events[3].get("label", "")) != "Boom" or int(events[3].get("start", -1)) != 8:
		failures.append("named period add should emit trimmed bounds")
	model.add_named_period("Boom", 8, 16)
	model.select_named_period("Boom")
	panel.bind_model(model)
	panel.set_named_inputs("Boom II", 8, 16)
	panel.press_period_rename()
	if events.size() != 5 or str(events[4].get("from", "")) != "Boom" or str(events[4].get("to", "")) != "Boom II":
		failures.append("named period rename should target the selected period")
	panel.press_period_remove()
	if events.size() != 6 or str(events[5].get("label", "")) != "Boom":
		failures.append("named period remove should target the selected period")

	panel.set_status("Range unavailable (test)")
	if panel.status_text() != "Range unavailable (test)":
		failures.append("panel status should stay explicit")
	panel.free()
	_check_session_history(failures)
	return failures


func _check_session_history(failures: Array) -> void:
	var session: SessionScript = _session_with_history(5)
	var modes: Array = []
	session.history_mode_changed.connect(func(active: bool) -> void: modes.append(active))
	session.enter_history()
	if not session.is_history_mode() or modes != [true]:
		failures.append("history entry should announce the mode")
	if session.transport.mode != session.transport.MODE_REPLAY or not session.transport.paused:
		failures.append("history entry should pause replay")
	if session._history_state != "loading_head":
		failures.append("history entry should wait for a fresh head")
	_deliver_head(session, 10)
	if session._history_intent.is_empty():
		failures.append("entry head should dispatch one exact seek")
	if str(session.last_request.get("kind", "")) == "events_window":
		failures.append("history entry must not request legacy event windows")
	if int(session.last_request.get("query", {}).get("tick", -1)) != 5:
		failures.append("entry should prove the previously displayed tick")
	_deliver_history_frame(session, 5)
	if session._history_state != "ready" or int(session.history_runtime_snapshot().get("displayed_tick", -1)) != 5:
		failures.append("accepted history frame should become the displayed tick")
	if session.world == null or int(session.world.tick) != 5:
		failures.append("accepted history frame should replace the map exactly")
	var before_repeat := session.request_log.size()
	session.seek_history_tick(5)
	if session.request_log.size() != before_repeat:
		failures.append("repeating the displayed tick should not seek again")

	session.seek_history_tick(11)
	if session._history_state != "unavailable" or session._history_reason != "out_of_range":
		failures.append("tick beyond the pinned head should fail closed")

	session.seek_history_tick(6, "intent-6")
	if session._history_intent.is_empty() or int(session._history_intent.get("tick", -1)) != 6:
		failures.append("explicit history intent should dispatch")
	_deliver_history_frame(session, 6)
	if int(session.history_runtime_snapshot().get("displayed_tick", -1)) != 6:
		failures.append("second intent should display its exact boundary")

	session.seek_history_tick(7, "intent-7")
	session.seek_history_tick(8, "intent-8")
	if int(session._history_pending.get("tick", -1)) != 8:
		failures.append("newest scrub target should replace an older pending target")
	_deliver_history_frame(session, 7)
	if session._history_intent.is_empty() or int(session._history_intent.get("tick", -1)) != 8:
		failures.append("superseded completion should pump only the newest target")
	_deliver_history_frame(session, 8)

	session.seek_history_tick(9, "intent-9")
	_deliver_history_frame(session, 9, _frame_body(9, "run-2"))
	if session._history_state != "unavailable" or session._history_reason != "history_frame_mismatch":
		failures.append("wrong-run frame should fail closed")
	if session.world == null or int(session.world.tick) != 8:
		failures.append("a rejected frame must keep the last valid map")
	if int(session.history_runtime_snapshot().get("displayed_tick", -1)) != 8:
		failures.append("a rejected frame must not relabel the displayed tick")

	session.exit_history(false)
	if session.is_history_mode() or modes[-1] != false:
		failures.append("history exit should clear the mode")
	session.play()
	if session.transport.paused:
		failures.append("ordinary playback should be available after exit")
	session.free()

	_check_history_credentials(failures)
	_check_history_entry_modes(failures)
	_check_history_exit_cancel(failures)


func _check_history_entry_modes(failures: Array) -> void:
	var zero: SessionScript = _session_with_history(5)
	zero.enter_history()
	_deliver_head(zero, 0)
	if zero._history_intent.is_empty() or int(zero._history_intent.get("tick", -1)) != 0:
		failures.append("a zero-tick run should seek boundary zero")
	_deliver_history_frame(zero, 0)
	if int(zero.history_runtime_snapshot().get("displayed_tick", -1)) != 0:
		failures.append("zero boundary should display exactly")
	zero.free()

	var prefix: SessionScript = _session_with_history(5)
	prefix._playback_last_accepted_tick = 3
	prefix.cursor_after_tick = 5
	prefix.cursor_after_sequence = 2
	prefix.enter_history()
	_deliver_head(prefix, 6)
	if prefix._history_intent.is_empty() or int(prefix._history_intent.get("tick", -1)) != 5:
		failures.append("a genuine event prefix should seek its tick start")
	_deliver_history_frame(prefix, 5)
	if int(prefix.history_runtime_snapshot().get("displayed_tick", -1)) != 5:
		failures.append("prefix entry should land on the full boundary")
	prefix.free()

	var clamped: SessionScript = _session_with_history(8)
	clamped.enter_history()
	_deliver_head(clamped, 6)
	var runtime: Dictionary = clamped.history_runtime_snapshot()
	if clamped._history_intent.is_empty() or int(clamped._history_intent.get("tick", -1)) != 6:
		failures.append("a displayed tick above the head should clamp to the head")
	if str(runtime.get("reason_code", "")) != "range_clamped":
		failures.append("clamped entry should expose a range status")
	clamped.free()


func _check_history_exit_cancel(failures: Array) -> void:
	var session: SessionScript = _session_with_history(4)
	session.enter_history()
	_deliver_head(session, 6)
	_deliver_history_frame(session, 4)
	session.seek_history_tick(5)
	var request_id := "late-history-%d" % session._seek_serial
	var meta := {
		"kind": "state_tick",
		"seek_id": session._seek_serial,
		"epoch": session._http_epoch,
		"history_intent": str(session._history_intent.get("id", "")),
		"history_epoch": session._history_epoch,
		"history_layout": session._layout_id,
		"history_tick": 5,
	}
	session.exit_history(false)
	var prior_tick := int(session.world.tick)
	session._pending[request_id] = meta
	session._on_http(request_id, 200, _frame_body(5), "")
	if session.world == null or int(session.world.tick) != prior_tick:
		failures.append("a late history completion after exit must not replace the map")
	if int(session.history_runtime_snapshot().get("displayed_tick", -1)) != -1:
		failures.append("exit should clear the history display label")
	if not session.transport.paused or session.transport.mode != session.transport.MODE_REPLAY:
		failures.append("plain exit should leave the accepted replay paused")
	session.free()


func _check_history_credentials(failures: Array) -> void:
	var session: SessionScript = _session_with_history(4)
	session._inspection_token = "inspection-a"
	session._debug_token = "debug-a"
	session.history.set_context("run-1", session._http_epoch, session._credential_generation)
	session.enter_history()
	_deliver_head(session, 6)
	_deliver_history_frame(session, 4)
	session.request_log.clear()
	session.configure_credentials("inspection-a", "debug-b")
	if session._history_state != "loading":
		failures.append("debug-only credential change should retry the displayed boundary")
	if session.world == null or int(session.world.tick) != 4:
		failures.append("debug-only credential change should keep the inspection frame")
	if _saw_kind(session, "state_live"):
		failures.append("debug-only credential change must not request live state")
	if not _saw_kind(session, "state_tick"):
		failures.append("debug-only credential change should retry with a tick-only seek")
	_deliver_history_frame(session, 4)

	session.request_log.clear()
	session.configure_credentials("inspection-b", "debug-b")
	if session._history_state != "unavailable" or session._history_reason != "credential_replaced":
		failures.append("inspection replacement should clear the displayed boundary")
	if session.world != null:
		failures.append("inspection replacement should clear objective data")
	if _saw_kind(session, "state_live") or _saw_kind(session, "state"):
		failures.append("inspection replacement must not request live state")
	if session.history.head_intent == "":
		failures.append("inspection replacement should reauthorize the same range")

	session.request_log.clear()
	session.forget_credentials()
	if session._history_state != "unavailable" or session._history_reason != "credentials_missing":
		failures.append("forgetting inspection credentials should clear history state")
	if _saw_kind(session, "state_live") or _saw_kind(session, "state"):
		failures.append("forgetting credentials must not request live state")
	session.free()


func _saw_kind(session: SessionScript, kind: String) -> bool:
	for item in session.request_log:
		if str(item.get("kind", "")) == kind:
			return true
	return false
