# Phase 3: Godot modes and historical playback

Plan: [index.md](index.md)  
Tasks: 5–7  
Depends on: Phase 1 / Tasks 1–2 and Phase 2 / Tasks 3–4

## Objective

Show three selectable, inspectable data modes over the accepted observer frame, with paced historical playback, visible evidence limits, and synchronous privacy clearing.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/net/session.gd` | `request_diplomacy_conflict`, `_request_diplomacy_conflict_via_session`, `configure_credentials`, `enter_history`, `seek_history_tick`, `_adopt_frame`, `_apply_sought_frame` | Credential-bound sidecar pattern and single accepted replay authority |
| `clients/godot-observer/scripts/protocol/urls.gd`, `clients/godot-observer/scripts/net/http_client.gd` | `ObserverUrls._build`, `get_json`, `_pump`, `cancel_active` | Query keys are allowlisted; the shared queue retains tokens until it pumps |
| `clients/godot-observer/scripts/main.gd` | `_on_perspective`, `_on_labels_cleared`, `_on_multiscale_scope_changed`, `_on_history_mode_changed`, `_on_history_state_changed` | Accepted generation, perspective state and lifetime integration |
| `clients/godot-observer/scripts/net/history_map_source.gd`, `clients/godot-observer/scripts/ui/history_timeline_model.gd` | Existing pin, marker paging, range validation | Reuse the historical timeline and ordinary events scan |
| `clients/godot-observer/scripts/protocol/v4_objective_models.gd`, `clients/godot-observer/scripts/net/v4_objective_source.gd` | `ecological-state` support | Existing wire decoder/admission for managed stock facts |
| `clients/godot-observer/scripts/presentation/economy_view.gd`, `clients/godot-observer/scripts/view/world_view.gd` | `EconomyView.place`, `centers_snapshot`, layout set/clear pairs | Keep overlays separately placed and independent of frame/camera |
| `clients/godot-observer/tests/test_history_map_integration.gd`, `clients/godot-observer/tests/test_diplomacy_conflict_source.gd` | Accepted-history and fake transport patterns | Exercise frame and network races headlessly |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `clients/godot-observer/scripts/protocol/research_modes_models.gd`, `clients/godot-observer/scripts/net/research_modes_source.gd` | Create | Closed page decoder, current-scope only request reducer and authorization class |
| `clients/godot-observer/scripts/net/version_client.gd`, `clients/godot-observer/scripts/ui/status_bar.gd`, `clients/godot-observer/scripts/net/session.gd` | Modify | Capability discovery and session-scoped HTTP transport |
| `clients/godot-observer/scripts/protocol/urls.gd` | Modify | Allow only the two new query keys required by the research route |
| `clients/godot-observer/scripts/net/http_client.gd` | Modify | Allow the fixed status codes needed for research page-limit fallback and budget chrome |
| `clients/godot-observer/scripts/main.gd`, `clients/godot-observer/scripts/ui/ui_layer.gd`, `clients/godot-observer/scenes/ui/ui_layer.tscn` | Modify | Mode/perspective/timeline integration and mount the workspace |
| `clients/godot-observer/scripts/ui/research_modes_panel.gd`, `clients/godot-observer/scenes/ui/research_modes_panel.tscn` | Create | Mode controls, lane status/details, pagination and history Play/Pause |
| `clients/godot-observer/scripts/presentation/research_modes_view.gd`, `clients/godot-observer/scripts/view/research_modes_layer.gd` | Create | Pure placement/grouping and a retained draw layer |
| `clients/godot-observer/scripts/view/world_view.gd` | Modify | Set/clear/render the separate map layer |
| `clients/godot-observer/tests/test_research_modes_source.gd`, `clients/godot-observer/tests/test_research_modes_integration.gd` | Create | Strict source parser, view rules, privacy and history integration |
| `clients/godot-observer/tests/run_protocol.gd` | Modify | Register both suites |

## Task 5: Build the gated Godot reader and perspective boundary

### Intent
Make unauthorized, stale, cross-mode and cross-perspective results ineligible before display or store.

### Implementation Steps
1. In `version_client.gd` parse the `research_modes` capability and exact schema string; propagate support using `status_bar.gd` capability signals. Missing or mismatched protocol => no workspace network traffic. Add `boundary` and `window_start` to `ObserverUrls._build`'s existing query allowlist; use `build_get` and pass no credential through query or source intent. Keep the shared URL builder GET-only. Allow `invalid_observer_v4_query` and `observer_research_budget_exceeded` explicitly in `HttpClient.SAFE_ERROR_CODES` for the page-limit retry and neutral budget label; never expose arbitrary server details.
2. Add a per-session `ResearchModesSource` and a dedicated `HttpClient` owned by `Session`, following `_history_sidecar_get` and `_history_sidecar_clear`. Do not use shared `_request_path` for research lanes: its HTTP queue can pump stored credentials after the UI changes. Bind each intent to `(run, session HTTP epoch, credential generation, accepted scope generation, boundary, through_sequence, mode, perspective generation, family, page)` plus a monotonic transport request ID. `Session` resolves `_token_for` only when submitting the one active request. Gate at intent creation, immediately before dispatch, before admitting a result, and before paint. Associate completion with the original request ID; `cancel_active` clears the research transport, and stale completions cannot retire a new slot or publish. No credentials in URLs, intent state, offline fixtures, bookmarks, or browser storage.
3. Connect accepted scope to `v4_scope_changed`. Require the accepted full frame from `_adopt_frame`, `_apply_sought_frame` or `_accept_playback_bundle`. Reject true event prefixes; the existing final-event normalization remains eligible. When `Session._apply_live_event` emits the next accepted increment, invalidate/retract workspace data before `WorldView.play_event` begins reducing that event (connect a pre-reduction signal/handler ahead of the current `live_event` draw handler). Wait for the next accepted full frame rather than pairing old sidecar contents with a reduced map. A slider target, focus field or incoming event is never a request boundary.
4. Track *applied* agent perspective from `_on_perspective` and `_on_labels_cleared`; the editable agent ID is not the mode flag. Before any overlay work in `_on_perspective`, bump the generation, stop the research history timer, close the workspace, clear panel/map/selection/tooltips/legend/details/cursors, and cancel privileged reads. Invalidate every async callback even if HTTP is already in flight. Keep the workspace unavailable while any owner perspective is active; clearing perspective requires an explicit mode reopen. Apply the same synchronous clear on same-presence credential replacement, forget, run/session change, unsupported protocol, disconnect and workspace close.
5. Hold at most the current mode's rows (four pages of up to 25 rows per family); do not prefetch private evidence. Keep one network request active and hold latest-wins queued intents without tokens in `ResearchModesSource`; dispatch only after the active request retires and the next intent passes the gate again. Explicit **More** queues one continuation for its family only and cannot append after state changed. On clear, invalidate the generation and active request ID before canceling to eliminate reentrant/late callbacks. Do not clear the ordinary/history HTTP clients or cancel other observer operations.

### Required Interfaces and Contracts
- `ResearchModesSource.set_context(...)`, `request_scope(intent)`, `request_more(family)`, `clear(reason)` and `lane_changed(family, snapshot)` are new GDScript interfaces; closely follow Session's existing sidecar dispatch and HTTP result demultiplexing. `snapshot` contains scope, family, state, validated rows and continuation; no token.
- Researcher inspection only: science's ordinary experiment lane plus ecology, with retained science and epidemic restricted. Inspection plus debug tokens: all lanes enabled by the run. Agent perspective, offline or unsupported server: zero research-workspace requests. No mode/token fallback.

### Requirement Evidence
- Original Request — agent perspective privacy; `.ai-factory/ARCHITECTURE.md` — distinct research capabilities; `docs/godot-observer.md` — accepted cursor and in-memory credentials.

### Error Handling and Logging
- Treat malformed, denied, expired, conflicting or superseded response as lane-local and clear its rows, details and continuation. Show neutral restricted chrome for missing debug; do not probe the source. DEBUG fixed state codes and accepted scope only; omit row payload and restricted counts or identities.

### Tests
- `test_research_modes_source.gd`: use `ObserverUrls.build_get` to assert an encoded URL includes `boundary`, `window_start`, and only allowed query keys. Deny on offline/no capability, missing inspection/debug, unsupported schema, true prefix and agent context. Test response family/type/limit/version mismatches, stale seek, same-presence credential replacement, active-plus-queued cancellation during perspective entry, late completion after reopen, scope-bound More, and single active request. Verify a pending ordinary GET survives research clear.

### Acceptance Criteria
- No research result can dispatch, be retained, paint or reappear while agent perspective is active, even with a valid debug credential still held by Session and an old response arriving late.

### Verification
- Import classes and run `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; expect `godot_protocol_tests failed=0` with new source suite registered.

