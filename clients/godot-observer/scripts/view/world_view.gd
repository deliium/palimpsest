extends Node2D

const ObserverLog := preload("res://scripts/log.gd")
const Playback := preload("res://scripts/protocol/playback.gd")
const ReducerScript := preload("res://scripts/protocol/reducer.gd")
const Router := preload("res://scripts/protocol/event_router.gd")
const CivilizationPlan := preload("res://scripts/presentation/civilization_plan.gd")
const BorderOverlay := preload("res://scripts/view/border_overlay.gd")
const MigrationOverlay := preload("res://scripts/view/migration_overlay.gd")
const InfrastructureOverlay := preload("res://scripts/view/infrastructure_overlay.gd")
const TradeOverlay := preload("res://scripts/view/trade_overlay.gd")
const MultiscaleLayer := preload("res://scripts/view/multiscale_layer.gd")
const HistoryMapLayer := preload("res://scripts/view/history_map_layer.gd")
const DiplomacyConflictLayer := preload("res://scripts/view/diplomacy_conflict_layer.gd")
const EconomyLayer := preload("res://scripts/view/economy_layer.gd")
const ResearchModesLayer := preload("res://scripts/view/research_modes_layer.gd")
const CultureKnowledgeLayer := preload("res://scripts/view/culture_knowledge_layer.gd")
const EventClusterLayer := preload("res://scripts/view/event_cluster_layer.gd")

var playback_speed := 1.0
var navigation_lens := "location"

var _last_scope: Dictionary = {}
var _last_camera_target: Dictionary = {}
var _world_state: Variant = null
var _centers := {}
var _reducer = ReducerScript.new()
var _civilization_states := {}
var _civilization_cursor := {}
var _civilization_warning := ""
var _civilization_anchor_warning := ""
var _civilization_plan: Dictionary = {}
var presentation_detail := "full"
var _history_map: Node2D = null
var _diplomacy_conflict: Node2D = null
var _economy: Node2D = null
var _research_modes: Node2D = null
var _culture_knowledge: Node2D = null
var _event_clusters: Node2D = null
var _event_cluster_rows: Dictionary = {}
var _event_cluster_overflow := 0
var _event_cluster_unplaced := 0
var _event_cluster_bucket := -1
var _event_cluster_dirty := false
var _policy_speed := -1.0
var _policy_pending := -1
var _policy_cache: Dictionary = {}

@onready var _locations: Node2D = $LocationLayer
@onready var _claims: Node2D = $ClaimOverlay
@onready var _analytics: Node2D = $AnalyticsOverlay
@onready var _labels: Node2D = $LabelOverlay
@onready var _relationships: Node2D = get_node_or_null("RelationshipOverlay")
@onready var _comm_flows: Node2D = get_node_or_null("CommunicationFlowOverlay")
@onready var _groups: Node2D = get_node_or_null("GroupOverlay")
@onready var _norms: Node2D = get_node_or_null("NormOverlay")
@onready var _conventions: Node2D = get_node_or_null("ConventionOverlay")
@onready var _reputation: Node2D = get_node_or_null("ReputationOverlay")
@onready var _teaching: Node2D = get_node_or_null("TeachingOverlay")
@onready var _skills: Node2D = get_node_or_null("SkillOverlay")
@onready var _narrative: Node2D = get_node_or_null("NarrativeOverlay")
@onready var _connections: Node2D = $ConnectionLayer
@onready var _objects: Node2D = $ObjectLayer
@onready var _agents: Node2D = $AgentLayer
@onready var _effects: Node2D = $EffectsLayer
@onready var _camera: Camera2D = $Camera2D
@onready var _generational: Node2D = get_node_or_null("GenerationalOverlay")
@onready var _civilization: Node2D = get_node_or_null("CivilizationFacilities")
@onready var _civilization_flows: Node2D = get_node_or_null("CivilizationFlows")
@onready var _civilization_beliefs: Node2D = get_node_or_null("CivilizationBeliefs")
const BORDER_OVERLAY_KINDS := [
	"border_physical",
	"border_claims",
	"border_agreements",
	"border_patterns",
]
const MIGRATION_OVERLAY_KINDS := [
	"migration_route",
	"migration_cause",
	"migration_wave",
	"migration_integration",
]
const INFRASTRUCTURE_OVERLAY_KINDS := [
	"infrastructure_node",
	"infrastructure_edge",
	"infrastructure_damaged",
	"infrastructure_destroyed",
]
const TRADE_OVERLAY_KINDS := [
	"trade_corridors",
	"trade_major_locations",
	"trade_cross_society",
	"trade_coverage",
]
var _borders: Dictionary = {}
var _migrations: Dictionary = {}
var _infrastructure: Dictionary = {}
var _trade: Dictionary = {}
var _multiscale: Node2D = null
var _fine_visibility: Dictionary = {}
var _fine_input: Dictionary = {}
var _fine_suppressed := false
var trade_summary: Variant = null

signal inspect_requested(snapshot: Dictionary)
signal inspect_cleared
signal location_selected(location_id: String)
signal civilization_inspect_requested(summary: Dictionary)
signal multiscale_glyph_selected(kind: String, row_id: String)
signal camera_settled
signal camera_interrupted

