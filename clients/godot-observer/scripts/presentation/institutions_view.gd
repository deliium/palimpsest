extends RefCounted

## Pure render model for lineage junctions and role tracks.

const MAX_NODES := 64
const MAX_LINKS := 128


static func build_lineage(rows: Array) -> Dictionary:
	var nodes := {}
	var links: Array = []
	var junctions: Array = []
	var truncated := false
	for value in rows:
		if typeof(value) != TYPE_DICTIONARY:
			continue
		if str(value.get("kind", "")) != "lineage":
			continue
		var data: Dictionary = value.get("data", {})
		var transition_id := str(data.get("transition_id", ""))
		if transition_id == "":
			continue
		var predecessors: Array = data.get("predecessor_ids", [])
		var successors: Array = data.get("successor_ids", [])
		for node_id in predecessors + successors:
			var token := str(node_id)
			if token == "":
				continue
			if not nodes.has(token):
				if nodes.size() >= MAX_NODES:
					truncated = true
					continue
				nodes[token] = {
					"id": token,
					"first_tick": int(value.get("first_tick", 0)),
				}
		for source in predecessors:
			for target in successors:
				if links.size() >= MAX_LINKS:
					truncated = true
					break
				(
					links
					. append(
						{
							"from": str(source),
							"to": str(target),
							"transition_id": transition_id,
							"kind": str(data.get("transition_kind", "")),
							"provenance": str(data.get("provenance", "")),
						}
					)
				)
		(
			junctions
			. append(
				{
					"transition_id": transition_id,
					"kind": str(data.get("transition_kind", "")),
					"provenance": str(data.get("provenance", "")),
					"predecessors": predecessors.duplicate(),
					"successors": successors.duplicate(),
					"tick": int(value.get("last_tick", 0)),
				}
			)
		)
	var ordered_nodes: Array = nodes.values()
	ordered_nodes.sort_custom(
		func(left: Dictionary, right: Dictionary) -> bool: return str(left["id"]) < str(right["id"])
	)
	return {
		"nodes": ordered_nodes,
		"links": links,
		"junctions": junctions,
		"truncated": truncated,
	}


static func build_role_tracks(rows: Array) -> Dictionary:
	var tracks := {}
	for value in rows:
		if typeof(value) != TYPE_DICTIONARY:
			continue
		if str(value.get("kind", "")) != "role":
			continue
		var data: Dictionary = value.get("data", {})
		var role := str(data.get("role_ref", ""))
		if role == "":
			continue
		if not tracks.has(role):
			tracks[role] = {"role_ref": role, "points": []}
		var track: Dictionary = tracks[role]
		var occupant: Variant = data.get("occupant_token", null)
		(
			track["points"]
			. append(
				{
					"row_id": str(value.get("id", "")),
					"tick": int(value.get("last_tick", 0)),
					"record_kind": str(data.get("record_kind", "")),
					"status": str(data.get("status", "")),
					"occupant": null if occupant == null else str(occupant),
					"predecessor":
					(
						null
						if data.get("predecessor_ref", null) == null
						else str(data["predecessor_ref"])
					),
				}
			)
		)
	var ordered: Array = tracks.values()
	for track in ordered:
		track["points"].sort_custom(
			func(left: Dictionary, right: Dictionary) -> bool:
				if int(left["tick"]) != int(right["tick"]):
					return int(left["tick"]) < int(right["tick"])
				return str(left["row_id"]) < str(right["row_id"])
		)
	ordered.sort_custom(
		func(left: Dictionary, right: Dictionary) -> bool:
			return str(left["role_ref"]) < str(right["role_ref"])
	)
	return {"tracks": ordered, "count": ordered.size()}


static func text_equivalent_roles(model: Dictionary) -> String:
	var parts: Array = []
	for track in model.get("tracks", []):
		var points: Array = []
		for point in track.get("points", []):
			(
				points
				. append(
					"%d %s/%s%s"
					% [
						int(point.get("tick", 0)),
						str(point.get("record_kind", "")),
						str(point.get("status", "")),
						(
							" " + str(point.get("occupant"))
							if point.get("occupant", null) != null
							else ""
						),
					]
				)
			)
		parts.append("role %s: %s" % [str(track.get("role_ref", "")), ", ".join(points)])
	return "\n".join(parts)


static func text_equivalent(model: Dictionary) -> String:
	var parts: Array = []
	for junction in model.get("junctions", []):
		(
			parts
			. append(
				(
					"%s %s: %s -> %s"
					% [
						str(junction.get("kind", "")),
						str(junction.get("transition_id", "")),
						",".join(junction.get("predecessors", [])),
						",".join(junction.get("successors", [])),
					]
				)
			)
		)
	return "\n".join(parts)