## Task 6: Add the three researcher views

### Intent
Display each mode's evidence clearly with no fabricated spatial links or meaning, and keep presentation separate from authoritative playback and selection.

### Implementation Steps
1. Mount the default-closed panel with `SCIENCE`, `EPIDEMIC`, `ECOLOGY` mode buttons. Only one mode is active; mode change cancels the prior readers and clears all their UI/map state before drawing new rows. Use stable control IDs for browser tests. Each lane shows evidence class, accepted tick, applicable source window, and a distinct restricted/disabled/uncaptured/outside-coverage/partial/empty/status label.
2. Science: display retained hypotheses and models in separate distribution lists/counts grouped by the native available owner or declared context. Map exact hypothesis context as a hollow marker labeled “declared context”; map actual experiment origin with a separate solid mark. Diffusion and theory support use off-map grouped relationship rows that expose provenance, stage, polarity and retention window. Do not invent owner locations, links, causal tests, or support scores.
3. Epidemic researcher: mark current body phase and use a separate panel list for transitions and a receipt-tick progression series. Use fixed labels/icons for latent, active and immune and distinct onset/end/removal; colored paint is accompanied by labels. For bodies placed by the accepted frame use exact matching body/location IDs. Symptom history without a location remains list-only. No arrow or inferred transmission edge.
4. Ecology: show frame resource quantity/unit even without a managed match (renewability unverified). Show the effective capacity and damage only on matching managed rows. Give depletion and recovery separate markers; keep degradation and recorded disaster effects distinct in the legend and detail panel. Present source quantity and damage values before/after only for recorded transitions. Rows with no exact location remain selectable in an Unplaced section. Any lane with continuation or local page/glyph caps shows loaded coverage, not a total or a confirmed empty state.
5. Build `ResearchModesView.place(rows, centers, accepted_world)` with exact anchor lookup, stable offsets for coincident markers and deterministic ordering. Cap visible map glyphs at 256 across the active mode and label overflow; cap retained panel data via Task 5. In `world_view.gd`, set/clear only new layout values; redraw on accepted scope/data changes and let existing camera transforms handle motion. Selection opens details, never seeks, changes camera, or alters the accepted world.

