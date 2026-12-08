extends CanvasLayer

const ObserverLog := preload("res://scripts/log.gd")

signal credentials_apply_requested(inspection_token: String, debug_token: String)
signal credentials_forget_requested
signal population_toggled(enabled: bool)
signal demographic_section_selected(section: String)
signal demographic_load_more_requested
signal generational_agent_selected(agent_id: String)
signal lineage_tab_selected(tab: String)
signal lineage_entry_selected(kind: String, native_kind: String, ref_id: String)
signal lineage_back_requested
signal connect_requested(run_id: String)
signal zoom_in_requested
signal zoom_out_requested
signal reset_requested
signal focus_requested
signal speed_changed(speed: float)
signal speed_selected(speed: float)
signal control_pressed(action: String)
signal event_seek_requested(tick: int, sequence: int)
signal timeline_seek_requested(tick: int, sequence: int)
signal play_fixture_requested
signal perspective_requested(agent_id: String)
signal labels_cleared
signal overlay_toggled(kind: String, evidence_class: String, enabled: bool)
signal narrative_variant_selected(variant_id: String)
signal explain_requested(tick: int, sequence: int, event_id: String)
signal debugger_focus_requested(tick: int, sequence: int, event_id: String)
signal debugger_provenance_requested(lineage_kind: String, subject_id: String, owner_id: String)
signal return_previous_run_requested
signal open_parent_branch_requested
signal open_child_branch_requested(child_run_id: String, fork_tick: int)
signal load_more_branches_requested
signal location_focus_requested(location_id: String)
signal follow_agent_requested(enabled: bool)
signal follow_location_requested(enabled: bool)
signal focused_prev_requested
signal focused_next_requested
signal bookmark_add_requested(note: String)
signal bookmark_jump_requested(tick: int, sequence: Variant)
signal bookmark_delete_requested(index: int)
signal bookmark_edit_requested(index: int, note: String)
signal civilization_layer_toggled(layer_id: String, enabled: bool)
signal civilization_layer_mode_selected(layer_id: String, mode: String, owner_id: String)
signal civilization_owner_changed(owner_id: String)
signal civilization_filters_changed(layer_id: String, filters: Dictionary)
signal civilization_load_more_requested(layer_id: String)
signal civilization_restart_requested(layer_id: String)
signal civilization_retry_requested(layer_id: String)
signal civilization_layer_cleared(layer_id: String, reason_code: String)
signal civilization_credentials_help_requested
signal civilization_timeline_seek_requested(tick: int)
signal civilization_marker_window_requested(
	from_tick: int, to_tick: int, evidence_class: String, owner_id: String, layer: String
)
signal civilization_marker_load_more_requested(
	from_tick: int, to_tick: int, evidence_class: String, owner_id: String, layer: String
)
signal civilization_catalogue_requested(evidence_class: String, owner_id: String)
signal civilization_catalogue_load_more_requested(evidence_class: String, owner_id: String)
signal civilization_recorded_mode_changed(enabled: bool)
signal research_focus_open_requested
signal research_focus_back_requested
signal research_focus_share_requested
signal multiscale_lens_requested(lens: String)
signal multiscale_scope_requested(kind: String, scope_id: String)
signal multiscale_reframe_requested
signal multiscale_research_toggled(enabled: bool)
signal multiscale_claims_toggled(enabled: bool)
signal multiscale_retry_requested
signal multiscale_institution_owner_changed(owner_id: String)
signal multiscale_row_activated(kind: String, row_id: String, tick: int, sequence: int)
signal history_range_requested
signal history_entry_requested
signal history_exit_requested
signal history_refresh_requested
signal history_tick_scrub_requested(tick: int)
signal history_tick_seek_requested(tick: int)
signal history_generation_seek_requested(generation_index: int)
signal history_generation_first_requested
signal history_generation_next_requested
signal history_generation_previous_requested
signal history_period_seek_requested(tick: int)
signal history_period_add_requested(label: String, start: int, end: int)
signal history_period_rename_requested(from_label: String, to_label: String)
signal history_period_remove_requested(label: String)
signal history_snapshot_changed(value: String)
signal history_owner_changed(owner_id: String)
signal history_marker_categories_changed(categories: Array)
signal history_marker_seek_requested(boundary: int)
signal history_marker_first_requested
signal history_marker_previous_requested
signal history_marker_next_requested
signal history_layers_changed(layers: Array)
signal history_pin_requested
signal history_unpin_requested
signal diplomacy_conflict_toggled(enabled: bool)
signal diplomacy_conflict_filter_changed(enabled: Dictionary)
signal diplomacy_conflict_selection_changed(family: String, row_id: String)
signal diplomacy_conflict_retry_requested
signal diplomacy_conflict_more_requested(family: String)
signal diplomacy_conflict_closed
signal diplomacy_conflict_event_jump_requested(tick: int, sequence: int)
signal economy_toggled(enabled: bool)
signal economy_filter_changed(enabled: Dictionary)
signal economy_window_changed(selection: Dictionary)
signal economy_selector_changed(selector_key: String)
signal economy_retry_requested
signal economy_more_requested(family: String)
signal economy_closed
signal research_mode_selected(mode: String)
signal research_modes_closed
signal research_more_requested(family: String)
signal research_jump_requested(row_id: String, tick: int)
signal research_history_play_requested
signal research_history_pause_requested
signal research_row_selected(row_id: String)
signal institutions_toggled(enabled: bool)
signal institutions_boundary_selected(boundary: int)
signal institutions_organization_selected(organization_id: String)
signal institutions_tab_selected(tab: String)
signal institutions_jump_requested(tick: int, sequence: int)
signal institutions_closed
signal culture_knowledge_toggled(enabled: bool)
signal culture_family_changed(family: String)
signal culture_view_changed(view: String, owner_id: String)
signal culture_trait_selected(trait_id: String)
signal culture_section_changed(section: String)
signal culture_play_toggled(running: bool)
signal culture_retry_requested
signal culture_knowledge_closed

