# Phase 3: Historical map rendering and configurable major markers

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phase 2 / Tasks 3–4

## Objective

Draw nine independently inspectable channels on the existing location map.
Make major committed events selectable timeline landmarks, with explicit
researcher controls and no inferred chronology.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `clients/godot-observer/scripts/view/world_view.gd`, `clients/godot-observer/scripts/view/multiscale_layer.gd` | Accepted frame render and location-based coarse presentation; borrow placement and input ownership rules. |
| `clients/godot-observer/scripts/ui/multiscale_panel.gd` | Read-only evidence/coverage UI and browser probe conventions. |
| `docs/observer.md` §§ Routes, Bounded playback | Ordered, observer-visible receipts, bounded event reads and tick-start semantics. |
| `src/api/routes/observer.py`, `src/api/observer_service.py`, `src/simulation/replay.py` | `list_observer_events`, `ObserverReadService.events`, `read_event_keyset_page` (already accepts `to_tick` and internal `after_sequence=-1`). |
| `src/observer/version.py` | Closed semantic event names and aliases. |
| `docs/godot-civilization-overlays.md` §§ Evidence classes, Historical playback | Coverage and proof rules for rendering retained classifications and lineages. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `clients/godot-observer/scripts/net/history_map_source.gd` | Modify | Bounded marker lane using the semantic event GET. |
| `clients/godot-observer/scripts/ui/history_map_panel.gd` | Modify | Major-marker settings/list and history-layer legend, comparison and inspect controls. |
| `clients/godot-observer/scripts/view/history_map_layer.gd` | Create | Exact accepted historical glyphs, edges, and evidence-class decoration. |
| `clients/godot-observer/scripts/view/world_view.gd` | Modify | Mount exact history draw layer on existing map; route focus without mutating playback. |
| `clients/godot-observer/scripts/view/camera_rig.gd`, `clients/godot-observer/scenes/world_view.tscn` | Modify | Existing gesture-owner routing and retained history draw node. |
| `src/api/routes/observer.py`, `src/api/observer_service.py`, `src/api/observer_schemas.py`, `tests/unit/test_observer_api.py` | Modify | Bounded optional journal window, confirmation and regression tests. |
| `clients/godot-observer/scripts/protocol/history_map_models.gd` | Modify | Strict window and scan-cursor validation before materializing markers. |
| `clients/godot-observer/tests/test_history_map_markers.gd`, `clients/godot-observer/tests/test_history_map_rendering.gd` | Create | Marker paging/preferences and all nine historical render-channel assertions. |
| `clients/godot-observer/tests/run_protocol.gd` | Modify | Register marker and rendering suites in this phase. |

## Task 5: Add configurable major-event markers

1. Add a closed presentation mapping from existing semantic names to researcher
   categories: Population (`AGENT_CREATED`, `AGENT_ENTERED_WORLD`, `AGENT_DIED`);
   Environment (`RESOURCE_NODE_DEPLETED`, `RESOURCE_NODE_RECOVERED`,
   `ENVIRONMENTAL_HAZARD_STARTED`, `ENVIRONMENTAL_HAZARD_ENDED`);
   Infrastructure and records (`PROJECT_COMPLETED`, `REPOSITORY_ESTABLISHED`);
   Movement and exchange (`JOURNEY_ARRIVED`, `EXCHANGE_COMPLETED`).
   Use literal constants from the existing event
   and parser catalog, never raw domain kinds or broad text matching. Start with
   Population, Environment and Infrastructure/records enabled; let users toggle
   every category independently, including none, and reset defaults. Keep these
   choices in the current client session only. Separately place organization,
   institution and fragmentation transitions in their evidence lanes; they are
   never promoted to journal events.
