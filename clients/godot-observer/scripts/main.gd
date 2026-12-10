extends Node

const ObserverLog := preload("res://scripts/log.gd")
const FixturePlayer := preload("res://scripts/net/fixture_player.gd")
const Bookmarks := preload("res://scripts/protocol/bookmarks.gd")
const ResearchUiLink := preload("res://scripts/protocol/research_ui_link.gd")
const Origin := preload("res://scripts/net/origin.gd")
const V4ObjectivePanel := preload("res://scripts/ui/v4_objective_panel.gd")
const MultiscaleNavigation := preload("res://scripts/presentation/multiscale_navigation.gd")
const MultiscalePlan := preload("res://scripts/presentation/multiscale_plan.gd")
const MultiscaleModels := preload("res://scripts/protocol/multiscale_models.gd")
const HistoryTimelineModel := preload("res://scripts/ui/history_timeline_model.gd")
const HistoryMapPlan := preload("res://scripts/presentation/history_map_plan.gd")
const DiplomacyConflictView := preload("res://scripts/presentation/diplomacy_conflict_view.gd")
const EconomySource := preload("res://scripts/net/economy_source.gd")
const EconomyView := preload("res://scripts/presentation/economy_view.gd")
const ResearchModesView := preload("res://scripts/presentation/research_modes_view.gd")
const ResearchModesSource := preload("res://scripts/net/research_modes_source.gd")
const CultureKnowledgeSource := preload("res://scripts/net/culture_knowledge_source.gd")
const ComparisonSource := preload("res://scripts/net/comparison_source.gd")
const ComparisonPanel := preload("res://scripts/ui/comparison_panel.gd")
const CollapseHistorySource := preload("res://scripts/net/collapse_history_source.gd")
const CollapseHistoryPanel := preload("res://scripts/ui/collapse_history_panel.gd")
const AgentSymptomSource := preload("res://scripts/net/agent_symptom_source.gd")
const CultureKnowledgeView := preload("res://scripts/presentation/culture_knowledge_view.gd")
const CultureHistoryController := preload("res://scripts/presentation/culture_history_controller.gd")
const ResearchOccurrencesSource := preload("res://scripts/net/research_occurrences_source.gd")
const V4ObjectiveSource := preload("res://scripts/net/v4_objective_source.gd")
const HistoryMapModels := preload("res://scripts/protocol/history_map_models.gd")

@onready var _world: Node2D = $WorldView
@onready var _ui: CanvasLayer = $UILayer
@onready var _session: Node = $Session

var _v4_panel: PanelContainer
var _navigation = MultiscaleNavigation.new()
var _navigation_waiting := false
var _navigation_offline := false
var _navigation_scope: Dictionary = {}
var _resolved_scope: Dictionary = {}
var _settlement_rows: Array = []
var _multiscale_lanes: Dictionary = {}
var _diplomacy_conflict_enabled := false
var _diplomacy_conflict_categories := {
	"claim": false,
	# Keep one research category on so Alt+D issues a real retained GET.
	"agreement": true,
	"physical_control": false,
	"analytical_society_boundary": false,
	"representatives": false,
	"diplomatic_communication": false,
	"organized_conflict": false,
	"movement_groups": false,
	"route_blockages": false,
}
var _diplomacy_conflict_states: Dictionary = {}
var _diplomacy_conflict_lineage: Dictionary = {}
var _economy_source: Node
var _economy_enabled := false
var _economy_states: Dictionary = {}
var _economy_catalog: Dictionary = {}
var _economy_window_index := 0
var _economy_selector := ""
var _economy_families_enabled := {
	"infrastructure": true,
	"route-quality": true,
	# Research economy GETs only fire for the families below; keep one on so
	# KEY_E opens a real retained read instead of an empty panel.
	"trade": true,
	"resource-flows": false,
	"supply-dependencies": false,
	"production-chains": false,
	"market-locations": false,
	"credit-debt": false,
	"inequality": false,
}
var _research_modes_source: Node
var _collapse_source: Node
var _collapse_panel: Control
var _collapse_enabled := false
var _symptom_source: Node
var _symptom_label: Label
var _symptom_enabled := false
var _research_occurrences_source: Node
var _research_occurrences: Array = []
var _ecology_levels_source: Node
var _ecology_managed_rows: Array = []
var _research_modes_enabled := false
var _research_modes_states: Dictionary = {}
var _research_mode := "SCIENCE"
var _research_modes_supported := false
var _institutions_supported := false
var _culture_source: Node
var _culture_view: RefCounted
var _culture_supported := false
var _culture_enabled := false
var _culture_boundary := 0
var _culture_revision := ""
var _culture_family := "cultural_narratives"
var _culture_view_name := "researcher"
var _culture_owner := ""
var _culture_trait := ""
var _culture_trait_ids: Array = []
var _culture_slots: Array = []
var _culture_controller: RefCounted
var _culture_step_timer: Timer
var _culture_evidence_pending := false
var _culture_perspective_generation := 0
var _culture_perspective_owner := ""
var _culture_play_pending := false
var _comparison_source: Node
var _comparison_panel: Control
var _compare_button: Button
var _comparison_supported := false
var _comparison_enabled := false
var _comparison_perspective_generation := 0
var _comparison_perspective_active := false
var _pending_event_log: Array = []
const _ARRIVAL_EVENT_TYPES: Array[String] = [
	"AGENT_CREATED", "AGENT_ENTERED_WORLD", "AGENT_INITIALIZED",
]
var _pending_follow_events: Array = []
var _event_log_dropped := 0
var _research_history_timer: Timer
var _research_history_playing := false
var _research_history_wait_started := 0
var _multiscale_plan: Dictionary = {}
var _multiscale_research := false
var _multiscale_claims := false
var _multiscale_institution_owner := ""
var _multiscale_v4_supported := false
var _multiscale_request_key := ""
var _multiscale_transition := 0
var _multiscale_logged := -1
var _multiscale_started_msec := 0
var _history_model := HistoryTimelineModel.new()
var _history_source_generation := -1
var _history_plan: Dictionary = {}
var _history_plan_dirty := true
var _history_pin: Dictionary = {}
var _history_snapshot := ""
var _history_owner := ""
var _history_marker_categories: Array = ["population", "environment", "infrastructure", "movement"]
var _history_marker_cursor := ""
var _history_marker_previous: Array = []
var _history_markers_disabled := false
var _history_markers_tick := -1
var _history_frag_proof_tick := -1
var _history_layers: Array = ["population", "infrastructure", "migration"]


