extends RefCounted

## Pure economy layout and analytical styling.
##
## Placement requires an explicit location typed by the source lane. Credit,
## inequality and abstract dependency endpoints stay unplaced. Width and alpha
## are a fixed function of the analytical count and never feed simulation or
## route state.

const MAX_GLYPHS := 240
const MAX_LINKS := 160
const OFFSET := 6.0
const LOG_DENOMINATOR := 4.174387269895637  # log(65)

const TRADE_FAMILY := "trade"
const RESOURCE_FAMILY := "resource-flows"
const SUPPLY_FAMILY := "supply-dependencies"
const PRODUCTION_FAMILY := "production-chains"
const MARKET_FAMILY := "market-locations"
const CREDIT_FAMILY := "credit-debt"
const INEQUALITY_FAMILY := "inequality"


static func trade_level(count: int) -> float:
	if count <= 0:
		return 0.0
	return minf(1.0, log(1.0 + float(count)) / LOG_DENOMINATOR)


static func trade_width(count: int) -> float:
	if count <= 0:
		return 0.0
	return 1.5 + 5.0 * trade_level(count)


static func trade_alpha(count: int) -> float:
	if count <= 0:
		return 0.0
	return 0.30 + 0.60 * trade_level(count)


static func place(family: String, rows: Array, centers: Dictionary, selected: String = "") -> Dictionary:
	var glyphs: Array = []
	var links: Array = []
	var labels: Array = []
	var unplaced := 0
	var omitted := 0
	var seen := {}
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY:
			unplaced += 1
			continue
		var row: Dictionary = row_value
		var row_id := str(row.get("row_id", ""))
		if row_id == "":
			continue
		var is_selected := row_id == selected
		var kind := str(row.get("row_type", ""))
		if kind == "trade_corridor":
			var origin: Variant = _center(centers, str(row.get("from_location_id", "")))
			var destination: Variant = _center(centers, str(row.get("to_location_id", "")))
			if origin == null or destination == null:
				unplaced += 1
				continue
			var count := int(row.get("transfer_count", 0))
			links.append(_link(row_id, origin, destination, count, "trade", is_selected))
		elif kind == "resource_movement":
			var origin: Variant = _center(centers, str(row.get("origin_location_id", "")))
			var destination: Variant = _center(centers, str(row.get("destination_location_id", "")))
			if origin == null or destination == null:
				unplaced += 1
				continue
			links.append(_link(row_id, origin, destination, int(row.get("observed_item_count", 0)), "named", is_selected))
		elif kind == "resource_activity":
			var location := str(row.get("location_id", ""))
			var point: Variant = _center(centers, location)
			if point == null:
				unplaced += 1
				continue
			glyphs.append(_glyph(row_id, point, "activity", is_selected))
		elif kind == "supply_dependency":
			if str(row.get("from_kind", "")) != "location" or str(row.get("to_kind", "")) != "location":
				unplaced += 1
				continue
			var origin: Variant = _center(centers, str(row.get("from_token", "")))
			var destination: Variant = _center(centers, str(row.get("to_token", "")))
			if origin == null or destination == null:
				unplaced += 1
				continue
			links.append(_link(row_id, origin, destination, int(row.get("observed_count", 0)), "supply", is_selected))
		elif kind == "production_site":
			var location := str(row.get("location_id", ""))
			var point: Variant = _center(centers, location)
			if point == null:
				unplaced += 1
				continue
			glyphs.append(_glyph(row_id, point, "production", is_selected))
			labels.append({"row_id": row_id, "label": str(row.get("output_label", "")), "position": point})
		elif kind == "production_chain":
			var placed := false
			for edge in row.get("edges", []):
				if typeof(edge) != TYPE_DICTIONARY:
					continue
				if str(edge.get("from_kind", "")) != "location" or str(edge.get("to_kind", "")) != "location":
					continue
				var origin: Variant = _center(centers, str(edge.get("from_token", "")))
				var destination: Variant = _center(centers, str(edge.get("to_token", "")))
				if origin == null or destination == null:
					continue
				links.append(_link(row_id, origin, destination, int(row.get("completed_count", 0)), "chain", is_selected))
				placed = true
			if not placed:
				unplaced += 1
				continue
		elif kind == "market_venue":
			var location := str(row.get("location_id", ""))
			var point: Variant = _center(centers, location)
			if point == null:
				unplaced += 1
				continue
			glyphs.append(_glyph(row_id, point, "market", is_selected))
		else:
			# Credit, inequality and unknown rows never acquire geography.
			unplaced += 1
		if glyphs.size() > MAX_GLYPHS:
			glyphs = glyphs.slice(0, MAX_GLYPHS)
			omitted += 1
		if links.size() > MAX_LINKS:
			links = links.slice(0, MAX_LINKS)
			omitted += 1
		seen[row_id] = true
	return {
		"family": family,
		"glyphs": glyphs,
		"links": links,
		"labels": labels,
		"unplaced": unplaced,
		"omitted": omitted,
		"count": seen.size(),
	}


static func _link(row_id: String, origin: Vector2, destination: Vector2, count: int, category: String, selected: bool) -> Dictionary:
	var direction := 1.0 if destination.x >= origin.x else -1.0
	var midpoint := (origin + destination) * 0.5
	var normal := (destination - origin).normalized().orthogonal()
	return {
		"row_id": row_id,
		"from": origin + normal * OFFSET * direction,
		"to": destination + normal * OFFSET * direction,
		"count": count,
		"width": trade_width(count),
		"alpha": trade_alpha(count),
		"category": category,
		"selected": selected,
	}


static func _glyph(row_id: String, point: Vector2, category: String, selected: bool) -> Dictionary:
	return {
		"row_id": row_id,
		"position": point,
		"category": category,
		"selected": selected,
	}


static func _center(centers: Dictionary, location_id: String) -> Variant:
	if location_id == "":
		return null
	var value: Variant = centers.get(location_id, null)
	if value == null:
		return null
	if typeof(value) == TYPE_VECTOR2:
		return value
	if typeof(value) == TYPE_DICTIONARY:
		if value.has("position"):
			return value["position"]
		if value.has("center"):
			return value["center"]
		if value.has("x") and value.has("y"):
			return Vector2(float(value["x"]), float(value["y"]))
	return null
