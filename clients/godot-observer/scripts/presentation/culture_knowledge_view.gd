extends RefCounted

## Pure presentation model for the Culture & Knowledge workspace.
##
## This model never seeks, never reads credentials and never invents lineage.
## Macro classifications always carry the ANALYTICAL badge.

const MODELS := preload("res://scripts/protocol/culture_knowledge_models.gd")
const MAX_ROWS := 100

var family := "technology_diffusion"
var view := "researcher"
var owner_id := ""
var boundary := 0
var revision := ""
var trait_id := ""
var section := "boundaries"
var page: Dictionary = {}
var error := ""


func clear() -> void:
	page = {}
	error = ""
	trait_id = ""
	boundary = 0
	revision = ""


func select_family(value: String) -> void:
	if value in MODELS.FAMILIES and value != family:
		family = value
		clear()


func next_family() -> String:
	var index := MODELS.FAMILIES.find(family)
	return MODELS.FAMILIES[(index + 1) % MODELS.FAMILIES.size()]


func select_view(value: String) -> void:
	if value in MODELS.VIEWS and value != view:
		view = value
		clear()


func select_owner(value: String) -> void:
	if value != owner_id:
		owner_id = value
		clear()


func apply_page(value: Dictionary) -> void:
	if str(value.get("family", "")) != family or str(value.get("view", "")) != view:
		clear()
		error = "scope_mismatch"
		return
	page = value.duplicate(true)
	boundary = int(page.get("boundary", boundary))
	revision = str(page.get("revision", revision))
	section = str(page.get("section", section))
	if page.get("trait_id", null) != null:
		trait_id = str(page["trait_id"])


func rows() -> Array:
	return (page.get("rows", []) as Array).duplicate(true)


func badge(row: Dictionary) -> String:
	var evidence := str(row.get("evidence_class", ""))
	if evidence == "ANALYTICAL":
		return "ANALYTICAL"
	if evidence == "OBJECTIVE":
		return "OBJECTIVE"
	return "SUBJECTIVE"


func is_macro() -> bool:
	return family in ["ideology_like_clusters", "religion_like_clusters"]


func available() -> bool:
	return str(page.get("coverage", "")) in ["complete", "partial"]


func coverage_text() -> String:
	var coverage := str(page.get("coverage", ""))
	if coverage == "complete":
		return "Complete"
	if coverage == "partial":
		return "Partial evidence"
	return "Unavailable"


func place(centers: Dictionary) -> Dictionary:
	var placed: Array = []
	var unplaced := 0
	for row_value in rows():
		if typeof(row_value) != TYPE_DICTIONARY:
			unplaced += 1
			continue
		var row: Dictionary = row_value
		if str(row.get("axis", "")) != "geographic":
			continue
		var anchor_kind := str(row.get("anchor_kind", ""))
		var anchor_id := str(row.get("anchor_id", ""))
		if anchor_kind not in ["location", "region"] or anchor_id == "":
			unplaced += maxi(1, int(row.get("count", 1)))
			continue
		var center: Variant = centers.get(anchor_id, null)
		if center == null:
			unplaced += maxi(1, int(row.get("count", 1)))
			continue
		placed.append({
			"row_id": str(row.get("id", "")),
			"position": center,
			"count": int(row.get("count", 1)),
			"badge": badge(row),
			"relation": str(row.get("relation", "")),
		})
		if placed.size() >= MAX_ROWS:
			break
	return {"placed": placed, "unplaced": unplaced, "family": family, "boundary": boundary}


func social_rows() -> Array:
	var output: Array = []
	for row_value in rows():
		if typeof(row_value) == TYPE_DICTIONARY and str(row_value.get("axis", "")) == "social":
			output.append(row_value.duplicate(true))
	return output


func lineage_rows() -> Array:
	return rows()


func inspect_lineage(row: Dictionary) -> Dictionary:
	# A lineage row is usable only when its target is a qualified trait and its
	# source, if any, matches the same scope. Geography is never inferred here.
	if str(row.get("relation", "")) == "":
		return {"ok": false, "reason": "invalid_response"}
	return {
		"ok": true,
		"source": row.get("source_label", null),
		"target": row.get("target_label", null),
		"relation": str(row.get("relation", "")),
		"native_tick": row.get("native_tick", null),
		"observed_boundary": int(row.get("observed_boundary", 0)),
		"badge": badge(row),
	}