2. Extend `/observer/events` with optional paired inclusive `from_tick` /
   `to_tick` (bounded path only), because the existing public cursor has
   neither window bound nor a way to start at `(lower_tick,-1)`. Validate
   pair, duplicates, ordering, `to_tick - from_tick + 1 <= 32`,
   `to_tick < head.next_tick`, cursor inside
   the window, and reject `catch_up=true` and server event/agent/location
   filters in this mode (`observer_event_window_invalid` for invalid
   combinations; existing ahead-of-head error for upper bound). Start at
   `(from_tick,-1)` internally when no resume pair is given, pass
   `to_tick=Tick(to_tick)` to `read_event_keyset_page`, preserve hidden-type
   exclusion and read admission, and return the existing opt-in scan
   continuation only when the replay page proves `next_offset` is present.
   On bounded success set `event_window: {from_tick, to_tick}` explicitly in
   `ObserverEventPageOut`; omit it in legacy replies (`exclude_unset`).
   This distinguishes a real restricted empty page from a legacy server
   silently ignoring unknown query parameters. Translate the bounded
   replay read budget failure into an explicit retryable read error, not
   normal EOF. Keep existing route parameters, bytes and behavior when the
   new pair is absent. No new endpoint or journal schema.
3. Use the bounded GET with inspection authorization and `include_scan_cursor=true`.
   The window is the
   selected period intersected with the 32-boundary default block containing the
   displayed tick (if it falls outside the newly requested period, keep its
   accepted block until the requested seek succeeds), shifted into event-tick space by subtracting one from each
   boundary; exclude negative event ticks and `event_tick >= H`. This positions
   event `T` at finalized boundary `T+1`. Read when the window changes or an
   explicitly requested incomplete window retries; toggles filter already read
   rows. Do not use legacy event prefix seek for history markers. Dedupe receipt
   pairs across pages; order by `(event_tick, sequence)` and group at equal
   destination ticks while preserving the exact receipts and per-category counts
   available to inspect. If a proved location is absent, keep the marker on the
   timeline only. Highlight markers after the displayed tick as future navigation
   targets within the pinned run; never feed them into current map state.
4. Page at 50 rows (retry once with limit 1 on `limit_exceeds_maximum`).
   Keep one displayed page and a 16-entry previous-cursor stack; First and
   Next can reach the full interval via explicit clicks. Do not auto-scan
   every page. Show “No matching markers on this page” with Next enabled
   when the window continues; a filtered later page must be reachable even
   after many non-matching receipts. Distinguish “end of window” from a
   claim that all previous pages were empty. Changing enabled categories
   filters the current page without a network read; disabling all stops
   requests and displays off. Reset page/cursor state on window, run,
   layout or inspection epoch change.
5. Reuse the strict event-page boundary field checks in
   `multiscale_models.gd`; the base `Protocol.parse_event_page` does not
   validate `run_id` or preserve `scan_cursor`. Require echoed window/run,
   integral keys strictly ordered after the request cursor and within the
   requested window, matching count/limit, and a non-null continuation
   equal to the last visible key (unfiltered server path). A missing echo
   displays unsupported; a nonadvancing/malformed cursor or mixed-window
   page fails closed. No end-of-window assertion after a read failure.
   Use existing `layout_id`, hide raw event bodies and location-free markers
   remain nonspatial. The dedicated slot cannot block a seek. In logs use
   counts, durations and status codes only.

**Contract and verification:** Original Request's configurable markers plus
`docs/observer.md` cursor/visibility contracts. In `test_history_map_markers.gd`,
cover duplicate pairs, multiple receipts per tick, 0/head bounds, changes of
filter or period while requests are pending, sparse/dense windows, legacy
response without echo, invalid scan cursor, a late matching marker after
several no-match pages, missing location, and a click that sends exactly
`tick=T+1`. Register the marker suite and run the pinned protocol suite;
confirm no debug-only, hidden or raw event endpoint calls.
In `tests/unit/test_observer_api.py` cover the zero sequence at the lower
bound, empty ticks, filtered hidden rows, true EOF versus full page, advancing
head without sliding the range, and invalid selector combinations. Run
`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_api.py tests/unit/test_observer_replay.py`.

