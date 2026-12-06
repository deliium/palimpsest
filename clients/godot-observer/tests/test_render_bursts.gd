extends RefCounted

const StreamClient := preload("res://scripts/net/stream_client.gd")
const Session := preload("res://scripts/net/session.gd")
const ClusterLayer := preload("res://scripts/view/event_cluster_layer.gd")
const EventLog := preload("res://scripts/ui/event_log.gd")
const WorldScene := preload("res://scenes/world_view.tscn")


class Event:
	var tick: int
	var sequence: int
	var event_id: String
	var type: String
	var actor_id: Variant = null
	var target_id: Variant = null
	var origin_location_id: Variant = null
	var destination_location_id: Variant = null
	var known := true


class Mark:
	var tick: int


func run() -> Array:
	var failures: Array = []
	_expect(failures, int(StreamClient.MAX_EVENTS_PER_FRAME) == 128, "stream event budget")
	_expect(failures, int(StreamClient.MAX_DRAIN_MSEC) == 4, "stream time budget")
	_expect(failures, int(Session.CATCH_UP_FRAME_EVENTS) == 128, "catch-up event budget")
	_expect(failures, int(Session.CATCH_UP_FRAME_MSEC) == 4, "catch-up time budget")
	_expect(failures, int(Session.LIVE_FRAME_EVENTS) == 128, "live event budget")
	_expect(failures, int(EventLog.MAX_LINES) == 200, "event log tail budget")
	_cluster_layer(failures)
	_event_log_tail(failures)
	_cluster_boundaries(failures)
	_socket_close_with_pending_page(failures)
	return failures


func _cluster_layer(failures: Array) -> void:
	var layer: Node2D = ClusterLayer.new()
	var root := (Engine.get_main_loop() as SceneTree).root
	root.add_child(layer)
	var clusters: Array = []
	for index in 300:
		clusters.append({
			"cell": [index, 0], "point": Vector2(float(index), 0),
			"count": index + 1, "category": "speech",
		})
	layer.set_clusters(clusters)
	_expect(failures, layer.cluster_count() == 300, "cluster layer accepts bounded rows")
	layer.clear()
	_expect(failures, layer.cluster_count() == 0, "cluster layer clears on seek")
	layer.queue_free()


func _event_log_tail(failures: Array) -> void:
	var log := EventLog.new()
	var events: Array = []
	for index in 300:
		var event := Event.new()
		event.tick = 1 + index / 64
		event.sequence = index % 64
		event.event_id = "evt-%03d" % index
		event.type = "AGENT_WAITED"
		events.append(event)
	log.append_events(events)
	_expect(failures, log.lines.size() == 200, "event log keeps the 200-row tail")
	_expect(failures, log.appended_total == 300, "event log counts every accepted receipt")
	_expect(failures, log.last_tick == 5 and log.last_sequence == 43, "event log tail cursor")
	log.append_event(_event(5, 44))
	_expect(failures, log.lines.size() == 200, "event log stays bounded after append")
	_expect(failures, log.appended_total == 301, "event log digest continues after trim")


func _cluster_boundaries(failures: Array) -> void:
	var view: Node2D = WorldScene.instantiate()
	var root := (Engine.get_main_loop() as SceneTree).root
	root.add_child(view)
	for tick in 8:
		view._record_event_cluster(_event(tick, 0), _cluster_command(Vector2(10, 10)))
	_expect(failures, int(view.event_cluster_stats()["keys"]) == 1, "eight-tick cluster bucket")
	view._record_event_cluster(_event(8, 0), _cluster_command(Vector2(10, 10)))
	_expect(failures, int(view.event_cluster_stats()["keys"]) == 2, "cluster bucket rolls at eight")
	view.clear_event_clusters()
	_expect(failures, int(view.event_cluster_stats()["keys"]) == 0, "cluster clear on seek")
	for index in 300:
		view._record_event_cluster(
			_event(16, index), _cluster_command(Vector2(float(index) * 64.0, 0))
		)
	var stats: Dictionary = view.event_cluster_stats()
	_expect(failures, int(stats["keys"]) == 256, "cluster key cap")
	_expect(failures, int(stats["overflow"]) == 44, "cluster overflow counted")
	view.clear_event_clusters()
	_expect(failures, int(view.event_cluster_stats()["keys"]) == 0, "cluster clear after overflow")
	view.queue_free()


func _socket_close_with_pending_page(failures: Array) -> void:
	var session: Session = Session.new()
	var world := Mark.new()
	world.tick = 9
	session.world = world
	session.transport.set_cursor(session.transport.MODE_LIVE, 3, 0, 1.0, false)
	session.cursor_after_tick = 1
	session.cursor_after_sequence = 0
	session._catch_up_pending = [{ "type": "NOTE", "tick": 4, "sequence": 0 }]
	session.request_log.clear()
	session._on_socket_closed("dropped")
	_expect(failures, str(session.last_request.get("kind", "")) == "gap", "socket loss requests gap")
	_expect(failures, session._catch_up_pending.size() == 1, "pending page survives socket loss")


func _event(tick: int, sequence: int) -> Event:
	var event := Event.new()
	event.tick = tick
	event.sequence = sequence
	event.event_id = "evt-%s-%s" % [tick, sequence]
	event.type = "AGENT_WAITED"
	return event


func _cluster_command(point: Vector2) -> Dictionary:
	return {"known": true, "entity_id": "", "ground": point}


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)