func _ready() -> void:
	_history_map = HistoryMapLayer.new()
	_history_map.name = "HistoryMapLayer"
	add_child(_history_map)
	_diplomacy_conflict = DiplomacyConflictLayer.new()
	_diplomacy_conflict.name = "DiplomacyConflictLayer"
	add_child(_diplomacy_conflict)
	_economy = EconomyLayer.new()
	_economy.name = "EconomyLayer"
	add_child(_economy)
	_research_modes = ResearchModesLayer.new()
	_research_modes.name = "ResearchModesLayer"
	add_child(_research_modes)
	_culture_knowledge = CultureKnowledgeLayer.new()
	_culture_knowledge.name = "CultureKnowledgeLayer"
	add_child(_culture_knowledge)
	_event_clusters = EventClusterLayer.new()
	_event_clusters.name = "EventClusterLayer"
	add_child(_event_clusters)
	for kind in BORDER_OVERLAY_KINDS:
		var node_name := "BorderOverlay_%s" % kind
		var overlay: Node2D = get_node_or_null(node_name)
		if overlay == null:
			overlay = BorderOverlay.new()
			overlay.name = node_name
			add_child(overlay)
		_borders[kind] = overlay
	for kind in MIGRATION_OVERLAY_KINDS:
		var migration_name := "MigrationOverlay_%s" % kind
		var migration: Node2D = get_node_or_null(migration_name)
		if migration == null:
			migration = MigrationOverlay.new()
			migration.name = migration_name
			add_child(migration)
		_migrations[kind] = migration
	for kind in INFRASTRUCTURE_OVERLAY_KINDS:
		var infra_name := "InfrastructureOverlay_%s" % kind
		var infra: Node2D = get_node_or_null(infra_name)
		if infra == null:
			infra = InfrastructureOverlay.new()
			infra.name = infra_name
			add_child(infra)
		_infrastructure[kind] = infra
	for kind in TRADE_OVERLAY_KINDS:
		var trade_name := "TradeOverlay_%s" % kind
		var trade: Node2D = get_node_or_null(trade_name)
		if trade == null:
			trade = TradeOverlay.new()
			trade.name = trade_name
			add_child(trade)
		_trade[kind] = trade
	_agents.agent_selected.connect(_on_agent_selected)
	_agents.selection_cleared.connect(func() -> void: inspect_cleared.emit())
	_multiscale = MultiscaleLayer.new()
	_multiscale.name = "MultiscaleLayer"
	add_child(_multiscale)
	_multiscale.glyph_selected.connect(func(kind: String, row_id: String) -> void:
		multiscale_glyph_selected.emit(kind, row_id)
	)
	_camera.coarse_glyph_selected.connect(func(kind: String, row_id: String) -> void:
		multiscale_glyph_selected.emit(kind, row_id)
	)
	_camera.set_coarse_input(false, Callable(_multiscale, "hit_at"))
	_camera.transition_settled.connect(func() -> void:
		if _multiscale != null and _multiscale.has_method("_log_acceptance_controls"):
			_multiscale.call_deferred("_log_acceptance_controls")
		camera_settled.emit()
	)
	_camera.transition_interrupted.connect(func() -> void: camera_interrupted.emit())
	if _locations != null and _locations.has_signal("location_selected"):
		_locations.location_selected.connect(func(location_id: String) -> void:
			location_selected.emit(location_id)
		)
	if _civilization != null and _civilization.has_signal("row_inspect_requested"):
		_civilization.row_inspect_requested.connect(func(summary: Dictionary) -> void:
			civilization_inspect_requested.emit(summary)
		)
	if _civilization_flows != null and _civilization_flows.has_signal("row_inspect_requested"):
		_civilization_flows.row_inspect_requested.connect(func(summary: Dictionary) -> void:
			civilization_inspect_requested.emit(summary)
		)
	if _civilization_beliefs != null and _civilization_beliefs.has_signal("row_inspect_requested"):
		_civilization_beliefs.row_inspect_requested.connect(func(summary: Dictionary) -> void:
			civilization_inspect_requested.emit(summary)
		)

func _process(_delta: float) -> void:
	if _agents != null and _camera != null:
		_agents.set_camera_zoom(
			_camera.zoom.x, get_viewport().get_visible_rect().size
		)
	if _event_cluster_dirty and _event_clusters != null:
		_event_clusters.set_clusters(event_clusters())
		_event_cluster_dirty = false


func replace_sought_frame(frame: Variant, event: Variant, forward: bool) -> void:
	var prior: Dictionary = _agents.capture_positions()
	var selected: String = _agents.selected_entity_id
	_agents.clear_motions()
	_effects.clear_motions()
	ObserverLog.debug("view", "motions_cleared")
	show_world(frame.world)
	if selected == "":
		_maybe_tween(event, forward, prior)
		return
	var choice: Dictionary = _agents.selection_for(selected, frame.world.agents)
	if not bool(choice.get("keep", false)) or not _agents.highlight(selected):
		inspect_cleared.emit()
		_maybe_tween(event, forward, prior)
		return
	_on_agent_selected(selected)
	_maybe_tween(event, forward, prior)

func apply_history_map(model: Dictionary) -> void:
	if _history_map != null:
		_history_map.set_model(model, _centers)


func clear_history_map() -> void:
	if _history_map != null:
		_history_map.clear()


func show_world(world: Variant) -> void:
	_world_state = world
	clear_event_clusters()
	_locations.show_world(world)
	_centers = {}
	for location in world.locations:
		_centers[location.location_id] = _locations.zone_center(location.location_id)
	_connections.show_world(world, _centers)
	_objects.show_world(world, _centers)
	_agents.show_world(world, _centers, _reducer.activity)
	if _claims != null:
		_claims.set_centers(_centers)
	if _multiscale != null:
		_multiscale.set_centers(_centers)
	if _history_map != null:
		_history_map.set_centers(_centers)
	for overlay in _borders.values():
		overlay.set_centers(_centers)
	for overlay in _migrations.values():
		overlay.set_centers(_centers)
	for overlay in _infrastructure.values():
		overlay.set_centers(_centers)
	if _analytics != null:
		_analytics.set_centers(_centers)
	if _labels != null:
		var names := {}
		for location in world.locations:
			var caption := str(location.display_name)
			if caption == "":
				caption = str(location.name)
			names[location.location_id] = caption
		_labels.set_objective_names(names)
		_labels.set_centers(_centers)
	var agent_points := {}
	if _agents != null and _agents.has_method("capture_positions"):
		agent_points = _agents.capture_positions()
	if _relationships != null:
		_relationships.set_agent_points(agent_points)
	if _comm_flows != null:
		_comm_flows.set_agent_points(agent_points)
	for layer in [_groups, _norms, _conventions, _reputation, _teaching, _skills]:
		if layer != null:
			layer.set_centers(_centers)
	if _narrative != null:
		_narrative.set_centers(_centers)
		_narrative.set_agent_points(agent_points)
	if _generational != null:
		_generational.set_positions(agent_points)
	_rebuild_civilization()

func _border_for(kind: String) -> Node2D:
	if _borders.has(kind):
		return _borders[kind]
	return _borders.get("border_physical", null)

func set_border_overlay(data: Variant, enabled_value: bool = true, kind: String = "") -> void:
	var overlay := _border_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		overlay.apply_payload(data, kind)


func set_diplomacy_conflict_layout(layout: Dictionary) -> void:
	if _diplomacy_conflict != null:
		_diplomacy_conflict.apply(layout)


func clear_diplomacy_conflict_layout() -> void:
	if _diplomacy_conflict != null:
		_diplomacy_conflict.clear()


func set_economy_layout(layout: Dictionary) -> void:
	if _economy != null:
		_economy.apply(layout)


func clear_economy_layout() -> void:
	if _economy != null:
		_economy.clear()


func set_research_modes_layout(layout: Dictionary) -> void:
	if _research_modes != null:
		_research_modes.apply(layout)


