# Phase 2: Replay-derived map facts and retained historical evidence

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1 / Tasks 1–2

## Objective

Use an accepted replay frame for physical map state and separately resolve
each optional historical lane against its own evidence contract. No lane
may synthesize or silently shift the selected world boundary.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `clients/godot-observer/scripts/protocol/multiscale_models.gd` | `summarize_frame` already orders layout locations and summarizes living and traveling bodies, structures and journeys. |
| `clients/godot-observer/scripts/net/civilization_source.gd`, `clients/godot-observer/scripts/protocol/civilization.gd` | Exact overlay request, publication continuation, typed overlay models and coverage. |
| `clients/godot-observer/scripts/net/multiscale_source.gd`, `clients/godot-observer/scripts/net/v4_objective_source.gd` | Authenticated, strictly parsed V4 reads and revision-scoped continuations; existing mode-specific result state. |
| `src/api/observer_v4_retained.py`, `src/api/observer_v4_service.py`, `src/api/routes/observer_v4.py` | `_trade` verifies the publication anchor; `_envelope` pages by row key, with the corridor before the window. Paging before selecting a window can miss the requested data. |
| `src/api/routes/organization.py`, `src/simulation/organization_lineage_query.py` | `select_organization_lineage_nodes` currently selects all visible nodes and sorts by opaque ID. |
| `src/api/routes/civilization_analytics.py` | `civilization_analytics_transitions` pages earliest target windows first; `through_tick` bounds **target start**, not target close. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `clients/godot-observer/scripts/presentation/history_map_plan.gd` | Create | Pure accepted-frame facts and lane assembly; no HTTP or scene mutation. |
| `clients/godot-observer/scripts/net/history_map_source.gd` | Modify | Isolated current-target GET queue, retained identities and coverage. |
| `clients/godot-observer/scripts/protocol/history_map_models.gd` | Create | Validated history lane DTOs and the two native artifact projections; reuse existing parsers for common contracts. |
| `clients/godot-observer/scripts/main.gd`, `clients/godot-observer/scripts/ui/history_map_panel.gd` | Modify | Feed accepted immutable data and current capability/scope into the history read model; opt-in digest input. |
| `src/api/routes/observer_v4.py`, `src/api/observer_v4_service.py`, `src/api/observer_v4_retained.py` | Modify | Bound the existing anchored trade projection by a selected window before pagination. |
| `src/api/routes/organization.py`, `src/simulation/organization_lineage_query.py`, `src/api/routes/civilization_analytics.py` | Modify | Exact first-observation and target-window selectors within current readers. |
| `tests/unit/test_observer_v4_api.py`, `tests/unit/test_organization_lineage_api.py`, `tests/unit/test_civilization_analytics_api.py` | Modify | Prove filtered paging/authorization and verify legacy calls. |
| `clients/godot-observer/tests/test_history_map_source.gd`, `clients/godot-observer/tests/test_history_map_evidence.gd` | Create | Exact temporal/evidence joins, bounded reads and cancellation. |
| `clients/godot-observer/tests/run_protocol.gd` | Modify | Register evidence suites in this phase. |

## Task 3: Assemble objective facts and isolate sidecar reads

1. In `HistoryMapPlan.from_frame(world)` build stable location and region
   keys, per-location living counts, framed structures and active journeys,
   using the same count and body-placement rules as the multiscale
   `summarize_frame`. Use the frame's complete current roster, never follow
   `actor_id` into an unrelated current body. Only actual layout locations
   are eligible for zero-body counts. Distinguish living active travelers
   at their folded origin from destination occupancy and show journey
   phase/origin/destination exactly as provided. Route lines indicate
   endpoints and phase; no animation of progress. Registry/cohort figures are
   not inferred from bodies; this map's objective population is living bodies.
2. Extend `HistoryMapSource` for the accepted `(run, layout, B, credential
   generation, history epoch)` and requested lane; add owner or publication
   pin only where applicable. Reuse URL/origin/header helpers and typed
   civilization, V4, generation and event parsers. Keep one history sidecar
   HTTP slot, one current target read plan, fixed lane IDs, round-robin
   continuation among enabled lanes, and bounded sequential pages. Do not
   initiate optional reads while a new frame seek is queued; do not place them
   on the frame's transport queue. Suspend duplicate legacy multiscale/civilization
   sidecar fetching during history and leave their existing availability and
   preferences intact when returning. Generation/marker queries use their own
   pinned horizon/window identities within the slot. On a scope change remove
   old lane rows immediately, cancel invalid work, and reject late responses
   even when their tick happens to equal the new tick. Evict on run/layout,
   credential generation, or exit. Keep active boundary and at most one
   reusable retained trade-window bundle per active run/horizon; do not
   cache all scrub ticks. Tag it by window and returned revision. Reuse
   `http_client.gd` header and safe JSON/error helpers on the dedicated
   request slot; do not use the shared session `_http`. Explicitly cancel
   or release the dedicated active slot on invalidation (`clear_queue()`
   alone does not cancel an active `HTTPRequest`).