var _live_tick := 0
var _selected_id := ""
var _population_enabled := false
var _institutions_supported := false
var _culture_supported := false
var _culture_panel: Control


func _ready() -> void:
	ObserverLog.debug("view", "scene_ready layer=%s" % name)
	$StatusBar.connect_requested.connect(
		func(run_id: String) -> void: connect_requested.emit(run_id)
	)
	$PerspectiveControl.perspective_requested.connect(
		func(agent_id: String) -> void: perspective_requested.emit(agent_id)
	)
	var focus_panel = get_node_or_null("ResearchFocusPanel")
	if focus_panel != null:
		focus_panel.open_research_requested.connect(
			func() -> void: research_focus_open_requested.emit()
		)
		focus_panel.back_requested.connect(func() -> void: research_focus_back_requested.emit())
		focus_panel.share_requested.connect(func() -> void: research_focus_share_requested.emit())
	var multiscale = get_node_or_null("MultiscalePanel")
	if multiscale != null:
		multiscale.lens_requested.connect(
			func(lens: String) -> void: multiscale_lens_requested.emit(lens)
		)
		multiscale.scope_requested.connect(
			func(kind: String, scope_id: String) -> void:
				multiscale_scope_requested.emit(kind, scope_id)
		)
		multiscale.reframe_requested.connect(func() -> void: multiscale_reframe_requested.emit())
		multiscale.research_toggled.connect(
			func(enabled: bool) -> void: multiscale_research_toggled.emit(enabled)
		)
		multiscale.claims_toggled.connect(
			func(enabled: bool) -> void: multiscale_claims_toggled.emit(enabled)
		)
		multiscale.retry_requested.connect(func() -> void: multiscale_retry_requested.emit())
		multiscale.institution_owner_changed.connect(
			func(owner_id: String) -> void: multiscale_institution_owner_changed.emit(owner_id)
		)
		multiscale.row_activated.connect(
			func(kind: String, row_id: String, tick: int, sequence: int) -> void:
				multiscale_row_activated.emit(kind, row_id, tick, sequence)
		)
		multiscale.diplomacy_conflict_toggled.connect(
			func(enabled: bool) -> void: diplomacy_conflict_toggled.emit(enabled)
		)
	var diplomacy_panel = get_node_or_null("DiplomacyConflictPanel")
	if diplomacy_panel != null:
		diplomacy_panel.filter_changed.connect(
			func(enabled: Dictionary) -> void: diplomacy_conflict_filter_changed.emit(enabled)
		)
		diplomacy_panel.selection_changed.connect(
			func(family: String, row_id: String) -> void:
				diplomacy_conflict_selection_changed.emit(family, row_id)
		)
		diplomacy_panel.retry_requested.connect(
			func() -> void: diplomacy_conflict_retry_requested.emit()
		)
		diplomacy_panel.more_requested.connect(
			func(family: String) -> void: diplomacy_conflict_more_requested.emit(family)
		)
		diplomacy_panel.closed.connect(func() -> void: diplomacy_conflict_closed.emit())
		diplomacy_panel.event_jump_requested.connect(
			func(tick: int, sequence: int) -> void:
				diplomacy_conflict_event_jump_requested.emit(tick, sequence)
		)
	var research_panel = get_node_or_null("ResearchModesPanel")
	if research_panel != null:
		research_panel.research_mode_selected.connect(
			func(mode: String) -> void: research_mode_selected.emit(mode)
		)
		research_panel.closed.connect(func() -> void: research_modes_closed.emit())
		research_panel.research_more_requested.connect(
			func(family: String) -> void: research_more_requested.emit(family)
		)
		research_panel.research_jump_requested.connect(
			func(row_id: String, tick: int) -> void: research_jump_requested.emit(row_id, tick)
		)
		research_panel.research_history_play_requested.connect(
			func() -> void: research_history_play_requested.emit()
		)
		research_panel.research_history_pause_requested.connect(
			func() -> void: research_history_pause_requested.emit()
		)
		research_panel.research_row_selected.connect(
			func(row_id: String) -> void: research_row_selected.emit(row_id)
		)
	var institutions_panel = get_node_or_null("InstitutionsPanel")
	if institutions_panel == null:
		var script: Script = load("res://scripts/ui/institutions_panel.gd")
		if script != null:
			institutions_panel = script.new()
			institutions_panel.name = "InstitutionsPanel"
			add_child(institutions_panel)
	if institutions_panel != null:
		institutions_panel.closed.connect(func() -> void: institutions_closed.emit())
		institutions_panel.boundary_selected.connect(
			func(boundary: int) -> void: institutions_boundary_selected.emit(boundary)
		)
		institutions_panel.organization_selected.connect(
			func(organization_id: String) -> void:
				institutions_organization_selected.emit(organization_id)
		)
		institutions_panel.tab_selected.connect(
			func(tab: String) -> void: institutions_tab_selected.emit(tab)
		)
		institutions_panel.jump_requested.connect(
			func(tick: int, sequence: int) -> void: institutions_jump_requested.emit(tick, sequence)
		)
		var status_row = $StatusBar.get_node_or_null("Column/Row")
		if status_row != null and status_row.get_node_or_null("InstitutionsToggle") == null:
			var toggle := Button.new()
			toggle.name = "InstitutionsToggle"
			toggle.text = "Institutions"
			toggle.toggle_mode = true
			toggle.pressed.connect(func() -> void: institutions_toggled.emit(toggle.button_pressed))
			institutions_panel.closed.connect(func() -> void: toggle.button_pressed = false)
			status_row.add_child(toggle)
			status_row.move_child(toggle, 0)
			call_deferred("_log_institutions_toggle", toggle)
	var culture_panel = get_node_or_null("CultureKnowledgePanel")
	if culture_panel == null:
		var culture_script: Script = load("res://scripts/ui/culture_knowledge_panel.gd")
		if culture_script != null:
			culture_panel = culture_script.new()
			culture_panel.name = "CultureKnowledgePanel"
			add_child(culture_panel)
			culture_panel.set_anchors_preset(Control.PRESET_TOP_RIGHT)
			culture_panel.offset_left = -500.0
			culture_panel.offset_top = 40.0
			culture_panel.offset_right = -20.0
			culture_panel.offset_bottom = 700.0
	if culture_panel != null:
		_culture_panel = culture_panel
		culture_panel.closed.connect(func() -> void: culture_knowledge_closed.emit())
		culture_panel.family_changed.connect(
			func(family: String) -> void: culture_family_changed.emit(family)
		)
		culture_panel.view_changed.connect(
			func(view: String, owner_id: String) -> void:
				culture_view_changed.emit(view, owner_id)
		)
		culture_panel.trait_selected.connect(
			func(trait_id: String) -> void: culture_trait_selected.emit(trait_id)
		)
		culture_panel.section_changed.connect(
			func(section: String) -> void: culture_section_changed.emit(section)
		)
		culture_panel.play_toggled.connect(
			func(running: bool) -> void: culture_play_toggled.emit(running)
		)
		culture_panel.retry_requested.connect(
			func() -> void: culture_retry_requested.emit()
		)
		var culture_row = $StatusBar.get_node_or_null("Column/Row")
		if culture_row != null and culture_row.get_node_or_null("CultureKnowledgeToggle") == null:
			var culture_toggle := Button.new()
			culture_toggle.name = "CultureKnowledgeToggle"
			culture_toggle.text = "Culture"
			culture_toggle.toggle_mode = true
			culture_toggle.pressed.connect(
				func() -> void: culture_knowledge_toggled.emit(culture_toggle.button_pressed)
			)
			culture_panel.closed.connect(func() -> void: culture_toggle.button_pressed = false)
			culture_row.add_child(culture_toggle)
			culture_row.move_child(culture_toggle, 0)
			call_deferred("_log_culture_toggle", culture_toggle)
	var economy_panel = get_node_or_null("EconomyPanel")
	if economy_panel != null:
		economy_panel.filter_changed.connect(
			func(enabled: Dictionary) -> void: economy_filter_changed.emit(enabled)
		)
		economy_panel.window_changed.connect(
			func(selection: Dictionary) -> void: economy_window_changed.emit(selection)
		)
		economy_panel.selector_changed.connect(
			func(selector_key: String) -> void: economy_selector_changed.emit(selector_key)
		)
		economy_panel.retry_requested.connect(func() -> void: economy_retry_requested.emit())
		economy_panel.more_requested.connect(
			func(family: String) -> void: economy_more_requested.emit(family)
		)
		economy_panel.closed.connect(func() -> void: economy_closed.emit())
	var history_panel = get_node_or_null("HistoryMapPanel")
	if history_panel != null:
		history_panel.range_requested.connect(func() -> void: history_range_requested.emit())
		history_panel.entry_requested.connect(func() -> void: history_entry_requested.emit())
		history_panel.exit_requested.connect(func() -> void: history_exit_requested.emit())
		history_panel.refresh_requested.connect(func() -> void: history_refresh_requested.emit())
		history_panel.tick_scrub_requested.connect(
			func(tick: int) -> void: history_tick_scrub_requested.emit(tick)
		)
		history_panel.tick_seek_requested.connect(
			func(tick: int) -> void: history_tick_seek_requested.emit(tick)
		)
		history_panel.generation_seek_requested.connect(
			func(index: int) -> void: history_generation_seek_requested.emit(index)
		)
		history_panel.generation_first_requested.connect(
			func() -> void: history_generation_first_requested.emit()
		)
		history_panel.generation_next_requested.connect(
			func() -> void: history_generation_next_requested.emit()
		)
		history_panel.generation_previous_requested.connect(
			func() -> void: history_generation_previous_requested.emit()
		)
		history_panel.period_seek_requested.connect(
			func(tick: int) -> void: history_period_seek_requested.emit(tick)
		)
		history_panel.period_add_requested.connect(
			func(label: String, start: int, finish: int) -> void:
				history_period_add_requested.emit(label, start, finish)
		)
		history_panel.period_rename_requested.connect(
			func(from_label: String, to_label: String) -> void:
				history_period_rename_requested.emit(from_label, to_label)
		)
		history_panel.period_remove_requested.connect(
			func(label: String) -> void: history_period_remove_requested.emit(label)
		)
		history_panel.snapshot_changed.connect(
			func(value: String) -> void: history_snapshot_changed.emit(value)
		)
		history_panel.owner_changed.connect(
			func(owner_id: String) -> void: history_owner_changed.emit(owner_id)
		)
		history_panel.marker_categories_changed.connect(
			func(categories: Array) -> void: history_marker_categories_changed.emit(categories)
		)
		history_panel.marker_seek_requested.connect(
			func(boundary: int) -> void: history_marker_seek_requested.emit(boundary)
		)
		history_panel.marker_first_requested.connect(
			func() -> void: history_marker_first_requested.emit()
		)
		history_panel.marker_previous_requested.connect(
			func() -> void: history_marker_previous_requested.emit()
		)
		history_panel.marker_next_requested.connect(
			func() -> void: history_marker_next_requested.emit()
		)
		history_panel.layers_changed.connect(
			func(layers: Array) -> void: history_layers_changed.emit(layers)
		)
		history_panel.pin_requested.connect(func() -> void: history_pin_requested.emit())
		history_panel.unpin_requested.connect(func() -> void: history_unpin_requested.emit())
	$PerspectiveControl.labels_cleared.connect(func() -> void: labels_cleared.emit())
	var perspective = $PerspectiveControl
	if perspective.has_signal("location_focus_requested"):
		perspective.location_focus_requested.connect(
			func(location_id: String) -> void: location_focus_requested.emit(location_id)
		)
	if perspective.has_signal("follow_agent_requested"):
		perspective.follow_agent_requested.connect(
			func(enabled: bool) -> void: follow_agent_requested.emit(enabled)
		)
	if perspective.has_signal("follow_location_requested"):
		perspective.follow_location_requested.connect(
			func(enabled: bool) -> void: follow_location_requested.emit(enabled)
		)
	if perspective.has_signal("focused_prev_requested"):
		perspective.focused_prev_requested.connect(func() -> void: focused_prev_requested.emit())
	if perspective.has_signal("focused_next_requested"):
		perspective.focused_next_requested.connect(func() -> void: focused_next_requested.emit())
	$OverlayLegend.overlay_toggled.connect(
		func(kind: String, evidence_class: String, enabled: bool) -> void:
			overlay_toggled.emit(kind, evidence_class, enabled)
	)
	var civilization = get_node_or_null("CivilizationPanel")
	if civilization != null:
		civilization.population_toggled.connect(
			func(enabled: bool) -> void: set_population_enabled(enabled)
		)
		civilization.layer_toggled.connect(
			func(layer_id: String, enabled: bool) -> void:
				civilization_layer_toggled.emit(layer_id, enabled)
		)
		civilization.layer_mode_selected.connect(
			func(layer_id: String, mode: String, owner_id: String) -> void:
				civilization_layer_mode_selected.emit(layer_id, mode, owner_id)
		)
		civilization.owner_changed.connect(
			func(owner_id: String) -> void: civilization_owner_changed.emit(owner_id)
		)
		civilization.filters_changed.connect(
			func(layer_id: String, filters: Dictionary) -> void:
				civilization_filters_changed.emit(layer_id, filters)
		)
		civilization.load_more_requested.connect(
			func(layer_id: String) -> void: civilization_load_more_requested.emit(layer_id)
		)
		civilization.restart_requested.connect(
			func(layer_id: String) -> void: civilization_restart_requested.emit(layer_id)
		)
		civilization.retry_requested.connect(
			func(layer_id: String) -> void: civilization_retry_requested.emit(layer_id)
		)
		civilization.layer_cleared.connect(
			func(layer_id: String, reason_code: String) -> void:
				civilization_layer_cleared.emit(layer_id, reason_code)
		)
		civilization.credentials_help_requested.connect(
			func() -> void: civilization_credentials_help_requested.emit()
		)
		civilization.set_population_pressed_no_signal(_population_enabled)
	$NarrativeSelector.variant_selected.connect(
		func(variant_id: String) -> void: narrative_variant_selected.emit(variant_id)
	)
	$Controls/ZoomIn.pressed.connect(func() -> void: zoom_in_requested.emit())
	$Controls/ZoomOut.pressed.connect(func() -> void: zoom_out_requested.emit())
	$Controls/Reset.pressed.connect(func() -> void: reset_requested.emit())
	$Controls/Focus.pressed.connect(func() -> void: focus_requested.emit())
	$Controls/Speed1.pressed.connect(func() -> void: _select_speed(1.0))
	$Controls/Speed2.pressed.connect(func() -> void: _select_speed(2.0))
	$Controls/Speed4.pressed.connect(func() -> void: _select_speed(4.0))
	$Controls/Speed8.pressed.connect(func() -> void: _select_speed(8.0))
	$Controls/PlayFixture.pressed.connect(func() -> void: play_fixture_requested.emit())
	$Playback/Play.pressed.connect(func() -> void: _press("play"))
	$Playback/Pause.pressed.connect(func() -> void: _press("pause"))
	$Playback/PreviousEvent.pressed.connect(func() -> void: _press("previous_event"))
	$Playback/NextEvent.pressed.connect(func() -> void: _press("next_event"))
	$Playback/PreviousTick.pressed.connect(func() -> void: _press("previous_tick"))
	$Playback/NextTick.pressed.connect(func() -> void: _press("next_tick"))
	$Playback/JumpToTick.pressed.connect(func() -> void: _press("jump_tick"))
	$Playback/JumpToEvent.pressed.connect(func() -> void: _press("jump_event"))
	$Playback/ReturnToLive.pressed.connect(func() -> void: _press("return_live"))
	$Playback/SpeedQuarter.pressed.connect(func() -> void: _select_speed(0.25))
	$Playback/SpeedHalf.pressed.connect(func() -> void: _select_speed(0.5))
	$Playback/Speed1.pressed.connect(func() -> void: _select_speed(1.0))
	$Playback/Speed2.pressed.connect(func() -> void: _select_speed(2.0))
	$Playback/Speed4.pressed.connect(func() -> void: _select_speed(4.0))
	$Playback/Speed8.pressed.connect(func() -> void: _select_speed(8.0))
	$Playback/Speed16.pressed.connect(func() -> void: _select_speed(16.0))
	$EventLog.seek_requested.connect(
		func(tick: int, sequence: int) -> void: event_seek_requested.emit(tick, sequence)
	)
	$EventLog.explain_requested.connect(
		func(tick: int, sequence: int, event_id: String) -> void:
			explain_requested.emit(tick, sequence, event_id)
	)
	$Timeline.seek_requested.connect(
		func(tick: int, sequence: int) -> void: timeline_seek_requested.emit(tick, sequence)
	)
	var civilization_timeline = get_node_or_null("CivilizationTimeline")
	if civilization_timeline != null:
		civilization_timeline.seek_requested.connect(
			func(tick: int) -> void: civilization_timeline_seek_requested.emit(tick)
		)
		civilization_timeline.marker_window_requested.connect(
			func(
				from_tick: int,
				to_tick: int,
				evidence_class: String,
				owner_id: String,
				layer: String
			) -> void:
				civilization_marker_window_requested.emit(
					from_tick, to_tick, evidence_class, owner_id, layer
				)
		)
		civilization_timeline.marker_load_more_requested.connect(
			func(
				from_tick: int,
				to_tick: int,
				evidence_class: String,
				owner_id: String,
				layer: String
			) -> void:
				civilization_marker_load_more_requested.emit(
					from_tick, to_tick, evidence_class, owner_id, layer
				)
		)
		civilization_timeline.catalogue_requested.connect(
			func(evidence_class: String, owner_id: String) -> void:
				civilization_catalogue_requested.emit(evidence_class, owner_id)
		)
		civilization_timeline.catalogue_load_more_requested.connect(
			func(evidence_class: String, owner_id: String) -> void:
				civilization_catalogue_load_more_requested.emit(evidence_class, owner_id)
		)
		civilization_timeline.recorded_mode_changed.connect(
			func(enabled: bool) -> void: civilization_recorded_mode_changed.emit(enabled)
		)
	var debugger = $DebuggerPanel
	if debugger != null and debugger.has_signal("focus_requested"):
		debugger.focus_requested.connect(
			func(tick: int, sequence: int, event_id: String) -> void:
				debugger_focus_requested.emit(tick, sequence, event_id)
		)
	if debugger != null and debugger.has_signal("provenance_requested"):
		debugger.provenance_requested.connect(
			func(lineage_kind: String, subject_id: String, owner_id: String) -> void:
				debugger_provenance_requested.emit(lineage_kind, subject_id, owner_id)
		)
	var branch = $BranchPanel
	if branch != null:
		branch.return_requested.connect(func() -> void: return_previous_run_requested.emit())
		branch.open_parent_requested.connect(func() -> void: open_parent_branch_requested.emit())
		branch.open_child_requested.connect(
			func(child_run_id: String, fork_tick: int) -> void:
				open_child_branch_requested.emit(child_run_id, fork_tick)
		)
		branch.load_more_children_requested.connect(
			func() -> void: load_more_branches_requested.emit()
		)
	var generational = get_node_or_null("GenerationalPanel")
	if generational != null:
		generational.population_toggled.connect(
			func(enabled: bool) -> void: set_population_enabled(enabled)
		)
		generational.set_population_enabled(_population_enabled)
		generational.section_selected.connect(
			func(section: String) -> void: demographic_section_selected.emit(section)
		)
		generational.load_more_requested.connect(
			func() -> void: demographic_load_more_requested.emit()
		)
		generational.agent_selected.connect(
			func(agent_id: String) -> void: generational_agent_selected.emit(agent_id)
		)
		generational.lineage_tab_selected.connect(
			func(tab: String) -> void: lineage_tab_selected.emit(tab)
		)
		generational.lineage_entry_selected.connect(
			func(kind: String, native_kind: String, ref_id: String) -> void:
				lineage_entry_selected.emit(kind, native_kind, ref_id)
		)
		generational.back_requested.connect(func() -> void: lineage_back_requested.emit())
	var credentials = get_node_or_null("CredentialsPanel")
	if credentials != null:
		credentials.apply_requested.connect(
			func(inspection_token: String, debug_token: String) -> void:
				credentials_apply_requested.emit(inspection_token, debug_token)
		)
		credentials.forget_requested.connect(func() -> void: credentials_forget_requested.emit())
	var bookmarks = $BookmarksPanel
	if bookmarks != null:
		bookmarks.add_requested.connect(
			func(note: String) -> void: bookmark_add_requested.emit(note)
		)
		bookmarks.jump_requested.connect(
			func(tick: int, sequence: Variant) -> void: bookmark_jump_requested.emit(tick, sequence)
		)
		bookmarks.delete_requested.connect(
			func(index: int) -> void: bookmark_delete_requested.emit(index)
		)
		bookmarks.edit_requested.connect(
			func(index: int, note: String) -> void: bookmark_edit_requested.emit(index, note)
		)
	call_deferred("_log_acceptance_controls")