func _ready() -> void:
	ObserverLog.start()
	ObserverLog.info("main", "client_boot renderer=gl_compatibility")
	_ensure_shortcuts()
	_session.status_changed.connect(_ui.show_status)
	_session.status_changed.connect(_on_status_changed)
	_session.world_replaced.connect(_world.show_world)
	_session.frame_sought.connect(_world.replace_sought_frame)
	_session.events_loaded.connect(_on_events_loaded)
	_session.run_loaded.connect(_on_run_loaded)
	_session.live_event.connect(_world.play_event)
	_session.live_event.connect(_enqueue_event_log)
	_session.source_cleared.connect(_on_source_cleared)
	_session.branch_updated.connect(_on_branch_updated)
	_session.nav_stack_changed.connect(_ui.set_nav_depth)
	_session.marker_enrichment_loaded.connect(_ui.set_marker_enrichment)
	_world.inspect_cleared.connect(_ui.clear_inspector)
	_ui.connect_requested.connect(_session.start_with_run_id)
	_session.run_id_applied.connect(_ui.set_run_id)
	_ui.zoom_in_requested.connect(_world.zoom_in)
	_ui.zoom_out_requested.connect(_world.zoom_out)
	_ui.reset_requested.connect(_world.reset_view)
	_ui.focus_requested.connect(_world.focus_selected)
	_ui.speed_changed.connect(_world.set_playback_speed)
	_ui.speed_selected.connect(_session.set_speed)
	_ui.control_pressed.connect(_on_control)
	_ui.event_seek_requested.connect(_on_event_seek)
	_ui.timeline_seek_requested.connect(_on_event_seek)
	var timeline = _ui.get_node_or_null("Timeline")
	if timeline != null and timeline.has_signal("generation_seek_requested"):
		timeline.generation_seek_requested.connect(_session.seek_tick)
	_ui.play_fixture_requested.connect(_play_fixture)
	_ui.perspective_requested.connect(_on_perspective)
	_ui.labels_cleared.connect(_on_labels_cleared)
	_ui.overlay_toggled.connect(_on_overlay_toggled)
	_ui.narrative_variant_selected.connect(_on_narrative_variant_selected)
	_ui.explain_requested.connect(_on_explain_requested)
	_ui.debugger_focus_requested.connect(_on_debugger_focus)
	_ui.debugger_provenance_requested.connect(_on_debugger_provenance)
	_ui.return_previous_run_requested.connect(_session.return_to_previous_run)
	_ui.open_parent_branch_requested.connect(_session.open_parent_at_fork)
	_ui.open_child_branch_requested.connect(_session.open_child_branch)
	_ui.load_more_branches_requested.connect(_on_load_more_branches)
	_ui.location_focus_requested.connect(_on_location_focus)
	_ui.follow_agent_requested.connect(_on_follow_agent)
	_ui.follow_location_requested.connect(_on_follow_location)
	_ui.focused_prev_requested.connect(_session.previous_focused_event)
	_ui.focused_next_requested.connect(_session.next_focused_event)
	_session.follow_changed.connect(_ui.note_follow)
	_session.follow_changed.connect(_on_follow_changed)
	_session.world_replaced.connect(_on_world_for_follow)
	_session.frame_sought.connect(_on_frame_for_follow)
	_session.live_event.connect(_enqueue_follow_event)
	_session.overlay_payload.connect(_on_overlay_payload)
	_session.overlay_unavailable.connect(_on_overlay_unavailable)
	_world.inspect_requested.connect(
		func(snapshot: Dictionary) -> void:
			var entity_id := str(snapshot.get("entity_id", ""))
			_ui.note_selection(entity_id)
			_session.set_agent_focus(entity_id)
			if _navigation.lens in ["agent", "location", "settlement"]:
				_navigation.select_entity(entity_id, _world.displayed_world())
				_refresh_multiscale(false)
			var logical_agent := _agent_id_for_entity(entity_id)
			if logical_agent != "":
				_selected_agent_id = logical_agent
				_session.set_lineage_enabled(true)
				_session.select_demographic_agent(logical_agent)
				_ui.set_generational_agent(logical_agent)
			_ui.set_filters_from_focus(entity_id, _session.focus_location_id)
			snapshot["follow"] = _session.follow_mode == "agent"
			_ui.show_inspector(snapshot)
	)
	_world.inspect_cleared.connect(
		func() -> void:
			_ui.note_selection("")
			if _session.follow_mode == "agent":
				_session.set_follow("agent", false)
	)
	_world.location_selected.connect(_on_location_focus)
	_ui.bookmark_add_requested.connect(_on_bookmark_add)
	_ui.bookmark_jump_requested.connect(_on_bookmark_jump)
	_ui.bookmark_delete_requested.connect(_on_bookmark_delete)
	_ui.bookmark_edit_requested.connect(_on_bookmark_edit)
	_ui.credentials_apply_requested.connect(_on_credentials_apply)
	_ui.credentials_forget_requested.connect(_on_credentials_forget)
	_session.credentials_changed.connect(_ui.set_credential_state)
	_session.credentials_changed.connect(
		func(_inspection: bool, _debug: bool) -> void:
			_refresh_civilization_timeline_context()
			_ui.clear_civilization_timeline_private()
			_ui.refresh_civilization_timeline()
	)
	_session.credentials_error.connect(_on_credentials_error)
	_v4_panel = V4ObjectivePanel.new()
	_ui.add_child(_v4_panel)
	_v4_panel.position = Vector2(16.0, 300.0)
	_session.v4_scope_changed.connect(_on_v4_scope_changed)
	_session.credentials_changed.connect(_on_v4_credentials_changed)
	_session.source_cleared.connect(_v4_panel.clear)
	_v4_panel.set_credentials(Origin.resolve(), _session.inspection_token())
	_collapse_source = CollapseHistorySource.new()
	_collapse_source.name = "CollapseHistorySource"
	add_child(_collapse_source)
	_collapse_source.configure(
		Origin.resolve(),
		func(capability: String) -> String: return _session._token_for(capability)
	)
	_collapse_source.set_supported(true)
	_collapse_source.set_enabled(false)
	_collapse_source.state_changed.connect(func(state: Dictionary) -> void:
		if _collapse_panel != null:
			_collapse_panel.set_state(state)
	)
	_collapse_panel = CollapseHistoryPanel.new()
	_collapse_panel.name = "CollapseHistoryPanel"
	_collapse_panel.position = Vector2(16.0, 360.0)
	_ui.add_child(_collapse_panel)
	_collapse_panel.closed.connect(func() -> void:
		_collapse_enabled = false
		if _collapse_source != null:
			_collapse_source.set_enabled(false)
	)
	_symptom_source = AgentSymptomSource.new()
	_symptom_source.name = "AgentSymptomSource"
	add_child(_symptom_source)
	_symptom_source.configure(
		Origin.resolve(),
		func(capability: String) -> String: return _session._token_for(capability)
	)
	_symptom_source.set_supported(true)
	_symptom_source.set_enabled(false)
	_symptom_source.state_changed.connect(_on_symptom_state)
	_symptom_label = Label.new()
	_symptom_label.name = "AgentSymptomCue"
	_symptom_label.position = Vector2(16.0, 400.0)
	_symptom_label.visible = false
	_ui.add_child(_symptom_label)
	_economy_source = EconomySource.new()
	_economy_source.name = "EconomySource"
	add_child(_economy_source)
	_economy_source.configure(
		Origin.resolve(), func(capability: String) -> String: return _session._token_for(capability)
	)
	_economy_source.set_supported(true)
	_economy_source.state_changed.connect(_on_economy_changed)
	_economy_source.catalog_changed.connect(_on_economy_catalog)
	_research_modes_source = _session.research_modes
	if _research_modes_source == null:
		_research_modes_source = ResearchModesSource.new()
		_research_modes_source.name = "ResearchModesSource"
		add_child(_research_modes_source)
		_research_modes_source.configure(
			Origin.resolve(),
			func(capability: String) -> String: return _session._token_for(capability)
		)
	_research_modes_source.state_changed.connect(_on_research_modes_changed)
	_research_modes_source.busy_changed.connect(_ui.set_research_modes_busy)
	_ui.configure_institutions(
		Origin.resolve(), func(capability: String) -> String: return _session._token_for(capability)
	)
	_ui.set_institutions_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_ui.set_institutions_credentials(_session._token_for("debug") != "")
	_ui.set_institutions_world_boundary(0, false)
	_research_occurrences_source = ResearchOccurrencesSource.new()
	_research_occurrences_source.name = "ResearchOccurrencesSource"
	add_child(_research_occurrences_source)
	_research_occurrences_source.configure(
		Origin.resolve(), func(capability: String) -> String: return _session._token_for(capability)
	)
	_research_occurrences_source.set_supported(true)
	_research_occurrences_source.occurrences_changed.connect(_on_research_occurrences_changed)
	_ecology_levels_source = V4ObjectiveSource.new()
	_ecology_levels_source.name = "EcologyLevelsSource"
	add_child(_ecology_levels_source)
	_ecology_levels_source.page_ready.connect(_on_ecology_levels_page)
	_ecology_levels_source.load_failed.connect(
		func(_reason: String) -> void:
			_ecology_managed_rows = []
			_rebuild_research_modes_layout()
	)
	_research_history_timer = Timer.new()
	_research_history_timer.one_shot = true
	_research_history_timer.wait_time = 0.75
	_research_history_timer.name = "ResearchHistoryTimer"
	add_child(_research_history_timer)
	_research_history_timer.timeout.connect(_on_research_history_step)
	var status_bar = _ui.get_node_or_null("StatusBar")
	if status_bar != null and status_bar.has_signal("v4_representations_changed"):
		status_bar.v4_representations_changed.connect(_v4_panel.set_supported)
		status_bar.v4_representations_changed.connect(
			func(supported: bool) -> void:
				_multiscale_v4_supported = supported
				_session.set_multiscale_v4_supported(supported)
		)
		if status_bar.has_signal("diplomacy_conflict_changed"):
			status_bar.diplomacy_conflict_changed.connect(
				func(supported: bool) -> void: _session.set_diplomacy_conflict_supported(supported)
			)
		if status_bar.has_signal("research_modes_changed"):
			status_bar.research_modes_changed.connect(
				func(supported: bool) -> void:
					_research_modes_supported = supported
					_session.set_research_modes_supported(supported)
					if _research_modes_source != null:
						_research_modes_source.set_supported(supported)
					if not supported and _research_modes_enabled:
						_on_research_modes_toggled(false)
			)
		if status_bar.has_signal("culture_knowledge_changed"):
			status_bar.culture_knowledge_changed.connect(
				func(supported: bool) -> void:
					_culture_supported = supported
					_culture_source.set_supported(supported)
					_ui.set_culture_supported(supported)
					if not supported and _culture_enabled:
						_on_culture_toggled(false)
			)
		if status_bar.has_signal("comparison_changed"):
			status_bar.comparison_changed.connect(
				func(supported: bool) -> void:
					_comparison_supported = supported
					if _comparison_source != null:
						_comparison_source.set_supported(supported)
					if _compare_button != null:
						_compare_button.disabled = not supported
					if not supported and _comparison_enabled:
						_on_comparison_toggled(false)
			)
		if status_bar.has_signal("institutions_changed"):
			status_bar.institutions_changed.connect(
				func(supported: bool) -> void:
					_institutions_supported = supported
					_ui.set_institutions_supported(supported)
					if not supported:
						_ui.set_institutions_visible(false)
			)
	_session.generational_updated.connect(_on_generational_updated)
	_session.lineage_source_updated.connect(_on_lineage_updated)
	_session.focus_changed.connect(_on_session_focus_changed)
	_session.research_focus_changed.connect(
		func() -> void: _ui.set_research_focus(_session.research_focus.state())
	)
	_ui.research_focus_open_requested.connect(_on_research_focus_open)
	_ui.research_focus_share_requested.connect(_on_research_focus_open)
	_ui.research_focus_back_requested.connect(
		func() -> void: _session.research_focus.clear("panel_closed")
	)
	_session.civilization_layer_changed.connect(_on_civilization_layer_changed)
	_session.civilization_bundle_ready.connect(_on_civilization_bundle)
	_session.civilization_markers_changed.connect(_on_civilization_markers)
	_session.civilization_catalogue_changed.connect(_on_civilization_catalogue)
	_session.playback_bundle_ready.connect(_on_civilization_playback_bundle)
	_session.playback_target_changed.connect(
		func(target: int, accepted: int, skipped: int) -> void:
			_ui.note_civilization_playback_state(accepted, target, skipped)
	)
	_session.frame_sought.connect(_on_civilization_frame_sought)
	_world.civilization_inspect_requested.connect(_ui.show_civilization_inspector)
	_ui.population_toggled.connect(_on_population_toggled)
	_ui.civilization_layer_toggled.connect(_on_civilization_layer_toggled)
	_ui.civilization_layer_mode_selected.connect(_on_civilization_mode)
	_ui.civilization_owner_changed.connect(_on_civilization_owner)
	_ui.civilization_filters_changed.connect(_on_civilization_filters)
	_ui.civilization_load_more_requested.connect(_on_civilization_load_more)
	_ui.civilization_restart_requested.connect(_on_civilization_restart)
	_ui.civilization_retry_requested.connect(_on_civilization_restart)
	_ui.civilization_layer_cleared.connect(_on_civilization_layer_cleared)
	_ui.civilization_credentials_help_requested.connect(_on_civilization_credentials_help)
	_ui.civilization_timeline_seek_requested.connect(_on_civilization_timeline_seek)
	_ui.civilization_marker_window_requested.connect(_on_civilization_marker_window)
	_ui.civilization_marker_load_more_requested.connect(_on_civilization_marker_load_more)
	_ui.civilization_catalogue_requested.connect(_on_civilization_catalogue_requested)
	_ui.civilization_catalogue_load_more_requested.connect(_on_civilization_catalogue_load_more)
	_ui.civilization_recorded_mode_changed.connect(_on_civilization_recorded_mode)
	_ui.demographic_section_selected.connect(_on_demographic_section)
	_ui.demographic_load_more_requested.connect(_on_demographic_load_more)
	_ui.generational_agent_selected.connect(_on_generational_agent)
	_ui.lineage_tab_selected.connect(_on_lineage_tab)
	_ui.lineage_entry_selected.connect(_on_lineage_entry)
	_ui.lineage_back_requested.connect(_on_lineage_back)
	if _ui.has_signal("generation_seek_requested"):
		_ui.generation_seek_requested.connect(_session.seek_tick)
	_ui.multiscale_lens_requested.connect(_on_multiscale_lens)
	_ui.multiscale_scope_requested.connect(_on_multiscale_scope)
	_ui.multiscale_reframe_requested.connect(_on_multiscale_reframe)
	_ui.multiscale_research_toggled.connect(_on_multiscale_research)
	_ui.multiscale_claims_toggled.connect(_on_multiscale_claims)
	_ui.multiscale_retry_requested.connect(_on_multiscale_retry)
	_ui.multiscale_institution_owner_changed.connect(_on_multiscale_institution_owner)
	_ui.multiscale_row_activated.connect(_on_multiscale_row)
	_ui.diplomacy_conflict_toggled.connect(_on_diplomacy_conflict_toggled)
	_ui.diplomacy_conflict_filter_changed.connect(_on_diplomacy_conflict_filter)
	_ui.diplomacy_conflict_selection_changed.connect(_on_diplomacy_conflict_selection)
	_ui.diplomacy_conflict_retry_requested.connect(_on_diplomacy_conflict_retry)
	_ui.diplomacy_conflict_more_requested.connect(_on_diplomacy_conflict_more)
	_ui.diplomacy_conflict_closed.connect(func() -> void: _on_diplomacy_conflict_toggled(false))
	_ui.diplomacy_conflict_event_jump_requested.connect(_on_event_seek)
	_ui.economy_toggled.connect(_on_economy_toggled)
	_ui.economy_filter_changed.connect(_on_economy_filter)
	_ui.economy_window_changed.connect(_on_economy_window)
	_ui.economy_selector_changed.connect(_on_economy_selector)
	_ui.economy_retry_requested.connect(_on_economy_retry)
	_ui.economy_more_requested.connect(_on_economy_more)
	_ui.economy_closed.connect(func() -> void: _on_economy_toggled(false))
	_ui.research_mode_selected.connect(_on_research_mode_selected)
	_ui.research_modes_closed.connect(func() -> void: _on_research_modes_toggled(false))
	_ui.research_more_requested.connect(_on_research_modes_more)
	_ui.research_history_play_requested.connect(_on_research_history_play)
	_ui.research_history_pause_requested.connect(_on_research_history_pause)
	_ui.research_row_selected.connect(
		func(row_id: String) -> void:
			ObserverLog.debug("main", "research_row_selected row_id=%s" % row_id)
	)
	_ui.research_jump_requested.connect(_on_research_jump_requested)
	_ui.institutions_jump_requested.connect(_on_institutions_jump_requested)
	_ui.institutions_toggled.connect(_on_institutions_toggled)
	_culture_view = CultureKnowledgeView.new()
	_culture_source = CultureKnowledgeSource.new()
	_culture_source.name = "CultureKnowledgeSource"
	add_child(_culture_source)
	_culture_source.configure(
		Origin.resolve(), func(capability: String) -> String: return _session._token_for(capability)
	)
	_culture_source.state_changed.connect(_on_culture_changed)
	_culture_controller = CultureHistoryController.new()
	_culture_controller.step_requested.connect(_request_culture_history_step)
	_culture_controller.state_changed.connect(_on_culture_playback_state)
	_culture_step_timer = Timer.new()
	_culture_step_timer.name = "CultureStepTimer"
	_culture_step_timer.one_shot = true
	_culture_step_timer.wait_time = 0.75
	_culture_step_timer.timeout.connect(_on_culture_step_timeout)
	add_child(_culture_step_timer)
	_culture_source.request_finished.connect(_on_culture_request_finished)
	_session.history_state_changed.connect(_on_culture_history_state)
	_session.culture_history_intent_finished.connect(_on_culture_history_finished)
	_culture_source.set_credentials(
		_session._token_for("debug") != "", _session._token_for("inspection") != ""
	)
	_ui.culture_knowledge_toggled.connect(_on_culture_toggled)
	_ui.culture_family_changed.connect(_on_culture_family)
	_ui.culture_view_changed.connect(_on_culture_view_changed)
	_ui.culture_trait_selected.connect(_on_culture_trait)
	_ui.culture_section_changed.connect(_on_culture_section)
	_ui.culture_play_toggled.connect(_on_culture_play)
	_ui.culture_retry_requested.connect(_on_culture_retry)
	_ui.culture_knowledge_closed.connect(func() -> void: _on_culture_toggled(false))
	_comparison_source = ComparisonSource.new()
	_comparison_source.name = "ComparisonSource"
	add_child(_comparison_source)
	_comparison_source.configure(
		Origin.resolve(), func(capability: String) -> String: return _session._token_for(capability)
	)
	_comparison_panel = ComparisonPanel.new()
	_comparison_panel.name = "ComparisonPanel"
	_comparison_panel.visible = false
	_ui.add_child(_comparison_panel)
	_comparison_panel.size = Vector2(900, 560)
	_comparison_panel.position = Vector2(40, 80)
	_comparison_panel.z_index = 100
	_comparison_panel.setup(_comparison_source)
	_comparison_panel.closed.connect(func() -> void: _on_comparison_toggled(false))
	_compare_button = Button.new()
	_compare_button.name = "Compare"
	_compare_button.text = "Compare"
	_compare_button.tooltip_text = "Read-only side-by-side civilization comparison"
	_compare_button.position = Vector2(20, 120)
	_compare_button.size = Vector2(112, 32)
	_compare_button.disabled = true
	_compare_button.pressed.connect(func() -> void: _on_comparison_toggled(not _comparison_enabled))
	_ui.add_child(_compare_button)
	_session.world_replaced.connect(_on_comparison_world_replaced)
	_world.multiscale_glyph_selected.connect(_on_multiscale_glyph)
	_world.camera_settled.connect(
		func() -> void: ObserverLog.debug("acceptance", "camera settled lens=%s" % _navigation.lens)
	)
	_world.camera_interrupted.connect(
		func() -> void:
			ObserverLog.debug("acceptance", "camera interrupted lens=%s" % _navigation.lens)
	)
	_session.multiscale_lane_changed.connect(_on_multiscale_lane)
	_session.diplomacy_conflict_changed.connect(_on_diplomacy_conflict_changed)
	_session.diplomacy_conflict_lineage_changed.connect(_on_diplomacy_conflict_lineage)
	_session.world_replaced.connect(_on_multiscale_world_applied)
	_session.frame_sought.connect(_on_multiscale_frame_sought)
	_session.playback_bundle_ready.connect(_on_multiscale_playback_bundle)
	_session.source_cleared.connect(_on_multiscale_source_cleared)
	_session.live_event.connect(_on_multiscale_live_event)
	_session.v4_scope_changed.connect(_on_multiscale_scope_changed)
	_session.run_id_applied.connect(_on_multiscale_run_changed)
	_session.history_changed.connect(_on_history_changed)
	_session.history_mode_changed.connect(_on_history_mode_changed)
	_session.history_state_changed.connect(_on_history_state_changed)
	_session.history_lane_changed.connect(_on_history_lane_changed)
	_ui.history_range_requested.connect(_on_history_range)
	_ui.history_entry_requested.connect(_on_history_entry)
	_ui.history_exit_requested.connect(_on_history_exit)
	_ui.history_refresh_requested.connect(_on_history_refresh)
	_ui.history_tick_scrub_requested.connect(_on_history_scrub)
	_ui.history_tick_seek_requested.connect(_on_history_tick_seek)
	_ui.history_generation_seek_requested.connect(_on_history_generation_seek)
	_ui.history_generation_first_requested.connect(_on_history_generation_first)
	_ui.history_generation_next_requested.connect(_on_history_generation_next)
	_ui.history_generation_previous_requested.connect(_on_history_generation_previous)
	_ui.history_period_seek_requested.connect(_on_history_tick_seek)
	_ui.history_period_add_requested.connect(_on_history_period_add)
	_ui.history_period_rename_requested.connect(_on_history_period_rename)
	_ui.history_period_remove_requested.connect(_on_history_period_remove)
	_ui.history_snapshot_changed.connect(_on_history_snapshot)
	_ui.history_owner_changed.connect(_on_history_owner)
	_ui.history_marker_categories_changed.connect(_on_history_marker_categories)
	_ui.history_marker_seek_requested.connect(_on_history_tick_seek)
	_ui.history_marker_first_requested.connect(_on_history_marker_first)
	_ui.history_marker_previous_requested.connect(_on_history_marker_previous)
	_ui.history_marker_next_requested.connect(_on_history_marker_next)
	_ui.history_layers_changed.connect(_on_history_layers_changed)
	_ui.history_pin_requested.connect(_on_history_pin)
	_ui.history_unpin_requested.connect(_on_history_unpin)
	_ui.bind_history_model(_history_model)
	_refresh_multiscale(false)
	_session.run_id_applied.connect(_reload_bookmarks)
	_session.begin()


var _last_events: Array = []


func _on_events_loaded(events: Array, focus_tick: int, focus_sequence: int) -> void:
	_ui.replace_events(events, focus_tick, focus_sequence, _session.world)
	_last_events = events.duplicate()
	_world.clear_generational_transients()
	_world.apply_arrival_events(events)
	if _ui.is_generational_overlay_enabled("caregiving"):
		_world.apply_care_events(events)
	_refresh_markers()


var _timeline_initialized := false


func _on_status_changed(code: String, _detail: String) -> void:
	if code == "ready" and not _timeline_initialized:
		_timeline_initialized = true
		_refresh_civilization_timeline_context()
		_ui.refresh_civilization_timeline()


func _on_source_cleared() -> void:
	_timeline_initialized = false
	_history_model.reset()
	_ui.bind_history_model(_history_model)
	_ui.clear_civilization_timeline()
	_world.clear_world()
	_ui.clear_for_source_switch()
	_lineage_history.clear()
	_selected_agent_id = ""
	if _culture_source != null:
		_culture_source.clear("source_replaced")
		_culture_play_pending = false
		_culture_evidence_pending = false
		if _culture_step_timer != null:
			_culture_step_timer.stop()
		if _culture_controller != null:
			_culture_controller.cancel()
		_world.clear_culture_knowledge_layout()
	_pending_event_log.clear()
	_pending_follow_events.clear()
	_event_log_dropped = 0
	if _comparison_enabled:
		_on_comparison_toggled(false)
	ObserverLog.debug("main", "source_cleared")


func _on_branch_updated() -> void:
	(
		_ui
		. show_branch_panel(
			_session.run_id,
			_session.lineage,
			_session.branch_children,
			_session.branch_next_cursor,
			_session.branch_reason_code,
			_session.nav_stack_depth(),
		)
	)
	_apply_branch_marks()
	_refresh_markers()


func _apply_branch_marks() -> void:
	var ticks: Array = []
	var fork_tick := int(_session.lineage.get("fork_tick", -1))
	if fork_tick >= 0 and str(_session.lineage.get("parent_run_id", "")) != "":
		ticks.append(fork_tick)
	for child in _session.branch_children:
		if typeof(child) != TYPE_DICTIONARY:
			continue
		ticks.append(int(child.get("fork_tick", 0)))
	_ui.set_branch_marks(ticks)


func _refresh_markers() -> void:
	_session.start_marker_enrichment(_ui.marker_enrichment_types(3))


func _on_load_more_branches() -> void:
	_session.fetch_branch_children(_session.branch_next_cursor)


func _on_location_focus(location_id: String) -> void:
	_session.set_location_focus(location_id)
	_ui.note_location_focus(location_id)
	_ui.set_filters_from_focus(_session.focus_agent_id, location_id)
	if _navigation.lens in ["agent", "location", "settlement"]:
		_navigation.select_location(location_id, _world.displayed_world())
		_refresh_multiscale(true)


func _on_follow_agent(enabled: bool) -> void:
	_session.set_follow("agent", enabled)
	_apply_follow_camera()


func _on_follow_location(enabled: bool) -> void:
	_session.set_follow("location", enabled)
	_apply_follow_camera()


func _on_follow_changed(_mode: String) -> void:
	_apply_follow_camera()


func _on_world_for_follow(_world_state: Variant) -> void:
	if not _session.civilization_detail.is_empty():
		_world.set_presentation_detail(_session.civilization_detail)
	_apply_follow_camera()


func _on_frame_for_follow(_frame: Variant, _event: Variant, _forward: bool) -> void:
	_apply_follow_camera()


func _process(_delta: float) -> void:
	if not _pending_event_log.is_empty():
		var log_batch: Array = _pending_event_log.slice(0, 128)
		_pending_event_log = _pending_event_log.slice(128)
		_ui.append_events(log_batch)
	if not _pending_follow_events.is_empty():
		var follow_batch: Array = _pending_follow_events.slice(0, 64)
		_pending_follow_events = _pending_follow_events.slice(64)
		_on_live_for_follow_batch(follow_batch)


func _enqueue_event_log(event: Variant) -> void:
	if _pending_event_log.size() >= 512:
		_event_log_dropped += 1
		return
	_pending_event_log.append(event)


func _enqueue_follow_event(event: Variant) -> void:
	if _pending_follow_events.size() >= 512:
		return
	_pending_follow_events.append(event)


func _on_live_for_follow(event: Variant) -> void:
	if str(event.type) in _ARRIVAL_EVENT_TYPES:
		_world.apply_arrival_events([event])
	if _ui.is_generational_overlay_enabled("caregiving"):
		_world.apply_care_events([event])
	_apply_follow_camera()


func _on_live_for_follow_batch(events: Array) -> void:
	var arrivals: Array = []
	for event in events:
		if str(event.type) in _ARRIVAL_EVENT_TYPES:
			arrivals.append(event)
	if not arrivals.is_empty():
		_world.apply_arrival_events(arrivals)
	if _ui.is_generational_overlay_enabled("caregiving"):
		_world.apply_care_events(events)
	_apply_follow_camera()


func _apply_follow_camera() -> void:
	if _navigation.lens not in ["agent", "location"]:
		return
	if _session.follow_mode == "agent" and _session.focus_agent_id != "":
		_world.focus_agent(_session.focus_agent_id)
	elif _session.follow_mode == "location" and _session.focus_location_id != "":
		_world.focus_location(_session.focus_location_id)


func _reload_bookmarks(_run_id: String = "") -> void:
	if _session.run_id.is_empty():
		_ui.show_bookmarks([])
		return
	_ui.show_bookmarks(Bookmarks.load_for(_session.run_id))


func _on_bookmark_add(note: String) -> void:
	if _session.run_id.is_empty():
		return
	var items := (
		Bookmarks
		. add(
			_session.run_id,
			_session.transport.tick,
			_session.transport.sequence,
			note,
		)
	)
	_ui.show_bookmarks(items)


func _on_bookmark_jump(tick: int, sequence: Variant) -> void:
	ObserverLog.info("main", "bookmark_jump tick=%s" % tick)
	if sequence == null:
		_session.jump_to_tick(tick)
	else:
		_session.jump_to_event(tick, int(sequence))