func clear_research_modes_layout() -> void:
	if _research_modes != null:
		_research_modes.clear()


func set_culture_knowledge_layout(layout: Dictionary) -> void:
	if _culture_knowledge == null:
		return
	_culture_knowledge.set_frame(
		str(layout.get("run_id", "")),
		str(layout.get("layout_id", "")),
		int(layout.get("boundary", -1)),
	)
	_culture_knowledge.set_scope(layout.get("scope", {}))
	_culture_knowledge.set_data(
		layout.get("placed", []),
		int(layout.get("unplaced", 0)),
	)


func clear_culture_knowledge_layout() -> void:
	if _culture_knowledge != null:
		_culture_knowledge.clear("cleared")


func centers_snapshot() -> Dictionary:
	return _centers.duplicate()

func clear_border_overlay(kind: String = "") -> void:
	if kind == "":
		for overlay in _borders.values():
			overlay.clear()
			overlay.set_enabled(false)
		return
	var overlay := _border_for(kind)
	if overlay != null:
		overlay.clear()
		overlay.set_enabled(false)

func set_border_overlay_enabled(enabled_value: bool, kind: String = "") -> void:
	var overlay := _border_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		if not enabled_value:
			overlay.clear()
		elif kind != "":
			overlay.apply_payload(null, kind)

func _migration_for(kind: String) -> Node2D:
	if _migrations.has(kind):
		return _migrations[kind]
	return _migrations.get("migration_route", null)

func set_migration_overlay(data: Variant, enabled_value: bool = true, kind: String = "") -> void:
	var overlay := _migration_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		overlay.apply_payload(data, kind)

func clear_migration_overlay(kind: String = "") -> void:
	if kind == "":
		for overlay in _migrations.values():
			overlay.clear()
			overlay.set_enabled(false)
		return
	var overlay := _migration_for(kind)
	if overlay != null:
		overlay.clear()
		overlay.set_enabled(false)

func set_migration_overlay_enabled(enabled_value: bool, kind: String = "") -> void:
	var overlay := _migration_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		if not enabled_value:
			overlay.clear()
		elif kind != "":
			overlay.apply_payload(null, kind)

func _infrastructure_for(kind: String) -> Node2D:
	if _infrastructure.has(kind):
		return _infrastructure[kind]
	return _infrastructure.get("infrastructure_node", null)

func set_infrastructure_overlay(data: Variant, enabled_value: bool = true, kind: String = "") -> void:
	var overlay := _infrastructure_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		overlay.apply_payload(data, kind)

func clear_infrastructure_overlay(kind: String = "") -> void:
	if kind == "":
		for overlay in _infrastructure.values():
			overlay.clear()
			overlay.set_enabled(false)
		return
	var overlay := _infrastructure_for(kind)
	if overlay != null:
		overlay.clear()
		overlay.set_enabled(false)

func set_infrastructure_overlay_enabled(enabled_value: bool, kind: String = "") -> void:
	var overlay := _infrastructure_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		if not enabled_value:
			overlay.clear()
		elif kind != "":
			overlay.apply_payload(null, kind)

func _trade_for(kind: String) -> Node2D:
	if _trade.has(kind):
		return _trade[kind]
	return _trade.get("trade_corridors", null)


func set_trade_overlay(data: Variant, enabled_value: bool = true, kind: String = "") -> void:
	var overlay := _trade_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		overlay.apply_payload(data, kind)


func clear_trade_overlay(kind: String = "") -> void:
	if kind == "":
		for overlay in _trade.values():
			overlay.clear()
			overlay.set_enabled(false)
		return
	var overlay := _trade_for(kind)
	if overlay != null:
		overlay.clear()
		overlay.set_enabled(false)


func set_trade_overlay_enabled(enabled_value: bool, kind: String = "") -> void:
	var overlay := _trade_for(kind)
	if overlay != null:
		overlay.set_enabled(enabled_value)
		if not enabled_value:
			overlay.clear()


func apply_trade_summary(payload: Variant) -> void:
	trade_summary = payload


func set_trade_window_index(value: int) -> void:
	for overlay in _trade.values():
		overlay.set_window_index(value)


func trade_overlay_window() -> int:
	var overlay := _trade_for("trade_corridors")
	return -1 if overlay == null else overlay.selected_window()


func set_claim_overlay_enabled(enabled: bool) -> void:
	if _claims != null:
		_claims.set_enabled(enabled)

func apply_subjective_claims(payload: Variant) -> void:
	if _claims != null:
		_claims.apply_payload(payload)

func set_analytics_overlay_enabled(enabled: bool) -> void:
	if _analytics != null:
		_analytics.set_enabled(enabled)

func apply_research_analytics(payload: Variant) -> void:
	if _analytics != null:
		_analytics.apply_payload(payload)

func set_label_overlay_enabled(enabled: bool) -> void:
	if _labels != null:
		_labels.set_enabled(enabled)

func apply_subjective_labels(payload: Variant) -> void:
	if _labels != null:
		_labels.apply_payload(payload)
		_labels.set_enabled(payload != null)

func set_relationship_overlay_enabled(enabled: bool) -> void:
	if _relationships != null:
		_relationships.set_enabled(enabled)

func apply_relationships(payload: Variant) -> void:
	if _relationships != null:
		_relationships.apply_payload(payload)

func set_communication_flows_enabled(enabled: bool) -> void:
	if _comm_flows != null:
		_comm_flows.set_enabled(enabled)

func set_metric_overlay_enabled(kind: String, enabled: bool) -> void:
	var layer := _metric_layer(kind)
	if layer != null:
		layer.set_enabled(enabled)

func apply_metric_overlay(kind: String, payload: Variant) -> void:
	var layer := _metric_layer(kind)
	if layer != null:
		layer.apply_payload(payload)

func clear_subjective_overlays() -> void:
	apply_subjective_labels(null)
	apply_subjective_claims(null)
	apply_relationships(null)
	apply_narrative_hops(null)
	set_claim_overlay_enabled(false)
	set_relationship_overlay_enabled(false)
	set_narrative_overlay_enabled(false)
	if _labels != null:
		_labels.set_enabled(false)