3. Optional evidence is nonblocking and bounded: 25 rows per successful page,
   at most four pages per endpoint selection and at most 100 retained rows per
   lane (markers and generation use their own phase-specific page sizes).
   Set an 8-second read deadline; yield to newer work on timeout or overload and
   offer explicit retry for the current scope (no automatic loops). If the
   endpoint documents a distinct page-limit error, retry the first request
   once at limit 1 then preserve that limit for all continuation pages.
   For V4 use its default if custom page sizing is rejected; never retry
   an invalid pin/continuation as a page-limit error. Parse
   before retaining data, enforce existing endpoint response limits and a
   1 MiB per-page upper bound where none is declared. Report `loading`,
   `available`, `empty`, `partial`, `unavailable`, or `off` with a closed
   reason code. Only known complete, exhausted coverage can be `empty`; if
   class-qualified rows are validated on an incomplete source, show those
   rows as partial. On malformed data, pin mismatch, source or auth failure,
   clear affected rows; a refresh starts a new pin. A capped prefix never
   proves absence. Log only lane, outcome, counts, timing, and safe error code.

**Tests and verification:** In `test_history_map_source.gd` and
`test_history_map_evidence.gd`, exercise complete objective aggregation,
independent inspection/debug credentials, timeout and explicit retry, run and
layout switches, stale/racing continuations, cursor/revision mismatch, hidden
rows, lane disable, and bounded 50-gesture bursts. Register both suites
before running the pinned headless suite from Phase 4. Expected: accepted base map draws before the optional
data, and late responses cannot alter it.

## Task 4: Attach all nine channels with explicit temporal meaning

Build each lane using the following table. In these routes, `B` is the
accepted exact world boundary and `H` the timeline head fixed on entry.
Renderers do not query native world state, unredacted events, or live owner
state; all non-frame data comes from the authorized GETs below.

| Lane | Source and selection | Interpretation and placement |
|---|---|---|
| Settlement growth / decline | Accepted frame occupancy and comparison from Task 6; analytical `/observer/civilization/overlays?tick=B&evidence_class=ANALYTICAL&layer=settlements` with fixed publication continuation. | Compare observed count endpoints even without capture. Distinguish settlement candidate `active`, `inactive`, `censored`, `insufficient_history` from location occupancy. Place at its explicit location only; earliest observed qualification is not founding. |
| Infrastructure | Accepted frame `structures`; V4 `/observer/representations/OBJECTIVE/infrastructure?tick=B` with revision and `after_key`. | Exact structures and, separately, assets by kind/status/integrity; location or explicit endpoint. Structure fallback is available when V4 assets are disabled; never infer asset IDs or duplicate totals. Respect the advertised V4 capability. |
| Migration | Accepted frame `agents[].journey`; exact-B civilization `OBJECTIVE` `migration` overlay for its trailing receipt window where captured. | Display active journeys and separate observed start/arrival/end counts. An ended journey is not arrival, a gap is not zero, and the link never represents an interpolated position. |
| Population | Accepted frame living bodies grouped at actual location; optional configured region grouping of the same rows. | Show counts and labeled endpoint difference; region counts use frame membership and include unassigned in a separate group. No assumed generation or interpolated density. |
| Trade routes | Read `/observer/representations/ANALYTICAL/trade?tick=H&window_index=W` only if V4 is advertised and debug authorized. Use the last fully elapsed 32-event-tick window `[W*32,(W+1)*32)` where `W = floor(B/32)-1`, only for `B >= 32`; pin the filtered revision. | Label publication boundary `H` and retrospective window next to observed transfer counts and directed corridor endpoints. Never use later windows or turn geography/local exchange into a route. Unanchored or mismatched reads are unavailable; no retained corridor rows does not assert that no trade occurred. |
| Organization emergence | `/organizations/historical-lineage?as_of=B&first_seen_boundary=B&limit=25`; pin `snapshot_digest`, `publication_id`, `as_of` and continuation. | Show owner-qualified subjects first observed at B. Never backdate from `creation_tick` or place at owner location. Report uncaptured owner coverage separately, even when the selected page has no rows. |
| Institutional changes | Exact-B analytical `institutions` civilization overlay and separately the selected owner's `SUBJECTIVE` institution markers at B. | Render analytical episode status and evidence boundaries; only a published marker proves a reported owner status change. If no matching marker is available, retain the analytical status without fabricating a transition. Place only at an explicitly typed physical witness. |
| Technology spread | Exact-B analytical `technology` civilization overlay and its explicit acquisition boundaries and attribution. | Show observed source-to-holder attribution only where the source is unique and typed. Draw a location link only if both historical endpoints are explicitly in the row. Otherwise list attribution or holder count as available, and preserve unknown/ambiguous/rediscovery labels. Do not substitute present owner positions. |
| Societal fragmentation | Existing `/civilization-analytics/windows` and `/transitions` with an explicit researcher-selected `snapshot` digest, `through_tick=B`, and pinned continuations. For `B >= 64`, find the last fully elapsed 32-tick target window `[floor(B/32)*32-32,floor(B/32)*32)` and its immediately previous window, then query `/transitions?target_window_start=<target start>`. Require both published windows to be `matched` with complete coverage; admit only edges between those two starts labeled `fragmentation`. | Label as analytical civilization-candidate fragmentation, show source/target IDs and explicit added/removed region references only. No geographic boundary or implied collapse; no linking across a gap. A complete nonmatching target slot must not reuse the previous result; display no candidate for that slot rather than infer a split. |