func _on_bookmark_delete(index: int) -> void:
	if _session.run_id.is_empty():
		return
	_ui.show_bookmarks(Bookmarks.remove_at(_session.run_id, index))


func _on_bookmark_edit(index: int, note: String) -> void:
	if _session.run_id.is_empty():
		return
	_ui.show_bookmarks(Bookmarks.update_note(_session.run_id, index, note))


func _ensure_shortcuts() -> void:
	_bind_key("observer_play_pause", KEY_SPACE)
	_bind_key("observer_prev_event", KEY_LEFT)
	_bind_key("observer_next_event", KEY_RIGHT)
	_bind_key("observer_prev_tick", KEY_LEFT, true)
	_bind_key("observer_next_tick", KEY_RIGHT, true)
	_bind_key("observer_live", KEY_L)
	_bind_key("observer_follow", KEY_F)
	_bind_key("observer_bookmark", KEY_B)
	_bind_key("observer_focus_prev", KEY_BRACKETLEFT)
	_bind_key("observer_focus_next", KEY_BRACKETRIGHT)
	_bind_key("observer_clear_focus", KEY_ESCAPE)


func _bind_key(action: String, keycode: Key, shift: bool = false) -> void:
	if not InputMap.has_action(action):
		InputMap.add_action(action)
	var event := InputEventKey.new()
	event.keycode = keycode
	event.shift_pressed = shift
	InputMap.action_add_event(action, event)


func _unhandled_input(event: InputEvent) -> void:
	if _text_field_focused():
		return
	if event.is_action_pressed("observer_play_pause"):
		_shortcut("play_pause")
		if _session.transport.paused:
			_session.play()
		else:
			_session.pause()
	elif event.is_action_pressed("observer_prev_event"):
		_shortcut("previous_event")
		_session.previous_event()
	elif event.is_action_pressed("observer_next_event"):
		_shortcut("next_event")
		_session.next_event()
	elif event.is_action_pressed("observer_prev_tick"):
		_shortcut("previous_tick")
		_session.previous_tick()
	elif event.is_action_pressed("observer_next_tick"):
		_shortcut("next_tick")
		_session.next_tick()
	elif event.is_action_pressed("observer_live"):
		_shortcut("return_live")
		_session.return_to_live()
	elif event.is_action_pressed("observer_follow"):
		_shortcut("follow_toggle")
		_session.toggle_follow_agent()
	elif event.is_action_pressed("observer_bookmark"):
		_shortcut("bookmark")
		_on_bookmark_add("")
	elif event.is_action_pressed("observer_focus_prev"):
		_shortcut("focus_prev")
		_session.previous_focused_event()
	elif event.is_action_pressed("observer_focus_next"):
		_shortcut("focus_next")
		_session.next_focused_event()
	elif event.is_action_pressed("observer_clear_focus"):
		_shortcut("clear_focus")
		_session.clear_focus()
		_session.set_follow("", false)
		_ui.note_selection("")


func _shortcut(action: String) -> void:
	ObserverLog.debug("main", "shortcut action=%s" % action)
	get_viewport().set_input_as_handled()


func _text_field_focused() -> bool:
	var focused := get_viewport().gui_get_focus_owner()
	return focused is LineEdit or focused is TextEdit or focused is SpinBox


func _on_run_loaded(record: Dictionary) -> void:
	if _collapse_source != null:
		_collapse_source.set_context(
			_session.run_id, _session._http_epoch, _session._credential_generation
		)
		_collapse_source.set_credentials(_session._token_for("debug") != "")
	if _symptom_source != null:
		_symptom_source.set_context(
			_session.run_id, _session._http_epoch, _session._credential_generation
		)
		_symptom_source.set_credentials(_session._token_for("agent_visible") != "")
	_ui.note_live_tick(int(record.get("tick", 0)))
	_ui.note_civilization_timeline_tick(_session.transport.tick, int(record.get("tick", 0)))
	if not _timeline_initialized:
		_timeline_initialized = true
		_refresh_civilization_timeline_context()
		_ui.refresh_civilization_timeline()


func _on_event_seek(tick: int, sequence: int) -> void:
	_session.seek_event(tick, sequence, null)


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey):
		return
	if _text_field_focused():
		if (event as InputEventKey).keycode == KEY_G:
			ObserverLog.debug("acceptance", "coarse_glyph blocked=text_field")
		return
	var key := event as InputEventKey
	if not key.pressed or key.echo:
		return
	if key.keycode == KEY_G:
		var selected := bool(_world.select_coarse_glyph())
		ObserverLog.debug("acceptance", "coarse_glyph selected=%s" % selected)
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_E:
		_on_economy_toggled(not _economy_enabled)
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_I:
		_on_institutions_toggled(not _ui.institutions_visible())
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_K:
		_on_culture_toggled(not _culture_enabled)
	if key.keycode == KEY_C:
		_on_comparison_toggled(not _comparison_enabled)
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_Y:
		_toggle_collapse_history()
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_U:
		_toggle_symptom_cue()
		get_viewport().set_input_as_handled()
		return
	if _culture_enabled and key.keycode == KEY_F:
		var family := str(_culture_view.next_family())
		_on_culture_family(family)
		_ui.select_culture_family(family)
		get_viewport().set_input_as_handled()
		return
	if _culture_enabled and key.keycode == KEY_T:
		if not _culture_trait_ids.is_empty():
			_on_culture_trait(str(_culture_trait_ids[0]))
		get_viewport().set_input_as_handled()
		return
	if _culture_enabled and key.keycode == KEY_P:
		_on_culture_play(not _culture_controller.is_running())
		get_viewport().set_input_as_handled()
		return
	if _culture_enabled and key.keycode == KEY_L:
		_on_culture_section("lineage")
		get_viewport().set_input_as_handled()
		return
	if key.keycode == KEY_R:
		_on_research_modes_toggled(not _research_modes_enabled)
		get_viewport().set_input_as_handled()
		return
	if not key.alt_pressed:
		return
	if key.keycode == KEY_D:
		_on_diplomacy_conflict_toggled(not _diplomacy_conflict_enabled)
		get_viewport().set_input_as_handled()
		return
	var shortcuts := {
		KEY_1: "agent",
		KEY_2: "location",
		KEY_3: "settlement",
		KEY_4: "region",
		KEY_5: "world",
	}
	if key.keycode in shortcuts:
		_on_multiscale_lens(str(shortcuts[key.keycode]))
		get_viewport().set_input_as_handled()


func _on_control(action: String) -> void:
	match action:
		"play":
			_world.set_playback_paused(false)
			_session.play()
		"pause":
			_session.pause()
			_world.set_playback_paused(true)
		"previous_event":
			_session.previous_event()
		"next_event":
			_session.next_event()
		"previous_tick":
			_session.previous_tick()
		"next_tick":
			_session.next_tick()
		"jump_tick":
			_session.jump_to_tick(_ui.jump_tick_value())
		"jump_event":
			_session.jump_to_event(_ui.jump_tick_value(), _ui.jump_sequence_value())
		"return_live":
			_session.return_to_live()


func _play_fixture() -> void:
	var context: Dictionary = FixturePlayer.play_into(_world, _ui.get_node("EventLog"))
	if not bool(context.get("ok", false)):
		return
	_navigation_offline = true
	_navigation_waiting = false
	_navigation.reset_selections()
	_multiscale_lanes.clear()
	_settlement_rows = []
	_multiscale_request_key = ""
	var cursor: Dictionary = context.get("cursor", {})
	var tick := int(cursor.get("tick", 0))
	var through: Variant = cursor.get("sequence", null)
	var window := MultiscaleModels.event_window(tick, through)
	var rows: Array = []
	for row in context.get("events", []):
		if rows.size() >= MultiscaleModels.MAX_EVENT_ROWS:
			break
		if typeof(row) != TYPE_DICTIONARY:
			continue
		(
			rows
			. append(
				{
					"type": str(row.get("type", "")),
					"tick": int(row.get("tick", 0)),
					"sequence": int(row.get("sequence", 0)),
				}
			)
		)
	_multiscale_lanes["events"] = {
		"status": "partial",
		"reason_code": "offline_fixture",
		"evidence_class": "OBJECTIVE",
		"lane": "events",
		"rows": rows,
		"row_count": rows.size(),
		"unplaced": 0,
		"truncated": bool(context.get("events", []).size() > rows.size()),
		"window": window,
		"history": "partial",
		"pages": 1,
		"scan_cursor": null,
		"coverage": {"state": "partial", "reason": "offline_fixture"},
	}
	_refresh_multiscale(false)
	ObserverLog.debug(
		"main", "multiscale_offline_fixture events=%s" % str(context.get("events", []).size())
	)


func _perspective_agent_id() -> String:
	var control = _ui.get_node_or_null("PerspectiveControl")
	if control == null or not control.has_method("agent_id"):
		return ""
	return str(control.agent_id())


func _on_perspective(agent_id: String) -> void:
	if _research_modes_enabled or _research_modes_source != null:
		_on_research_modes_toggled(false)
		if _session != null:
			_session.clear_research_modes("perspective")
	_apply_culture_perspective(agent_id)
	if _comparison_panel != null:
		_comparison_perspective_generation += 1
		_comparison_perspective_active = true
		_comparison_panel.set_perspective(true, _comparison_perspective_generation)
	_ui.set_institutions_visible(false)
	ObserverLog.info("main", "perspective_entered agent_id=%s" % agent_id)
	_session.request_label_overlay(agent_id)
	if _ui.is_overlay_enabled("relationships"):
		_session.request_relationship_overlay(agent_id)
	if _ui.is_overlay_enabled("territorial_claims"):
		_session.request_claim_overlay(agent_id)
	if _ui.is_overlay_enabled("narrative_hops"):
		_session.request_narrative_hop_overlay(agent_id)


func _on_labels_cleared() -> void:
	ObserverLog.info("main", "perspective_cleared")
	_clear_culture_perspective()
	if _comparison_panel != null:
		_comparison_perspective_generation += 1
		_comparison_perspective_active = false
		_comparison_panel.set_perspective(false, _comparison_perspective_generation)
	_research_history_playing = false
	if _research_history_timer != null:
		_research_history_timer.stop()
	if _research_occurrences_source != null:
		_research_occurrences_source.clear()
	_research_occurrences = []
	_world.clear_research_modes_layout()
	_ui.clear_research_modes()
	_ui.set_institutions_visible(false)
	_world.clear_subjective_overlays()
	_ui.clear_narrative_variants()


func _on_narrative_variant_selected(variant_id: String) -> void:
	if variant_id == "":
		_ui.focus_narrative_event_ids([])
		return
	_world.select_narrative_variant(variant_id)
	var opaque: Array = _world.narrative_opaque_event_ids()
	_ui.focus_narrative_event_ids(opaque)
	(
		ObserverLog
		. debug(
			"main",
			"narrative_log_focus variant_id=%s opaque_event_count=%s" % [variant_id, opaque.size()],
		)
	)


func _on_overlay_toggled(kind: String, evidence_class: String, enabled: bool) -> void:
	if kind == "population":
		_ui.set_generational_panel_visible(enabled)
		_session.set_demographics_enabled(enabled)
		_session.set_generation_markers_enabled(enabled)
	if kind == "generation":
		_session.set_generation_markers_enabled(enabled)
		if not enabled:
			_ui.set_generation_markers([])
	if kind in ["generation", "cohort", "age_stage"]:
		var kinds: Array = []
		for candidate in ["generation", "cohort", "age_stage"]:
			if _ui.is_generational_overlay_enabled(candidate):
				kinds.append(candidate)
		_world.apply_demographics(_session.generational.model_view, kinds)
	if kind == "kinship" or kind in ["mentorship_subjective", "mentorship_analytical"]:
		_world.set_generational_overlay_enabled(kind, enabled)
		if not enabled:
			_world.apply_generational_links([])
		else:
			_apply_lineage_links()
	if kind == "caregiving":
		_world.set_generational_overlay_enabled(kind, enabled)
		if enabled:
			_world.apply_care_events(_last_events)
		else:
			_world.apply_care_events([])
	(
		ObserverLog
		. debug(
			"main",
			(
				"overlay_toggled kind=%s evidence_class=%s enabled=%s"
				% [kind, evidence_class, enabled]
			),
		)
	)
	var agent_id := _perspective_agent_id()
	match kind:
		"communication_flows":
			_world.set_communication_flows_enabled(enabled)
		"territorial_claims":
			_world.set_claim_overlay_enabled(enabled)
			if enabled and agent_id != "":
				_session.request_claim_overlay(agent_id)
		"relationships":
			_world.set_relationship_overlay_enabled(enabled)
			if enabled and agent_id != "":
				_session.request_relationship_overlay(agent_id)
		"border_physical":
			_world.set_border_overlay_enabled(enabled, "border_physical")
			if enabled:
				_session.request_border_control("physical")
			else:
				_world.clear_border_overlay("border_physical")
		"border_claims":
			_world.set_border_overlay_enabled(enabled, "border_claims")
			if enabled:
				_session.request_border_claims()
			else:
				_world.clear_border_overlay("border_claims")
		"border_agreements":
			_world.set_border_overlay_enabled(enabled, "border_agreements")
			if enabled:
				_session.request_border_agreements()
			else:
				_world.clear_border_overlay("border_agreements")
		"border_patterns":
			_world.set_border_overlay_enabled(enabled, "border_patterns")
			if enabled:
				_session.request_border_control("all")
			else:
				_world.clear_border_overlay("border_patterns")
		"migration_route":
			_world.set_migration_overlay_enabled(enabled, "migration_route")
			if enabled:
				_session.fetch_migration_routes()
			else:
				_world.clear_migration_overlay("migration_route")
		"migration_cause":
			_world.set_migration_overlay_enabled(enabled, "migration_cause")
			if enabled:
				_session.fetch_migration_causes()
			else:
				_world.clear_migration_overlay("migration_cause")
		"migration_wave":
			_world.set_migration_overlay_enabled(enabled, "migration_wave")
			if enabled:
				_session.fetch_migration_waves()
			else:
				_world.clear_migration_overlay("migration_wave")
		"migration_integration":
			_world.set_migration_overlay_enabled(enabled, "migration_integration")
			if enabled:
				_session.fetch_migration_outcomes()
			else:
				_world.clear_migration_overlay("migration_integration")
		"infrastructure_node":
			_world.set_infrastructure_overlay_enabled(enabled, "infrastructure_node")
			if enabled:
				_session.fetch_infrastructure_assets()
			else:
				_world.clear_infrastructure_overlay("infrastructure_node")
		"infrastructure_edge":
			_world.set_infrastructure_overlay_enabled(enabled, "infrastructure_edge")
			if enabled:
				_session.fetch_infrastructure_routes()
			else:
				_world.clear_infrastructure_overlay("infrastructure_edge")
		"infrastructure_damaged":
			_world.set_infrastructure_overlay_enabled(enabled, "infrastructure_damaged")
			if enabled:
				_session.fetch_infrastructure_damaged()
			else:
				_world.clear_infrastructure_overlay("infrastructure_damaged")
		"infrastructure_destroyed":
			_world.set_infrastructure_overlay_enabled(enabled, "infrastructure_destroyed")
			if enabled:
				_session.fetch_infrastructure_destroyed()
			else:
				_world.clear_infrastructure_overlay("infrastructure_destroyed")
		"trade_corridors":
			_world.set_trade_overlay_enabled(enabled, "trade_corridors")
			if enabled:
				_session.fetch_trade_summary()
				_session.fetch_trade_corridors(_world.trade_overlay_window())
			else:
				_world.clear_trade_overlay("trade_corridors")
		"trade_major_locations":
			_world.set_trade_overlay_enabled(enabled, "trade_major_locations")
			if enabled:
				_session.fetch_trade_major_locations(_world.trade_overlay_window())
			else:
				_world.clear_trade_overlay("trade_major_locations")
		"trade_cross_society":
			_world.set_trade_overlay_enabled(enabled, "trade_cross_society")
			if enabled:
				_session.fetch_trade_cross_society(_world.trade_overlay_window())
			else:
				_world.clear_trade_overlay("trade_cross_society")
		"trade_coverage":
			_world.set_trade_overlay_enabled(enabled, "trade_coverage")
			if enabled:
				_session.fetch_trade_coverage(_world.trade_overlay_window())
			else:
				_world.clear_trade_overlay("trade_coverage")
		"spatial_control":
			_world.set_analytics_overlay_enabled(enabled)
			if enabled:
				_session.request_analytics_overlay()
		"emergent_group_formation", "emergent_social_norms", "persistent_social_conventions", "distributed_reputation":
			_world.set_metric_overlay_enabled(kind, enabled)
			if enabled:
				_session.request_metric_family_overlay(kind, kind)
		"narrative_hops":
			_world.set_narrative_overlay_enabled(enabled)
			if enabled and agent_id != "":
				_session.request_narrative_hop_overlay(agent_id)
			elif not enabled:
				_ui.clear_narrative_variants()
		"communication_strategy_audit":
			_world.set_research_speech_enabled(enabled)
			if enabled:
				_session.request_strategy_audit_overlay()
		"cultural_transmission", "skill_learning":
			_world.set_metric_overlay_enabled(kind, enabled)
			if enabled:
				_session.request_metric_family_overlay(kind, kind)
		_:
			pass