func clear_world() -> void:
	## Drop occupancy/overlays for the prior ObserverSource. Bookmarks stay on disk.
	if _history_map != null:
		_history_map.clear()
	_camera.cancel_transition()
	_camera.reset_gesture()
	if _multiscale != null:
		_multiscale.clear_plan()
	_agents.clear_motions()
	_effects.clear_motions()
	_agents.clear_tokens()
	_locations.clear_world()
	_objects.clear_world()
	_connections.clear_world()
	if _comm_flows != null and _comm_flows.has_method("clear_edges"):
		_comm_flows.clear_edges()
	clear_subjective_overlays()
	if _generational != null:
		_generational.clear()
		_generational.set_enabled(false)
	if _agents != null and _agents.has_method("clear_demographic_badges"):
		_agents.clear_demographic_badges()
	apply_research_analytics(null)
	apply_strategy_audit(null)
	for kind in [
		"emergent_group_formation",
		"emergent_social_norms",
		"persistent_social_conventions",
		"distributed_reputation",
		"cultural_transmission",
		"skill_learning",
	]:
		apply_metric_overlay(kind, null)
		set_metric_overlay_enabled(kind, false)
	_centers = {}
	_world_state = null
	_last_scope = {}
	_last_camera_target = {}
	_reducer.clear()
	_civilization_states.clear()
	_civilization_cursor.clear()
	_civilization_plan = {}
	if _civilization != null:
		_civilization.clear_plan()
	if _civilization_flows != null:
		_civilization_flows.clear_plan()
	if _civilization_beliefs != null:
		_civilization_beliefs.clear_plan()
	inspect_cleared.emit()
	ObserverLog.debug("view", "world_cleared")

func apply_civilization_bundle(cursor: Dictionary, states: Dictionary) -> void:
	_civilization_cursor = cursor.duplicate(true)
	_civilization_states = states.duplicate(true)
	_rebuild_civilization()

func apply_civilization_plan(plan: Dictionary) -> void:
	if plan.is_empty() or not bool(plan.get("ok", false)):
		_civilization_plan = {}
		if _civilization != null:
			_civilization.clear_plan()
		if _civilization_flows != null:
			_civilization_flows.clear_plan()
		if _civilization_beliefs != null:
			_civilization_beliefs.clear_plan()
		return
	_civilization_plan = plan.duplicate(true)
	if _civilization != null:
		_civilization.apply_plan(_civilization_plan)
	if _civilization_flows != null:
		_civilization_flows.apply_plan(_civilization_plan)
	if _civilization_beliefs != null:
		_civilization_beliefs.apply_plan(_civilization_plan)

func set_presentation_detail(lod: String) -> void:
	if lod not in ["full", "reduced", "snap", "aggregate"]:
		return
	if lod == presentation_detail:
		return
	presentation_detail = lod
	if _civilization != null:
		_civilization.set_lod(lod)
	if _civilization_flows != null:
		_civilization_flows.set_lod(lod)
	if _civilization_beliefs != null:
		_civilization_beliefs.set_lod(lod)
	if _effects != null and _effects.has_method("set_lod"):
		_effects.set_lod(lod)
	if _agents != null and _agents.has_method("set_presentation_detail"):
		_agents.set_presentation_detail(lod)
	if _objects != null and _objects.has_method("set_presentation_detail"):
		_objects.set_presentation_detail(lod)
	ObserverLog.debug("view", "presentation_detail lod=%s" % lod)

func presentation_lod() -> String:
	return presentation_detail

func semantic_snapshot() -> Dictionary:
	var layers := {}
	var keys: Array = _civilization_states.keys()
	keys.sort()
	var total_rows := 0
	for layer_id in keys:
		var state: Dictionary = _civilization_states[layer_id]
		var rows: Array = state.get("rows", [])
		total_rows += rows.size()
		var identities: Array = []
		for row in rows:
			identities.append(_row_identity(row))
		var publication: Variant = state.get("publication", null)
		layers[str(layer_id)] = {
			"status": str(state.get("status", "")),
			"evidence_class": str(state.get("evidence_class", "")),
			"owner_id": state.get("owner_id", null),
			"coverage": _coverage_identity(state.get("coverage", null)),
			"publication": (
				null if publication == null else {
					"publication_id": publication.get("publication_id", null),
					"digest": publication.get("digest", null),
				}
			),
			"cursor": state.get("cursor", {}),
			"row_count": rows.size(),
			"row_ids": identities,
		}
	return {
		"world": _world_semantics(),
		"cursor": _civilization_cursor.duplicate(true),
		"layers": layers,
		"counts": {"layers": layers.size(), "rows": total_rows},
	}

func semantic_digest() -> String:
	return JSON.stringify(semantic_snapshot()).sha256_text()

func _world_semantics() -> Dictionary:
	if _world_state == null:
		return {}
	var locations: Array = []
	for location in _world_items(_world_state, "locations"):
		locations.append(str(_value(location, "location_id", "")))
	locations.sort()
	var agents: Array = []
	for agent in _world_items(_world_state, "agents"):
		agents.append({
			"entity_id": str(_value(agent, "entity_id", "")),
			"agent_id": _value(agent, "agent_id", null),
			"location_id": _value(agent, "location_id", null),
			"life_status": _value(agent, "life_status", null),
		})
	agents.sort_custom(func(left: Dictionary, right: Dictionary) -> bool:
		return str(left["entity_id"]) < str(right["entity_id"])
	)
	var structures: Array = []
	for structure in _world_items(_world_state, "structures"):
		structures.append(str(_value(structure, "structure_id", "")))
	structures.sort()
	var items: Array = []
	for item in _world_items(_world_state, "items"):
		items.append(str(_value(item, "item_id", "")))
	items.sort()
	return {
		"world_id": _value(_world_state, "world_id", null),
		"tick": _value(_world_state, "tick", null),
		"revision": _value(_world_state, "revision", null),
		"locations": locations,
		"agents": agents,
		"structures": structures,
		"items": items,
	}

func _world_items(source: Variant, key: String) -> Array:
	var value: Variant = _value(source, key, [])
	if value == null or typeof(value) != TYPE_ARRAY:
		return []
	return value

func _coverage_identity(value: Variant) -> Variant:
	if value == null:
		return null
	if typeof(value) == TYPE_DICTIONARY:
		return value.duplicate(true)
	if value is Object:
		return {"state": value.get("state"), "reason": value.get("reason")}
	return null

func _row_identity(row: Variant) -> String:
	if typeof(row) == TYPE_DICTIONARY:
		var context: Variant = row.get("context", null)
		if typeof(context) == TYPE_DICTIONARY and context.get("row_id", null) != null:
			return str(context["row_id"])
		if row.get("row_id", null) != null:
			return str(row["row_id"])
	if row is Object:
		var object_context: Variant = row.get("context")
		if object_context != null:
			var object_row_id: Variant = object_context.get("row_id")
			if object_row_id != null and str(object_row_id) != "":
				return str(object_row_id)
		var direct_row_id: Variant = row.get("row_id")
		if direct_row_id != null and str(direct_row_id) != "":
			return str(direct_row_id)
	return ""