func _log_acceptance_controls() -> void:
	if not is_inside_tree():
		return
	await get_tree().process_frame
	await get_tree().process_frame
	for entry in [
		["zoom_in", $Controls/ZoomIn],
		["zoom_out", $Controls/ZoomOut],
		["play", $Playback/Play],
		["pause", $Playback/Pause],
		["next_event", $Playback/NextEvent],
		["previous_event", $Playback/PreviousEvent],
	]:
		var control: Control = entry[1]
		var rect := control.get_global_rect()
		(
			ObserverLog
			. debug(
				"acceptance",
				(
					"control id=%s x=%s y=%s w=%s h=%s"
					% [
						entry[0],
						rect.position.x,
						rect.position.y,
						rect.size.x,
						rect.size.y,
					]
				),
			)
		)


func jump_tick_value() -> int:
	return int($Playback/JumpTick.value)


func jump_sequence_value() -> int:
	return int($Playback/JumpSequence.value)


func _press(action: String) -> void:
	ObserverLog.debug("ui", "control_pressed action=%s" % action)
	control_pressed.emit(action)


func _select_speed(speed: float) -> void:
	ObserverLog.debug("ui", "speed_selected speed=%s" % speed)
	speed_changed.emit(speed)
	speed_selected.emit(speed)


func set_run_id(value: String) -> void:
	$StatusBar.set_run_id(value)


