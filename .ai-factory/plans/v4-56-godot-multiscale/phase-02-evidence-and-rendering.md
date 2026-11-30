# Phase 2: Cursor-scoped evidence and scale-specific rendering

Plan: [index.md](index.md)  
Tasks: 4–6  
Depends on: Phase 1 / Tasks 1–3

## Objective

Show the requested priorities at each lens using existing frames and GETs.
Keep objective facts, owner claims, and analytical classifications visibly
separate, including when an evidence lane is unavailable or unplaced.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/api/routes/observer.py`, `src/api/observer_service.py`, `src/observer/adapt.py` | `list_observer_events`, `ObserverReadService.events`, `HIDDEN_OBSERVER_EVENT_TYPES` | Visible events, actor-or-target and location filters, opt-in scan progress. No end-cursor filter; the view must clip. |
| `src/api/observer_service.py`, `src/persistence/orm.py`, `tests/unit/test_observer_api.py` | `_event_matches_agent`, `_reject_ahead`, `WorldEventOrm.sequence`, `test_observer_events_agent_id_matches_actor_or_target` | Body-ID filter semantics and a bounded keyset lower fence; the API does not require the prior sequence to be an actual event. |
| `src/api/observer_schemas.py`, `src/simulation/observer_civilization.py`, `src/simulation/civilization_rows.py` | `ObserverWorldStateOut`, `_location_rows`, `CivilizationSettlementRow`, `CivilizationMigrationRow`, `CivilizationInstitutionRow` | Physical location/body/structure facts, settled-location candidates, and evidence anchors have distinct meanings. |
| `src/api/routes/civilization.py`, `clients/godot-observer/scripts/protocol/civilization.gd` | `civilization_overlays`, `parse_overlay` | Exact finalized boundaries and publication-pinned continuations; reuse the typed decoder. |
| `src/api/observer_v4_schemas.py`, `src/api/observer_v4_retained.py` | `OrganizationRowOut`, `TradeRowOut`, `MacroSocietyRowOut`, `_organizations`, `_trade`, `_macro` | Organization rows have no geography, trade has logical endpoints and window index, macro-society windows have counts rather than boundaries. |
| `src/api/routes/borders.py`, `clients/godot-observer/scripts/view/border_overlay.gd` | `get_border_claims`, `get_borders_summary`, `_location_token` | Tokens can match exact displayed location identities, but the claim publication does not prove replay as-of. |
| `clients/godot-observer/scripts/net/session.gd`, `clients/godot-observer/scripts/net/v4_objective_source.gd` | `_token_for`, `_emit_v4_scope`, `credential_generation`, HTTP bounds | Compose a read source outside playback staging and use the established credential split. |
| `clients/godot-observer/scripts/protocol/urls.gd`, `clients/godot-observer/scripts/net/http_client.gd` | `ObserverUrls.build_get`, `build_headers`, `error_reason` | Reuse encoding and safe headers/errors; the current query allowlist lacks multiscale paging selectors. |
| `clients/godot-observer/scripts/ui/status_bar.gd`, `clients/godot-observer/scripts/net/version_client.gd` | `v4_representations_changed`, discovery payload | Subscribe to existing discovery instead of issuing an extra version request per scope. |
| `clients/godot-observer/scripts/view/world_view.gd`, `clients/godot-observer/scripts/presentation/civilization_plan.gd` | `set_presentation_detail`, `semantic_snapshot`, `build_semantic`, `draw_plan` | Semantic rows are separate from drawing; existing playback LOD and optional overlays must keep their behavior. |

## Files to Change

| Path (under `clients/godot-observer/`) | Action | Required change |
|---|---|---|
| `scripts/net/multiscale_source.gd`, `scripts/protocol/multiscale_models.gd` | Create | Single bounded read source and validation adapters for existing GETs. |
| `scripts/net/session.gd`, `scripts/main.gd` | Modify | Register the source, pass accepted display intent, dispatch through existing credential selection, and invalidate on lifecycle changes. |
| `scripts/protocol/urls.gd`, `tests/test_urls.gd` | Modify | Preserve the four new query selectors only for the exact observer read families that use them. |
| `scripts/presentation/multiscale_plan.gd`, `scripts/view/multiscale_layer.gd` | Create | Derive scope summaries and bounded draw/hit plans. |
| `scripts/view/world_view.gd`, `scenes/world_view.tscn`, `scripts/ui/multiscale_panel.gd`, `scenes/ui/multiscale_panel.tscn` | Modify | Reuse one map, add coarse drawing and separate evidence lanes. |
| `scripts/view/camera_rig.gd` | Modify | Arbitrate coarse click-versus-pan using bounded hit results from the new layer. |
| `tests/test_multiscale_source.gd`, `tests/test_multiscale_rendering.gd`, `tests/run_protocol.gd` | Create/modify | Register read-overtake, parsing, accuracy and render budget checks. |

## Task 4: Read and summarize objective events at the displayed cursor

### Intent and implementation

1. Add a session-owned `MultiscaleSource` with one dedicated `HTTPRequest` slot
   and a test sink. Session supplies its resolved `origin` and active layout ID
   and chooses headers with `_token_for` at dispatch, never storing tokens in
   queued intents, UI state or a new accessor. Construct only the named route
   paths with an encoded run ID; use `ObserverUrls.build_get`, including the
   existing paired-key encoding. In `urls.gd` allow `include_scan_cursor`
   only for observer events, `cursor` only for civilization overlays or
   border claims, and `revision` plus `after_key` only for the closed
   analytical representation paths. Keep inspection/debug selection outside
   the URL builder and reuse `http_client.gd`'s static `build_headers`.
   Use the accepted resolved origin only, no redirects, a five-second timeout,
   a 1 MiB objective body cap, and bounded JSON/row validation. Do not route
   through the session's general HTTP queue; this slot never stages or
   blocks playback.
2. Key every accepted response by source/run epoch, credential generation,
   accepted display `(tick, through_sequence)`, lens, scope, evidence intent,
   and request serial. Keep one queued scope intent (its lane order is
   objective events, settlement candidate and institutions, or trade,
   organizations and macro-society; separately submitted claims come last).
   Within a scope run the next lane when the current one finishes; replace
   the entire remaining queue with the newest scope intent. Reject
   superseded callbacks before parsing or emitting even a failure. Bind each
   completion to the dispatched immutable request serial, not the mutable
   current intent. On cancellation, invalidate that serial and disconnect its
   handler, cancel the request and release the slot synchronously; never wait
   for a cancellation callback. Clear rows immediately when scope changes;
   cancel and purge on run, branch, origin, fixture or credential changes,
   including credential replacement within the same run. Keep only the
   current, bounded result per lane; do not add disk/browser storage or
   cross-run cache. During continuous
   playback coalesce read starts to at most four per second; show pending
   while rendering the current frame with no stale rows. An explicit paused
   lens/target change may start immediately. A budget/authorization/malformed
   response is visible and offers manual retry, without a retry storm.
3. Use the authenticated `GET /v1/simulations/{run_id}/observer/events` with
   `include_scan_cursor=true`, `limit=50` and the session's active `layout_id`
   if selected. Agent sends the selected body's **`entity_id` as the value
   of the `agent_id` query key**. This corrects the Phase 1 event-filter
   assumption; consume `resolve(...).anchors.entity_id`, leaving the
   nullable `anchors.agent_id` available for display and other callers.
   Omit the read when no body anchor is available rather than requesting
   unfiltered events. A registered ID is not needed. Actor/target receipt coverage does not
   extend to a participant listed only in a journey or contact payload.
   Location and Settlement use `location_id`; Region and World
   use one unfiltered feed, with Region filtering exact origin/destination or
   journey endpoints locally. For display at full boundary `B`, take
   `[max(0,B-32), B)`; for `(T,S)`, take `[max(0,T+1-32), T]` and at `T`
   include only sequence `<= S`. For an interval starting at nonzero tick
   `X`, use the exclusive lower fence `(X-1, 2147483647)` (maximum stored
   signed `Integer` sequence; the route accepts a key, not an event ID).
   Omit both keys at tick 0. Full boundary 0 is known-empty without a request.
4. At Agent, Region and World, spend up to two of the four pages on the
   recent tail first: the last four ticks of the window, clipped at its
   lower and upper bounds. Reserve the remaining pages for the earlier
   disjoint interval; if the tail covers the whole window, spend all four
   there. Location and Settlement use up to four pages on the whole activity
   window. This makes recent receipts visible even if the earlier span
   exceeds budget, and preserves a truthful partial state if the tail itself
   is dense. Prioritize the newest *loaded* receipts; do not imply the
   newest overall when the relevant interval is incomplete.
5. Clip and account for each scanned interval independently. A validated
   delivered or scan key past its upper bound, or a valid response with no
   `scan_cursor` on the supported server, proves completion for that interval.
   Completion of one interval does not fill a gap in the other. Validate
   page run and count; progress fields are `scan_cursor.after_tick` and
   `after_sequence`. Advance strictly from the frozen prior key
   (including scan pages without matches), reject out-of-order/regressing
   keys, a progress key behind a delivered event, and conflicting IDs.
   Deduplicate by cursor with consistent IDs. A short page with progress is
   not exhausted. Unproved exhaustion or a cap preserves a partial lower
   bound, not zero. On legacy servers without the V4-55-era capability,
   absent progress does not prove exhaustion; mark partial unless the
   relevant interval was positively crossed.
6. Validate protocol identity, ordered integer cursor, and nonempty event ID
   before adapting existing `parse_event` models. Keep safe event metadata
   only; use the server's existing visibility filter. Agent lists individual
   actor/target receipts with exact `(tick, sequence)` and selection for the
   existing seek flow. Location shows physical roster/structures and recent
   visible activity; Settlement displays unique event count in its labeled
   window (ends/origins counted once per event; uses the API's existing
   origin-or-destination filter, not a count of all activity). Region/World list major
   visible events of fixed presentation types: `ENVIRONMENTAL_HAZARD_STARTED`,
   `ENVIRONMENTAL_HAZARD_ENDED`, `PROJECT_COMPLETED`, `PROJECT_ABANDONED`,
   `JOURNEY_ARRIVED`, `CONTACT_RECORDED`, and `REPOSITORY_ESTABLISHED`.
   Sort recent events by descending `(tick, sequence)` after collecting;
   missing region endpoint stays World-only/unplaced. This is a curated
   visibility policy, without a severity or complete-history claim.
   Existing unknown-animation events may still be listed by supported wire
   type. Never read raw journal/disease/disaster events or fabricate a hidden
   event from a gap.
7. Derive exact living body counts, structure rows and current journeys from
   the accepted base frame using existing frame/reducer semantics. A journey
   lacking placement is unplaced; route topology and observed journeys are
   different. Group currently active participant bodies by directed pair and
   phase, count each body once, keep the origin until arrival, and label
   recent journal arrivals separately as event counts (no claim of unique
   migrants). For Region show inbound, outbound and internal links using
   exact location endpoints. At World roll up by directed pair of configured
   regions or Unassigned and by phase; anchor a cross-bucket summary on the
   lexicographically first observed location pair in that group with both
   coordinates, labeled as summarized flow. Same-bucket flow is a list total,
   not a self-loop. A group without drawable endpoints remains unplaced.
   Use no synthesized path or mid-edge position.

### Contract, failures and verification

- Source anchors: `docs/observer.md` §§ Routes and Bounded playback; existing
  event and frame routes; Original Request. No event catalog, route or
  public API changes. Offline/fixture uses only already available framed
  facts and fixture event rows with a known cursor, with partial/unavailable
  history otherwise; it never starts HTTP.
- Extend `tests/test_urls.gd` and `tests/test_multiscale_source.gd` with final
  encoded URL assertions (paired scan keys, layout, V4 revision/after key and
  opaque overlay/claims cursor, with no token), and a cancellation where an
  old callback arrives after the replacement starts. Test full vs prefix,
  last-event normalization, actor and target body with a different or null
  registered ID, hidden/unknown events, scan-without-rows, and regressing
  progress. Include a dense earlier interval with a known eligible tail
  receipt and a separate case where both intervals exhaust and totals become
  exact. Check body-at-origin, wrong origin/credential generation, timeout,
  403 and 503. Assert pending history never changes flow totals to known zero.
  Run the pinned Task 1 command and `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_api.py::test_observer_events_agent_id_matches_actor_or_target`.
  Safe diagnostics: lane, lens, status/reason, capped counts and timing;
  never body/raw URL, IDs from private evidence, cursor tokens or credentials.

## Task 5: Read optional settlement, trade, organization and claims evidence

### Intent and implementation

1. Use the Task 4 queue with primary objective content rendered immediately;
   optional reads are enabled by the default-off **Research evidence** switch
   and require the existing debug credential. On a full displayed boundary
   fetch civilization `settlements` and `institutions` with `tick`,
   `location_id` and `evidence_class=ANALYTICAL`; show the candidate's reported
   status, including inactive, censored and insufficient history. For institutions an
   explicit selected-owner mode uses `SUBJECTIVE` and `owner_id` without
   reusing another owner's rows. Check parsed run, resolved cursor, evidence
   class, filters and publication against the request. Use the existing
   `parse_overlay` and `CivilizationRenderPlan` grounding rules. Keep
   institutions with exact typed place witnesses separate from unplaced ones,
   and do not derive a candidate from physical counts. A full boundary uses
   the frame's resolved identity, not a guessed alias from an event prefix.
2. In Region/World use `StatusBar.v4_representations_changed` and its existing
   `/version` discovery; only if `v4_representations` and
   `observer-v4-representations-v1` are advertised,
   fetch the closed `ANALYTICAL` pairs `trade`, `organizations`,
   `macro-society-analytics` with explicit `tick`. Add an independent strict
   analytical parser for the three DTOs in `observer_v4_schemas.py`; keep
   `v4_objective_models.gd` and its disease/debug exclusions intact.
   Validate envelope, channel/family, row bounds/order, exact requested and
   resolved boundary, coverage, revision, and publication where required
   (organization rows may have no `publication_id` on the wire). Use the
   documented revision + `after_key` continuation; never fall back to
   current head or unanchored native trade when exact coverage fails.
3. Preserve source window IDs. Trade ranks the available rows of a single
   explicit window by transfer count, breaking ties by stable ID; select the
   highest loaded `window_index` initially and label it as such, never
   “latest overall” when truncated. Region filters only by exact endpoint
   membership; draw only links with both anchor locations and never treat
   them as travel routes. For major organizations prioritize `recognized`
   first, then `fragmented`, `disputed`, `partial`, `temporary`, `dissolved`
   and other statuses, then longest observed span (`last_tick-first_tick`),
   then organization ID. Label this rule, “observed continuity,” and
   qualify partial rankings. Organization rows are **run-wide / unplaced** in
   either lens because they lack locations. Macro-society window counts,
   overlap and tick bounds remain analytical and run-wide; no conversion to
   territorial edges.
4. Add a separate opt-in **Published claims (not replay as-of)** section at
   Region/World. Read existing debug-gated `/borders` and `/borders/claims`
   through the same source and isolated request intent; do not join their
   rows to historical frame overlays. Verify a summary before and after
   the bounded claims page sequence; publish only if the run, publication
   ID and digest match, checking each signed continuation in order. Use
   the existing `bloc-` location-token matching for a labeled lookup/filter
   on displayed known region locations only. Keep unmatched claims
   unplaced, keep owner tokens/status visible, and render described edge
   pairs in the claims list. No polygon/hull, sovereignty, geometry
   inferred from counts, or current-border fill. Hide it on partial prefixes;
   restarting a published lookup after a cursor/credential change requires
   explicit intent. If no verified anchored society boundary exists, label
   it unavailable rather than substituting the region layout.
5. Limit optional pages to 50 rows per page and two pages per lane per
   accepted intent (1 MiB civilization and 256 KiB V4/claims responses
   respectively); run one request at a time and never reload pages per
   animation frame. Retain at most 100 rows per lane; body caps apply before
   parsing. Surface `restricted`, `disabled`, `not_captured`, `outside_coverage`,
   `partial`, `empty`, and `available` distinctly; include local truncation
   and unplaced counts. Complete explicitly empty lanes alone attest no rows.
   Reject changed revision/publication and discard staged rows on mismatch.

### Contract, failures and verification

- Source anchors: `docs/godot-civilization-overlays.md` §§ Evidence classes,
  Availability and errors, Historical playback; `docs/observer.md` §§ V4
  representations, Cursors and coverage, Evidence anchors. Preserve the
  existing V4 objective panel and native trade/borders overlays; the new
  switch never flips their toggles or playback blocking behavior.
- Extend `tests/test_multiscale_source.gd` with exact vs mismatched boundary,
  wrong family/evidence/owner, partial prefix, legacy server, pending store,
  truncated pagination, anchor absent, 403, revision/publication change,
  credential purge, and correct claim token matching. Add render checks for
  unplaced organization/institution/claim and overlapping claims. Run pinned
  headless and `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_v4_api.py tests/unit/test_civilization_overlay_api.py tests/unit/test_observer_civilization_api.py`.
  Expect no writes or altered API envelopes. Log only bounded metadata as in Task 4.

## Task 6: Render the five lenses without changing accepted data

### Intent and implementation

1. `MultiscaleRenderPlan` accepts the resolved scope, immutable accepted world
   and matching ready lane states, producing display rows and positioned
   glyph/link targets. Panel order: Agent selected body → individual events;
   Location local roster → structures → activity; Settlement **population →
   activity → structures → institutions**; Region/World **migration →
   trade → major organizations → society boundaries/claims → major events**.
   Configured regions, logical locations, counts and unresolved-coordinate
   rows remain independently inspectable. Show evidence class as text and
   use distinct visual treatments; window and coverage appear with their lane.
2. Keep existing agent/effect rendering at Agent/Location; at Settlement
   retain structure/location detail and replace crowd glyphs with counts;
   at Region/World render location/region summaries and bounded links above
   the same base layout, suppressing individual body/object/effect drawing.
   Keep the accepted world, reducer and legacy overlay data intact. Save
   and restore camera-independent layer visibility on lenses that use the
   legacy presentation, rather than changing user toggles. Do not create a
   second full frame or renderer tree per transition. Coarse roots explicitly
   disable the competing fine and legacy-overlay `_unhandled_input` handlers
   (visibility alone does not unregister input); restore their prior input
   state on fine drill-in. Keep location geometry available for camera fit
   while masking the uncapped legacy location/connection paint at Region and
   World. Under coarse lenses, `camera_rig.gd` owns the canvas gesture after
   GUI input. Capture on press; below an 8 viewport-pixel displacement
   dispatch on release to the nearest eligible coarse glyph within its hit
   radius, with stable ID tie-break. On reaching the drag threshold, pan and
   suppress the click for the entire gesture. The draw layer exposes a
   bounded hit query and does not run a second input handler. Reset pending
   gestures on focus loss or lens/source change. Unplaced and historical
   claims do not intercept canvas input. Dispatch the existing Phase 1 scope
   intent alone and reuse its current location-layout fallback for known
   anchors; do not manufacture geometry for unknown location IDs.
3. Cap the new renderer at 160 glyphs, 80 links and 48 labels; cap each
   panel section at 25 displayed rows. Sort by section priority, relevant
   count and stable ID; preserve selected glyph within its own scope before
   applying the cap. Show `display capped` independently of source
   coverage. Rebuild only on accepted frame, scope, evidence/credential or
   viewport fit changes; camera tween frames do not re-parse or re-aggregate.
   Use `queue_redraw` and existing theme/evidence conventions.

### Contract, failures and verification

- Missing geometry produces a list row, not a guessed coordinate. Unassigned
  locations are included at World. Region envelopes are layout guides, not
  society boundaries. Provenance and event selection remain available on
  the normal UI path. Source: Original Request; `.ai-factory/RULES.md` and
  `.ai-factory/ARCHITECTURE.md` authority principles; overlay documentation.
- `tests/test_multiscale_rendering.gd`: scope order, sparse/empty/dense
  frames, deterministic budgets, selected-glyph retention, fine/coarse
  visibility and input (overlap, click on release, drag from a glyph, GUI
  consumption, and fine handler restoration), read-only evidence separation, and rendering mode
  transitions with the accepted-frame semantic digest unchanged. Run the
  Task 1 command and preserve existing civilization-rendering and playback
  tests. Debug trace summarizes rendered/suppressed counts and lens only.

## Phase Risks and Mitigations

- Sidecars may fail later than navigation: clear on scope change, draw the
  accepted map first, keep one latest-wins read slot, and label all gaps.
- Optional data can look authoritative when rendered at coarse scale:
  use separate evidence badges, no guessed institutions/headquarters/borders,
  and no placement of unproved publication claims on the replay map.
- Draw limits do not establish server throughput: preserve replay and
  snapshot behavior; document the base frame dependency and collect browser
  evidence for the bounded rendering workload only.

## Phase Completion Checklist

- Every lens shows its required priorities with coverage and correct semantics.
- Headless and read-contract regressions pass; update Tasks 4–6 in `index.md` only.
