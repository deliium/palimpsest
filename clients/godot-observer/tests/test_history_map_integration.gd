extends RefCounted

const SessionScript := preload("res://scripts/net/session.gd")
const HistorySource := preload("res://scripts/net/history_map_source.gd")
const HistoryMapPlan := preload("res://scripts/presentation/history_map_plan.gd")

const ORIGIN := "https://observer.example"


class Mark:
	var tick: int
	var revision: int = 1


func _world(tick: int, location: String, destination: String = "") -> Dictionary:
	var journey: Variant = null
	if destination != "":
		journey = {
			"origin_location_id": location,
			"destination_location_id": destination,
			"phase": "preparing",
		}
	return {
		"tick": tick,
		"revision": tick,
		"locations": [
			{"location_id": "a", "name": "A", "region_id": "r1"},
			{"location_id": "b", "name": "B", "region_id": "r1"},
		],
		"structures": [{"location_id": "a"}],
		"agents": [{
			"entity_id": "one",
			"location_id": location,
			"life_status": "alive",
			"journey": journey,
		}],
	}


func _frame(tick: int, location: String, destination: String = "") -> Dictionary:
	return {
		"protocol_version": "observer-protocol-v1",
		"cursor": {
			"run_id": "run-1",
			"mode": "replay",
			"tick": tick,
			"protocol_version": "observer-protocol-v1",
			"after_tick": null,
			"after_sequence": null,
		},
		"world": _world(tick, location, destination),
		"events": [],
	}


func _session() -> SessionScript:
	var session: SessionScript = SessionScript.new()
	session.run_id = "run-1"
	session.origin = ORIGIN
	session._layout_id = "layout-1"
	var world := Mark.new()
	world.tick = 0
	session.world = world
	session._opened = true
	session.transport.set_cursor(session.transport.MODE_LIVE, 0, 0, 1.0, false)
	session.history = HistorySource.new()
	session.history.set_request_sink(Callable(session, "_request_path"))
	session.history.changed.connect(session._on_history_source_changed)
	session.history.set_context("run-1", 0, 0)
	return session


func _head(session: SessionScript, tick: int) -> void:
	var source = session.history
	var meta := {
		"kind": "history_head",
		"epoch": source._epoch,
		"credential_generation": source._credential_generation,
		"serial": int(source._pending.get("history_head", -1)),
		"head_intent": source.head_intent,
	}
	source.handle_response(meta, {"tick": tick, "latest_tick": tick}, "", 200)


func _deliver(session: SessionScript) -> void:
	if session._history_intent.is_empty():
		return
	var tick := int(session._history_intent.get("tick", -1))
	var request_id := "integration-%d" % session._seek_serial
	session._pending[request_id] = {
		"kind": "state_tick",
		"seek_id": session._seek_serial,
		"epoch": session._http_epoch,
		"history_intent": str(session._history_intent.get("id", "")),
		"history_epoch": session._history_epoch,
		"history_layout": session._layout_id,
		"history_tick": tick,
	}
	session._on_http(request_id, 200, _frame(tick, "a" if tick != 6 else "b"), "")


func run() -> Array:
	var failures: Array = []
	var session: SessionScript = _session()
	session.enter_history()
	_head(session, 8)
	_deliver(session)
	var first: Dictionary = HistoryMapPlan.from_frame(session.world)
	if not bool(first.get("ok", false)) or int(first.get("living_total", -1)) != 1:
		failures.append("entry frame should produce exact objective facts")
	if int(first.get("structure_total", -1)) != 1:
		failures.append("entry frame should keep structures")
	if not (first.get("journeys", []) as Array).is_empty():
		failures.append("a non-travelling body must not invent a journey")

	session.seek_history_tick(3)
	_deliver(session)
	var at_three: Dictionary = HistoryMapPlan.from_frame(session.world)
	var three_bodies := {}
	for row in at_three.get("locations", []):
		three_bodies[str(row.get("location_id", ""))] = int(row.get("living", 0))
	if int(three_bodies.get("a", -1)) != 1 or int(three_bodies.get("b", -1)) != 0:
		failures.append("tick three occupancy should be exact")

	session.seek_history_tick(6)
	_deliver(session)
	var at_six: Dictionary = HistoryMapPlan.from_frame(session.world)
	var six_bodies := {}
	for row in at_six.get("locations", []):
		six_bodies[str(row.get("location_id", ""))] = int(row.get("living", 0))
	if int(six_bodies.get("b", -1)) != 1:
		failures.append("a later boundary should replace occupancy exactly")

	session.seek_history_tick(3)
	_deliver(session)
	var again: Dictionary = HistoryMapPlan.from_frame(session.world)
	if HistoryMapPlan.occupancy_snapshot(again) != HistoryMapPlan.occupancy_snapshot(at_three):
		failures.append("a backward seek to the same boundary must reproduce the same occupancy")
	if HistoryMapPlan.occupancy_snapshot(again) != HistoryMapPlan.occupancy_snapshot(at_three):
		failures.append("historical parity must not depend on the request path")

	var before_repeat := session.request_log.size()
	session.seek_history_tick(3)
	if session.request_log.size() != before_repeat:
		failures.append("a repeated seek to the displayed boundary should not redraw")

	if session.transport.mode != session.transport.MODE_REPLAY or not session.transport.paused:
		failures.append("history must stay paused replay")
	var saw_raw_events := false
	for item in session.request_log:
		if str(item.get("kind", "")) == "events_window":
			saw_raw_events = true
	if saw_raw_events:
		failures.append("history must not fold an event prefix")

	session.exit_history(false)
	if session.is_history_mode() or int(session.history_runtime_snapshot().get("displayed_tick", 0)) != -1:
		failures.append("exit should clear history state but leave the map")
	session.free()
	return failures