func _value(source: Variant, key: String, fallback: Variant = null) -> Variant:
	if source == null:
		return fallback
	if typeof(source) == TYPE_DICTIONARY:
		return source.get(key, fallback)
	if source is Object:
		var value: Variant = source.get(key)
		return fallback if value == null else value
	return fallback

func apply_civilization_layer(layer_id: String, state: Dictionary) -> void:
	var status := str(state.get("status", "off"))
	if status not in ["available", "partial", "empty"]:
		_civilization_states.erase(layer_id)
		_rebuild_civilization()
		return
	_civilization_states[layer_id] = state.duplicate(true)
	var cursor: Variant = state.get("cursor", null)
	if typeof(cursor) == TYPE_DICTIONARY and not cursor.is_empty():
		_civilization_cursor = cursor.duplicate(true)
	_rebuild_civilization()

func clear_civilization_layer(layer_id: String) -> void:
	if _civilization_states.erase(layer_id):
		_rebuild_civilization()

func clear_civilization_layers() -> void:
	_civilization_states.clear()
	_civilization_cursor.clear()
	_civilization_warning = ""
	_civilization_anchor_warning = ""
	if _civilization != null:
		_civilization.clear_plan()
	if _civilization_flows != null:
		_civilization_flows.clear_plan()
	if _civilization_beliefs != null:
		_civilization_beliefs.clear_plan()

func civilization_plan() -> Dictionary:
	if _civilization == null:
		return {}
	return _civilization.semantic_plan()

func _rebuild_civilization() -> void:
	if _civilization == null:
		return
	if _world_state == null or _civilization_states.is_empty() or _civilization_cursor.is_empty():
		apply_civilization_plan({})
		return
	var plan: Dictionary = CivilizationPlan.build_semantic(
		_world_state,
		_civilization_states,
		_civilization_cursor,
		_centers,
	)
	if not bool(plan.get("ok", false)):
		var reason := str(plan.get("reason_code", "invalid_plan"))
		if reason != _civilization_warning:
			_civilization_warning = reason
			ObserverLog.warn("civilization", "render_plan_rejected reason=%s" % reason)
		apply_civilization_plan({})
		return
	_civilization_warning = ""
	apply_civilization_plan(plan)
	if int(plan.get("unresolved_anchor_count", 0)) > 0:
		var anchor_key := "%s|%s" % [
			str(_civilization_cursor.get("tick", "")),
			str(_civilization_cursor.get("revision", "")),
		]
		if anchor_key != _civilization_anchor_warning:
			_civilization_anchor_warning = anchor_key
			ObserverLog.warn(
				"civilization",
				"unresolved_anchor count=%s code=anchor_unavailable" % str(
					plan.get("unresolved_anchor_count", 0)
				),
			)
	ObserverLog.debug(
		"civilization",
		"render_plan layers=%s rows=%s unplaced=%s" % [
			_civilization_states.size(),
			plan.get("rows", []).size(),
			int(plan.get("unresolved_anchor_count", 0)),
		],
	)
	var rendered_counts: Dictionary = plan.get("counts", {})
	var rendered_format := (
		"civilization_rendered digest=%s layers=%s locations=%s regions=%s routes=%s "
		+ "settlements=%s projects=%s public_acts=%s repositories=%s records=%s "
		+ "migration=%s trade=%s culture=%s technology=%s groups=%s institutions=%s "
		+ "unplaced=%s lod=%s"
	)
	ObserverLog.debug(
		"acceptance",
		rendered_format % [
			semantic_digest(),
			_civilization_states.size(),
			int(rendered_counts.get("locations", 0)),
			int(rendered_counts.get("regions", 0)),
			int(rendered_counts.get("routes", 0)),
			int(rendered_counts.get("settlements", 0)),
			int(rendered_counts.get("projects", 0)),
			int(rendered_counts.get("public_act", 0)),
			int(rendered_counts.get("repositories", 0)),
			int(rendered_counts.get("records", 0)),
			int(rendered_counts.get("migration", 0)),
			int(rendered_counts.get("trade", 0)),
			int(rendered_counts.get("culture", 0)),
			int(rendered_counts.get("technology", 0)),
			int(rendered_counts.get("social_groups", 0)),
			int(rendered_counts.get("institutions", 0)),
			int(plan.get("unresolved_anchor_count", 0)),
			presentation_detail,
		],
	)

func set_narrative_overlay_enabled(enabled: bool) -> void:
	if _narrative != null:
		_narrative.set_enabled(enabled)

func apply_narrative_hops(payload: Variant) -> void:
	if _narrative != null:
		_narrative.apply_payload(payload)

func select_narrative_variant(variant_id: String) -> void:
	if _narrative != null:
		_narrative.select_variant(variant_id)

func narrative_variant_ids() -> Array:
	if _narrative != null:
		return _narrative.variant_ids()
	return []

func narrative_opaque_event_ids() -> Array:
	if _narrative != null and _narrative.has_method("selected_opaque_event_ids"):
		return _narrative.selected_opaque_event_ids()
	return []

func apply_strategy_audit(payload: Variant) -> void:
	if _effects != null and _effects.has_method("set_strategy_audit"):
		_effects.set_strategy_audit(payload)

func set_research_speech_enabled(enabled: bool) -> void:
	if _effects != null and _effects.has_method("set_research_speech_enabled"):
		_effects.set_research_speech_enabled(enabled)

func _metric_layer(kind: String) -> Node2D:
	match kind:
		"emergent_group_formation":
			return _groups
		"emergent_social_norms":
			return _norms
		"persistent_social_conventions":
			return _conventions
		"distributed_reputation":
			return _reputation
		"cultural_transmission":
			return _teaching
		"skill_learning":
			return _skills
		_:
			return null

func play_event(event: Variant) -> void:
	if _world_state == null or not bool(event.known):
		if event != null and not bool(event.known):
			_effects.play({"action": "unknown", "type": str(event.type), "event_id": str(event.event_id)}, _agents, _locations)
		return
	var pending: int = _agents.active_motions() + _effects.active_count()
	var policy: Dictionary = _playback_policy(pending)
	var ground: Vector2 = _item_ground(event)
	var logical: Dictionary = _reducer.apply_event(_world_state, event)
	var command: Dictionary = Router.route(event, policy, logical)
	command["ground"] = ground
	_effects.play(command, _agents, _locations, _connections, _objects)
	if str(command.get("action", "")) == "speech" and _comm_flows != null:
		_comm_flows.record_delivery(
			str(command.get("entity_id", "")),
			str(command.get("other_id", "")),
			str(command.get("type", "")),
		)
	_record_event_cluster(event, command)


