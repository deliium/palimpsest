extends RefCounted

const RenderLod := preload("res://scripts/presentation/render_lod.gd")
const AgentLayer := preload("res://scripts/view/agent_layer.gd")
const IconBatch := preload("res://scripts/view/render_icon_batch.gd")
const EffectsLayer := preload("res://scripts/view/effects_layer.gd")
const ReducerScript := preload("res://scripts/protocol/reducer.gd")


func run() -> Array:
	var failures: Array = []
	_near_and_aggregate(failures)
	_hysteresis(failures)
	_label_and_animation_budgets(failures)
	_icon_caps(failures)
	_effect_caps(failures)
	_reducer_index(failures)
	return failures


func _expect(failures: Array, condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)


func _agents(count: int, packed: bool) -> Array:
	var agents: Array = []
	var points := {}
	for index in count:
		var point := Vector2(float(index % 50) * 8.0, float(index / 50) * 8.0) if packed else Vector2(float(index) * 12.0, 0)
		var id := "agent-%05d" % index
		agents.append({"entity_id": id})
		points[id] = point
	return [agents, points]


func _near_and_aggregate(failures: Array) -> void:
	var data := _agents(5000, true)
	var plan: Dictionary = RenderLod.plan(
		data[0], data[1], 1.0, "full", ["agent-00001"], Vector2(1280, 800), "near"
	)
	_expect(failures, int(RenderLod.MAX_NEAR_TOKENS) == 256, "near token budget")
	_expect(failures, int(AgentLayer.PLAN_SLICE_ROWS) == 256, "render slice rows")
	_expect(failures, int(AgentLayer.PLAN_SLICE_MSEC) == 3, "render slice msec")
	_expect(failures, str(plan["mode"]) == "near", "near mode")
	_expect(failures, plan["individual_ids"].size() <= 256, "near token cap")
	_expect(failures, plan["individual_ids"].has("agent-00001"), "pinned kept")
	_expect(failures, plan["overflow"] >= 4700, "near overflow counted")
	var far: Dictionary = RenderLod.plan(
		data[0], data[1], 0.5, "full", ["agent-00001"], Vector2(1280, 800), "near"
	)
	_expect(failures, str(far["mode"]) == "aggregate", "distant aggregate")
	_expect(failures, far["clusters"].size() <= 256, "cluster glyph cap")
	_expect(failures, far["individual_ids"] == ["agent-00001"], "pinned individual in aggregate")
	var total := 0
	for cluster in far["clusters"]:
		total += int(cluster["count"])
	_expect(failures, total == 4999, "cluster conservation")
	_expect(failures, float(far["cluster_cell_px"]) >= 64.0, "cell grew for density")


func _hysteresis(failures: Array) -> void:
	var data := _agents(10, false)
	var near: Dictionary = RenderLod.plan(data[0], data[1], 0.7, "full", [], Vector2(1280, 800), "near")
	_expect(failures, str(near["mode"]) == "near", "near hysteresis")
	var enter: Dictionary = RenderLod.plan(data[0], data[1], 0.65, "full", [], Vector2(1280, 800), "near")
	_expect(failures, str(enter["mode"]) == "aggregate", "distant enter")
	var hold: Dictionary = RenderLod.plan(data[0], data[1], 0.7, "full", [], Vector2(1280, 800), "aggregate")
	_expect(failures, str(hold["mode"]) == "aggregate", "distant hold")
	var exit: Dictionary = RenderLod.plan(data[0], data[1], 0.8, "full", [], Vector2(1280, 800), "aggregate")
	_expect(failures, str(exit["mode"]) == "near", "near exit")


func _label_and_animation_budgets(failures: Array) -> void:
	_expect(failures, RenderLod.label_budget("near", 500) == 64, "near label budget")
	_expect(failures, RenderLod.label_budget("aggregate", 500) == 24, "distant label budget")
	_expect(failures, RenderLod.animation_budget("full") == 32, "full animation budget")
	_expect(failures, RenderLod.animation_budget("reduced") == 8, "reduced animation budget")
	_expect(failures, RenderLod.animation_budget("snap") == 0, "snap animation budget")


func _icon_caps(failures: Array) -> void:
	var icons: Array = []
	for index in 3000:
		icons.append({"id": "icon-%05d" % index, "point": Vector2(float(index), 0.0), "color": Color.WHITE})
	var plan: Dictionary = RenderLod.icon_plan(icons, ["icon-02999"], Vector2.ZERO)
	_expect(failures, plan["icons"].size() == 2048, "icon cap")
	_expect(failures, int(plan["overflow"]) == 952, "icon overflow")
	_expect(failures, str(plan["icons"][0]["id"]) == "icon-02999", "pinned icon first")
	var root := (Engine.get_main_loop() as SceneTree).root
	var batch: Node2D = IconBatch.new()
	root.add_child(batch)
	batch.apply(icons, ["icon-02999"], Vector2.ZERO)
	_expect(failures, batch.instance_count() == 2048, "icon batch instances")
	_expect(failures, batch.batch_count() == 1, "one draw batch")
	_expect(failures, batch.hit_id_at(Vector2(2999.0, 0.0)) == "icon-02999", "batch hit test")
	batch.queue_free()


func _effect_caps(failures: Array) -> void:
	var layer: Node2D = EffectsLayer.new()
	var root := (Engine.get_main_loop() as SceneTree).root
	root.add_child(layer)
	layer.set_lod("reduced")
	for index in 20:
		layer._append_mark({"action": "mark", "life": 10.0, "age": 0.0})
	_expect(failures, layer.active_count() <= 8, "reduced animation cap")
	layer.set_lod("snap")
	_expect(failures, layer.active_count() == 0, "snap clears effects")
	layer.queue_free()


func _reducer_index(failures: Array) -> void:
	var reducer = ReducerScript.new()
	var world := {
		"agents": [{"entity_id": "body-a", "location_id": "loc-a", "life_status": "alive", "inventory_ids": []}],
		"items": [{"item_id": "item-a", "holder_id": null, "location_id": "loc-a"}],
	}
	reducer.adopt_frame({"world": world})
	# The real event contract exposes methods; index lookup is covered by reducer
	# tests. Here we assert invalidation resets the index containers.
	reducer._index(world)
	_expect(failures, reducer._agents_by_id.has("body-a"), "agent index")
	_expect(failures, reducer._items_by_id.has("item-a"), "item index")
	reducer._index({"agents": [], "items": []})
	_expect(failures, reducer._agents_by_id.is_empty(), "agent index invalidated")