func show_status(code: String, detail: String) -> void:
	$StatusBar.show_state(code, detail)


func append_event(event: Variant) -> void:
	$EventLog.append_event(event)


func append_events(events: Array) -> void:
	$EventLog.append_events(events)


func set_filters_from_focus(agent_id: String, location_id: String) -> void:
	$EventLog.set_filters(agent_id, "", location_id)


func replace_events(events: Array, focus_tick: int, focus_sequence: int, world: Variant) -> void:
	$EventLog.set_world(world)
	$EventLog.replace_window(events, focus_tick, focus_sequence)
	$Timeline.set_window(events, focus_tick, _live_tick, _selected_id)


func set_marker_enrichment(events: Array) -> void:
	$Timeline.set_enriched_events(events)


func set_branch_marks(ticks: Array) -> void:
	$Timeline.set_branch_points(ticks)


func marker_enrichment_types(budget: int = 3) -> Array:
	return $Timeline.enabled_enrichment_types(budget)


func note_live_tick(live_tick: int) -> void:
	_live_tick = live_tick
	$Timeline.set_live_tick(live_tick)


func note_selection(entity_id: String) -> void:
	_selected_id = entity_id
	$Timeline.set_selected(entity_id)
	var perspective = $PerspectiveControl
	if perspective != null and perspective.has_method("set_agent_id"):
		perspective.set_agent_id(entity_id)