func _on_overlay_payload(kind: String, payload: Variant) -> void:
	if kind == "subjective_labels":
		_world.apply_subjective_labels(payload)
	elif kind == "territorial_claims":
		_world.apply_subjective_claims(payload)
	elif kind == "relationships":
		_world.apply_relationships(payload)
	elif kind == "narrative_hops":
		_world.apply_narrative_hops(payload)
		var ids: Array = _world.narrative_variant_ids()
		_ui.set_narrative_variants(ids)
	elif kind in ["border_physical", "border_claims", "border_agreements", "border_patterns"]:
		_world.set_border_overlay(payload, true, kind)
	elif kind in ["migration_route", "migration_cause", "migration_wave", "migration_integration"]:
		_world.set_migration_overlay(payload, true, kind)
	elif (
		kind
		in [
			"infrastructure_node",
			"infrastructure_edge",
			"infrastructure_damaged",
			"infrastructure_destroyed"
		]
	):
		_world.set_infrastructure_overlay(payload, true, kind)
	elif (
		kind
		in ["trade_corridors", "trade_major_locations", "trade_cross_society", "trade_coverage"]
	):
		_world.set_trade_overlay(payload, true, kind)
	elif kind == "trade_summary":
		_world.apply_trade_summary(payload)
	elif kind == "spatial_control":
		_world.apply_research_analytics(payload)
	elif (
		kind
		in [
			"emergent_group_formation",
			"emergent_social_norms",
			"persistent_social_conventions",
			"distributed_reputation",
			"cultural_transmission",
			"skill_learning",
		]
	):
		_world.apply_metric_overlay(kind, payload)
	elif kind == "communication_strategy_audit":
		_world.apply_strategy_audit(payload)
		(
			ObserverLog
			. debug(
				"main",
				(
					"strategy_audit_payload count=%s"
					% (0 if payload == null else int(payload.get("count", 0)))
				),
			)
		)
	elif kind == "causal_debugger":
		if typeof(payload) == TYPE_DICTIONARY:
			_ui.open_debugger_payload(payload)
		elif payload == null:
			pass
	elif kind == "causal_debugger_lineage":
		if typeof(payload) == TYPE_DICTIONARY:
			_ui.open_debugger_lineage(payload)
		elif payload == null:
			pass


func _on_overlay_unavailable(kind: String, reason_code: String) -> void:
	if kind == "causal_debugger":
		_ui.show_debugger_unavailable(reason_code)
	elif kind == "causal_debugger_lineage":
		_ui.show_debugger_lineage_unavailable(reason_code)


func _on_explain_requested(tick: int, sequence: int, event_id: String) -> void:
	_session.request_causal_trace(event_id, tick, sequence)


func _on_debugger_focus(tick: int, sequence: int, event_id: String) -> void:
	(
		ObserverLog
		. info(
			"main",
			"debugger_seek tick=%s sequence=%s event_id=%s" % [tick, sequence, event_id],
		)
	)
	if sequence >= 0:
		_session.seek_event(tick, sequence, null)
	if event_id != "":
		_ui.focus_narrative_event_ids([event_id])


func _on_debugger_provenance(lineage_kind: String, subject_id: String, owner_id: String) -> void:
	(
		ObserverLog
		. info(
			"main",
			(
				"debugger_provenance kind=%s subject_id=%s owner_id=%s"
				% [
					lineage_kind,
					subject_id,
					owner_id,
				]
			),
		)
	)
	_session.request_debugger_lineage(lineage_kind, subject_id, owner_id)


func _on_credentials_apply(inspection_token: String, debug_token: String) -> void:
	var ok := bool(_session.configure_credentials(inspection_token, debug_token))
	_ui.note_credentials_result(ok, "" if ok else "invalid_credential")
	ObserverLog.debug("acceptance", "credentials_applied ok=%s" % ok)
	if ok:
		_multiscale_lanes.clear()
		_multiscale_request_key = ""
		_refresh_multiscale(false)
	if ok and not _session._opened:
		_session.retry_start()


func _on_credentials_forget() -> void:
	_session.forget_credentials()
	_ui.note_credentials_result(true, "")
	_multiscale_lanes.clear()
	_multiscale_request_key = ""
	_multiscale_claims = false
	_multiscale_institution_owner = ""
	_ui.set_multiscale_claims(false)
	_ui.set_multiscale_institution_owner("")
	_refresh_multiscale(false)


func _on_v4_scope_changed(
	run_id: String, tick: int, through_sequence: Variant, _generation: int
) -> void:
	_v4_panel.apply_scope(run_id, tick, through_sequence)


func _on_v4_credentials_changed(_inspection_present: bool, _debug_present: bool) -> void:
	_history_plan_dirty = true
	_history_markers_tick = -1
	_v4_panel.set_credentials(Origin.resolve(), _session.inspection_token())
	if _economy_source != null:
		_economy_source.set_credentials(_debug_present)
	if _culture_source != null:
		_culture_source.set_credentials(
			_session._token_for("debug") != "", _session._token_for("inspection") != ""
		)
		_culture_source.clear("credential_changed")
		_world.clear_culture_knowledge_layout()
		if _culture_enabled:
			_request_culture("boundaries")
	if _comparison_panel != null:
		_comparison_panel.set_credentials(
			_session._token_for("debug") != "",
			_session._token_for("inspection") != "",
		)


func _on_credentials_error(reason_code: String) -> void:
	_ui.note_credentials_result(false, reason_code)


func _agent_id_for_entity(entity_id: String) -> String:
	if _session.world == null:
		return ""
	for agent in _session.world.agents:
		if str(agent.entity_id) == entity_id and agent.agent_id != null:
			return str(agent.agent_id)
	return ""


func _on_population_toggled(enabled: bool) -> void:
	ObserverLog.debug(
		"acceptance", "main_population_toggled enabled=%s opened=%s" % [enabled, _session._opened]
	)
	_ui.set_generational_panel_visible(enabled)
	_session.set_demographics_enabled(enabled)
	_session.set_civilization_layer_enabled("locations", enabled)
	if enabled:
		_session.set_generation_markers_enabled(_ui.is_generational_overlay_enabled("generation"))


func _on_demographic_section(section: String) -> void:
	_session.choose_demographic_section(section)


func _on_demographic_load_more() -> void:
	_session.load_more_demographics()
	_session.load_more_demographic_section()
	_session.load_more_generation_markers()


func _on_civilization_layer_toggled(layer_id: String, enabled: bool) -> void:
	_session.set_civilization_layer_enabled(layer_id, enabled)
	ObserverLog.debug("acceptance", "civilization_toggle layer=%s enabled=%s" % [layer_id, enabled])


func _on_civilization_layer_changed(layer_id: String, state: Dictionary) -> void:
	_ui.apply_civilization_layer(layer_id, state)
	_world.apply_civilization_layer(layer_id, state)


func _on_civilization_bundle(cursor: Dictionary, states: Dictionary) -> void:
	_world.apply_civilization_bundle(cursor, states)


func _on_civilization_markers(state: Dictionary) -> void:
	_ui.apply_civilization_timeline_markers(state)


func _on_civilization_catalogue(state: Dictionary) -> void:
	_ui.apply_civilization_timeline_catalogue(state)
	if (
		_session.recorded_boundaries_only
		and (str(state.get("status", "")) != "available" or state.get("boundaries", []).is_empty())
	):
		_session.set_recorded_boundaries_only(false)


func _on_civilization_playback_bundle(
	frame: Variant, cursor: Dictionary, states: Dictionary
) -> void:
	_world.replace_sought_frame(frame, null, true)
	_world.apply_civilization_bundle(cursor, states)
	for layer_id in states.keys():
		_ui.apply_civilization_layer(str(layer_id), states[layer_id])
	var snapshot: Dictionary = _session.playback_snapshot()
	_ui.note_civilization_timeline_tick(int(frame.world.tick), _session.transport.live_tick)
	(
		_ui
		. note_civilization_playback_state(
			int(frame.world.tick),
			int(snapshot.get("desired_tick", -1)),
			int(snapshot.get("skipped", 0)),
		)
	)
	_on_frame_for_follow(frame, null, true)
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"civilization_playback_bundle tick=%s layers=%s"
				% [
					str(frame.world.tick),
					states.size(),
				]
			),
		)
	)


func _on_civilization_frame_sought(_frame: Variant, _event: Variant, _forward: bool) -> void:
	_world.clear_civilization_layers()
	_ui.note_civilization_timeline_tick(_session.transport.tick, _session.transport.live_tick)
	_refresh_civilization_timeline_context()
	_ui.refresh_civilization_timeline()


func _on_civilization_mode(layer_id: String, mode: String, owner_id: String) -> void:
	if mode == "subjective" and owner_id.is_empty():
		_ui.show_status("restricted", "Selected owner required")
		return
	_session.set_civilization_layer_mode(layer_id, mode, owner_id)


func _on_civilization_owner(owner_id: String) -> void:
	_session.set_civilization_owner(owner_id)
	_ui.set_civilization_owner(owner_id)
	_refresh_civilization_timeline_context()
	_ui.refresh_civilization_timeline()


func _on_civilization_filters(layer_id: String, filters: Dictionary) -> void:
	_session.set_civilization_filters(layer_id, filters)


func _on_civilization_load_more(layer_id: String) -> void:
	_session.load_more_civilization(layer_id)


func _on_civilization_restart(layer_id: String) -> void:
	_session.restart_civilization_layer(layer_id)


func _on_civilization_layer_cleared(layer_id: String, reason_code: String) -> void:
	if _world.has_method("clear_civilization_layer"):
		_world.clear_civilization_layer(layer_id)
	ObserverLog.debug(
		"acceptance", "civilization_layer_cleared layer=%s reason=%s" % [layer_id, reason_code]
	)


func _on_civilization_credentials_help() -> void:
	_ui.focus_credentials()


func _on_civilization_timeline_seek(tick: int) -> void:
	_session.seek_tick(tick)


func _on_civilization_marker_window(
	from_tick: int,
	to_tick: int,
	evidence_class: String,
	owner_id: String,
	layer: String,
) -> void:
	_session.request_civilization_markers(from_tick, to_tick, evidence_class, owner_id, layer)


func _on_civilization_marker_load_more(
	from_tick: int,
	to_tick: int,
	evidence_class: String,
	owner_id: String,
	layer: String,
) -> void:
	_session.load_more_civilization_markers(from_tick, to_tick, evidence_class, owner_id, layer)


func _on_civilization_catalogue_requested(evidence_class: String, owner_id: String) -> void:
	_session.request_civilization_catalogue(evidence_class, owner_id)


func _on_civilization_catalogue_load_more(evidence_class: String, owner_id: String) -> void:
	_session.load_more_civilization_catalogue(evidence_class, owner_id)


func _on_civilization_recorded_mode(enabled: bool) -> void:
	var active: bool = _session.set_recorded_boundaries_only(enabled)
	if enabled and not active:
		_ui.show_status("recorded_unavailable", "Recorded boundaries unavailable")


func _refresh_civilization_timeline_context() -> void:
	(
		_ui
		. set_civilization_timeline_context(
			_session.run_id,
			_ui.selected_civilization_owner(),
			_session.has_debug_credential(),
			_session.has_inspection_credential(),
		)
	)


func _on_generational_updated() -> void:
	var source: Variant = _session.generational
	var model: Variant = source.model_view
	_ui.apply_demographics(model)
	var kinds: Array = []
	for candidate in ["generation", "cohort", "age_stage"]:
		if _ui.is_generational_overlay_enabled(candidate):
			kinds.append(candidate)
	_world.apply_demographics(model, kinds)
	_ui.set_generation_markers(source.markers, _session.run_id)
	_ui.set_civilization_population_context(model)
	if source.selected_agent_id != "":
		_ui.apply_demographic_selection(source.selected_row, source.selection_state)
		_ui.show_demographic_inspector(source.selected_row)
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"generational_rendered demographics=%s care=%s links=%s markers=%s"
				% [
					model != null,
					_world.generational_care_count(),
					_world.generational_link_count(),
					source.markers.size(),
				]
			),
		)
	)


func _on_lineage_updated() -> void:
	var data: Dictionary = (
		_session.private_lineage.genealogy
		if _active_lineage_tab == "genealogy"
		else _session.private_lineage.participants
	)
	_ui.apply_lineage_panel(_active_lineage_tab, data)
	_apply_lineage_links()


var _active_lineage_tab := "genealogy"
var _active_lineage_ui_tab := "parents"
var _selected_agent_id := ""
var _lineage_history: Array = []


func _lineage_agent_id() -> String:
	if not _selected_agent_id.is_empty():
		return _selected_agent_id
	if not _session.private_lineage.selected_agent_id.is_empty():
		return _session.private_lineage.selected_agent_id
	var from_focus := _agent_id_for_entity(_session.focus_agent_id)
	if not from_focus.is_empty():
		return from_focus
	# Deep links may already carry a logical agent id in focus_agent_id.
	return str(_session.focus_agent_id).strip_edges()


func _on_lineage_tab(tab: String) -> void:
	ObserverLog.debug("acceptance", "lineage_tab_clicked tab=%s" % tab)
	_active_lineage_ui_tab = tab
	var agent_id := _lineage_agent_id()
	if agent_id.is_empty():
		return
	_request_lineage_tab(tab, agent_id)


func _request_lineage_tab(tab: String, agent_id: String) -> void:
	_active_lineage_tab = "genealogy" if tab in ["parents", "children"] else "participants"
	_session.set_lineage_enabled(true)
	_session.set_generational_agent(agent_id)
	if tab == "parents":
		_session.request_genealogy(agent_id, "ancestors")
	elif tab == "children":
		_session.request_genealogy(agent_id, "descendants")
	elif tab == "teachers":
		_session.request_participants(agent_id, "teacher", "subjective", agent_id)
	elif tab == "students":
		_session.request_participants(agent_id, "learner", "subjective", agent_id)
	else:
		_session.request_participants(agent_id, "both", "subjective", agent_id)


func _select_lineage_agent(agent_id: String) -> void:
	_selected_agent_id = agent_id
	_session.select_demographic_agent(agent_id)
	_session.set_generational_agent(agent_id)
	_session.set_lineage_enabled(true)
	_session.set_generational_agent(agent_id)
	var entity_id: String = _world.agent_entity_for(agent_id)
	if entity_id != "":
		_world.focus_agent(entity_id)
		_world.highlight_selected(entity_id)


func _push_lineage_history() -> void:
	var agent_id := _lineage_agent_id()
	if agent_id.is_empty():
		return
	(
		_lineage_history
		. append(
			{
				"run_id": _session.run_id,
				"agent_id": agent_id,
				"tab": _active_lineage_ui_tab,
			}
		)
	)
	while _lineage_history.size() > 20:
		_lineage_history.pop_front()


func _on_lineage_entry(kind: String, native_kind: String, ref_id: String) -> void:
	(
		ObserverLog
		. debug(
			"acceptance",
			"lineage_entry_selected kind=%s native_kind=%s ref=%s" % [kind, native_kind, ref_id],
		)
	)
	if ref_id.is_empty():
		return
	if kind == "content":
		var owner_id := str(_session.private_lineage.participants.get("owner_id", ""))
		_session.set_lineage_enabled(true)
		_session.request_knowledge_root(native_kind, ref_id, "subjective", owner_id)
		return
	_push_lineage_history()
	_select_lineage_agent(ref_id)
	_request_lineage_tab(_active_lineage_ui_tab, ref_id)


func _on_generational_agent(agent_id: String) -> void:
	ObserverLog.debug("acceptance", "panel_agent_selected agent_id=%s" % agent_id)
	_select_lineage_agent(agent_id)


func _on_lineage_back() -> void:
	if not _lineage_history.is_empty():
		var previous: Dictionary = _lineage_history.pop_back()
		if str(previous.get("run_id", "")) == _session.run_id:
			_select_lineage_agent(str(previous.get("agent_id", "")))
			_request_lineage_tab(
				str(previous.get("tab", "parents")), str(previous.get("agent_id", ""))
			)
			return
	_ui.set_generational_agent("")
	_session.set_lineage_enabled(false)


func _apply_lineage_links() -> void:
	var links: Array = []
	if _ui.is_generational_overlay_enabled("kinship"):
		var genealogy: Dictionary = _session.private_lineage.genealogy
		var selected_entity: String = _world.agent_entity_for(_lineage_agent_id())
		if genealogy.get("status", "") == "available" and not selected_entity.is_empty():
			for group in ["parents", "children"]:
				for node in genealogy.get(group, []):
					var entity: String = _world.agent_entity_for(str(node.ref.native_id))
					if entity.is_empty():
						continue
					links.append({"from": entity, "to": selected_entity})
	if (
		_ui.is_generational_overlay_enabled("mentorship_subjective")
		or _ui.is_generational_overlay_enabled("mentorship_analytical")
	):
		var participants: Dictionary = _session.private_lineage.participants
		if participants.get("status", "") == "available":
			for card in participants.get("items", []):
				var teacher: String = _world.agent_entity_for(str(card.teacher_id))
				var learner: String = _world.agent_entity_for(str(card.learner_id))
				if not teacher.is_empty() and not learner.is_empty():
					links.append({"from": teacher, "to": learner})
	_world.apply_generational_links(links)


func _on_research_focus_open() -> void:
	var state: Dictionary = _session.research_focus.state()
	if not bool(state.get("active", false)):
		return
	var kind := str(state.get("kind", ""))
	var view := "overview"
	if kind == "agent":
		view = "agent"
	elif kind == "location":
		view = "migration"
	elif kind == "institution":
		view = "institutions"
	elif kind == "technology":
		view = "technology"
	elif kind == "narrative":
		view = "narratives"
	var options := {
		"native_kind": state.get("native_kind", ""),
		"lineage_family": state.get("family", ""),
		"evidence_class": state.get("evidence_class", ""),
		"identity_owner": state.get("identity_owner", ""),
		"entity_source": state.get("source", ""),
		"lineage_node_key": state.get("node_key", ""),
		"lineage_publication_id":
		state.get("publication_id", "") if str(state.get("source", "")) == "lineage" else "",
		"civilization_publication_id":
		state.get("publication_id", "") if str(state.get("source", "")) == "civilization" else "",
		"civilization_row_id": state.get("civilization_row_id", ""),
	}
	if str(state.get("owner_id", "")) != "":
		options["owner_id"] = state.get("owner_id")
	if kind == "institution":
		options["institution_id"] = state.get("native_id", "")
	elif kind == "narrative":
		options["narrative_id"] = state.get("native_id", "")
	elif kind == "technology":
		options["technology_id"] = state.get("native_id", "")
	elif kind == "location":
		options["location_id"] = state.get("native_id", "")
	var agent_id := str(state.get("native_id", "")) if kind == "agent" else ""
	(
		ResearchUiLink
		. open(
			_session.run_id,
			state.get("captured_tick", state.get("requested_tick", null)),
			"",
			null,
			agent_id,
			view,
			options,
		)
	)