## Task 6: Draw evidence using exact state and spatial anchors

1. Mount the retained `HistoryMapLayer` in `WorldView` using the same location
   layout/camera and V4-56 hit-target and input ownership conventions. Feed it one
   immutable display snapshot from the latest accepted boundary and replace rows
   atomically per lane. Remove old overlays as soon as their scope becomes stale;
   retain loading/availability indicators. The renderer must not update
   trajectories, opacity, population, borders, or structure integrity between
   frames to suggest an intermediate simulation state. Camera-only smooth pan and
   zoom are permitted. Clear history draw/input state on exit.
2. Show nine toggles with an evidence legend and a per-lane status/count. Use
   occupied counts and infrastructure anchors as location glyphs, active migration
   and proved trade/technology endpoints as styled links, and establishment,
   change, loss and fragmentation as labeled evidence rows. Draw geometry only
   when all necessary endpoints are explicitly present in validated evidence and
   the accepted layout. List unplaced rows without inventing headquarters,
   locations, hulls, route paths, or territories. Give objective, subjective and
   analytical rows distinct labels and styles; show finalized/sample/window
   provenance and the actual data tick/range in the details. Reuse V4-56 scale
   focus for clicks (one gesture owner); evidence inspect neither seeks nor
   changes mode. Only timeline controls and marker selection seek.
   For unplaced evidence, use a non-geographic details track: group organization
   first observations by their true boundary; render attributable technology
   as source-token → holder/knowledge-token with acquisition boundary, and
   confirmed fragmentation as source-candidate → target-candidate within its
   closed window. Use labels/arrows, never map coordinates, and show no link
   for rows that lack proof.
3. Provide a **Pin comparison** action storing at most one accepted objective
   count map and its tick, run/layout, and credential epoch. At a later
   displayed boundary show signed per-location population changes with both
   endpoints; when examining an earlier tick keep the labels and calculate
   `displayed − pinned`, explicitly showing the direction. Without a baseline,
   label counts as current occupancy only. Display this as **occupancy change**
   even for a settlement candidate; separately show retained settlement status
   when captured. Do not interpret zero change as continuous occupation, a gap
   as decline, or compare analytical states when either required boundary lacks
   coverage. Unpin/clear by user action, source change, or credential epoch
   change. Do not retain full historic frames for comparison.
4. Size objective population glyphs from exact totals but label them in the
   inspect panel; bound drawing to 256 glyphs and 128 links for the active view.
   Sort by stable tie-break keys after existing scope filtering; report total
   available versus drawn and expose the retained list with bounded pages. Reuse
   draw nodes, redraw on frame/scope/lane changes rather than every idle frame,
   and never use render limits to alter scientific values. Browser verification
   probes record only counts, statuses, timings and displayed tick via the
   existing opt-in test hook.

**Contract and verification:** Original Request's nine visual channels and
no interpolation; Phase 2 table and `.ai-factory/ARCHITECTURE.md` authority
boundaries. In `test_history_map_rendering.gd`, assert one valid positive model
for each channel, plus unavailable/partial, missing endpoints, matched versus
mismatched ticks, known empty, comparison reversal, lane clearing, and cap order.
Register the render suite and run the pinned headless suite; assert geometry and counts change only at an
accepted boundary, independently of camera interpolation and rendering scale.

## Phase Risks and Mitigations

- An analytical cluster may be mistaken for geographic control: no derived
  territories or fabricated geometry; use coverage and unplaced evidence.
- A marker may be mistaken for state at the start of its event tick: use an
  explicit post-commit destination and keep marker data out of state rendering.

## Phase Completion Checklist

- All nine channels, comparison and marker settings are reachable from history
  mode and tested with positive and unavailable evidence.
- Required headless checks pass; update Tasks 5–6 in `index.md` only.