func note_location_focus(location_id: String) -> void:
	var perspective = $PerspectiveControl
	if perspective != null and perspective.has_method("set_location_id"):
		perspective.set_location_id(location_id)


func note_follow(mode: String) -> void:
	var perspective = $PerspectiveControl
	if perspective == null:
		return
	if perspective.has_method("set_follow_agent"):
		perspective.set_follow_agent(mode == "agent")
	if perspective.has_method("set_follow_location"):
		perspective.set_follow_location(mode == "location")


func show_inspector(snapshot: Dictionary) -> void:
	$Inspector.show_agent(snapshot)


func show_civilization_inspector(summary: Dictionary) -> void:
	$Inspector.show_civilization(summary)


func clear_inspector() -> void:
	$Inspector.clear_agent()


func clear_for_source_switch() -> void:
	## Clear presentation chrome for a new ObserverSource. Bookmark files stay.
	$EventLog.replace_window([], 0, 0)
	$Timeline.clear_marks()
	clear_civilization_timeline()
	clear_inspector()
	clear_narrative_variants()
	note_selection("")
	close_debugger()
	var branch = $BranchPanel
	if branch != null:
		branch.set_busy(true)
	ObserverLog.debug("ui", "source_cleared")


func show_branch_panel(
	run_id: String,
	lineage: Dictionary,
	children: Array,
	next_cursor: Variant,
	reason_code: String,
	nav_depth: int,
) -> void:
	var branch = $BranchPanel
	if branch == null:
		return
	var payload := lineage.duplicate(true)
	payload["run_id"] = run_id
	branch.show_lineage(payload, children, next_cursor, reason_code, nav_depth)
	branch.set_busy(false)