func _on_multiscale_lens(lens: String) -> void:
	if not _navigation.set_lens(lens):
		ObserverLog.debug("main", "multiscale_lens lens=%s code=rejected" % lens)
		return
	_multiscale_transition += 1
	_multiscale_started_msec = Time.get_ticks_msec()
	var moved := _refresh_multiscale(true)
	(
		ObserverLog
		. debug(
			"main",
			"multiscale_lens lens=%s code=%s" % [lens, "framed" if moved else "state_only"],
		)
	)


func _on_multiscale_scope(kind: String, scope_id: String) -> void:
	if kind not in MultiscaleNavigation.LENSES:
		ObserverLog.debug("main", "multiscale_scope code=rejected")
		return
	_navigation.set_lens(kind)
	var world: Variant = _world.displayed_world()
	match kind:
		"agent":
			_navigation.select_entity(scope_id, world)
		"location":
			_navigation.select_location(scope_id, world)
		"settlement":
			_navigation.select_settlement_candidate(scope_id)
		"region":
			var value: Variant = null if scope_id == MultiscaleNavigation.UNASSIGNED else scope_id
			_navigation.select_region(value, world)
		"world":
			_navigation.select_world()
	_multiscale_transition += 1
	_multiscale_started_msec = Time.get_ticks_msec()
	var moved := _refresh_multiscale(true)
	(
		ObserverLog
		. debug(
			"main",
			"multiscale_scope kind=%s code=%s" % [kind, "framed" if moved else "state_only"],
		)
	)


func _on_multiscale_reframe() -> void:
	if not _world.has_method("reframe_current"):
		return
	var applied := bool(_world.reframe_current())
	ObserverLog.debug(
		"main", "multiscale_reframe code=%s" % ("applied" if applied else "unavailable")
	)


func _on_multiscale_world_applied(_world_state: Variant) -> void:
	if _navigation_offline:
		_multiscale_lanes.clear()
		_multiscale_request_key = ""
	_navigation_offline = false
	_navigation_waiting = false
	_refresh_multiscale(false)


func _on_multiscale_frame_sought(_frame: Variant, _event: Variant, _forward: bool) -> void:
	if _navigation_offline:
		_multiscale_lanes.clear()
		_multiscale_request_key = ""
	_navigation_offline = false
	_navigation_waiting = false
	_refresh_multiscale(false)


func _on_multiscale_playback_bundle(
	_frame: Variant, _cursor: Dictionary, _states: Dictionary
) -> void:
	if _navigation_offline:
		_multiscale_lanes.clear()
		_multiscale_request_key = ""
	_navigation_offline = false
	_navigation_waiting = false
	_refresh_multiscale(false)


func _on_multiscale_source_cleared() -> void:
	_navigation_offline = false
	_navigation_waiting = false
	_navigation_scope.clear()
	_settlement_rows = []
	_multiscale_lanes.clear()
	_multiscale_plan = {}
	_multiscale_request_key = ""
	_multiscale_institution_owner = ""
	_navigation.reset_selections()
	_ui.set_multiscale_institution_owner("")
	_refresh_multiscale(false)
	ObserverLog.debug("main", "multiscale_source_cleared")


func _on_multiscale_live_event(_event: Variant) -> void:
	if _navigation_offline or _navigation_waiting:
		return
	_navigation_waiting = true
	_multiscale_lanes.clear()
	_settlement_rows = []
	_multiscale_request_key = ""
	_ui.set_multiscale_waiting(true)
	ObserverLog.debug("main", "multiscale_cursor_pending code=awaiting_full_frame")


func _on_session_focus_changed() -> void:
	var world: Variant = _world.displayed_world()
	if world == null:
		return
	if _session.focus_agent_id != "":
		_navigation.select_entity(_session.focus_agent_id, world)
	elif _session.focus_location_id != "":
		_navigation.select_location(_session.focus_location_id, world)
	_refresh_multiscale(false)


func _on_multiscale_scope_changed(
	run_id: String, tick: int, through_sequence: Variant, generation: int
) -> void:
	var prior := _navigation_scope.duplicate(true)
	_navigation_scope = {
		"run_id": run_id,
		"tick": tick,
		"through_sequence": through_sequence,
		"generation": generation,
	}
	var changed := (
		prior.is_empty()
		or str(prior.get("run_id", "")) != run_id
		or int(prior.get("tick", -1)) != tick
		or str(prior.get("through_sequence", "")) != str(through_sequence)
	)
	if changed:
		_multiscale_lanes.clear()
		_settlement_rows = []
		_multiscale_request_key = ""
		if _multiscale_claims:
			_multiscale_claims = false
			_session.set_multiscale_claims(false)
			_ui.set_multiscale_claims(false)
			ObserverLog.debug("acceptance", "multiscale_claims_restart required=true")
		if through_sequence != null:
			ObserverLog.debug("acceptance", "multiscale_evidence_cleared scope=prefix")
	if _navigation_offline or _navigation_waiting:
		return
	if _world.displayed_world() == null:
		return
	if _session != null:
		_ui.set_institutions_context(run_id, _session._http_epoch, _session._credential_generation)
		_ui.set_institutions_credentials(_session._token_for("debug") != "")
	_ui.set_institutions_world_boundary(tick, through_sequence != null)
	_refresh_multiscale(false)
	if _diplomacy_conflict_enabled:
		_request_diplomacy_conflict()


func _on_multiscale_run_changed(_run_id: String) -> void:
	_navigation.reset_selections()
	_history_model.reset()
	_history_plan_dirty = true
	_history_frag_proof_tick = -1
	_ui.bind_history_model(_history_model)
	_multiscale_lanes.clear()
	_settlement_rows = []
	_multiscale_plan = {}
	_multiscale_request_key = ""
	_multiscale_institution_owner = ""
	_ui.set_multiscale_institution_owner("")
	_refresh_multiscale(false)
	ObserverLog.debug("main", "multiscale_run_reset")


func _on_history_changed() -> void:
	var snapshot: Dictionary = _session.history_snapshot()
	if snapshot.is_empty():
		return
	var head := int(snapshot.get("head", -1))
	var head_state := str(snapshot.get("head_state", "unavailable"))
	if head_state == "available" and head >= 0:
		var applied: Dictionary = _history_model.set_head(head)
		if bool(applied.get("ok", false)) and bool(applied.get("changed", false)):
			_history_plan_dirty = true
			_history_markers_tick = -1
			_session.request_history_markers_first()
	var marker_state := str(snapshot.get("marker_state", "off"))
	if marker_state in ["available", "partial"]:
		(
			_history_model
			. apply_marker_page(
				snapshot.get("marker_rows", []),
				snapshot.get("marker_next", null),
				marker_state,
				str(snapshot.get("marker_reason", "")),
			)
		)
	elif marker_state == "unavailable":
		_history_model.set_marker_error(str(snapshot.get("marker_reason", "unavailable")))
	_ui.bind_history_model(_history_model)
	_set_history_status(snapshot)
	_ui.apply_history_runtime(_session.history_runtime_snapshot())


func _set_history_status(snapshot: Dictionary) -> void:
	var head_state := str(snapshot.get("head_state", "unavailable"))
	if head_state == "loading":
		_ui.set_history_status("Loading pinned range")
		return
	if head_state != "available":
		_ui.set_history_status(
			"Range unavailable (%s)" % str(snapshot.get("head_reason", "unavailable"))
		)
		return
	var marker_state := str(snapshot.get("marker_state", "off"))
	if marker_state == "loading":
		_ui.set_history_status("Loading admitted generations")
	elif marker_state == "unavailable":
		_ui.set_history_status(
			(
				"Generation markers unavailable (%s)"
				% str(snapshot.get("marker_reason", "unavailable"))
			)
		)


func _on_history_range() -> void:
	_history_model.reset()
	_history_plan_dirty = true
	_ui.bind_history_model(_history_model)
	_session.request_history_head()
	ObserverLog.debug("main", "history_range_requested")


func _history_descriptors(plan: Dictionary) -> Array:
	var tick := int(plan.get("tick", -1))
	if tick < 0:
		return []
	var run_id: String = _session.run_id
	var head := int(_session.history_snapshot().get("head", -1))
	var debug: bool = _session.has_debug_credential()
	var inspection: bool = _session.has_inspection_credential()
	var descriptors: Array = []
	if inspection:
		(
			descriptors
			. append(
				{
					"lane": "infrastructure",
					"kind": "objective_infrastructure",
					"path":
					"/v1/simulations/%s/observer/representations/OBJECTIVE/infrastructure" % run_id,
					"query": {"tick": tick},
					"capability": "inspection",
					"evidence_class": "OBJECTIVE",
					"scope_key": "infrastructure:%d" % tick,
					"expected":
					{
						"run_id": run_id,
						"tick": tick,
						"through_sequence": null,
					},
				}
			)
		)
		(
			descriptors
			. append(
				{
					"lane": "migration",
					"kind": "civilization_overlay",
					"path": "/v1/simulations/%s/observer/civilization/overlays" % run_id,
					"query": {"tick": tick, "evidence_class": "OBJECTIVE", "layer": "migration"},
					"capability": "inspection",
					"evidence_class": "OBJECTIVE",
					"scope_key": "migration:%d" % tick,
					"cursor_param": "cursor",
					"expected": {"tick": tick, "layer": "migration"},
				}
			)
		)
		_append_marker_descriptor(descriptors, tick, head, run_id)
	if debug:
		for layer in ["settlements", "institutions", "technology"]:
			(
				descriptors
				. append(
					{
						"lane": layer,
						"kind": "civilization_overlay",
						"path": "/v1/simulations/%s/observer/civilization/overlays" % run_id,
						"query": {"tick": tick, "evidence_class": "ANALYTICAL", "layer": layer},
						"capability": "debug",
						"evidence_class": "ANALYTICAL",
						"scope_key": "%s:%d" % [layer, tick],
						"cursor_param": "cursor",
						"expected": {"tick": tick, "layer": layer},
					}
				)
			)
		(
			descriptors
			. append(
				{
					"lane": "organizations",
					"kind": "organization_first_observed",
					"path": "/v1/simulations/%s/organizations/historical-lineage" % run_id,
					"query": {"as_of": tick, "first_seen_boundary": tick},
					"capability": "debug",
					"evidence_class": "ANALYTICAL",
					"scope_key": "organizations:%d" % tick,
					"expected": {"as_of": tick, "first_seen_boundary": tick},
				}
			)
		)
		if _history_owner != "":
			(
				descriptors
				. append(
					{
						"lane": "institutions_owner",
						"kind": "civilization_markers",
						"path": "/v1/simulations/%s/observer/civilization/markers" % run_id,
						"query":
						{
							"from_tick": tick,
							"to_tick": tick + 1,
							"evidence_class": "SUBJECTIVE",
							"owner_id": _history_owner,
							"layer": "institutions",
						},
						"capability": "debug",
						"evidence_class": "SUBJECTIVE",
						"scope_key": "institutions_owner:%d:%s" % [tick, _history_owner],
						"expected":
						{
							"run_id": run_id,
							"boundary": tick,
							"marker_type": "institution_transition",
							"owner_id": _history_owner,
						},
					}
				)
			)
		if tick >= 32 and _multiscale_v4_supported:
			var window_index := int(tick / 32) - 1
			(
				descriptors
				. append(
					{
						"lane": "trade",
						"kind": "trade_window",
						"path":
						"/v1/simulations/%s/observer/representations/ANALYTICAL/trade" % run_id,
						"query": {"tick": head, "window_index": window_index},
						"capability": "debug",
						"evidence_class": "ANALYTICAL",
						"window_index": window_index,
						"scope_key": "trade:%d:%d" % [head, window_index],
						"window": {"window_index": window_index, "publication_boundary": head},
						"expected": {"family": "trade", "tick": head, "through_sequence": null},
					}
				)
			)
		if tick >= 64 and _history_snapshot.length() == 64:
			var target_start := int(tick / 32) * 32 - 32
			var window_scope := (
				"fragmentation_windows:%d:%s" % [tick, _history_snapshot.substr(0, 8)]
			)
			(
				descriptors
				. append(
					{
						"lane": "fragmentation_windows",
						"kind": "fragmentation_windows",
						"path": "/v1/simulations/%s/civilization-analytics/windows" % run_id,
						"query":
						{
							"snapshot": _history_snapshot,
							"through_tick": tick,
							"limit": 50,
						},
						"capability": "debug",
						"evidence_class": "ANALYTICAL",
						"scope_key": window_scope,
						"window": {"target_window_start": target_start, "boundary": tick},
						"page_rows": 50,
						"max_pages": 64,
						"cursor_param": "cursor",
						"expected":
						{
							"run_id": run_id,
							"snapshot_digest": _history_snapshot,
							"target_window_start": target_start,
							"min_window_start": target_start - 32,
							"boundary": tick,
						},
					}
				)
			)
			var windows_state: Dictionary = _session.history_lane_snapshot().get(
				"fragmentation_windows", {}
			)
			var proof := HistoryMapModels.fragmentation_window_proof(
				windows_state.get("rows", []), target_start, tick
			)
			if bool(proof.get("ok", false)):
				(
					descriptors
					. append(
						{
							"lane": "fragmentation",
							"kind": "fragmentation_transitions",
							"path":
							"/v1/simulations/%s/civilization-analytics/transitions" % run_id,
							"query":
							{
								"snapshot": _history_snapshot,
								"through_tick": tick,
								"target_window_start": target_start,
							},
							"capability": "debug",
							"evidence_class": "ANALYTICAL",
							"scope_key":
							"fragmentation:%d:%s" % [tick, _history_snapshot.substr(0, 8)],
							"window":
							{
								"target_window_start": target_start,
								"source_window_start": target_start - 32,
								"proof": proof,
							},
							"expected":
							{
								"snapshot_digest": _history_snapshot,
								"target_window_start": target_start,
								"source_window_start": target_start - 32,
							},
						}
					)
				)
	return descriptors


func _append_marker_descriptor(descriptors: Array, tick: int, head: int, run_id: String) -> void:
	if (
		not _session.has_inspection_credential()
		or not _history_model.has_head()
		or _history_marker_categories.is_empty()
	):
		return
	var block_start := int(tick / 32) * 32
	var block_end := block_start + 31
	var period: Dictionary = _history_model.selected_period
	var range_start := maxi(block_start, int(period.get("start", block_start)))
	var range_end := mini(mini(block_end, head), int(period.get("end", block_end)))
	var from_event := maxi(0, range_start - 1)
	var to_event := mini(mini(head - 1, range_end - 1), from_event + 31)
	(
		ObserverLog
		. debug(
			"history",
			(
				"marker_window tick=%d from=%d to=%d period_kind=%s categories=%s"
				% [
					tick,
					from_event,
					to_event,
					str(period.get("kind", "default")),
					",".join(_history_marker_categories),
				]
			),
		)
	)
	if from_event > to_event:
		return
	var marker_query := HistoryMapModels.marker_query(
		from_event, to_event, _history_marker_cursor, 50
	)
	(
		descriptors
		. append(
			{
				"lane": "markers",
				"kind": "marker_window",
				"path": "/v1/simulations/%s/observer/events" % run_id,
				"query": marker_query,
				"capability": "inspection",
				"evidence_class": "OBJECTIVE",
				"scope_key":
				(
					"markers:%d:%d:%s:%s"
					% [
						from_event,
						to_event,
						_history_marker_cursor,
						",".join(_history_marker_categories),
					]
				),
				"enabled_categories": ["population", "environment", "infrastructure", "movement"],
				"page_rows": 50,
				"single_page": true,
				"cursor_param": "scan",
				"expected":
				{
					"run_id": run_id,
					"from_tick": from_event,
					"to_tick": to_event,
					"limit": 50,
				},
			}
		)
	)


func _on_history_owner(owner_id: String) -> void:
	_history_owner = owner_id.strip_edges()
	if not _history_plan.is_empty() and _session.is_history_mode():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_marker_categories(categories: Array) -> void:
	_history_marker_categories = categories.duplicate()
	if _history_marker_categories.is_empty():
		_history_markers_disabled = true
		_ui.apply_history_markers([], {"status": "off"})
		if not _history_plan.is_empty() and _session.is_history_mode():
			_session.request_history_read_plan(_history_descriptors(_history_plan))
		return
	if _history_markers_disabled:
		_history_markers_disabled = false
		_history_marker_cursor = ""
		_history_marker_previous = []
		if not _history_plan.is_empty() and _session.is_history_mode():
			_session.request_history_read_plan(_history_descriptors(_history_plan))
		return
	# Filtering an already-read page must not issue another network read.
	(
		_ui
		. apply_history_markers(
			_session.history_lane_snapshot().get("markers", {}).get("rows", []),
			_session.history_lane_snapshot().get("markers", {}),
		)
	)


func _on_history_marker_first() -> void:
	_history_marker_cursor = ""
	_history_marker_previous = []
	if not _history_plan.is_empty() and _session.is_history_mode():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_marker_previous() -> void:
	if _history_marker_previous.is_empty():
		return
	_history_marker_cursor = str(_history_marker_previous.pop_back())
	if not _history_plan.is_empty() and _session.is_history_mode():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_marker_next() -> void:
	var state: Dictionary = _session.history_lane_snapshot().get("markers", {})
	var next_cursor: Variant = state.get("next_cursor", state.get("next_after_key", null))
	if next_cursor == null or str(next_cursor) == "":
		return
	if _history_marker_previous.size() >= 16:
		_history_marker_previous.pop_front()
	_history_marker_previous.append(_history_marker_cursor)
	_history_marker_cursor = str(next_cursor)
	if not _history_plan.is_empty() and _session.is_history_mode():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_lane_changed(lane: String, state: Dictionary) -> void:
	if lane == "markers":
		var rows: Array = state.get("rows", [])
		_ui.apply_history_markers(rows, state)
	if lane == "fragmentation_windows":
		var status := str(state.get("status", "off"))
		if status in ["available", "partial", "empty", "unavailable"]:
			var tick := int(_history_plan.get("tick", -1))
			if tick >= 0 and _history_frag_proof_tick != tick:
				_history_frag_proof_tick = tick
				call_deferred("_request_history_plan_now")
	_refresh_history_render()


