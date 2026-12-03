extends RefCounted

const SourceScript := preload("res://scripts/net/research_occurrences_source.gd")

const RUN := "run-v460"


func run() -> Array:
	var failures: Array = []
	var source: Node = SourceScript.new()
	(Engine.get_main_loop() as SceneTree).root.add_child(source)
	source.configure("https://observer.example", func(_cap: String) -> String:
		return "inspection-token"
	)
	source.set_context(RUN, 1, 1)
	source.set_supported(true)
	source.set_enabled(true)
	source.set_credentials(true)
	source.set_scope(64, 32)
	var calls: Array = []
	source.set_transport(func(_lane: String, path: String, query: Dictionary, _serial: int) -> void:
		calls.append({"path": path, "query": query})
	)
	var captured: Array = []
	source.occurrences_changed.connect(func(value: Array) -> void:
		captured.append(value)
	)
	source.request()
	_expect(failures, calls.size() == 1, "one occurrence request")
	_expect(failures, str(calls[0]["query"].get("event_type", "")) == "experiment_resolved", "exact kind")
	_expect(failures, int(calls[0]["query"].get("to_tick", -1)) == 63, "half-open bound")
	source.deliver(200, JSON.stringify({
		"count": 1, "limit": 25,
		"events": [{
			"protocol_version": "observer-protocol-v1",
			"type": "experiment_resolved",
			"domain_kind": "experiment_resolved",
			"event_id": "evt-experiment-1",
			"tick": 40,
			"sequence": 0,
			"origin_location_id": "loc-a",
		}],
		"event_window": {"from_tick": 32, "to_tick": 63},
	}))
	_expect(failures, captured.size() == 1 and (captured[-1] as Array).size() == 1, "occurrence parsed")
	if captured.size() == 1 and (captured[-1] as Array).size() == 1:
		var row: Dictionary = captured[-1][0]
		_expect(failures, str(row["row_kind"]) == "science_experiment", "occurrence row kind")
		_expect(failures, str(row["location_id"]) == "loc-a", "occurrence location")
	var before := calls.size()
	source.set_credentials(false)
	source.request()
	_expect(failures, calls.size() == before, "missing inspection does not dispatch")
	source.queue_free()
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)
