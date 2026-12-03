extends RefCounted

## Pure placement for the three researcher modes.
##
## Only an explicit native location may produce a marker. Hypothesis declared
## contexts are hollow; experiment origins are solid. Diffusion, theory,
## spread aggregates and every owner/opaque row stay off-map.

const MAX_GLYPHS := 256
const OFFSET := 5.0


static func place(family: String, rows: Array, centers: Dictionary, selected: String = "") -> Dictionary:
	var glyphs: Array = []
	var labels: Array = []
	var unplaced := 0
	var omitted := 0
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY:
			unplaced += 1
			continue
		var row: Dictionary = row_value
		var row_id := str(row.get("row_id", ""))
		if row_id == "":
			continue
		var is_selected := row_id == selected
		var location := str(row.get("location_id", ""))
		if family == "science_hypotheses" and str(row.get("declared_location_id", "")) != "":
			location = str(row.get("declared_location_id", ""))
			if centers.has(location):
				glyphs.append(_glyph(row_id, _offset(centers[location], glyphs.size()), "declared_context", is_selected))
			else:
				unplaced += 1
			continue
		if location == "" or not centers.has(location):
			unplaced += 1
			continue
		var kind := _category(family, row)
		if kind == "":
			unplaced += 1
			continue
		var point := _offset(centers[location], glyphs.size())
		glyphs.append(_glyph(row_id, point, kind, is_selected))
		if family == "ecology_disasters":
			labels.append({"row_id": row_id, "label": str(row.get("disaster_kind", "")), "position": point})
		if glyphs.size() >= MAX_GLYPHS:
			omitted += rows.size() - glyphs.size()
			break
	return {
		"family": family,
		"glyphs": glyphs,
		"labels": labels,
		"unplaced": unplaced,
		"omitted": omitted,
		"count": glyphs.size() + unplaced,
	}


static func _category(family: String, row: Dictionary) -> String:
	if family == "science_experiments":
		return "experiment_origin"
	if family == "ecology_levels":
		return "ecology_level_managed" if bool(row.get("managed", false)) else "ecology_level"
	if family == "epidemic_infections":
		var phase := str(row.get("phase", ""))
		return "infection_%s" % phase if phase in ["latent", "active", "immune"] else ""
	if family == "epidemic_symptoms":
		return "symptom_%s" % str(row.get("transition", ""))
	if family == "ecology_changes":
		return "ecology_%s" % str(row.get("change_kind", ""))
	if family == "ecology_disasters":
		return "disaster_%s" % str(row.get("disaster_kind", ""))
	return ""


static func _offset(point: Vector2, index: int) -> Vector2:
	var ring := float(index % 8) * 0.7853981633974483
	return point + Vector2(cos(ring), sin(ring)) * OFFSET * float(1 + index / 8)


static func _glyph(row_id: String, point: Vector2, category: String, selected: bool) -> Dictionary:
	return {
		"row_id": row_id,
		"position": point,
		"category": category,
		"hollow": category == "declared_context",
		"selected": selected,
	}