func set_nav_depth(depth: int) -> void:
	var branch = $BranchPanel
	if branch != null:
		branch.set_nav_depth(depth)


func show_bookmarks(items: Array) -> void:
	var bookmarks = $BookmarksPanel
	if bookmarks != null:
		bookmarks.show_bookmarks(items)


func is_overlay_enabled(kind: String) -> bool:
	return $OverlayLegend.is_overlay_enabled(kind)


func set_overlay_enabled(kind: String, enabled: bool) -> void:
	$OverlayLegend.set_overlay_enabled(kind, enabled)


func set_narrative_variants(ids: Array) -> void:
	$NarrativeSelector.set_variants(ids)


func clear_narrative_variants() -> void:
	$NarrativeSelector.clear_variants()
	$EventLog.clear_event_focus()


func focus_narrative_event_ids(event_ids: Array) -> void:
	$EventLog.focus_event_ids(event_ids)


func open_debugger_payload(payload: Dictionary) -> void:
	$DebuggerPanel.open_payload(payload)


func open_debugger_lineage(payload: Dictionary) -> void:
	$DebuggerPanel.open_lineage_payload(payload)


func show_debugger_unavailable(reason_code: String) -> void:
	$DebuggerPanel.show_unavailable(reason_code)


func show_debugger_lineage_unavailable(reason_code: String) -> void:
	$DebuggerPanel.show_lineage_unavailable(reason_code)


func close_debugger() -> void:
	$DebuggerPanel.close_panel()


func note_credentials_result(ok: bool, reason_code: String) -> void:
	var credentials = get_node_or_null("CredentialsPanel")
	if credentials != null:
		credentials.note_result(ok, reason_code)


func set_credential_state(inspection_present: bool, debug_present: bool) -> void:
	var credentials = get_node_or_null("CredentialsPanel")
	if credentials != null:
		credentials.set_present(inspection_present, debug_present)


func apply_demographics(model: Variant) -> void:
	var panel = get_node_or_null("GenerationalPanel")
	if panel != null:
		panel.apply_demographics(model)


func apply_demographic_selection(row: Variant, state: String) -> void:
	var panel = get_node_or_null("GenerationalPanel")
	if panel != null:
		panel.apply_selection(row, state)


func apply_lineage_panel(panel_name: String, data: Dictionary) -> void:
	var panel = get_node_or_null("GenerationalPanel")
	if panel != null:
		panel.apply_lineage(panel_name, data)


func set_generational_agent(agent_id: String) -> void:
	var panel = get_node_or_null("GenerationalPanel")
	if panel != null:
		panel.set_selected_agent(agent_id)


func set_generation_markers(markers: Array, run_id: String = "") -> void:
	var timeline = get_node_or_null("Timeline")
	if timeline != null and timeline.has_method("set_generation_markers"):
		timeline.set_generation_markers(markers, run_id)


func set_generational_panel_visible(value: bool) -> void:
	var panel = get_node_or_null("GenerationalPanel")
	if panel != null:
		panel.visible = value
		if value:
			panel.move_to_front()


func generational_panel_visible() -> bool:
	var panel = get_node_or_null("GenerationalPanel")
	return panel != null and panel.visible


func is_generational_overlay_enabled(kind: String) -> bool:
	var legend = get_node_or_null("OverlayLegend")
	return legend != null and bool(legend.is_overlay_enabled(kind))


func show_demographic_inspector(row: Variant) -> void:
	var inspector = get_node_or_null("Inspector")
	if inspector != null and inspector.has_method("show_demographics"):
		inspector.show_demographics(row)


func population_enabled() -> bool:
	return _population_enabled


func set_population_enabled(enabled: bool) -> void:
	var changed := enabled != _population_enabled
	_population_enabled = enabled
	var generational = get_node_or_null("GenerationalPanel")
	if generational != null:
		generational.set_population_enabled(enabled)
	var civilization = get_node_or_null("CivilizationPanel")
	if civilization != null:
		civilization.set_population_pressed_no_signal(enabled)
	if changed:
		ObserverLog.debug("acceptance", "population_toggle_state enabled=%s" % enabled)
		population_toggled.emit(enabled)


