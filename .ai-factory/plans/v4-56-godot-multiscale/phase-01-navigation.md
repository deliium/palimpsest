# Phase 1: Presentation scope and camera navigation

Plan: [index.md](index.md)  
Tasks: 1–3  
Depends on: none

## Objective

Let a researcher move among five explicit views of the current frame via the
existing observer controls and a new scale bar. An optional research store is
not needed to open any view.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/observer/scale.py`, `clients/godot-observer/scripts/presentation/scale.gd` | `OBSERVER_SCALE_PROFILES`, `level_for_population`, `to_pixels` | The mirrored population profiles are a separate existing contract; reuse coordinate conversion. |
| `clients/godot-observer/scripts/view/camera_rig.gd`, `clients/godot-observer/scripts/view/world_view.gd` | `zoom_step`, `focus_on`, `show_world`, `replace_sought_frame`, `focus_agent`, `focus_location` | Existing camera and frame lifecycle; no second world or camera. |
| `clients/godot-observer/scripts/main.gd`, `clients/godot-observer/scripts/ui/ui_layer.gd` | `_ready`, `_on_location_focus`, follow callbacks, existing event and world signals | Composition point; existing follow, timeline, and focus behavior need to survive. |
| `clients/godot-observer/scripts/net/fixture_player.gd`, `clients/godot-observer/scripts/net/session.gd` | `play_into`, `_adopt_frame`, `_apply_sought_frame`, `_apply_live_event` | Fixtures bypass Session; incremental live events can precede the next full frame. |
| `clients/godot-observer/tests/test_multiscale_presentation.gd` | Existing presentation contract tests | Protect the population-profile and rendering-LOD regressions. |

## Files to Change

| Path (under `clients/godot-observer/`) | Action | Required change |
|---|---|---|
| `scripts/presentation/multiscale_navigation.gd` | Create | Pure lens selection and scope resolution. |
| `scripts/view/camera_rig.gd`, `scripts/view/world_view.gd` | Modify | One interruptible camera transition and a read-only view target adapter. |
| `scripts/ui/multiscale_panel.gd`, `scenes/ui/multiscale_panel.tscn` | Create | Five accessible selectors, breadcrumbs and scope/availability chrome. |
| `scripts/ui/ui_layer.gd`, `scenes/ui/ui_layer.tscn`, `scripts/main.gd` | Modify | Wire intent, rendered state, input, and normal observer lifecycle. |
| `scripts/net/fixture_player.gd` | Modify | Return bounded local display context from the existing fixture playback path. |
| `tests/test_multiscale_navigation.gd`, `tests/run_protocol.gd` | Create/modify | Register new headless cases. |

## Task 1: Define five presentation scopes

### Intent and implementation

1. Define a closed, client-local `Agent → Location → Settlement → Region →
   World` vocabulary in `multiscale_navigation.gd`. Start at Location with no
   entity selected and the existing map/camera untouched. All five buttons are
   always reachable, including in an unregionalized run.
2. Maintain preferred `entity_id`, `location_id`, `settlement_candidate_id`
   and `region_id` under the current run/source epoch, independently of the
   active lens. Resolve chosen scopes against the **displayed** frame. Use the
   observer body `entity_id` for placing an agent and its frame-provided
   `agent_id` for event filters; never synthesize either. Use exact world
   location and configured region membership. A journey does not move a body
   into a destination before arrival. Keep dead/absent selected IDs available
   for historical back-navigation but do not draw an absent body.
3. Current-scope precedence is an explicit selection for the target lens,
   then its exact ancestor/anchor from the selected body/location, then the
   scope's chooser. An explicit new map selection clears inconsistent child
   preferences; zooming out and back without a new selection preserves them.
   Do not pick the first region, first settlement, or nearest location. Region
   chooser includes **Unassigned** only for real locations with no region.
   World covers all locations including unassigned ones.
4. Settlement is a lens over a selected physical location. If Phase 2 provides
   an exactly anchored candidate at that location, add its analytical badge
   and candidate link; otherwise label it **Settlement view · Location
   context** and say candidate evidence is unavailable. A non-candidate location
   is never renamed a settlement. If the frame has no applicable location,
   show the chooser, not an inferred parent. Clear selections on run/branch
   or fixture/live source replacement, while retaining the chosen lens; a seek
   or a reconnect within the same run/source re-resolves IDs.

### Contract, failures and verification

- `set_lens(lens) -> bool` rejects unknown lenses without state change;
  `resolve(frame_world, settlement_rows) -> Dictionary` returns lens, typed
  scope ID, exact anchors, chooser/availability state and breadcrumb targets.
  Run/source reset is explicit. State is memory-only; no URL, persistence or
  backend configuration fields. Leave `observer-scale-v1`, its mirror and
  population thresholds intact. Source: Original Request and `.ai-factory/ARCHITECTURE.md`
  § Key Principles / Versioned Extension Contract.
- Headless: test all lenses at empty, sparse and two-region worlds, unassigned
  locations, stale/absent/cross-run IDs, pre-arrival and post-arrival, verified
  and absent candidate, and a World → Agent round trip.
- Run `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`.
  Expect `godot_protocol_tests failed=0`; neither selections nor missing data
  create facts or move the accepted cursor. Navigation model emits no logs.

## Task 2: Add interruptible camera framing

### Intent and implementation

1. In `world_view.gd` expose a pure target calculation using `_centers` and
   current token positions already displayed. Agent: one present token at
   detail zoom 2.0; Location/Settlement: anchor center plus its existing local
   layout bounds, default 1.0 if only a point; Region/World: bounding rect of
   member location centers (World includes unassigned). Empty scopes have no
   camera target. Ignore non-finite geometry. Never use an analytical hull.
2. In `camera_rig.gd` add `transition_to(center, target_zoom, animate = true)`;
   interpolate position and zoom together with one cancellable 220 ms
   ease-in-out tween. Fit multi-point targets against the canvas viewport with
   48 px minimum padding and 1 px extent floor. Keep normal optical range
   0.35–2.5; permit a lower **fit** floor of 0.05 solely to frame broad scopes.
   From below normal zoom, wheel/keyboard steps use the fit floor until back
   in range, without snapping. Clamp and make incomplete fits pannable.
3. Kill the previous tween on new lens/target, source replacement, manual
   pan/zoom, reset and existing follow/focus takeover. Render from the
   **current** interpolated transform when interrupted. Do not re-fit on
   every playback tick: reframe only on explicit scale/target transition or a
   user-requested reframe. Existing follow applies only in Agent/Location;
   suspend its camera motion at coarser lenses and resume on drill-in while
   retaining the follow setting. Do not disable or stall playback. Avoid
   playing entrance effects solely because of zoom.

### Contract, failures and verification

- A zero-size viewport, missing/dead token or unresolved region produces
  no transition and keeps the camera usable. Provide an instant path when
  animation is disabled (used by headless tests) and a keyboard-reachable
  reframe affordance. Manual optical zoom **never** selects a lens. Source:
  Original Request; `docs/observer.md` § Layout and privacy.
- Extend `tests/test_multiscale_navigation.gd` for bounded broad/degenerate
  fits, rapid reversal, pan cancellation, follow suspension, and changing
  playback frames without camera reset. Use the Task 1 command; expect zero
  failures and only one live camera tween. Debug logs use action/reason codes
  and lens only; no camera target identities or private content in new logs.

## Task 3: Wire the scale bar, drill-down and existing controls

### Intent and implementation

1. Instance `MultiscalePanel` in `ui_layer.tscn`; add a compact scale bar with
   visible selected state, tooltip/accessible text, keyboard Tab/Enter and a
   breadcrumb for resolved anchors. Expose `lens_requested`, `scope_requested`
   and `reframe_requested`; give `main.gd` sole ownership of dispatch into the
   navigation model and camera. Scale changes do not call seek, follow
   selectors, playback selectors, or transport methods.
2. Add click-to-select through the existing location/agent focus signals
   at fine scales; an explicit **Open Agent/Location/Settlement/Region**
   control and breadcrumb perform drill-down. Coarse glyphs introduced in
   Task 6 call the same scope intent. A scope chooser lists only known items
   and shows a truncation state if bounded; preserve existing location finder
   for full access. Unresolved or unplaced rows do not emit a camera intent.
3. Wire accepted `world_replaced`, `frame_sought` and `playback_bundle_ready`
   refreshes after world application; pair them with Session's accepted
   `v4_scope_changed` normalization, not pending seek intent. On incremental
   `live_event` ahead of a full frame, keep normal rendering and immediately
   clear prior cursor sidecars; mark aggregate panels as waiting for a full
   frame until the existing live refresh arrives. Invalidate on
   `source_cleared` and when the run or source epoch changes.
4. `FixturePlayer.play_into` returns local displayed world, last valid
   cursor and up to 200 parsed local event metadata rows from its existing
   replay pass; its existing callers may ignore the return. On successful
   `_play_fixture`, use this as an explicitly offline scope; no Session
   reads or server seek are issued from fixture rows. Restore normal scope on
   the next accepted network frame. Preserve playback, selection/focus
   filters, event stepping, bookmarks, credentials and Research UI deep
   links. In a network scope, event rows only seek through the existing
   event navigation when explicitly clicked. Do not re-emit agent/location
   click signals while updating controls.

### Contract, failures and verification

- Debug trace records lens transition, scope kind and result code only; no
  event body, tokens, request URL or analyzed subjects. Missing world disables
  scope actions with visible explanation; missing optional research data never
  disables lens buttons. Invalid/absent UI intents do not change session state.
  Source: Original Request; `docs/godot-civilization-overlays.md` § Historical
  playback; `.ai-factory/ARCHITECTURE.md` § LLM and outer composition.
- Add UI signal/keyboard cases to `tests/test_multiscale_navigation.gd` and
  preserve existing `tests/test_focus_playback.gd` and
  `tests/test_observer_graphical_controls.gd`. Run the Task 1 command; expect
  identical timeline/session cursor, transport and credential state before
  and after a five-lens round trip, with camera/selection navigation available.

## Phase Risks and Mitigations

- Confusing map lens with population profile or playback LOD: use a separate
  typed lens vocabulary, with no writes to either existing detail setting.
- A follow update could fight a coarse lens tween: gate follow camera motion
  by lens, preserving the user's setting and target.

## Phase Completion Checklist

- All five selectors and drill paths work with frame-only data.
- The pinned headless suite passes; update Tasks 1–3 in `index.md` only.
