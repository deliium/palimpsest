extends RefCounted

## Pure placement and styling for diplomacy/conflict evidence.
##
## The view never invents a boundary, fill, or route. A row with no accepted
## anchor stays selectable but unplaced.

const MAX_GLYPHS := 160
const MAX_LINKS := 80
const MAX_LABELS := 48
const OFFSET_RADIUS := 14.0

const FAMILY_CATEGORY := {
	"territorial_claims": "claim",
	"disputed_claims": "claim",
	"border_agreements": "agreement",
	"diplomatic_agreements": "agreement",
	"treaties": "agreement",
	"ceasefires": "agreement",
	"physical_control": "physical_control",
	"analytical_society_boundary": "analytical_society_boundary",
	"representatives": "representative",
	"diplomatic_communication": "communication",
	"organized_conflict": "conflict",
	"movement_groups": "movement",
	"route_blockages": "route",
}

const CATEGORY_STYLE := {
	"claim": "dashed_ring",
	"agreement": "double_outline",
	"physical_control": "solid_outline",
	"analytical_society_boundary": "dotted_hollow",
	"representative": "badge",
	"communication": "badge",
	"conflict": "cross",
	"movement": "endpoint",
	"route": "crossbar",
}


static func border_token(location_id: String) -> String:
	if location_id == "":
		return ""
	return "bloc-" + _sha256(location_id).substr(0, 16)


static func migration_token(location_id: String) -> String:
	if location_id == "":
		return ""
	return "mdl-" + _sha256("location|" + location_id).substr(0, 16)


static func category_for_family(family: String) -> String:
	return str(FAMILY_CATEGORY.get(family, ""))


static func style_for_category(category: String) -> String:
	return str(CATEGORY_STYLE.get(category, ""))


static func place_rows(
	family: String,
	rows: Array,
	centers: Dictionary,
	selected: String = ""
) -> Dictionary:
	var category := category_for_family(family)
	var style := style_for_category(category)
	var glyphs: Array = []
	var links: Array = []
	var labels: Array = []
	var unplaced := 0
	var omitted := 0
	var seen := {}
	var offsets := {}
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY:
			continue
		var row: Dictionary = row_value
		var row_id := str(row.get("row_id", ""))
		if row_id == "":
			continue
		var anchors: Array = row.get("anchors", [])
		if anchors.is_empty():
			unplaced += 1
			continue
		for anchor_value in anchors:
			if typeof(anchor_value) != TYPE_DICTIONARY:
				continue
			var anchor: Dictionary = anchor_value
			var position: Variant = _resolve(anchor, centers)
			if position == null:
				unplaced += 1
				continue
			var key := _quantized(position)
			var duplicate := int(offsets.get(key, 0))
			offsets[key] = duplicate + 1
			var shifted: Vector2 = position + _offset(duplicate)
			var identity := "%s|%s|%s" % [family, row_id, str(anchor.get("anchor_type", ""))]
			if seen.has(identity):
				continue
			seen[identity] = true
			if glyphs.size() >= MAX_GLYPHS:
				omitted += 1
				continue
			glyphs.append({
				"family": family,
				"row_id": row_id,
				"category": category,
				"style": style,
				"position": shifted,
				"selected": row_id == selected,
				"kind": str(row.get("kind", "")),
				"status": str(row.get("status", "")),
				"anchor_type": str(anchor.get("anchor_type", "")),
			})
			if labels.size() < MAX_LABELS:
				labels.append({
					"row_id": row_id,
					"position": shifted,
					"text": _label(category, row),
				})
	if category == "agreement":
		links = _agreement_links(rows, centers, selected)
	return {
		"glyphs": glyphs,
		"links": links,
		"labels": labels,
		"unplaced": unplaced,
		"omitted": omitted,
	}


static func _agreement_links(rows: Array, centers: Dictionary, _selected: String) -> Array:
	var result: Array = []
	var seen := {}
	for row_value in rows:
		if typeof(row_value) != TYPE_DICTIONARY or result.size() >= MAX_LINKS:
			continue
		var row: Dictionary = row_value
		var anchors: Array = row.get("anchors", [])
		var positions: Array = []
		for anchor_value in anchors:
			if typeof(anchor_value) == TYPE_DICTIONARY:
				var position: Variant = _resolve(anchor_value, centers)
				if position != null:
					positions.append(position)
		if positions.size() < 2:
			continue
		var key := "%s|%s" % [row.get("row_id", ""), str(positions[0])]
		if seen.has(key):
			continue
		seen[key] = true
		result.append({
			"row_id": str(row.get("row_id", "")),
			"from": positions[0],
			"to": positions[1],
			"style": "double",
		})
	return result


static func _resolve(anchor: Dictionary, centers: Dictionary) -> Variant:
	if str(anchor.get("anchor_type", "")) == "route_edge":
		var origin := str(anchor.get("origin_id", ""))
		var destination := str(anchor.get("destination_id", ""))
		if centers.has(origin) and centers.has(destination):
			return (centers[origin] + centers[destination]) * 0.5
		return null
	if str(anchor.get("anchor_type", "")) == "location_id":
		return centers.get(str(anchor.get("location_id", "")), null)
	var token := str(anchor.get("token", ""))
	if token == "":
		return null
	if centers.has(token):
		return centers[token]
	for key in centers.keys():
		if border_token(str(key)) == token or migration_token(str(key)) == token:
			return centers[key]
	return null


static func _offset(index: int) -> Vector2:
	if index <= 0:
		return Vector2.ZERO
	var ring := int(ceil(float(index) / 6.0))
	var slot := (index - 1) % 6
	var angle := TAU * float(slot) / 6.0
	return Vector2(cos(angle), sin(angle)) * OFFSET_RADIUS * ring


static func _label(category: String, row: Dictionary) -> String:
	if category == "claim":
		return "disputed" if str(row.get("kind", "")) == "dispute" else "claimed"
	if category == "agreement":
		return "ceasefire" if str(row.get("kind", "")) == "ceasefire" else "agreement"
	if category == "physical_control":
		return "observed presence/use"
	if category == "analytical_society_boundary":
		return "analytical"
	if category == "route":
		return "Route closed"
	return ""


static func _quantized(value: Vector2) -> String:
	return "%d:%d" % [int(round(value.x / 4.0)), int(round(value.y / 4.0))]


static func _sha256(value: String) -> String:
	var context := HashingContext.new()
	context.start(HashingContext.HASH_SHA256)
	context.update(value.to_utf8_buffer())
	return context.finish().hex_encode()