func set_civilization_layer_enabled(layer_id: String, enabled: bool) -> void:
	var panel = get_node_or_null("CivilizationPanel")
	if panel != null:
		panel.set_layer_enabled(layer_id, enabled)


func apply_civilization_layer(layer_id: String, state: Dictionary) -> void:
	var panel = get_node_or_null("CivilizationPanel")
	if panel != null:
		panel.apply_layer_state(layer_id, state)


func set_civilization_owner(owner_id: String) -> void:
	var panel = get_node_or_null("CivilizationPanel")
	if panel != null:
		panel.set_selected_owner(owner_id)


func selected_civilization_owner() -> String:
	var panel = get_node_or_null("CivilizationPanel")
	if panel != null and panel.has_method("selected_owner"):
		return str(panel.selected_owner())
	return ""


func clear_civilization_views(reason_code: String = "cleared") -> void:
	var panel = get_node_or_null("CivilizationPanel")
	if panel != null:
		panel.clear_all_states(reason_code)


func civilization_panel_visible() -> bool:
	var panel = get_node_or_null("CivilizationPanel")
	return panel != null and panel.visible


func set_civilization_timeline_context(
	run_id: String,
	owner_id: String,
	debug_present: bool,
	inspection_present: bool,
) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.set_context(run_id, owner_id, debug_present, inspection_present)


func refresh_civilization_timeline() -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.refresh()


func apply_civilization_timeline_catalogue(state: Dictionary) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.apply_catalogue(state)


func apply_civilization_timeline_markers(state: Dictionary) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.apply_markers(state)


func note_civilization_timeline_tick(tick: int, live_tick: int = -1) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline == null:
		return
	var next_live := _live_tick if live_tick < 0 else live_tick
	timeline.set_span(tick, next_live)
	timeline.set_playback_state(tick, -1, 0)


func note_civilization_playback_state(accepted_tick: int, target_tick: int, skipped: int) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.set_playback_state(accepted_tick, target_tick, skipped)


func set_civilization_population_context(model: Variant) -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.set_population_context(model)


func clear_civilization_timeline() -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.clear_all()


func clear_civilization_timeline_private() -> void:
	var timeline = get_node_or_null("CivilizationTimeline")
	if timeline != null:
		timeline.clear_private()


func focus_credentials() -> void:
	var credentials = get_node_or_null("CredentialsPanel")
	if credentials == null:
		return
	var debug = credentials.get_node_or_null("Column/Debug")
	if debug != null and debug.has_method("grab_focus"):
		debug.grab_focus()


func set_research_focus(state: Dictionary) -> void:
	var panel = get_node_or_null("ResearchFocusPanel")
	if panel != null and panel.has_method("set_research_focus"):
		panel.set_research_focus(state)


func research_focus_state() -> Dictionary:
	var panel = get_node_or_null("ResearchFocusPanel")
	if panel != null and panel.has_method("focus_state"):
		return panel.focus_state()
	return {}


func set_multiscale_state(resolved: Dictionary) -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null:
		panel.set_state(resolved)


func set_multiscale_available(available: bool, reason_code: String = "") -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null:
		panel.set_available(available, reason_code)


func set_multiscale_waiting(waiting: bool) -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null:
		panel.set_waiting_for_frame(waiting)


func bind_history_model(model: RefCounted) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("bind_model"):
		panel.bind_model(model)


func set_history_status(text: String) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("set_status"):
		panel.set_status(text)


func apply_history_runtime(runtime: Dictionary) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("apply_runtime"):
		panel.apply_runtime(runtime)


func apply_history_markers(rows: Array, state: Dictionary) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("apply_history_markers"):
		panel.apply_history_markers(rows, state)


func apply_history_render(model: Dictionary) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("apply_history_render"):
		panel.apply_history_render(model)


func apply_history_plan(plan: Dictionary) -> void:
	var panel = get_node_or_null("HistoryMapPanel")
	if panel != null and panel.has_method("apply_history_plan"):
		panel.apply_history_plan(plan)


func history_panel() -> Node:
	return get_node_or_null("HistoryMapPanel")


func set_multiscale_claims(enabled: bool) -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null and panel.has_method("set_claims_enabled"):
		panel.set_claims_enabled(enabled)


func set_multiscale_institution_owner(owner_id: String) -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null and panel.has_method("set_institution_owner"):
		panel.set_institution_owner(owner_id)


func multiscale_lens() -> String:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null and panel.has_method("current_lens"):
		return str(panel.current_lens())
	return ""


func set_multiscale_plan(plan: Dictionary) -> void:
	var panel = get_node_or_null("MultiscalePanel")
	if panel != null and panel.has_method("apply_plan"):
		panel.apply_plan(plan)


func multiscale_research_enabled() -> bool:
	var panel = get_node_or_null("MultiscalePanel")
	return panel != null and panel.has_method("research_enabled") and bool(panel.research_enabled())


func set_diplomacy_conflict_context(run_id: String) -> void:
	var panel = get_node_or_null("DiplomacyConflictPanel")
	if panel != null and panel.has_method("set_run_id"):
		panel.set_run_id(run_id)


func set_diplomacy_conflict_visible(enabled: bool) -> void:
	var panel = get_node_or_null("DiplomacyConflictPanel")
	if panel != null:
		panel.visible = enabled
		if enabled and panel.get_parent() != null:
			panel.get_parent().move_child(panel, -1)
		ObserverLog.debug("ui", "diplomacy_panel_visible enabled=%s" % enabled)
	if not enabled:
		clear_diplomacy_conflict()


func apply_diplomacy_conflict(states: Dictionary, lineage: Dictionary = {}) -> void:
	var panel = get_node_or_null("DiplomacyConflictPanel")
	if panel != null and panel.has_method("apply_state"):
		panel.apply_state(states, lineage)