func _playback_policy(pending: int) -> Dictionary:
	if _policy_speed != playback_speed or _policy_pending != pending:
		_policy_speed = playback_speed
		_policy_pending = pending
		_policy_cache = Playback.policy(playback_speed, pending)
	return _policy_cache


func clear_event_clusters() -> void:
	_event_cluster_rows.clear()
	_event_cluster_overflow = 0
	_event_cluster_unplaced = 0
	_event_cluster_bucket = -1
	_event_cluster_dirty = false
	if _event_clusters != null:
		_event_clusters.clear()


func event_clusters() -> Array:
	var rows: Array = _event_cluster_rows.values()
	rows.sort_custom(func(left, right) -> bool: return str(left["key"]) < str(right["key"]))
	return rows


func event_cluster_stats() -> Dictionary:
	return {
		"keys": _event_cluster_rows.size(),
		"overflow": _event_cluster_overflow,
		"unplaced": _event_cluster_unplaced,
	}


func _record_event_cluster(event: Variant, command: Dictionary) -> void:
	if event == null or not bool(event.known) or not bool(command.get("known", true)):
		return
	var tick := int(event.tick)
	var bucket := tick / 8
	if bucket != _event_cluster_bucket:
		if _event_cluster_bucket >= 0 and bucket > _event_cluster_bucket + 1:
			_event_cluster_rows.clear()
		_event_cluster_bucket = bucket
		var stale: Array = []
		for key in _event_cluster_rows.keys():
			var row: Dictionary = _event_cluster_rows[key]
			if int(row.get("bucket", 0)) < bucket - 1:
				stale.append(key)
		for key in stale:
			_event_cluster_rows.erase(key)
	var entity_id := str(command.get("entity_id", ""))
	var point: Variant = null
	if entity_id != "":
		var slot: Vector2 = _agents.slot_for(entity_id)
		if slot != Vector2.ZERO:
			point = slot
	if point == null and command.get("ground") != null:
		point = command["ground"]
	if point == null:
		_event_cluster_unplaced += 1
		return
	var category := _event_category(str(event.type))
	var cell := Vector2i(floori(point.x / 64.0), floori(point.y / 64.0))
	var key := "%s|%s|%s" % [bucket, category, cell]
	if _event_cluster_rows.has(key):
		var existing: Dictionary = _event_cluster_rows[key]
		existing["count"] = int(existing.get("count", 0)) + 1
		_event_cluster_rows[key] = existing
	elif _event_cluster_rows.size() < 256:
		_event_cluster_rows[key] = {
			"key": key,
			"bucket": bucket,
			"category": category,
			"cell": [cell.x, cell.y],
			"point": point,
			"count": 1,
			"event_id": str(event.event_id),
			"tick": tick,
			"sequence": int(event.sequence),
		}
	else:
		_event_cluster_overflow += 1
	if _event_clusters != null:
		_event_cluster_dirty = true


func _event_category(kind: String) -> String:
	if kind in ["TALK", "ASK", "TELL", "COMMUNICATE"]:
		return "speech"
	if kind.contains("MOVE") or kind.contains("JOURNEY") or kind in ["AGENT_FLED"]:
		return "movement"
	if kind.contains("ITEM") or kind.contains("HARVEST") or kind.contains("CRAFT") or kind.contains("RESOURCE"):
		return "resource"
	if kind.contains("ATTACK") or kind == "AGENT_DIED":
		return "conflict"
	return "other"

func set_playback_speed(speed: float) -> void:
	playback_speed = speed
	set_presentation_detail(Playback.level_of_detail(speed))

func set_playback_paused(paused: bool) -> void:
	set_presentation_detail("full" if paused else Playback.level_of_detail(playback_speed))

func zoom_in() -> void:
	_camera.zoom_step(1.1)

func zoom_out() -> void:
	_camera.zoom_step(0.9)

func set_navigation_lens(value: String) -> void:
	navigation_lens = value
	_camera.set_coarse_input(value in ["region", "world"], Callable(_multiscale, "hit_at"))
	_apply_multiscale_visibility()

func apply_multiscale_plan(plan: Dictionary) -> void:
	if _multiscale != null:
		_multiscale.apply_plan(plan)

func multiscale_plan() -> Array:
	if _multiscale == null:
		return []
	return _multiscale.glyph_plan()


func select_coarse_glyph() -> bool:
	if _multiscale == null:
		return false
	for glyph in _multiscale.glyph_plan():
		var kind := str(glyph.get("kind", ""))
		var row_id := str(glyph.get("id", ""))
		if kind in ["agent", "location", "settlement", "region"] and row_id != "":
			multiscale_glyph_selected.emit(kind, row_id)
			return true
	return false

func _apply_multiscale_visibility() -> void:
	var coarse := navigation_lens in ["region", "world"]
	var settlement := navigation_lens == "settlement"
	_locations.set_coarse_masked(coarse)
	if coarse or settlement:
		if not _fine_suppressed:
			_fine_visibility = {
				"agents": _agents.visible,
				"objects": _objects.visible,
				"effects": _effects.visible,
				"connections": _connections.visible,
			}
			_fine_input = _capture_fine_input()
			_fine_suppressed = true
		_agents.visible = false
		_objects.visible = settlement
		_effects.visible = false
		_connections.visible = false
		_restore_fine_input()
		_agents.set_process_unhandled_input(false)
		if coarse:
			_locations.set_process_unhandled_input(false)
			for node in _legacy_input_nodes():
				node.set_process_unhandled_input(false)
		return
	if _fine_suppressed:
		_agents.visible = bool(_fine_visibility.get("agents", true))
		_objects.visible = bool(_fine_visibility.get("objects", true))
		_effects.visible = bool(_fine_visibility.get("effects", true))
		_connections.visible = bool(_fine_visibility.get("connections", true))
		_restore_fine_input()
		_fine_suppressed = false
		_fine_visibility = {}
		_fine_input = {}


func _legacy_input_nodes() -> Array:
	var nodes: Array = []
	for node in [_civilization, _civilization_flows, _civilization_beliefs]:
		if node != null and node.has_method("set_process_unhandled_input"):
			nodes.append(node)
	return nodes


func _capture_fine_input() -> Dictionary:
	var captured := {}
	for node in [_agents, _locations] + _legacy_input_nodes():
		captured[node.get_instance_id()] = {
			"node": node,
			"enabled": node.is_processing_unhandled_input(),
		}
	return captured


