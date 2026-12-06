# Phase 3: Bounded rendering and event bursts

Plan: [index.md](index.md) · Tasks: 7–9 · Depends on: none (may be verified independently of comparison)

## Objective

Large accepted frames and dense ordered event bursts remain inspectable in the single-threaded Web observer. Rendering may aggregate or settle motion; evidence and accepted cursor semantics stay exact.

## Current-Code Evidence

| Path below `clients/godot-observer/` | Existing seam |
|---|---|
| `scripts/net/stream_client.gd` | `_process` drains every queued packet synchronously; per-envelope signal is the ordering boundary. |
| `scripts/net/session.gd`, `scripts/protocol/reducer.gd` | Catch-up and live-unpause also drain synchronously. `_apply_live_event` advances the accepted cursor before emitting; `world_view.play_event` applies the reducer, which currently scans `world.agents` and `world.items`. |
| `scripts/main.gd` and `scripts/view/world_view.gd` | `world_replaced`, `frame_sought`, `live_event` fan out to view, event log, and follow; `WorldView.set_presentation_detail` already uses `full`, `reduced`, `snap`, `aggregate`. |
| `scripts/view/agent_layer.gd`, `scripts/view/agent_token.gd` | Agent tokens are rebuilt, slot calculation scans occupants, and hiding names alone doesn't reduce per-agent drawing. |
| `scripts/view/object_layer.gd`, `scripts/view/label_overlay.gd`, `scripts/view/effects_layer.gd` | Existing icon selection, separate subjective captions, effect limits and item-motion cleanup. |
| `scripts/ui/event_log.gd`, `scripts/protocol/playback.gd` | 200 retained log lines and user request/automatic presentation policy; exact event/detail/seek split. |
| `export_presets.cfg` and `docs/godot-observer.md` (repo root) | Pinned 4.7.2 Compatibility Web, no threads. |

## Files to Change

| Path below `clients/godot-observer/` | Action / role |
|---|---|
| `scripts/presentation/render_lod.gd`, `scripts/view/render_icon_batch.gd` | New presentation budget planner and instanced icon batches. |
| `scripts/view/world_view.gd`, `scripts/view/agent_layer.gd`, `scripts/view/agent_token.gd`, `scripts/view/object_layer.gd`, `scripts/view/label_overlay.gd`, `scripts/view/camera_rig.gd` | Apply frame/lens/zoom-scoped plans, retain canonical position lookup and selection. |
| `scripts/protocol/reducer.gd`, `scripts/view/effects_layer.gd`, `scripts/net/stream_client.gd`, `scripts/net/session.gd`, `scripts/main.gd`, `scripts/ui/event_log.gd` | Indexed event reduction, bounded resumable ingest, post-reducer clusters, cleanup and batched log/follow redraw. |
| `tests/test_render_lod.gd`, `tests/test_render_bursts.gd`, `tests/run_protocol.gd` | Register structural bounds and observation/cursor parity tests. |

## Task 7: Index accepted frames and apply deterministic agent LOD

### Implementation steps and contracts

1. Place pure LOD decisions in `render_lod.gd`; combine existing presentation detail with zoom (Godot `Camera2D.zoom.x`: enter distant at ≤0.65, exit at ≥0.80) and visible density. Prefer near `full` for small scenes, cap near density at 256 individually actionable tokens (including pinned), and use distant aggregation for remaining agents. Keep aggregate mode when explicitly selected by the existing playback policy. Re-evaluate only when quantized viewport/LOD/frame changes, not each camera tween step; selection/follow overrides the usual budget ordering.
2. On `WorldView.show_world` and `replace_sought_frame`, bind reducer actor/item ID lookups to the accepted frame independently of visual plans, then build the display location/slot and spatial-cell indices. In `ObserverReducer`, replace linear `_agent` / `_move_item` lookup with indices invalidated by frame replacement and kept correct whenever an event changes indexed membership; retain existing reducer mutation rules. This work is independent of which tokens are drawn. Update old/new location slots and cells via dirty IDs on moves, deaths and arrival; reserve deterministic slots without per-move roster sorting. Use accepted placements and current centers; hidden or unplaced entities never acquire guessed positions. Cache layout per exact topology/layout generation. Resolve inspector and overlay/follow positions through the index even when no token exists. Preserve the existing Region/World lens visibility and click rules; do not route aggregate clicks to agent commands or history seek.
3. Aggregate by visible projected spatial cell (fixed 64 px screen-space grid for the frozen viewport generation). Use sorted nearest-visible buckets with a hard cap of 256 cluster glyphs; if cap exceeded, increase cell size by powers of two until all visible placed representatives fit, and show off-screen/unknown counts separately without drawing them. Show the count, label as rendered agents, and keep aggregate clicks zoom/focus-local only. Preserve actionable selected/followed agents with exact IDs, including through zoom and seeking; a displayed anchor is neither a new entity nor a network seek. Avoid double-counting individually pinned agents.
4. Stage dense render-plan work per process frame, with at most 256 rows or 3 ms per slice (whichever first), and one generation-bound pending plan. Include index population, glyph selection, label work and buffer fill in the slice budget, not only node creation. Coalesce dirty IDs by generation; camera invalidation restarts only the viewport pass, not the accepted ID index. Publish the completed render plan atomically and apply later dirtiness in subsequent slices; sustained movement cannot postpone the first plan indefinitely. Clear outstanding work on source reset, exact seek replacement or scope change; hide stale layers under a visible `Rendering` state while building the new plan. Semantic acceptance, seek acknowledgements and reducer mutation do not wait for renderer work. Small frames keep their usual synchronous presentation. JSON parsing/frame validation is a separate synchronous measurement in Task 11; a visual work slice is not evidence of bounded parse latency.