func _request_history_plan_now() -> void:
	if _session.is_history_mode() and not _history_plan.is_empty():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_layers_changed(layers: Array) -> void:
	_history_layers = layers.duplicate()
	_refresh_history_render()


func _on_history_pin() -> void:
	if bool(_history_plan.get("ok", false)):
		_history_pin = HistoryMapPlan.occupancy_snapshot(_history_plan)
		_refresh_history_render()


func _on_history_unpin() -> void:
	_history_pin = {}
	_refresh_history_render()


func _refresh_history_render() -> void:
	if _history_plan.is_empty() or not _session.is_history_mode():
		_world.clear_history_map()
		return
	var lanes := _history_render_lanes(_session.history_lane_snapshot())
	var model: Dictionary = (
		HistoryMapPlan
		. build_render(
			_history_plan,
			lanes,
			_history_layers,
			_history_pin,
		)
	)
	_world.apply_history_map(model)
	_ui.apply_history_render(model)
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"history_render tick=%s glyphs=%s links=%s unplaced=%s"
				% [
					int(model.get("tick", -1)),
					int(model.get("drawn_glyphs", 0)),
					int(model.get("drawn_links", 0)),
					int(model.get("total_unplaced", 0)),
				]
			),
		)
	)
	(
		ObserverLog
		. debug(
			"acceptance",
			"history_exact %s" % _history_summary(model, lanes),
		)
	)


func _history_render_lanes(lanes: Dictionary) -> Dictionary:
	## Fragmentation is admitted only after both closing windows prove matched
	## and complete. Until then the lane stays visibly partial rather than off.
	var result := lanes.duplicate(true)
	var tick := int(_history_plan.get("tick", -1))
	if _history_snapshot.length() != 64 or tick < 64:
		return result
	var target_start := int(tick / 32) * 32 - 32
	var windows_state: Dictionary = result.get("fragmentation_windows", {})
	var proof := HistoryMapModels.fragmentation_window_proof(
		windows_state.get("rows", []), target_start, tick
	)
	if bool(proof.get("ok", false)):
		return result
	var current: Dictionary = result.get("fragmentation", {})
	if str(current.get("status", "off")) in ["available", "partial", "loading"]:
		return result
	result["fragmentation"] = {
		"lane": "fragmentation",
		"status": "partial",
		"reason_code": str(proof.get("reason_code", "partial")),
		"rows": [],
		"retained": 0,
		"truncated": false,
		"evidence_class": "ANALYTICAL",
	}
	return result


func _history_summary(model: Dictionary, lanes: Dictionary) -> String:
	## Camera-independent, bounded summary of the exact drawn historical state.
	## It carries counts and proved retained rows, never a raw frame or label.
	var population: Array[String] = []
	for glyph in model.get("glyphs", []):
		if str(glyph.get("kind", "")) != "population":
			continue
		(
			population
			. append(
				(
					"%s=%d"
					% [
						str(glyph.get("location_id", "")),
						int(glyph.get("count", 0)),
					]
				)
			)
		)
	population.sort()
	var links: Array[String] = []
	for link in model.get("links", []):
		if str(link.get("kind", "")) != "migration":
			continue
		(
			links
			. append(
				(
					"%s>%s=%d:%s"
					% [
						str(link.get("origin_id", "")),
						str(link.get("destination_id", "")),
						int(link.get("count", 0)),
						str(link.get("phase", "")),
					]
				)
			)
		)
	links.sort()
	var lane_parts: Array[String] = []
	var migration_rows: Array[String] = []
	var lane_counts: Dictionary = model.get("lane_counts", {})
	for lane in lane_counts.keys():
		var state: Dictionary = lane_counts[lane]
		(
			lane_parts
			. append(
				(
					"%s=%s:%d:%s"
					% [
						str(lane),
						str(state.get("status", "off")),
						int(state.get("retained", 0)),
						str(state.get("reason_code", "")),
					]
				)
			)
		)
	for lane in lanes.keys():
		var state: Dictionary = lanes[lane]
		var status := str(state.get("status", "off"))
		if str(lane) != "migration" or status not in ["available", "partial"]:
			continue
		for row in state.get("rows", []):
			var arrived: Variant = row.get("arrived_tick", null)
			(
				migration_rows
				. append(
					(
						"%s>%s=%d@%s"
						% [
							str(row.get("origin_location_id", "")),
							str(row.get("destination_location_id", "")),
							int(row.get("arrival_count", 0)),
							"-" if arrived == null else str(int(arrived)),
						]
					)
				)
			)
	lane_parts.sort()
	migration_rows.sort()
	return (
		"tick=%d population=%s migration_links=%s migration_rows=%s lanes=%s"
		% [
			int(model.get("tick", -1)),
			",".join(population),
			",".join(links),
			",".join(migration_rows),
			",".join(lane_parts),
		]
	)


func _on_history_snapshot(value: String) -> void:
	var trimmed := value.strip_edges().to_lower()
	if trimmed != "" and (trimmed.length() != 64 or not trimmed.is_valid_hex_number()):
		_ui.set_history_status("Snapshot digest must be 64 lowercase hex characters")
		return
	_history_snapshot = trimmed
	_history_frag_proof_tick = -1
	if not _history_plan.is_empty() and _session.is_history_mode():
		_session.request_history_read_plan(_history_descriptors(_history_plan))


func _on_history_tick_seek(tick: int) -> void:
	if not _history_model.in_range(tick):
		ObserverLog.debug("main", "history_tick_rejected code=out_of_range")
		_ui.set_history_status("Tick outside the pinned range")
		return
	_session.seek_history_tick(tick)


func _on_history_scrub(tick: int) -> void:
	if not _history_model.in_range(tick):
		return
	_session.queue_history_tick(tick, false)


func _on_history_entry() -> void:
	_session.enter_history()


func _on_history_exit() -> void:
	_session.exit_history(false)


func _on_history_refresh() -> void:
	_session.refresh_history_range()


func _on_history_mode_changed(active: bool) -> void:
	if not active:
		_history_model.reset()
		_history_plan = {}
		_history_plan_dirty = true
		_history_markers_tick = -1
		_history_frag_proof_tick = -1
		_history_pin = {}
		_world.clear_history_map()
		_ui.bind_history_model(_history_model)
		_ui.apply_history_runtime(_session.history_runtime_snapshot())
		call_deferred("_refresh_multiscale", false)
		if _diplomacy_conflict_enabled:
			_session.set_diplomacy_conflict_enabled(true)
			call_deferred("_request_diplomacy_conflict")
		return
	# History owns the accepted frame; legacy automatic sidecar lanes stop
	# fetching until the researcher returns to live playback.
	_multiscale_lanes.clear()
	_multiscale_request_key = ""
	_history_frag_proof_tick = -1
	_session.set_diplomacy_conflict_enabled(false)
	_world.clear_diplomacy_conflict_layout()
	_ui.clear_diplomacy_conflict()


func _on_history_state_changed(state: Dictionary) -> void:
	var displayed := int(state.get("displayed_tick", -1))
	var reason := str(state.get("reason_code", ""))
	if (
		str(state.get("state", "")) == "unavailable"
		and reason in ["credentials_missing", "credential_replaced"]
	):
		_history_model.reset()
		_history_plan = {}
		_history_plan_dirty = true
		_history_markers_tick = -1
		_history_frag_proof_tick = -1
		_history_pin = {}
	if displayed >= 0 and str(state.get("state", "")) == "ready":
		_history_model.note_landed_tick(displayed)
		var world: Variant = _session.world
		if (
			world != null
			and (_history_plan_dirty or int(_history_plan.get("tick", -1)) != displayed)
		):
			_history_plan = HistoryMapPlan.from_frame(world)
			_history_plan_dirty = false
			_history_frag_proof_tick = -1
			if bool(_history_plan.get("ok", false)):
				var scope := {
					"tick": int(_history_plan.get("tick", -1)),
					"window_index": -1,
				}
				_session.set_history_read_scope(scope)
				_session.request_history_read_plan(_history_descriptors(_history_plan))
		if world != null:
			_refresh_history_render()
	_ui.bind_history_model(_history_model)
	_ui.apply_history_runtime(state)
	if (
		displayed >= 0
		and str(state.get("state", "")) == "ready"
		and displayed != _history_markers_tick
	):
		_history_markers_tick = displayed
		if str(_session.history_snapshot().get("marker_state", "off")) in ["off", "unavailable"]:
			# A seek cancels in-flight head-scoped reads; re-request the admitted
			# generation page once the accepted frame is settled.
			_session.request_history_markers_first()
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"history_seek_state requested=%s displayed=%s status=%s"
				% [
					int(state.get("requested_tick", -1)),
					int(state.get("displayed_tick", -1)),
					str(state.get("state", "off")),
				]
			),
		)
	)
	if not _history_plan.is_empty():
		_ui.apply_history_plan(_history_plan)


func _on_history_generation_seek(index: int) -> void:
	var selected: Dictionary = _history_model.select_generation(index)
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"history_generation_seek index=%d ok=%s tick=%s reason=%s"
				% [
					index,
					bool(selected.get("ok", false)),
					int(selected.get("tick", -1)),
					str(selected.get("reason", "")),
				]
			),
		)
	)
	if not bool(selected.get("ok", false)):
		_ui.set_history_status("Select a loaded admitted generation")
		return
	_ui.bind_history_model(_history_model)
	_session.seek_history_tick(int(selected.get("tick", 0)))


func _on_history_generation_first() -> void:
	_session.request_history_markers_first()


func _on_history_generation_next() -> void:
	_session.request_history_markers_next()


func _on_history_generation_previous() -> void:
	_session.request_history_markers_previous()


func _on_history_period_add(label: String, start: int, finish: int) -> void:
	var result: Dictionary = _history_model.add_named_period(label, start, finish)
	if not bool(result.get("ok", false)):
		_ui.set_history_status("Period rejected (%s)" % str(result.get("reason", "invalid")))
		return
	var period: Dictionary = result.get("period", {})
	_history_model.select_named_period(str(period.get("label", "")))
	_ui.bind_history_model(_history_model)


func _on_history_period_rename(from_label: String, to_label: String) -> void:
	var result: Dictionary = _history_model.rename_named_period(from_label, to_label)
	if not bool(result.get("ok", false)):
		_ui.set_history_status("Period rename rejected (%s)" % str(result.get("reason", "invalid")))
		return
	_ui.bind_history_model(_history_model)


func _on_history_period_remove(label: String) -> void:
	var result: Dictionary = _history_model.remove_named_period(label)
	if not bool(result.get("ok", false)):
		_ui.set_history_status(
			"Period removal rejected (%s)" % str(result.get("reason", "invalid"))
		)
		return
	_ui.bind_history_model(_history_model)


func _refresh_multiscale(move_camera: bool) -> bool:
	var world: Variant = _world.displayed_world()
	var resolved: Dictionary = _navigation.resolve(world, _settlement_rows)
	_resolved_scope = resolved
	_ui.set_multiscale_available(world != null, "" if world != null else "missing_world")
	_ui.set_multiscale_state(resolved)
	_ui.set_multiscale_waiting(_navigation_waiting)
	_world.set_navigation_lens(_navigation.lens)
	var summary: Dictionary = MultiscaleModels.summarize_frame(world, _navigation.lens, resolved)
	var claims_visible := (
		_multiscale_claims
		and not _navigation_offline
		and _navigation_scope.get("through_sequence", null) == null
	)
	_multiscale_plan = (
		MultiscalePlan
		. build(
			resolved,
			world,
			_multiscale_lanes,
			summary,
			claims_visible,
		)
	)
	_world.apply_multiscale_plan(_multiscale_plan)
	_ui.set_multiscale_plan(_multiscale_plan)
	if _multiscale_transition != _multiscale_logged:
		_multiscale_logged = _multiscale_transition
		call_deferred("_log_multiscale_rendered")
	_request_multiscale_evidence(move_camera)
	if not move_camera or not _camera_scope_ready(resolved):
		return false
	return bool(_world.apply_scope_camera(_navigation.lens, resolved, true))


func _request_multiscale_evidence(immediate: bool) -> void:
	if _navigation_offline or _navigation_waiting:
		return
	if _session.is_history_mode():
		# History has its own isolated sidecar slot. Do not duplicate legacy
		# multiscale reads while it owns the accepted frame.
		return
	var world: Variant = _world.displayed_world()
	if world == null:
		return
	var resolved: Dictionary = _resolved_scope
	var anchors: Dictionary = resolved.get("anchors", {})
	if not _camera_scope_ready(resolved):
		return
	var tick := int(world.tick)
	var through: Variant = null
	if (
		not _navigation_scope.is_empty()
		and str(_navigation_scope.get("run_id", "")) == _session.run_id
	):
		tick = int(_navigation_scope.get("tick", tick))
		through = _navigation_scope.get("through_sequence", null)
	var key := (
		"%s|%s|%s|%s|%s"
		% [
			_session.run_id,
			tick,
			str(through),
			_navigation.lens,
			str(resolved.get("scope_id", "")),
		]
	)
	if key == _multiscale_request_key and not immediate:
		return
	_multiscale_request_key = key
	var intent := {
		"tick": tick,
		"through_sequence": through,
		"lens": _navigation.lens,
		"scope": resolved,
		"institution_owner_id": _multiscale_institution_owner,
		"world": world,
	}
	var paused := bool(_session.transport.paused)
	_session.request_multiscale(intent, immediate or paused)
	(
		ObserverLog
		. debug(
			"main",
			(
				"multiscale_request lens=%s code=%s"
				% [_navigation.lens, "immediate" if (immediate or paused) else "coalesced"]
			),
		)
	)


func _on_multiscale_lane(lane: String, state: Dictionary) -> void:
	_multiscale_lanes[lane] = state.duplicate(true)
	if lane == "settlements":
		var rows: Array = []
		for row in state.get("rows", []):
			if str(row.get("location_id", "")) != "" and str(row.get("candidate_id", "")) != "":
				rows.append(row)
		_settlement_rows = rows
	_refresh_multiscale(false)
	(
		ObserverLog
		. debug(
			"main",
			(
				"multiscale_lane lane=%s status=%s rows=%s"
				% [lane, str(state.get("status", "")), int(state.get("row_count", 0))]
			),
		)
	)
	if str(state.get("status", "")) == "unavailable":
		(
			ObserverLog
			. debug(
				"acceptance",
				"lane_unavailable lane=%s reason=%s" % [lane, str(state.get("reason_code", ""))],
			)
		)


func _on_multiscale_research(enabled: bool) -> void:
	_multiscale_research = enabled
	_session.set_multiscale_research(enabled)
	_multiscale_lanes.clear()
	_multiscale_request_key = ""
	_refresh_multiscale(true)
	ObserverLog.debug("main", "multiscale_research enabled=%s" % enabled)


func _on_multiscale_claims(enabled: bool) -> void:
	if enabled and _navigation_scope.get("through_sequence", null) != null:
		_multiscale_claims = false
		_session.set_multiscale_claims(false)
		_ui.set_multiscale_claims(false)
		ObserverLog.debug("acceptance", "multiscale_claims_restart required=true code=prefix")
		return
	_multiscale_claims = enabled
	_session.set_multiscale_claims(enabled)
	_multiscale_request_key = ""
	_refresh_multiscale(true)
	ObserverLog.debug("main", "multiscale_claims enabled=%s" % enabled)


func _on_multiscale_retry() -> void:
	_session.retry_multiscale()
	_multiscale_request_key = ""
	_refresh_multiscale(true)
	ObserverLog.debug("main", "multiscale_retry code=requested")


func _on_multiscale_institution_owner(owner_id: String) -> void:
	_multiscale_institution_owner = owner_id.strip_edges()
	_multiscale_request_key = ""
	_refresh_multiscale(true)
	(
		ObserverLog
		. debug(
			"main",
			(
				"multiscale_institution_owner mode=%s"
				% ("selected" if _multiscale_institution_owner != "" else "analytical")
			),
		)
	)


func _on_multiscale_row(kind: String, row_id: String, tick: int, sequence: int) -> void:
	if kind == "event":
		if tick >= 0 and sequence >= 0:
			_on_event_seek(tick, sequence)
		return
	if kind in ["agent", "location", "settlement", "region"]:
		_on_multiscale_scope(kind, row_id)


func _on_multiscale_glyph(kind: String, row_id: String) -> void:
	if kind in ["agent", "location", "settlement", "region"]:
		_on_multiscale_scope(kind, row_id)


func _log_multiscale_rendered() -> void:
	if not is_inside_tree():
		return
	var glyphs := 0
	var links := 0
	var labels := 0
	var sections := 0
	var coverage_codes: Array[String] = []
	for section in _multiscale_plan.get("sections", []):
		sections += 1
		labels += section.get("rows", []).size()
		var coverage := str(section.get("coverage", ""))
		if coverage != "":
			coverage_codes.append(coverage.get_slice(" ", 0))
	glyphs = _multiscale_plan.get("glyphs", []).size()
	links = _multiscale_plan.get("links", []).size()
	var elapsed_ms := 0
	if _multiscale_started_msec > 0:
		elapsed_ms = Time.get_ticks_msec() - _multiscale_started_msec
	(
		ObserverLog
		. debug(
			"acceptance",
			(
				"lens_rendered transition=%s lens=%s sections=%s glyphs=%s links=%s labels=%s coverage=%s elapsed_ms=%s"
				% [
					_multiscale_transition,
					_navigation.lens,
					sections,
					glyphs,
					links,
					mini(labels, 48),
					",".join(coverage_codes) if not coverage_codes.is_empty() else "-",
					elapsed_ms,
				]
			),
		)
	)