func clear_diplomacy_conflict() -> void:
	var panel = get_node_or_null("DiplomacyConflictPanel")
	if panel != null and panel.has_method("clear"):
		panel.clear()


func diplomacy_conflict_selected() -> Dictionary:
	var panel = get_node_or_null("DiplomacyConflictPanel")
	if panel != null and panel.has_method("selected"):
		return panel.selected()
	return {}


func set_economy_visible(enabled: bool) -> void:
	var panel = get_node_or_null("EconomyPanel")
	if panel != null:
		panel.visible = enabled
		if enabled and panel.get_parent() != null:
			panel.get_parent().move_child(panel, -1)
	if not enabled:
		clear_economy()


func apply_economy(states: Dictionary, catalog: Dictionary = {}) -> void:
	var panel = get_node_or_null("EconomyPanel")
	if panel != null and panel.has_method("apply_state"):
		panel.apply_state(states, catalog)


func set_economy_scope_bounds(tick: int, latest_index: int) -> void:
	var panel = get_node_or_null("EconomyPanel")
	if panel != null and panel.has_method("set_scope_bounds"):
		panel.set_scope_bounds(tick, latest_index)


func clear_economy() -> void:
	var panel = get_node_or_null("EconomyPanel")
	if panel != null and panel.has_method("clear"):
		panel.clear()


func economy_selection() -> Dictionary:
	var panel = get_node_or_null("EconomyPanel")
	if panel != null and panel.has_method("window_selection"):
		return panel.window_selection()
	return {}


func set_research_modes_visible(enabled: bool) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null:
		panel.visible = enabled
		if enabled and panel.get_parent() != null:
			panel.get_parent().move_child(panel, -1)
		if enabled and panel.has_method("log_acceptance_controls"):
			panel.call_deferred("log_acceptance_controls")
	if not enabled:
		clear_research_modes()


func apply_research_modes(states: Dictionary) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("apply_states"):
		panel.apply_states(states)


func set_research_modes_context(run_id: String) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("set_run_id"):
		panel.set_run_id(run_id)


func set_research_modes_scope(tick: int, window_start: int) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("set_scope"):
		panel.set_scope(tick, window_start)


func set_research_modes_busy(busy: bool) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("set_busy"):
		panel.set_busy(busy)


func set_research_history_active(active: bool) -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("set_history_active"):
		panel.set_history_active(active)


func clear_research_modes() -> void:
	var panel = get_node_or_null("ResearchModesPanel")
	if panel != null and panel.has_method("apply_states"):
		panel.apply_states({})


func configure_institutions(origin: String, token_resolver: Callable) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("configure"):
		panel.configure(origin, token_resolver)


func set_institutions_supported(supported: bool) -> void:
	_institutions_supported = supported
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("set_supported"):
		panel.set_supported(supported)


func set_institutions_credentials(debug_present: bool) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("set_credentials"):
		panel.set_credentials(debug_present)


func set_institutions_context(run_id: String, epoch: int, generation: int) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("set_context"):
		panel.set_context(run_id, epoch, generation)


func set_institutions_perspective(active: bool, generation: int) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("set_perspective"):
		panel.set_perspective(active, generation)


func set_institutions_world_boundary(boundary: int, partial: bool) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null and panel.has_method("set_world_boundary"):
		panel.set_world_boundary(boundary, partial)


func set_institutions_visible(enabled: bool) -> void:
	var panel = get_node_or_null("InstitutionsPanel")
	if panel != null:
		if enabled:
			panel.open_panel()
		else:
			panel.close_panel()
	var toggle := get_node_or_null("StatusBar/Column/Row/InstitutionsToggle")
	if toggle is Button:
		toggle.button_pressed = enabled


func _log_culture_toggle(toggle: Button) -> void:
	var rect := toggle.get_global_rect()
	ObserverLog.info(
		"acceptance",
		"control id=culture_toggle x=%s y=%s w=%s h=%s" % [
			rect.position.x, rect.position.y, rect.size.x, rect.size.y,
		],
	)


func set_culture_supported(supported: bool) -> void:
	_culture_supported = supported
	if not supported and _culture_panel != null:
		_culture_panel.visible = false


func set_culture_visible(value: bool) -> void:
	if _culture_panel != null:
		if value:
			_culture_panel.open("researcher", "")
		else:
			_culture_panel.close()


func culture_visible() -> bool:
	return _culture_panel != null and _culture_panel.visible


func apply_culture_traits(rows: Array, coverage: String) -> void:
	if _culture_panel != null:
		_culture_panel.apply_traits(rows, coverage)


func apply_culture_detail(text: String, badge: String) -> void:
	if _culture_panel != null:
		_culture_panel.apply_detail(text, badge)


func set_culture_playing(playing: bool) -> void:
	if _culture_panel != null:
		_culture_panel.set_playing(playing)


func clear_culture_knowledge() -> void:
	if _culture_panel != null:
		_culture_panel.clear()


func set_culture_perspective(active: bool, owner_id: String) -> void:
	if _culture_panel != null:
		_culture_panel.set_perspective(active, owner_id)


func set_culture_status(text: String) -> void:
	if _culture_panel != null:
		_culture_panel.set_status(text)


func select_culture_family(family: String) -> void:
	if _culture_panel != null:
		_culture_panel.select_family(family)


func _log_institutions_toggle(toggle: Button) -> void:
	if toggle == null or not is_instance_valid(toggle) or not toggle.visible:
		return
	var rect: Rect2 = toggle.get_global_rect()
	(
		ObserverLog
		. debug(
			"ui",
			(
				"control id=institutions_toggle x=%s y=%s w=%s h=%s"
				% [rect.position.x, rect.position.y, rect.size.x, rect.size.y]
			),
		)
	)


func institutions_visible() -> bool:
	var panel = get_node_or_null("InstitutionsPanel")
	return panel != null and panel.visible