### Errors, tests, and acceptance

Valid but unplaced bodies are counted separately; do not fabricate hit targets. Aggregate/debug outputs expose only counts, queue age and budget reasons. Test mixed concentrated/spread 5,000-body frame, zoom hysteresis, aggregate conservation and deterministic ID ordering, followed/selected IDs, topology/slot reuse, movement/death/seek and clear mid-build, plus unchanged semantic digest for a normal fixture. Run the pinned suite (Task 10). Acceptance: no roster-proportional token creation or per-move roster sorting; inspector and acknowledged frames remain exact.

## Task 8: Batch icons and budget labels/animation

### Implementation steps and contracts

1. Implement `render_icon_batch.gd` using reused `MultiMeshInstance2D` buffers grouped by existing loaded local icon texture (or the existing fallback texture/material). Batch non-interactive agent glyphs and static item/structure icons; cap batches to the closed existing icon catalogue plus one fallback, and cap visible static instances at 2,048, selected first, then viewport distance and stable ID. Maintain exact hit-tests by index; dense static overflow is counted in a clearly labeled display indicator, not silently erased from the inspector. Only update instance transforms/colors on dirty data and reuse buffers by generation; never allocate one CanvasItem per dense icon.
2. Enforce a combined 64-name-label budget at near zoom, 24 distant (cluster numerals separately bounded by glyph caps). Priority is selected/followed, focused site, then visible nonoverlapping labels in stable distance/ID order. Coalesce label inputs; preserve canonical/subjective distinction and immediate perspective clear. Nearby small-world icon/label semantics stay recognizable.
3. Maintain at most 32 active per-entity animation/effect tweens in `full`, eight `reduced`, none `snap`/`aggregate`. If over budget, cancel the oldest non-pinned animation, settle its final committed position, and release item/effect reservations. Distant/dense presentation uses immediate transforms and static bounded cluster markers; never substitute renderer interpolation for actual state. Reset old tweens on seek or perspective/source clear.

### Errors, tests, and acceptance

Fallback icon is explicit; no external atlas download. Validate texture fallback, actual live batch count, caps, hit target parity, selection priority, transition cleanup and semantic digest in `tests/test_render_lod.gd`. Use inverse transforms for batch hit testing; material slots that fail on Compatibility Web fall back to bounded static drawing, never thousands of nodes. Draw-call qualification belongs to Task 11; Task 8 completes on pinned local structural tests. Acceptance: all caps hold under overflow, selection still resolves exact data, and `export_presets.cfg` remains thread-free.

## Task 9: Bound event ingest, clustering, and redraw

### Implementation steps and contracts

1. Apply an ordered drain budget of 128 packets/events or 4 ms per process frame (checked between parse/apply calls). `stream_client.gd:_process` leaves unread packets on the same peer and aborts an old drain when a signal resets it. In `session.gd`, reuse the same budget for the `catch_up` page loop and `play()`'s resume loop, processing one bounded page at a time. Serialize live intake during catch-up, requesting the next page or refreshing state only after the current page has drained and the accepted exclusive cursor is known. If the paused buffer overflowed, recover from the accepted cursor using the existing catch-up, without copying the entire backlog. For an actual post-upgrade 1013/transport loss resume only on the current run and live epoch; don't retry permanent permission failures. Do not advance the accepted cursor on queue admission, change the server protocol, or drop accepted receipts. Resume/seek/source reset must invalidate all pending work of an older epoch.
2. In `WorldView.play_event` retain ordered reducer application and collect render summaries after it. Cluster placed visible receipts by `(eight-tick bucket, allowed presentation category, projected cell)`, using one pinned viewport transform per cluster generation. Keep last two tick buckets and at most 256 active keys, with overflow and unplaced/unclassified separately counted. On projection or filter change discard old counters and show the new scope's exact coverage start; do not reuse or re-filter approximate counts or imply they cover the previous window. Deduplicate via native accepted occurrence delivery. Retain bounded representative references; detail uses existing event log/history reads with exact `(event_id, tick, sequence)` and no implicit seek.
3. Update aggregate visuals, the log and follow-camera at most once per frame; preserve exact reducer receipt order and the 200-row event-log tail. In `main.gd:_on_live_for_follow`, batch arrival/care presentation and apply follow camera at flush; preserve original evidence order and view state. Gate per-event geometry/log formatting on affected visible state, and emit aggregate DEBUG metrics only when requested. Reset clusters on history seeks, source and perspective change. When a native event window reloads, replace rather than add. Add tests for stream-close with outstanding pages, unpause after overflow, receive/seek race, and correct cluster coverage after filter/zoom change.

### Errors, tests, and acceptance

Add `tests/test_render_bursts.gd`: ordered dense burst beyond buffer/page limits, suspend/resume from accepted cursor, reset during envelope callback, pending effects cleanup, deterministic cluster bucket boundaries, filter/perspective isolation, log tail/filter/seek parity, stale work, and 200-row UI ceiling. Diagnostics are coalesced counts and bounded reason codes, never event text. Run the pinned suite (Task 10). Acceptance: accepted order, reducer state, cursor and event-log tail agree with the unclustered reference while frame work is bounded.

## Phase Risks and Mitigations

- Budgeting only nodes leaves an unbounded parse/dispatch loop; measure end-to-end through accepted HTTP frames and ordered WebSocket events.
- Server or parser limits may cap the reachable dense workload. Preserve scientific and authorization boundaries; use the full public transport in qualification and report any unsupported shape.

## Phase Completion Checklist

- Execute Tasks 7–9 tests before marking the matching index entries.