func _restore_fine_input() -> void:
	for key in _fine_input.keys():
		var entry: Dictionary = _fine_input[key]
		var node: Node = entry.get("node")
		if node != null:
			node.set_process_unhandled_input(bool(entry.get("enabled", true)))

func displayed_world() -> Variant:
	return _world_state

func camera_target_for(lens: String, scope: Dictionary) -> Dictionary:
	var anchors: Dictionary = scope.get("anchors", {})
	match lens:
		"agent":
			var entity_id := str(anchors.get("entity_id", ""))
			if entity_id == "":
				return _camera_target_error("missing_entity")
			var point: Variant = _agents.token_position(entity_id)
			if point == null:
				return _camera_target_error("missing_entity")
			var agent_point: Vector2 = point
			if not agent_point.is_finite():
				return _camera_target_error("invalid_geometry")
			return _camera_target(agent_point, 2.0, Rect2(agent_point, Vector2.ONE), "agent")
		"location", "settlement":
			var location_id := str(anchors.get("location_id", ""))
			if location_id == "" or _world_state == null:
				return _camera_target_error("missing_location")
			if not _centers.has(location_id):
				return _camera_target_error("missing_location")
			var bounds: Rect2 = _locations.zone_rect(location_id)
			if not _rect_finite(bounds):
				return _camera_target_error("invalid_geometry")
			if bounds.size.x <= 0.0 or bounds.size.y <= 0.0:
				var anchor: Vector2 = _centers[location_id]
				return _camera_target(anchor, 1.0, Rect2(anchor, Vector2.ONE), lens)
			var fit := _fit_zoom(bounds)
			if not bool(fit.get("ok", false)):
				return fit
			var zoom := minf(1.0, float(fit["zoom"]))
			return _camera_target(bounds.get_center(), zoom, bounds, lens)
		"region":
			var region_id: Variant = anchors.get("region_id", null)
			if _world_state == null:
				return _camera_target_error("missing_world")
			var member_points: Array[Vector2] = []
			for location in _world_state.locations:
				var key: Variant = location.region_id
				var matches := false
				if region_id == null:
					matches = key == null
				else:
					var region_text := str(region_id)
					if region_text == "" or region_text == "__unassigned__":
						matches = key == null or str(key) == ""
					else:
						matches = key != null and str(key) == region_text
				if not matches:
					continue
				var location_id := str(location.location_id)
				if _centers.has(location_id):
					var center: Vector2 = _centers[location_id]
					if center.is_finite():
						member_points.append(center)
			if member_points.is_empty():
				return _camera_target_error("missing_region")
			return _camera_target_for_points(member_points, "region")
		"world":
			var centers: Array[Vector2] = []
			for location_id in _centers.keys():
				var center: Vector2 = _centers[location_id]
				if center.is_finite():
					centers.append(center)
			if centers.is_empty():
				return _camera_target_error("missing_world")
			return _camera_target_for_points(centers, "world")
		_:
			return _camera_target_error("unknown_lens")

func reframe_current() -> bool:
	if _last_scope.is_empty():
		return false
	var target := camera_target_for(navigation_lens, _last_scope)
	if not bool(target.get("ok", false)):
		return false
	return _apply_camera_target(target, true)

func apply_scope_camera(lens: String, scope: Dictionary, animate: bool = true) -> bool:
	navigation_lens = lens
	_last_scope = scope.duplicate(true)
	var target := camera_target_for(lens, scope)
	if not bool(target.get("ok", false)):
		return false
	return _apply_camera_target(target, animate)

func _apply_camera_target(target: Dictionary, animate: bool) -> bool:
	_last_camera_target = target.duplicate(true)
	var center: Vector2 = target.get("center", Vector2.ZERO)
	var zoom := float(target.get("zoom", 1.0))
	ObserverLog.debug(
		"camera",
		"scope_target lens=%s zoom=%s animate=%s" % [navigation_lens, zoom, animate],
	)
	return _camera.transition_to(center, zoom, animate)

func _camera_target(center: Vector2, zoom: float, bounds: Rect2, lens: String) -> Dictionary:
	return {
		"ok": true,
		"lens": lens,
		"center": center,
		"zoom": clampf(zoom, 0.05, 2.5),
		"bounds": bounds,
		"reason_code": "",
	}

func _camera_target_for_points(points: Array[Vector2], lens: String) -> Dictionary:
	var bounds := Rect2(points[0], Vector2.ZERO)
	for index in range(1, points.size()):
		bounds = bounds.expand(points[index])
	var fit := _fit_zoom(bounds)
	if not bool(fit.get("ok", false)):
		return fit
	var zoom := minf(1.0, float(fit["zoom"])) if points.size() > 1 else 1.0
	return _camera_target(bounds.get_center(), zoom, bounds, lens)

func _fit_zoom(bounds: Rect2) -> Dictionary:
	var viewport := get_viewport_rect().size
	if viewport.x <= 0.0 or viewport.y <= 0.0:
		return _camera_target_error("zero_viewport")
	var extent := Vector2(maxf(viewport.x - 96.0, 1.0), maxf(viewport.y - 96.0, 1.0))
	var size := Vector2(maxf(bounds.size.x, 1.0), maxf(bounds.size.y, 1.0))
	var zoom := minf(extent.x / size.x, extent.y / size.y)
	if not is_finite(zoom):
		return _camera_target_error("invalid_geometry")
	return {"ok": true, "zoom": clampf(zoom, 0.05, 2.5), "reason_code": ""}

func _camera_target_error(reason_code: String) -> Dictionary:
	return {
		"ok": false,
		"lens": "",
		"center": Vector2.ZERO,
		"zoom": 1.0,
		"bounds": Rect2(),
		"reason_code": reason_code,
	}

func _rect_finite(rect: Rect2) -> bool:
	return rect.position.is_finite() and rect.size.is_finite()

func reset_view() -> void:
	var selected: Variant = _agents.selected_position()
	var target: Vector2 = _centroid() if selected == null else selected
	_camera.reset_to(target)

func focus_selected() -> void:
	var selected: Variant = _agents.selected_position()
	if selected == null:
		return
	_camera.focus_on(selected)

func focus_agent(entity_id: String) -> void:
	var point: Variant = _agents.token_position(entity_id)
	if point == null:
		return
	_camera.focus_on(point)
	ObserverLog.debug("view", "follow_camera entity_id=%s" % entity_id)

func focus_location(location_id: String) -> void:
	if location_id.is_empty() or not _centers.has(location_id):
		return
	_camera.focus_on(_centers[location_id])
	ObserverLog.debug("view", "follow_camera location_id=%s" % location_id)