func _camera_scope_ready(resolved: Dictionary) -> bool:
	if not bool(resolved.get("has_scope", false)):
		return false
	var anchors: Dictionary = resolved.get("anchors", {})
	match str(resolved.get("lens", "")):
		"agent":
			return str(anchors.get("entity_id", "")) != ""
		"location", "settlement":
			return str(anchors.get("location_id", "")) != ""
		"region":
			return str(resolved.get("scope_id", "")) != ""
		"world":
			return true
	return false


const DIPLOMACY_CATEGORY_FAMILIES := {
	"claim": ["territorial_claims", "disputed_claims"],
	"agreement":
	[
		"border_agreements",
		"diplomatic_agreements",
		"treaties",
		"ceasefires",
	],
	"physical_control": ["physical_control"],
	"analytical_society_boundary": ["analytical_society_boundary"],
	"representatives": ["representatives"],
	"diplomatic_communication": ["diplomatic_communication"],
	"organized_conflict": ["organized_conflict"],
	"movement_groups": ["movement_groups"],
	"route_blockages": ["route_blockages"],
}


func _economy_research_families() -> Array:
	var families: Array = []
	for key in [
		"trade",
		"resource-flows",
		"supply-dependencies",
		"production-chains",
		"market-locations",
		"credit-debt",
		"inequality"
	]:
		if bool(_economy_families_enabled.get(key, false)):
			families.append(key)
	return families


func _economy_tick() -> int:
	var tick := int(_navigation_scope.get("tick", -1))
	if tick < 0:
		var world: Variant = _world.displayed_world()
		if world != null:
			tick = int(world.tick)
	return tick


func _on_economy_toggled(enabled: bool) -> void:
	_economy_enabled = enabled
	ObserverLog.debug("main", "economy_toggle enabled=%s" % enabled)
	_ui.set_economy_visible(enabled)
	if _economy_source != null:
		_economy_source.set_enabled(enabled)
	if not enabled:
		_world.clear_economy_layout()
		_economy_states = {}
		_economy_catalog = {}
		return
	var tick := _economy_tick()
	var latest := maxi(0, tick / 32 - 1) if tick >= 0 else 0
	_ui.set_economy_scope_bounds(tick, latest)
	_request_economy()


func _on_economy_filter(enabled: Dictionary) -> void:
	for key in enabled.keys():
		_economy_families_enabled[str(key)] = bool(enabled[key])
	_request_economy()


func _on_economy_window(selection: Dictionary) -> void:
	_economy_window_index = int(selection.get("window_index", 0))
	_request_economy()


func _on_economy_selector(selector_key: String) -> void:
	_economy_selector = selector_key
	_request_economy()


func _on_economy_retry() -> void:
	_request_economy()


func _on_economy_more(family: String) -> void:
	if _economy_source != null and family != "":
		_economy_source.load_more(family)


func _request_economy() -> void:
	if not _economy_enabled or _economy_source == null:
		return
	var tick := _economy_tick()
	if tick < 0:
		return
	var families := _economy_research_families()
	if families.is_empty():
		return
	var latest := maxi(0, tick / 32 - 1)
	var window_index := clampi(_economy_window_index, 0, latest)
	_economy_source.set_context(_session.run_id, 0, 0)
	_economy_source.set_credentials(_session._token_for("debug") != "")
	(
		_economy_source
		. request_scope(
			{
				"tick": tick,
				"publication_cutoff": tick,
				"window_index": window_index,
				"selector": _economy_selector if _economy_selector != "" else null,
			},
			families,
			true
		)
	)


func _on_economy_changed(states: Dictionary) -> void:
	_economy_states = states
	_ui.apply_economy(states, _economy_catalog)
	_rebuild_economy_layout()


func _on_economy_catalog(catalog: Dictionary) -> void:
	_economy_catalog = catalog
	_ui.apply_economy(_economy_states, catalog)


func _rebuild_economy_layout() -> void:
	var centers: Dictionary = _world.centers_snapshot()
	var merged := {"glyphs": [], "links": [], "labels": [], "unplaced": 0}
	for family in _economy_states.keys():
		var state: Dictionary = _economy_states[family]
		var layout: Dictionary = EconomyView.place(family, state.get("rows", []), centers)
		merged["glyphs"].append_array(layout.get("glyphs", []))
		merged["links"].append_array(layout.get("links", []))
		merged["labels"].append_array(layout.get("labels", []))
		merged["unplaced"] = int(merged["unplaced"]) + int(layout.get("unplaced", 0))
	_world.set_economy_layout(merged)


func _research_modes_families() -> Array:
	match _research_mode:
		"EPIDEMIC":
			return ["epidemic_infections", "epidemic_symptoms", "epidemic_spread"]
		"ECOLOGY":
			return ["ecology_changes", "ecology_disasters"]
		_:
			return [
				"science_hypotheses",
				"science_models",
				"science_diffusion",
				"science_theories",
			]


func _research_modes_tick() -> int:
	var tick := int(_navigation_scope.get("tick", -1))
	if tick < 0:
		var world: Variant = _world.displayed_world()
		if world != null:
			tick = int(world.tick)
	return tick


func _on_research_modes_toggled(enabled: bool) -> void:
	_research_modes_enabled = enabled
	_ui.set_research_modes_visible(enabled)
	if _research_modes_source != null:
		_research_modes_source.set_enabled(enabled)
		_research_modes_source.set_mode(_research_mode if enabled else "")
	if _research_occurrences_source != null:
		_research_occurrences_source.set_enabled(enabled)
	if not enabled:
		_research_history_playing = false
		if _research_history_timer != null:
			_research_history_timer.stop()
		_world.clear_research_modes_layout()
		_research_modes_states = {}
		_research_occurrences = []
		_ecology_managed_rows = []
		if _ecology_levels_source != null:
			_ecology_levels_source.invalidate()
		ObserverLog.debug("main", "research_modes_workspace_cleared reason=toggle")
		return
	if _session != null:
		_session.research_focus.clear("research_modes")
		_ui.set_research_focus({})
	_request_research_modes()


func _on_research_mode_selected(mode: String) -> void:
	if mode not in ["SCIENCE", "EPIDEMIC", "ECOLOGY"]:
		return
	_on_research_history_pause()
	_research_mode = mode
	_research_modes_states = {}
	_world.clear_research_modes_layout()
	if _research_modes_source != null:
		_research_modes_source.set_mode(mode)
	_research_occurrences = []
	_ecology_managed_rows = []
	if _ecology_levels_source != null:
		_ecology_levels_source.invalidate()
	_request_research_modes()


func _on_research_modes_more(family: String) -> void:
	if _session != null and family != "":
		_session.load_more_research_modes(family)


func _request_research_modes() -> void:
	if not _research_modes_enabled or _research_modes_source == null:
		return
	var tick := _research_modes_tick()
	if tick < 0:
		return
	_research_modes_source.set_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	(
		_research_modes_source
		. set_credentials(
			_session._token_for("debug") != "",
			_session._token_for("inspection") != "",
		)
	)
	_research_modes_source.set_mode(_research_mode)
	var window_start := maxi(0, tick - 32)
	_ui.set_research_modes_context(_session.run_id)
	_ui.set_research_modes_scope(tick, window_start)
	for family in _research_modes_families():
		var query := {
			"family": family,
			"boundary": tick,
			"limit": 25,
		}
		if (
			family
			in [
				"epidemic_symptoms",
				"epidemic_spread",
				"ecology_changes",
				"ecology_disasters",
			]
		):
			query["window_start"] = window_start
		_research_modes_source.request_scope(query, true)
	if _research_occurrences_source != null:
		_research_occurrences_source.set_context(
			_session.run_id, _session._http_epoch, _session._credential_generation
		)
		_research_occurrences_source.set_credentials(_session._token_for("inspection") != "")
		_research_occurrences_source.set_scope(tick, window_start)
		if _research_mode == "SCIENCE":
			_research_occurrences_source.request()
		else:
			_research_occurrences_source.clear()
	if _ecology_levels_source != null:
		if _research_mode == "ECOLOGY":
			_ecology_levels_source.configure(Origin.resolve(), _session._token_for("inspection"))
			_ecology_levels_source.set_family("ecological-state")
			_ecology_levels_source.request_scope(_session.run_id, tick, null)
		else:
			_ecology_levels_source.invalidate()
			_ecology_managed_rows = []


func _on_research_modes_changed(states: Dictionary) -> void:
	_research_modes_states = states
	_ui.apply_research_modes(states)
	_rebuild_research_modes_layout()


func _on_research_occurrences_changed(rows: Array) -> void:
	_research_occurrences = rows
	_rebuild_research_modes_layout()


func _on_ecology_levels_page(page: Dictionary) -> void:
	_ecology_managed_rows = page.get("rows", [])
	_rebuild_research_modes_layout()


func _ecology_level_rows(centers: Dictionary) -> Array:
	var rows: Dictionary = {}
	var world: Variant = _world.displayed_world()
	if world != null and world.resources is Array:
		for resource in world.resources:
			var resource_id := str(resource.resource_id)
			var location_id := str(resource.location_id)
			if resource_id == "" or location_id == "":
				continue
			rows[resource_id] = {
				"row_kind": "ecology_level",
				"row_id": "frame:%s" % resource_id,
				"resource_id": resource_id,
				"location_id": location_id,
				"quantity": float(resource.quantity),
				"unit": str(resource.unit),
				"managed": false,
			}
	for managed in _ecology_managed_rows:
		if typeof(managed) != TYPE_DICTIONARY:
			continue
		var resource_id := str(managed.get("resource_id", ""))
		var location_id := str(managed.get("location_id", ""))
		if resource_id == "" or location_id == "" or not centers.has(location_id):
			continue
		var row: Dictionary = (
			rows
			. get(
				resource_id,
				{
					"row_kind": "ecology_level",
					"row_id": "managed:%s" % resource_id,
					"resource_id": resource_id,
					"location_id": location_id,
					"quantity": null,
					"unit": "",
				}
			)
		)
		row["managed"] = true
		row["effective_capacity_tenths"] = int(managed.get("effective_capacity_tenths", 0))
		row["damage_tenths"] = int(managed.get("damage_tenths", 0))
		rows[resource_id] = row
	return rows.values()


func _rebuild_research_modes_layout() -> void:
	var centers: Dictionary = _world.centers_snapshot()
	var merged := {"glyphs": [], "labels": [], "unplaced": 0, "omitted": 0}
	for family in _research_modes_states.keys():
		var state: Dictionary = _research_modes_states[family]
		var layout: Dictionary = ResearchModesView.place(family, state.get("rows", []), centers)
		merged["glyphs"].append_array(layout.get("glyphs", []))
		merged["labels"].append_array(layout.get("labels", []))
		merged["unplaced"] = int(merged["unplaced"]) + int(layout.get("unplaced", 0))
		merged["omitted"] = int(merged["omitted"]) + int(layout.get("omitted", 0))
	if _research_mode == "SCIENCE" and not _research_occurrences.is_empty():
		var occurrences: Dictionary = ResearchModesView.place(
			"science_experiments", _research_occurrences, centers
		)
		merged["glyphs"].append_array(occurrences.get("glyphs", []))
		merged["labels"].append_array(occurrences.get("labels", []))
		merged["unplaced"] = int(merged["unplaced"]) + int(occurrences.get("unplaced", 0))
	if _research_mode == "ECOLOGY":
		var levels: Dictionary = ResearchModesView.place(
			"ecology_levels", _ecology_level_rows(centers), centers
		)
		merged["glyphs"].append_array(levels.get("glyphs", []))
		merged["labels"].append_array(levels.get("labels", []))
		merged["unplaced"] = int(merged["unplaced"]) + int(levels.get("unplaced", 0))
	_world.set_research_modes_layout(merged)
	(
		ObserverLog
		. debug(
			"main",
			(
				(
					"research_modes_rendered mode=%s boundary=%s glyphs=%d labels=%d "
					+ "unplaced=%d omitted=%d"
				)
				% [
					_research_mode,
					_research_modes_tick(),
					(merged["glyphs"] as Array).size(),
					(merged["labels"] as Array).size(),
					int(merged["unplaced"]),
					int(merged["omitted"]),
				]
			),
		)
	)


func _on_institutions_toggled(enabled: bool) -> void:
	if _session == null:
		return
	if not enabled:
		_ui.set_institutions_visible(false)
		return
	_ui.set_institutions_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_ui.set_institutions_credentials(_session._token_for("debug") != "")
	(
		_ui
		. set_institutions_world_boundary(
			_research_modes_tick(),
			_navigation_scope.get("through_sequence", null) != null,
		)
	)
	_ui.set_institutions_visible(true)


func _on_institutions_jump_requested(tick: int, sequence: int) -> void:
	if tick < 0 or sequence < 0:
		return
	if bool(_session._history_mode):
		_session.seek_history_tick(tick + 1, "institutions")
	else:
		_session.seek_event(tick, sequence, null)


func _on_research_jump_requested(row_id: String, tick: int) -> void:
	if row_id == "" or tick < 0:
		return
	_on_research_history_pause()
	var boundary := tick + 1
	if bool(_session._history_mode):
		_session.seek_history_tick(boundary, "research_jump")
	else:
		_session.seek_tick(boundary)


func _on_research_history_play() -> void:
	if _session == null:
		return
	if not bool(_session._history_mode):
		_session.enter_history()
	_research_history_playing = true
	_research_history_wait_started = Time.get_ticks_msec()
	_ui.set_research_history_active(true)
	(
		ObserverLog
		. debug(
			"main",
			(
				"research_history_play history=%s displayed=%s head=%s"
				% [
					bool(_session._history_mode),
					int(_session.history_runtime_snapshot().get("displayed_tick", -1)),
					int(_session.history_runtime_snapshot().get("head", -1)),
				]
			),
		)
	)
	if _research_history_timer != null:
		_research_history_timer.start()


func _on_research_history_pause() -> void:
	_research_history_playing = false
	if _research_history_timer != null:
		_research_history_timer.stop()
	_ui.set_research_history_active(false)
	ObserverLog.debug("main", "research_history_pause")


func _on_research_history_step() -> void:
	if not _research_history_playing or _session == null:
		return
	var state: Dictionary = _session.history_runtime_snapshot()
	var displayed := int(state.get("displayed_tick", -1))
	var head := int(state.get("head", -1))
	var ready := str(state.get("state", "")) == "ready"
	(
		ObserverLog
		. debug(
			"main",
			(
				"research_history_step displayed=%s head=%s ready=%s pending=%s"
				% [
					displayed,
					head,
					ready,
					int(state.get("pending", 0)),
				]
			),
		)
	)
	if displayed >= head and head >= 0:
		_on_research_history_pause()
		return
	if not ready or displayed < 0 or head < 0 or int(state.get("pending", 0)) > 0:
		if Time.get_ticks_msec() - _research_history_wait_started > 5000:
			_on_research_history_pause()
			return
		if _research_history_timer != null:
			_research_history_timer.start()
		return
	_research_history_wait_started = Time.get_ticks_msec()
	_session.seek_history_tick(displayed + 1, "research_modes")
	if _research_history_timer != null:
		_research_history_timer.start()


func _diplomacy_conflict_families() -> Array:
	var families: Array = []
	for key in _diplomacy_conflict_categories.keys():
		if not bool(_diplomacy_conflict_categories[key]):
			continue
		for family in DIPLOMACY_CATEGORY_FAMILIES.get(str(key), []):
			if family not in families:
				families.append(family)
	return families


func _on_diplomacy_conflict_toggled(enabled: bool) -> void:
	_diplomacy_conflict_enabled = enabled
	ObserverLog.debug("main", "diplomacy_conflict_toggle enabled=%s" % enabled)
	_ui.set_diplomacy_conflict_visible(enabled)
	_session.set_diplomacy_conflict_enabled(enabled)
	if not enabled:
		_world.clear_diplomacy_conflict_layout()
		_session.set_diplomacy_conflict_enabled(false)
		return
	_session.set_diplomacy_conflict_families(_diplomacy_conflict_families())
	_request_diplomacy_conflict()


func _on_diplomacy_conflict_filter(enabled: Dictionary) -> void:
	for key in enabled.keys():
		_diplomacy_conflict_categories[str(key)] = bool(enabled[key])
	_session.set_diplomacy_conflict_families(_diplomacy_conflict_families())
	_request_diplomacy_conflict()


func _request_diplomacy_conflict() -> void:
	_ui.set_diplomacy_conflict_context(_session.run_id)
	if not _diplomacy_conflict_enabled:
		return
	var tick := int(_navigation_scope.get("tick", -1))
	var through: Variant = _navigation_scope.get("through_sequence", null)
	if tick < 0:
		var world: Variant = _world.displayed_world()
		if world != null:
			tick = int(world.tick)
	if tick < 0:
		return
	_session.set_diplomacy_conflict_enabled(true)
	_session.set_diplomacy_conflict_families(_diplomacy_conflict_families())
	(
		_session
		. request_diplomacy_conflict(
			{
				"tick": tick,
				"through_sequence": through,
				"families": _diplomacy_conflict_families(),
			},
			true
		)
	)


func _on_diplomacy_conflict_changed(states: Dictionary) -> void:
	_diplomacy_conflict_states = states
	_ui.apply_diplomacy_conflict(states, _diplomacy_conflict_lineage)
	_rebuild_diplomacy_conflict_layout()


func _on_diplomacy_conflict_lineage(lineage: Dictionary) -> void:
	_diplomacy_conflict_lineage = lineage
	_ui.apply_diplomacy_conflict(_diplomacy_conflict_states, lineage)