1. Add exactly three optional filters to the existing readers in the file
   table. Apply each before sorting/paging without mutating the publication.
   Preserve absent-filter bytes and the old revision/cursor fingerprints:
   - **Trade `window_index`:** permitted only for `ANALYTICAL/trade` with
     an explicit full `tick`, valid existing nonnegative integer limits and
     `32*(window_index+1) <= tick`. Pass it to `_trade` and filter after
     anchor verification, before materializing rows. Include the filter
     in the revision fingerprint only when present. Keep `after_key` scoped
     to that revision and the filtered rows; require every reply row to
     match W. Tests must put over a page of other-window rows before a
     positive target window in canonical key order.
   - **Organization `first_seen_boundary`:** nonnegative and at or before
     the resolved `as_of`; filter in `select_organization_lineage_nodes`,
     leaving the coverage fold at `as_of`. Include the selector only when
     supplied in `organization_query_fingerprint`. Require the response's
     digest/as-of and each row's first-observation boundary to match. Test a
     new emergence after a large earlier node set and rejection of a cursor
     replayed with another boundary.
   - **Civilization transitions `target_window_start`:** a nonnegative
     32-aligned tick, bounded by the pinned artifact and no later than
     `through_tick` if supplied. Combine with existing filters and include
     it in the purpose fingerprint only when supplied. Keep the existing
     digest, output schema and ordering. Client still proves source and
     target windows closed and correctly covered. Test more than a page of
     preceding transitions, a changed selector on continuation, and
     requests without the selector.
2. For native fragmentation reads, accept a trimmed lowercase 64-hex `snapshot`
   explicitly pasted/selected by the researcher for the current run only. Clear
   it on run replacement or access loss; do not poll, pick a revision by
   recency, generate one, or persist the selected artifact. Before the
   downstream pages, validate base summary digest/run and check `B` against
   `ticks_committed`; out-of-coverage returns unavailable, never clamp. Windows
   must actually close by `B` regardless of the transitions endpoint's
   `through_tick` semantics. If a bounded page scan cannot reach the selected
   slots/edges, display partial and never report no fragmentation. Keep added
   and removed region evidence separate from map coordinates.
3. For institutional changes use the existing `civilization.gd` marker parser and
   `/observer/civilization/markers` when subject owner is explicitly selected
   and its authorized exact publication can be pinned; use `from_tick=B`,
   `to_tick=B+1` (half-open), `evidence_class=SUBJECTIVE`, `layer=institutions` and the
   authorized `owner_id`. Select only `institution_transition` (the closed
   marker kind) with `seek_boundary == B`. Expose
   an owner-qualified marker lane separately; if the selected owner or
   publication is absent, use only analytical episode status at `B`. A
   retrospective episode's evidence start is not automatically a change marker.
4. Preserve each server's discovery, disabled, not-captured and coverage codes
   through a closed client mapping. Do not probe optional debug routes without
   the debug capability. Empty typed rows must never overwrite objective
   summaries. Keep an item list for supported facts with no place. Use explicit
   role/authority labels from published evidence only within its scope.

**Tests and verification:** Use typed positive fixtures from
`clients/godot-observer/fixtures/protocol/civilization/` where applicable; their
different run IDs are not a single historical run. Add positives and negatives
for all nine lanes, expired/gapped exact boundaries, capture-off, 31/32/33 trade
cutoffs, newer-than-B trade windows in the anchored artifact, unanchored trade,
organization backdating, ambiguous technology, and fragmentation target-start
versus target-close (future and missing slots). Match branch and publication IDs
before asserting a join. Run Phase 4's pinned suite and
`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_v4_api.py tests/unit/test_observer_civilization_api.py tests/unit/test_organization_lineage_api.py tests/unit/test_organization_lineage_history.py tests/unit/test_civilization_analytics_api.py tests/unit/test_civilization_publication.py tests/unit/test_civilization_transitions.py`.

## Phase Risks and Mitigations

- A completed-run artifact can describe older windows without proving a
  point-in-time observation: display its publication and source-window
  provenance separately from exact replay state.
- Long sealed artifacts can exceed the interactive page budget: surface partial
  coverage and retained positives; never reinterpret a cap as no data.

## Phase Completion Checklist

- Objective history works with inspection alone; all optional lane paths are
  scoped, timed, typed, and coverage-labeled.
- Focused checks pass and Tasks 3–4 are marked only in `index.md`.