func _maybe_tween(event: Variant, forward: bool, prior: Dictionary) -> void:
	if event == null or not forward or not bool(event.known):
		return
	var pending: int = _agents.active_motions() + _effects.active_count()
	var policy: Dictionary = Playback.policy(playback_speed, pending)
	if bool(policy.get("skip", false)):
		return
	var body := ""
	if event.has_method("affected_entity_id"):
		var affected: Variant = event.affected_entity_id()
		body = "" if affected == null else str(affected)
	var logical := {
		"entity_id": body,
		"origin": "" if event.origin_location_id == null else str(event.origin_location_id),
		"destination": "" if event.destination_location_id == null else str(event.destination_location_id),
		"moved": str(event.type) == "AGENT_MOVED" or str(event.type) == "AGENT_FLED",
	}
	var command: Dictionary = Router.route(event, policy, logical)
	command["ground"] = _item_ground(event)
	if str(command.get("action", "")) == "move" and body != "" and prior.has(body):
		_agents.restore_position(body, prior[body])
	_effects.play(command, _agents, _locations, _connections, _objects)

func _on_agent_selected(entity_id: String) -> void:
	if _world_state == null:
		return
	var agent = null
	for candidate in _world_state.agents:
		if str(candidate.entity_id) == entity_id:
			agent = candidate
			break
	if agent == null:
		return
	var location_name := entity_id
	for location in _world_state.locations:
		if str(location.location_id) == str(agent.location_id):
			location_name = str(location.display_name) if str(location.display_name) != "" else str(location.name)
			break
	var inventory: Array[String] = []
	for item_id in agent.inventory_ids:
		var summary := str(item_id)
		for item in _world_state.items:
			if str(item.item_id) == str(item_id):
				summary = "%s (%s)" % [item.name, item.kind]
				break
		inventory.append(summary)
	var fields: Dictionary = _reducer.event_fields_for(entity_id)
	var structure_snapshot = null
	var at_location: Variant = _objects.structure_at(str(agent.location_id))
	if at_location != null:
		structure_snapshot = {
			"structure_id": str(at_location.structure_id),
			"kind": str(at_location.kind),
			"integrity": float(at_location.integrity),
			"stored_quantity": int(at_location.stored_quantity),
		}
	inspect_requested.emit({
		"entity_id": str(agent.entity_id),
		"agent_id": "" if agent.agent_id == null else str(agent.agent_id),
		"location_name": location_name,
		"life_status": str(agent.life_status),
		"inventory": inventory,
		"latest_event": _reducer.activity_for(entity_id),
		"recipe_id": str(fields.get("recipe_id", "")),
		"structure_id": str(fields.get("structure_id", "")),
		"resource_id": str(fields.get("resource_id", "")),
		"item_id": str(fields.get("item_id", "")),
		"structure": structure_snapshot,
		"measures": agent.measures,
	})

func _item_ground(event: Variant) -> Vector2:
	var type_name := str(event.type)
	if type_name != "AGENT_TOOK_ITEM" and type_name != "AGENT_DROPPED_ITEM":
		return Vector2.ZERO
	var location_id := ""
	if type_name == "AGENT_TOOK_ITEM":
		location_id = _item_location(event.item_id)
		if location_id == "" and event.origin_location_id != null:
			location_id = str(event.origin_location_id)
	elif event.destination_location_id != null:
		location_id = str(event.destination_location_id)
	elif event.origin_location_id != null:
		location_id = str(event.origin_location_id)
	if location_id == "":
		return Vector2.ZERO
	var item_id := "" if event.item_id == null else str(event.item_id)
	return _objects.ground_point(location_id, item_id)

func _item_location(item_id: Variant) -> String:
	if item_id == null or _world_state == null:
		return ""
	for item in _world_state.items:
		if str(item.item_id) == str(item_id) and item.location_id != null:
			return str(item.location_id)
	return ""

func _centroid() -> Vector2:
	if _centers.is_empty():
		return Vector2.ZERO
	var total := Vector2.ZERO
	for location_id in _centers.keys():
		total += _centers[location_id]
	return total / float(_centers.size())

func apply_demographics(model: Variant, enabled_kinds: Array = []) -> void:
	if _agents == null or model == null:
		return
	var rows: Dictionary = {}
	if model.availability == "available":
		for row in model.agents:
			var parts: Array[String] = []
			if "age_stage" in enabled_kinds:
				parts.append(str(row.stage))
			if "generation" in enabled_kinds:
				parts.append("g%s" % row.generation_index)
			if "cohort" in enabled_kinds:
				parts.append(str(row.cohort_id))
			if not parts.is_empty():
				rows[row.entity_id] = " ".join(parts)
	_agents.apply_demographic_badges(rows)
	if _generational != null:
		_generational.set_positions(_agents.capture_positions())

func apply_arrival_events(events: Array) -> void:
	if _generational == null:
		return
	_generational.set_positions(_agents.capture_positions())
	_generational.apply_arrival_events(events)

func apply_care_events(events: Array) -> void:
	if _generational == null:
		return
	_generational.set_positions(_agents.capture_positions())
	_generational.apply_care_events(events)

func set_generational_overlay_enabled(kind: String, enabled: bool) -> void:
	if _generational == null:
		return
	if kind == "caregiving" or kind == "kinship" or kind == "mentorship_subjective" or kind == "mentorship_analytical":
		_generational.set_enabled(enabled or _generational.care_count() > 0)

func apply_generational_links(links: Array) -> void:
	if _generational == null:
		return
	_generational.set_positions(_agents.capture_positions())
	_generational.set_links(links)

func generational_care_count() -> int:
	if _generational == null or not _generational.has_method("care_count"):
		return 0
	return int(_generational.care_count())

func generational_link_count() -> int:
	if _generational == null or not _generational.has_method("link_count"):
		return 0
	return int(_generational.link_count())

func clear_generational_transients() -> void:
	if _generational == null:
		return
	_generational.clear()
	_generational.set_positions(_agents.capture_positions())

func agent_entity_for(agent_id: String) -> String:
	if _world_state == null or agent_id.is_empty():
		return ""
	var found := ""
	for agent in _world_state.agents:
		var bound := "" if agent.agent_id == null else str(agent.agent_id)
		if bound == agent_id:
			if found != "" and found != str(agent.entity_id):
				return ""
			found = str(agent.entity_id)
	return found

func demographic_badges_for_test() -> Dictionary:
	var badges := {}
	for child in _agents.get_children():
		if child.has_method("set_demographic_badge"):
			badges[str(child.entity_id)] = str(child.demographic_badge)
	return badges

func highlight_selected(entity_id: String) -> void:
	if _agents != null:
		_agents.highlight(entity_id)