func _on_diplomacy_conflict_selection(family: String, row_id: String) -> void:
	if not _diplomacy_conflict_enabled:
		return
	_diplomacy_conflict_lineage = {}
	_ui.apply_diplomacy_conflict(_diplomacy_conflict_states, {})
	_session.request_diplomacy_conflict_lineage(family, row_id)


func _on_diplomacy_conflict_retry() -> void:
	_request_diplomacy_conflict()


func _on_diplomacy_conflict_more(family: String) -> void:
	_session.load_more_diplomacy_conflict(family)


func _rebuild_diplomacy_conflict_layout() -> void:
	var centers: Dictionary = _world.centers_snapshot()
	var glyphs: Array = []
	var links: Array = []
	var labels: Array = []
	for family in _diplomacy_conflict_states.keys():
		var category := DiplomacyConflictView.category_for_family(str(family))
		if not bool(_diplomacy_conflict_categories.get(category, false)):
			continue
		var state: Dictionary = _diplomacy_conflict_states[family]
		var placed: Dictionary = (
			DiplomacyConflictView
			. place_rows(
				str(family),
				state.get("rows", []),
				centers,
				str(_diplomacy_conflict_lineage.get("row_id", "")),
			)
		)
		for glyph in placed.get("glyphs", []):
			glyphs.append(glyph)
		for link in placed.get("links", []):
			links.append(link)
		for label in placed.get("labels", []):
			labels.append(label)
	(
		_world
		. set_diplomacy_conflict_layout(
			{
				"glyphs": glyphs.slice(0, DiplomacyConflictView.MAX_GLYPHS),
				"links": links.slice(0, DiplomacyConflictView.MAX_LINKS),
				"labels": labels.slice(0, DiplomacyConflictView.MAX_LABELS),
			}
		)
	)

func _toggle_collapse_history() -> void:
	if _collapse_source == null or _collapse_panel == null:
		return
	_collapse_enabled = not _collapse_enabled
	_collapse_source.set_enabled(_collapse_enabled)
	if not _collapse_enabled:
		_collapse_panel.clear()
		return
	if _session.run_id.is_empty():
		_collapse_enabled = false
		_collapse_source.set_enabled(false)
		return
	_collapse_source.set_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_collapse_source.set_credentials(_session._token_for("debug") != "")
	_collapse_source.set_perspective(false, _session._credential_generation)
	_collapse_panel.open()
	_collapse_source.request()


func _toggle_symptom_cue() -> void:
	if _symptom_source == null or _symptom_label == null:
		return
	_symptom_enabled = not _symptom_enabled
	_symptom_source.set_enabled(_symptom_enabled)
	if not _symptom_enabled:
		_symptom_label.visible = false
		return
	var agent_id := _lineage_agent_id()
	if _session.run_id.is_empty() or agent_id.is_empty():
		_symptom_enabled = false
		_symptom_source.set_enabled(false)
		_symptom_label.visible = false
		return
	_symptom_source.set_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_symptom_source.set_credentials(_session._token_for("agent_visible") != "")
	_symptom_source.set_target(agent_id, _session.transport.tick)
	_symptom_label.visible = true
	_symptom_label.text = "Symptom cue: loading"
	_symptom_source.request()


func _on_symptom_state(state: Dictionary) -> void:
	if _symptom_label == null:
		return
	var availability := str(state.get("availability", "unavailable"))
	var cue: Variant = state.get("cue", null)
	var reason: Variant = state.get("reason", null)
	if availability != "available":
		_symptom_label.text = "Symptom cue: unavailable%s" % (
			"" if reason == null else " (%s)" % str(reason)
		)
	elif cue == null:
		_symptom_label.text = "No observable symptom cue"
	else:
		_symptom_label.text = "Symptom cue: Unwell"


func _on_comparison_toggled(enabled: bool) -> void:
	ObserverLog.info("comparison", "toggle enabled=%s" % enabled)
	_comparison_enabled = enabled
	if _compare_button != null:
		_compare_button.text = "Compare off" if enabled else "Compare"
	if not enabled:
		if _comparison_panel != null:
			_comparison_panel.close()
		if _comparison_source != null:
			_comparison_source.clear("closed")
		return
	if _session.run_id.is_empty():
		_comparison_enabled = false
		if _compare_button != null:
			_compare_button.text = "Compare"
		return
	if not _comparison_supported:
		# Default-closed: /version did not advertise the comparison protocol.
		_comparison_enabled = false
		if _compare_button != null:
			_compare_button.text = "Compare"
			_compare_button.disabled = true
		ObserverLog.warn("comparison", "open_rejected reason=unsupported")
		return
	if _comparison_perspective_active:
		_comparison_enabled = false
		if _compare_button != null:
			_compare_button.text = "Compare"
		ObserverLog.warn("comparison", "open_rejected reason=perspective")
		return
	_comparison_source.set_supported(true)
	_comparison_source.set_enabled(true)
	_comparison_source.set_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_comparison_source.set_credentials(
		_session._token_for("debug") != "", _session._token_for("inspection") != ""
	)
	_comparison_source.set_perspective(
		false, _comparison_perspective_generation
	)
	_comparison_panel.open(
		_session.run_id,
		_session._token_for("debug") != "",
		_session._token_for("inspection") != "",
	)


func _on_comparison_world_replaced(_state: Variant) -> void:
	if _comparison_enabled:
		_comparison_source.set_context(
			_session.run_id, _session._http_epoch, _session._credential_generation
		)


func _on_culture_toggled(enabled: bool) -> void:
	ObserverLog.info("culture_knowledge", "toggle enabled=%s" % enabled)
	_culture_enabled = enabled
	if not enabled:
		_culture_play_pending = false
		if _culture_step_timer != null:
			_culture_step_timer.stop()
		_culture_controller.cancel()
		_culture_source.clear("closed")
		_ui.set_culture_visible(false)
		_world.clear_culture_knowledge_layout()
		return
	if not _culture_supported:
		# /version may precede the status-bar capability callback. The source
		# still fails closed on missing credentials or a 503 response.
		_culture_supported = true
		_culture_source.set_supported(true)
	_culture_source.set_enabled(true)
	_culture_source.set_context(
		_session.run_id, _session._http_epoch, _session._credential_generation
	)
	_culture_source.set_credentials(
		_session._token_for("debug") != "", _session._token_for("inspection") != ""
	)
	_culture_source.set_perspective(
		_culture_perspective_owner != "", _culture_perspective_generation
	)
	if _culture_perspective_owner != "":
		_culture_view_name = "agent"
		_culture_owner = _culture_perspective_owner
		_ui.set_culture_perspective(true, _culture_perspective_owner)
	_culture_source.set_scope(_culture_scope())
	_ui.set_culture_visible(true)
	_ui.select_culture_family(_culture_family)
	_culture_view.select_family(_culture_family)
	_request_culture("boundaries")


func _on_culture_family(family: String) -> void:
	_culture_family = family
	_culture_view.select_family(family)
	_culture_trait = ""
	_world.clear_culture_knowledge_layout()
	if _culture_boundary > 0:
		_request_culture("traits")
	else:
		_request_culture("boundaries")


func _on_culture_view_changed(view: String, owner_id: String) -> void:
	if _culture_perspective_owner != "":
		view = "agent"
		owner_id = _culture_perspective_owner
	elif view == "agent" and owner_id.is_empty():
		_ui.set_culture_status("select an owner")
		return
	_culture_view_name = view
	_culture_owner = owner_id
	_culture_view.select_view(view)
	_culture_view.select_owner(owner_id if view == "agent" else "")
	_culture_trait = ""
	_world.clear_culture_knowledge_layout()
	_culture_source.set_scope(_culture_scope())
	_request_culture("traits")


func _on_culture_section(section: String) -> void:
	if section in ["distribution", "lineage"] and _culture_trait.is_empty():
		_ui.set_culture_status("select a trait")
		return
	_request_culture(section)


func _on_culture_trait(trait_id: String) -> void:
	_culture_trait = trait_id
	ObserverLog.info("acceptance", "culture_trait_selected")
	if _culture_boundary > 0:
		_request_culture("distribution")


func _on_culture_retry() -> void:
	_request_culture("traits")


func _on_culture_play(running: bool) -> void:
	if not running:
		_culture_play_pending = false
		if _culture_step_timer != null:
			_culture_step_timer.stop()
		_culture_controller.cancel()
		_ui.set_culture_playing(false)
		return
	if _culture_trait.is_empty():
		_ui.set_culture_playing(false)
		_ui.set_culture_status("select a trait")
		return
	if _culture_slots.is_empty():
		_ui.set_culture_playing(false)
		_ui.set_culture_status("unavailable")
		return
	var first := int(_culture_slots[0])
	_culture_controller.configure(first, _culture_slots, _culture_revision)
	if str(_session.history_runtime_snapshot().get("mode", "off")) != "history":
		_culture_play_pending = true
		_ui.set_culture_status("loading history")
		_session.enter_history()
		return
	_begin_culture_play()


func _begin_culture_play() -> void:
	_culture_play_pending = false
	_ui.set_culture_playing(true)
	ObserverLog.info("acceptance", "culture_play_started")
	_culture_controller.start()


func _on_culture_history_state(state: Dictionary) -> void:
	if not _culture_play_pending:
		return
	var status := str(state.get("state", ""))
	if status == "ready":
		_begin_culture_play()
	elif status == "unavailable":
		_culture_play_pending = false
		_ui.set_culture_playing(false)
		_ui.set_culture_status(str(state.get("reason_code", "unavailable")))


func _request_culture_history_step(boundary: int, request_id: int) -> void:
	var outcome: String = str(_session.request_culture_history_tick(
		boundary, "culture-%d" % request_id
	))
	if outcome == "already_displayed":
		_culture_controller.acknowledge(request_id, true)
		_culture_boundary = boundary
		_culture_evidence_pending = true
		_request_culture("distribution")
		return
	if outcome == "queued":
		return
	_culture_controller.acknowledge(request_id, false)


func _on_culture_history_finished(intent_id: String, boundary: int, outcome: String) -> void:
	if not intent_id.begins_with("culture-"):
		return
	var request_id := int(intent_id.trim_prefix("culture-"))
	var accepted := outcome == "accepted"
	_culture_controller.acknowledge(request_id, accepted)
	if not accepted:
		_culture_play_pending = false
		_ui.set_culture_playing(false)
		_ui.set_culture_status(outcome)
		return
	_culture_boundary = boundary
	_culture_evidence_pending = true
	ObserverLog.info("acceptance", "culture_play_accepted")
	_request_culture("distribution")


func _on_culture_request_finished(request: Dictionary) -> void:
	if str(request.get("outcome", "")) != "rejected":
		return
	if not _culture_evidence_pending:
		return
	_culture_evidence_pending = false
	if _culture_step_timer != null:
		_culture_step_timer.stop()
	_culture_controller.cancel()
	_ui.set_culture_playing(false)
	_ui.set_culture_status(str(request.get("message", "invalid_response")))


func _on_culture_step_timeout() -> void:
	if not _culture_controller.is_running():
		_ui.set_culture_playing(false)
		_ui.set_culture_status("end of samples")
		return
	ObserverLog.info("acceptance", "culture_play_step")
	_culture_controller.advance()
	if not _culture_controller.is_running():
		_ui.set_culture_playing(false)
		_ui.set_culture_status("end of samples")


func _on_culture_playback_state(state: Dictionary) -> void:
	if bool(state.get("running", false)) or not _culture_enabled:
		return
	_ui.set_culture_playing(false)


func _culture_scope() -> Dictionary:
	return {
		"view": _culture_view_name,
		"family": _culture_family,
		"owner_id": _culture_owner if _culture_view_name == "agent" else null,
	}


func _apply_culture_perspective(agent_id: String) -> void:
	_culture_perspective_generation += 1
	_culture_perspective_owner = agent_id
	_culture_view_name = "agent"
	_culture_owner = agent_id
	_culture_trait = ""
	_culture_boundary = 0
	_culture_revision = ""
	_culture_play_pending = false
	if _culture_step_timer != null:
		_culture_step_timer.stop()
	if _culture_controller != null:
		_culture_controller.cancel()
	_culture_source.set_perspective(true, _culture_perspective_generation)
	_culture_source.set_scope(_culture_scope())
	_culture_view.select_view("agent")
	_culture_view.select_owner(agent_id)
	_ui.set_culture_perspective(true, agent_id)
	_ui.clear_culture_knowledge()
	ObserverLog.info("acceptance", "culture_perspective")
	_world.clear_culture_knowledge_layout()
	if _culture_enabled:
		_request_culture("boundaries")


func _clear_culture_perspective() -> void:
	if _culture_perspective_owner == "":
		return
	_culture_perspective_generation += 1
	_culture_perspective_owner = ""
	_culture_view_name = "researcher"
	_culture_owner = ""
	_culture_trait = ""
	_culture_boundary = 0
	_culture_revision = ""
	_culture_play_pending = false
	if _culture_step_timer != null:
		_culture_step_timer.stop()
	if _culture_controller != null:
		_culture_controller.cancel()
	_culture_source.set_perspective(false, _culture_perspective_generation)
	_culture_source.set_scope(_culture_scope())
	_culture_view.select_view("researcher")
	_culture_view.select_owner("")
	_ui.set_culture_perspective(false, "")
	_ui.clear_culture_knowledge()
	_world.clear_culture_knowledge_layout()
	if _culture_enabled:
		_request_culture("boundaries")


func _request_culture(section: String) -> void:
	if not _culture_enabled:
		return
	var intent := {
		"section": section,
		"family": _culture_family,
		"view": _culture_view_name,
		"owner_id": _culture_owner if _culture_view_name == "agent" else null,
		"boundary": _culture_boundary if _culture_boundary > 0 else null,
		"revision": _culture_revision if _culture_revision != "" else null,
		"limit": 25,
		"perspective_owner_id": _culture_perspective_owner,
	}
	if _culture_trait != "" and section in ["distribution", "lineage"]:
		intent["trait_id"] = _culture_trait
	_culture_source.request_page(intent)


func _on_culture_changed(state: Dictionary) -> void:
	if state.is_empty():
		return
	_culture_view.apply_page(state)
	ObserverLog.debug(
		"culture_knowledge",
		"state section=%s rows=%s coverage=%s" % [
			str(state.get("section", "")),
			str((state.get("rows", []) as Array).size()),
			str(state.get("coverage", "")),
		],
	)
	_culture_revision = str(state.get("revision", _culture_revision))
	if state.get("boundary", null) != null:
		_culture_boundary = int(state["boundary"])
	var section := str(state.get("section", ""))
	var coverage := str(state.get("coverage", ""))
	if section == "boundaries":
		_culture_slots = []
		for row in _culture_view.rows():
			if typeof(row) == TYPE_DICTIONARY and row.has("boundary"):
				_culture_slots.append(int(row["boundary"]))
		if _culture_boundary <= 0 and not _culture_slots.is_empty():
			_culture_boundary = int(_culture_slots[-1])
		if _culture_boundary > 0 and not _culture_controller.is_running():
			_request_culture("traits")
	elif section == "traits":
		_culture_trait_ids = []
		for row in _culture_view.rows():
			if typeof(row) == TYPE_DICTIONARY:
				_culture_trait_ids.append(str(row.get("id", "")))
		_ui.apply_culture_traits(_culture_view.rows(), coverage)
		_world.clear_culture_knowledge_layout()
	elif section == "distribution":
		_render_culture_distribution(state, coverage)
	elif section == "lineage":
		_render_culture_lineage()
		_world.clear_culture_knowledge_layout()


func _render_culture_distribution(state: Dictionary, coverage: String) -> void:
	var accepted_tick := int(_session._current_displayed_tick())
	var frame_matches := accepted_tick == _culture_boundary
	if coverage == "unavailable":
		_world.clear_culture_knowledge_layout()
		_ui.set_culture_status(str(state.get("reason", "sample_unavailable")))
	elif not frame_matches:
		_world.clear_culture_knowledge_layout()
		_ui.set_culture_status("map frame differs")
	else:
		var placed: Dictionary = _culture_view.place(_world.centers_snapshot())
		_world.set_culture_knowledge_layout({
			"run_id": _session.run_id,
			"layout_id": str(state.get("layout_id", _culture_boundary)),
			"boundary": _culture_boundary,
			"scope": _culture_scope(),
			"placed": placed.get("placed", []),
			"unplaced": placed.get("unplaced", 0),
		})
		var social: Array = _culture_view.social_rows()
		if social.is_empty():
			_ui.apply_culture_detail("", "")
		else:
			var row: Dictionary = social[0]
			_ui.apply_culture_detail(
				"%s × %s" % [str(row.get("relation", "")), str(row.get("count", ""))],
				_culture_view.badge(row),
			)
		ObserverLog.info(
			"acceptance",
			"culture_distribution coverage=%s placed=%s unplaced=%s" % [
				coverage,
				(placed.get("placed", []) as Array).size(),
				int(placed.get("unplaced", 0)),
			],
		)
	if _culture_evidence_pending:
		_culture_evidence_pending = false
		if _culture_step_timer != null:
			_culture_step_timer.start()


func _render_culture_lineage() -> void:
	var rows: Array = _culture_view.lineage_rows()
	if rows.is_empty():
		_ui.apply_culture_detail("", "")
		return
	var detail: Dictionary = _culture_view.inspect_lineage(rows[0])
	var source := str(detail.get("source", ""))
	var target := str(detail.get("target", ""))
	var native_tick: Variant = detail.get("native_tick", null)
	ObserverLog.info("acceptance", "culture_lineage")
	_ui.apply_culture_detail(
		"%s → %s [%s] %s" % [
			source if source != "<null>" else "unknown",
			target,
			str(detail.get("relation", "")),
			("tick %s" % native_tick) if native_tick != null else "sample %s" % detail.get("observed_boundary", ""),
		],
		str(detail.get("badge", "")),
	)

