extends RefCounted

## Pure presentation budgets. This module never mutates accepted frames,
## reducer state, observer cursors, or simulation authority.

const NEAR_ZOOM_EXIT := 0.80
const DISTANT_ZOOM_ENTER := 0.65
const MAX_NEAR_TOKENS := 256
const MAX_CLUSTER_GLYPHS := 256
const CLUSTER_CELL_PX := 64.0
const MAX_NEAR_LABELS := 64
const MAX_DISTANT_LABELS := 24
const MAX_STATIC_ICONS := 2048
const MAX_FULL_ANIMATIONS := 32
const MAX_REDUCED_ANIMATIONS := 8
const MAX_ICON_BATCHES := 8


static func plan(
	agents: Array,
	points: Dictionary,
	zoom: float,
	detail: String,
	pinned_ids: Array,
	viewport_size: Vector2,
	previous_mode: String = "near",
) -> Dictionary:
	var mode := _mode(zoom, detail, previous_mode)
	var pinned := {}
	for item in pinned_ids:
		pinned[str(item)] = true
	var placed: Array = []
	var unplaced := 0
	for agent in agents:
		var entity_id := str(agent.entity_id)
		if not points.has(entity_id):
			unplaced += 1
			continue
		var point: Vector2 = points[entity_id]
		if not point.is_finite():
			unplaced += 1
			continue
		placed.append({"entity_id": entity_id, "point": point, "pinned": pinned.has(entity_id)})
	placed.sort_custom(func(left, right) -> bool:
		if bool(left["pinned"]) != bool(right["pinned"]):
			return bool(left["pinned"])
		return str(left["entity_id"]) < str(right["entity_id"])
	)
	if mode == "near" and detail != "aggregate":
		var visible: Array = []
		for row in placed:
			if visible.size() >= MAX_NEAR_TOKENS and not bool(row["pinned"]):
				continue
			visible.append(row)
		var individual_ids: Array = []
		for row in visible:
			individual_ids.append(str(row["entity_id"]))
		return {
			"mode": "near",
			"individual_ids": individual_ids,
			"clusters": [],
			"cluster_cell_px": CLUSTER_CELL_PX,
			"render_agents": individual_ids.size(),
			"unplaced": unplaced,
			"overflow": maxi(placed.size() - individual_ids.size(), 0),
			"label_budget": label_budget("near", individual_ids.size()),
			"animation_budget": animation_budget(detail),
		}
	var cell := CLUSTER_CELL_PX
	var clusters: Array = []
	var pinned_rows: Array = []
	while true:
		pinned_rows = []
		var grouped := {}
		for row in placed:
			if bool(row["pinned"]):
				pinned_rows.append(row)
				continue
			var point: Vector2 = row["point"]
			var key := Vector2i(floori(point.x / cell), floori(point.y / cell))
			var bucket: Array = grouped.get(key, [])
			bucket.append(row)
			grouped[key] = bucket
		clusters = []
		for key in grouped.keys():
			var bucket: Array = grouped[key]
			var sum := Vector2.ZERO
			var ids: Array = []
			for row in bucket:
				sum += row["point"]
				ids.append(str(row["entity_id"]))
			clusters.append({
				"cell": [key.x, key.y],
				"point": sum / maxf(float(bucket.size()), 1.0),
				"count": bucket.size(),
				"entity_ids": ids,
			})
		if clusters.size() <= MAX_CLUSTER_GLYPHS:
			break
		cell *= 2.0
	clusters.sort_custom(func(left, right) -> bool:
		return str(left["cell"]) < str(right["cell"])
	)
	var pinned_ids_out: Array = []
	for row in pinned_rows:
		pinned_ids_out.append(str(row["entity_id"]))
	return {
		"mode": "aggregate",
		"individual_ids": pinned_ids_out,
		"pinned_ids": pinned_ids_out,
		"clusters": clusters,
		"cluster_cell_px": cell,
		"render_agents": pinned_rows.size(),
		"unplaced": unplaced,
		"overflow": 0,
		"label_budget": MAX_DISTANT_LABELS,
		"animation_budget": animation_budget(detail),
	}


static func label_budget(mode: String, candidate_count: int) -> int:
	var limit := MAX_NEAR_LABELS if mode == "near" else MAX_DISTANT_LABELS
	return mini(limit, maxi(candidate_count, 0))


static func animation_budget(detail: String) -> int:
	if detail == "full":
		return MAX_FULL_ANIMATIONS
	if detail == "reduced":
		return MAX_REDUCED_ANIMATIONS
	return 0


static func icon_plan(
	icons: Array,
	pinned_ids: Array,
	viewport_center: Vector2,
) -> Dictionary:
	var pinned := {}
	for item in pinned_ids:
		pinned[str(item)] = true
	var ordered: Array = []
	for icon in icons:
		ordered.append(icon)
	ordered.sort_custom(func(left, right) -> bool:
		var left_pinned := pinned.has(str(left.get("id", "")))
		var right_pinned := pinned.has(str(right.get("id", "")))
		if left_pinned != right_pinned:
			return left_pinned
		var left_distance := (Vector2(left.get("point", Vector2.ZERO)) - viewport_center).length_squared()
		var right_distance := (Vector2(right.get("point", Vector2.ZERO)) - viewport_center).length_squared()
		if left_distance != right_distance:
			return left_distance < right_distance
		return str(left.get("id", "")) < str(right.get("id", ""))
	)
	var selected := ordered.slice(0, MAX_STATIC_ICONS)
	return {
		"icons": selected,
		"overflow": maxi(ordered.size() - selected.size(), 0),
		"batches": mini(MAX_ICON_BATCHES, maxi(selected.size(), 0)),
	}


static func _mode(zoom: float, detail: String, previous_mode: String) -> String:
	if detail == "aggregate":
		return "aggregate"
	if previous_mode == "aggregate":
		return "near" if zoom >= NEAR_ZOOM_EXIT else "aggregate"
	return "aggregate" if zoom <= DISTANT_ZOOM_ENTER else "near"