### Required Interfaces and Contracts
- Panel signals `research_mode_selected`, `research_modes_closed`, `research_more_requested`, `research_jump_requested`, `research_history_play_requested`, `research_history_pause_requested`. Add a distinct rendered state for ordinary context, objective evidence, restricted objective simulation data and detached analytical/subjective evidence.
- A row with no native geometry cannot add markers regardless of selection or camera; do not persist selected rows. On normal mode switches the base frame, transport and camera remain unchanged.

### Requirement Evidence
- Original Request — all three mode contents; `docs/godot-observer.md` — evidence classes and retained historical rendering; science source documentation in Task 2.

### Error Handling and Logging
- Gate rendering from the current source generation only. Treat missing anchors as unplaced and unavailable values as unknown, not zero. Only fixed category/availability and boundary markers for browser diagnostics.

### Tests
- `test_research_modes_integration.gd`: assert default close, lane legend separation, deterministic overlap handling, missing/opaque anchors, quantity vs capacity, equal-time ordering, mode close clearing without changing base frame/camera, and perspective transition clearing details, paint and selections. Use authored wire fixture rows in addition to browser native artifacts.

### Acceptance Criteria
- All three modes have distinct, readable views and exact map placement where available. Unplaced evidence remains usable in the panel.

### Verification
- `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; expect both new suites and standard observer regressions to pass.

## Task 7: Integrate history controls and existing objective sources

### Intent
Allow all three modes to move backward, forward and play through acknowledged saved boundaries while never crossing the pinned head.

### Implementation Steps
1. Keep the panel active when `Session.enter_history()` pins the run head, unlike the diplomacy sidecar. Attach to existing `HistoryTimelineModel` tick, generation and period controls. On seek pending, keep the last accepted map labeled at its original tick; update mode view only in the matching accepted full-frame path. Reuse accepted history scope in live-to-replay transitions; no second transport, local tick mutation, prefetch, or merging with existing historical lanes.
2. For `SCIENCE` experiment occurrences, dispatch the Task 2 bounded `GET /observer/events?event_type=experiment_resolved&from_tick=W&to_tick=B-1&include_scan_cursor=true&limit=25` (retry once with limit 1 on the existing `limit_exceeds_maximum` problem). Send no query at `B=0`. Reuse history-map keyset/scanned cursor validation with the existing event decoder and the same scope/generation checks as Task 5. Use `W=max(0,B-32)` and validate the echoed inclusive window, exact domain kind and continuation progress. If more pages exist, show loaded coverage until completion; a hidden or calibration receipt never enters this lane.
3. For `ECOLOGY` levels, use `OBJECTIVE/ecological-state?tick=B&limit=25` through the dedicated research transport and reuse the existing V4 objective decoder/continuation shape, without creating another `V4ObjectiveSource` request queue. If that well-formed first page receives `invalid_observer_v4_query`, retry once with limit 1 for deployments with smaller configured limits; keep the chosen limit for continuation. Establish snapshot quantity/unit from the accepted frame immediately, then enrich only on resource ID and location match at the same boundary. Disabled, denied, loading, or partial managed evidence leaves base quantities intact with an explicit coverage label. Do not read cache from the existing objective panel. Apply Task 5's page cap independently.
4. Implement workspace **Play history** / **Pause history** on the existing historical state, while regular playback controls keep their previous behavior. `_dispatch_history_target` already carries a caller intent ID to `_handle_history_state_response`; emit `history_frame_accepted(intent_id, tick, epoch)` only after `_apply_sought_frame` because `history_runtime_snapshot` currently carries no ID. A one-shot 750 ms timer may call `seek_history_tick(displayed_tick + 1, research_intent_id)` only at an idle acknowledged boundary and after enabled first pages settle. Apply a 5-second deadline to the owned accepted-frame wait and to first-page settlement; timeout pauses with a neutral reason. No wait for More pages. Stop at pinned head, seek failure, manual tick/generation/period changes, range refresh, mode switch, credential change, perspective, run change, history exit or live return. Add `cancel_research_history_intent(intent_id)` in `Session`: remove only matching pending work, or retire the matching active intent so its existing ID check rejects late HTTP; preserve and dispatch a different queued manual intent. Mark lanes with terminal failed/unavailable/empty states settled; do not treat a superseded seek or old ready notification as the requested acknowledgement.
5. For ordinary experiment occurrences, outside history use the existing explicit event seek; inside history use `seek_history_tick(receipt_tick + 1)`. Private/mapped transition rows offer only a boundary jump to `T+1`. Analytical/subjective publication rows do not create event markers. Validate target within the pinned range using `_history_model.in_range`; explicit click only.

### Required Interfaces and Contracts
- One accepted replay authority (`Session._adopt_frame` / `_apply_sought_frame`). Panel shows requested and accepted separately; at boundary `B` it can include only receipt ticks `< B`. The timer is UI pacing, never a simulation clock.
- Past science gaps remain unavailable at that exact boundary. Disaster/environment and epidemic series are latest verified window up to that accepted boundary; window width is 32 receipt ticks, not lifetime. A play session is pinned until the existing explicit refresh/exit.

### Requirement Evidence
- Original Request — historical playback; `docs/godot-observer.md` — Historical map mode; `docs/observer.md` — ordinary event selectors, V4 representations, exact receipt and boundary semantics.

### Error Handling and Logging
- A failed seek keeps the prior verified tick and pauses autoplay. Return to live uses existing session semantics and discards history-specific state. No cross-run render on re-open. Accepted boundary, requested boundary and fixed playback reason codes are sufficient for DEBUG.

### Tests
- Extend `test_research_modes_integration.gd` using `test_history_map_integration.gd` style: delayed/out-of-order and wrong-ID ready replies, pause during an in-flight step with a separate manual seek queued, autoplay and head stop, exact receipt boundary, terminal lane errors vs deadline, captured-empty and paginated windows, missing science publication, base quantity with unavailable/partial managed data, live-event invalidation before draw and fresh full-frame recovery. Assert no traffic after perspective switch.

### Acceptance Criteria
- Scrub, step, autoplay and return-live work across all three modes with no evidence advanced before its corresponding accepted frame. Sensitive receipt details are never requested by an ordinary event seek.

### Verification
- `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; expect `godot_protocol_tests failed=0`. Task 8 verifies the same controls through Web export.

## Phase Risks and Mitigations
- A source can race mode selection, history exit or credential changes. Clear synchronously and reject stale generations at request, response and paint.
- Playback can outrun sidecar pages. Pace from confirmed accepted frames and settled first pages with a bounded failure timeout.

## Phase Completion Checklist
- All three views, strict negative perspective checks and playback tests pass under pinned Godot.
- Mark Tasks 5–7 in [index.md](index.md) after verification.
