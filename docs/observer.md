# Read-only observer

[← Previous Page](research-ui.md) · [Back to README](../README.md) · [Next Page →](godot-observer.md)

The observer shows a run to a human or to the read-only [Godot observer](godot-observer.md). It does not decide what the run does. The client lives in `clients/godot-observer/` and is not part of the Python package. `simulation.WorldEngine` remains the only authority that commits a tick. Presentation coordinates come from a layout catalog and are not simulation coordinates. Camera motion and playback speed do not change the run.

Protocol version: `observer-protocol-v1`. Layout documents use `observer-layout-v1`. The default catalog id is `reference-v1`.

## Authority split

| Piece | Role |
| --- | --- |
| `WorldEngine` | Commits objective events and the world. |
| `simulation.observer_facts` | Copies locations, bodies, items, resources, weather, and registrations after a fold. No seed field. |
| `observer` | Adapts events and projects frames. It does not call engine methods that commit ticks. |
| `api` | Serves observer frames over HTTP and WebSocket, and serves the prebuilt presentation tree at `/` when `PALIMPSEST_PRESENTATION_WEB_ROOT` is set. It does not import the client. |

`simulation`, `world`, `agents`, `memory`, `social`, `llm`, `persistence`, and `experiments` do not import `observer`.

## Production facts

A frame may include `structures`. Each record has `structure_id`, `location_id`, `kind`, `integrity`, `stored_quantity`, and an optional presentation (`visual_category`, `icon_key`, `size_category`, optional `display_label`) from `observer.presentation`. Missing catalog rows leave presentation empty. Presentation is not stored on `Item`, `Resource`, `Structure`, `Location`, or `WorldEvent`.

The six production semantic types are `RESOURCE_HARVESTED`, `CRAFT_STARTED`, `ITEM_CRAFTED`, `STRUCTURE_BUILT`, `STRUCTURE_REPAIRED`, and `ITEM_STORED`. `ObserverEvent` adds `recipe_id` and `structure_id` only when they are set. Talk/Ask/Tell may add public-safe `declared_confidence_band` (speaker-declared band only; omitted when null). Protocol version stays `observer-protocol-v1`. The Godot client parses `structures`, production types, and optional confidence bands for presentation only.

## Artifact facts

A frame may include ordered `artifacts`. Each `ObserverArtifact` carries `artifact_id`, `kind`, placement (`location_id` or `holder_id`), `author_id`, `created_tick`, `content_revision`, optional mark tokens for researcher inspection, and optional `EntityPresentation`. Catalog rows use `visual_category="artifact"`, `icon_key="artifact_{kind}"`, `size_category="small"`, and `display_label` equal to the kind token (`"sign"`, …). Presentation must not encode an agent's private reading.

Artifact semantic types are `ARTIFACT_CREATED`, `ARTIFACT_MODIFIED`, `ARTIFACT_MOVED`, `ARTIFACT_DESTROYED`, plus durable `ARTIFACT_COPIED`, `ARTIFACT_ANNOTATED`, `ARTIFACT_DAMAGED`, and `ARTIFACT_PARTIALLY_LOST`. Knowledge repositories add `REPOSITORY_ESTABLISHED`, `REPOSITORY_MEMBER_DEPOSITED`, `REPOSITORY_MEMBER_RETRIEVED`, `REPOSITORY_MAINTAINED`, `REPOSITORY_INDEXED`, and `REPOSITORY_NEGLECTED`. Lifecycle appends `AGENT_CREATED`, `AGENT_ENTERED_WORLD`, `AGENT_INITIALIZED`, and `LIFECYCLE_STAGE_CHANGED`. Kinship adds `KINSHIP_EDGE_RECORDED`. Dependency care adds `AGENT_FED` and `AGENT_TRANSPORTED` (`len(SEMANTIC_EVENT_TYPES) == 53`). `ObserverArtifact` may carry optional objective lineage/integrity fields (`record_genre`, `parent_artifact_id`, `source_artifact_id`, `copy_generation`, `integrity`, …) when durable meta is present — never private readings. `ObserverRepository` projects objective container fields only (status, access_mode, membership counts, index meta when perception allows) — never cultural archive/library labels. `ObserverEvent` may add optional `artifact_id` / `repository_id` only when set. Possession succession adds `CORPSE_CUSTODY_OPENED`, `AGENT_TOOK_FROM_CORPSE`, and `POSSESSION_CLAIM_ASSERTED`. The closed semantic tuple length is 57. Those labels do not name a legal owner. Protocol stays `observer-protocol-v1`. Frames never carry per-agent interpretation ledgers. Domain/world payloads still reject `pixels`, `sprite`, `animation`, `dx`, `dy`, and inverse agent types (`presentation_instruction_forbidden`).

The Godot client replaces its world from `state_tick` / `world_replaced`, parses `world.artifacts`, and paints ground artifacts from kind → local theme/icon mapping in `theme_catalog.gd`. Held artifacts may appear in a slot cue only when `holder_id` matches a visible body. No interpretation overlays. Event router/log/`KNOWN_TYPES` recognize artifact, lifecycle, kinship, and care semantic types (including objective population, lifecycle, kinship, and care chrome described below). Timeline `birth` marks map to `AGENT_CREATED` / `AGENT_ENTERED_WORLD` / `AGENT_INITIALIZED` only (never invent births from roster presence alone). Lifespan death remains `AGENT_DIED`.

`observer.project` and `observer.adapt` log `artifacts_projected`. An unknown kind logs `unknown_event_kind`. A presentation command logs `presentation_instruction_forbidden`. Do not log icon keys at INFO.

## Environment tokens

When a run has an environmental dynamics spec, a frame at any tick carries the current season, the temperature band at each location, and the hazards active at each location. A dynamics-off frame omits those keys. Resource `quantity` is the folded quantity. Depleted means `quantity == 0`.

The six environment semantic types are `SEASON_CHANGED`, `TEMPERATURE_BAND_CHANGED`, `RESOURCE_NODE_DEPLETED`, `RESOURCE_NODE_RECOVERED`, `ENVIRONMENTAL_HAZARD_STARTED`, and `ENVIRONMENTAL_HAZARD_ENDED`. `public_mapping` includes `season`, `temperature_band`, and `hazard_kind` only when they are set. Domain events and frames do not carry color, sprite, pixel, or coordinate commands.

The Godot client replaces its world from `state_tick` through `world_replaced`. `theme_catalog.gd` maps the season, weather, band, hazard, and depleted tokens to local colors after that replacement. It does not read a color or a sprite from the server.

`observer.project` and `observer.adapt` log `environment_projected`. An unknown kind logs `unknown_event_kind`. A presentation command logs `presentation_instruction_forbidden`.

Visible structures use the same content visibility threshold as local resources (`0.5`). The actor always sees their own production occurrence. `recipe_id` is a public fact for that actor and for a bystander who passes the visibility check.

## Routes

All HTTP methods are GET. The capability is `objective_inspection` except researcher SUBJECTIVE/ANALYTICAL debug routes, which require `subjective_debug`.

| Path | Response |
| --- | --- |
| `GET /v1/simulations/{run_id}/observer/manifest` | Layout and protocol identity |
| `GET /v1/simulations/{run_id}/observer/state` | Current frame |
| `GET /v1/simulations/{run_id}/observer/state?tick=` | Frame at the start of that tick |
| `GET /v1/simulations/{run_id}/observer/state?tick=&through_sequence=` | Frame through one committed event |
| `GET /v1/simulations/{run_id}/observer/events` | Adapted events after an exclusive cursor |
| `GET /v1/simulations/{run_id}/observer/ticks` | Tick summaries |
| `GET /v1/simulations/{run_id}/observer/demographics` | `observer-demographics-v1` — bounded agents/cohorts/generations sections plus exact totals |
| `GET /v1/simulations/{run_id}/observer/generation-markers` | `observer-generation-markers-v1` — admitted-generation timeline markers |
| `GET /v1/simulations/{run_id}/observer/events/{event_id}` | One adapted event |
| `GET /v1/simulations/{run_id}/observer/run` | Run metadata without seed or credentials |
| `GET /v1/simulations/{run_id}/observer/agents/{agent_id}/relationships` | SUBJECTIVE dimension summaries when debug is on |
| `GET /v1/simulations/{run_id}/observer/agents/{agent_id}/labels` | SUBJECTIVE label overlay from the live runtime checkpoint when debug is on |
| `GET /v1/simulations/{run_id}/observer/agents/{agent_id}/narrative-hops` | SUBJECTIVE owner narrative-ledger hops (no content tokens) when debug is on |
| `GET /v1/simulations/{run_id}/observer/communication-strategy-audit` | ANALYTICAL per-event strategy categories for research/debug when debug is on |
| `WS /v1/simulations/{run_id}/observer/stream` | Live envelopes |

Analytical metric overlays resolve a `metric_set_id` via `GET /v1/simulations/{run_id}/metrics` (`objective_inspection`) before fetching a family document. Aggregate `cultural_narrative_lineage@1` and `communication_strategy@1` rates are not enough for hop order or per-event deception labels.

Optional `layout_id` defaults to `reference-v1`. Event cursors are `after_tick` and `after_sequence` together, or neither. An incomplete pair returns `incomplete_event_cursor`. A cursor at or past the high water returns `cursor_ahead_of_high_water`.

### Civilization sidecars

Optional read-only civilization overlays use independent GET envelopes and do not
widen observer frames or stream envelopes:

- `GET /v1/simulations/{run_id}/observer/civilization/map` — objective sections
  `regions`, `routes`, `locations`, `projects`, `repositories`, `records` at the
  displayed cursor.
- `GET /v1/simulations/{run_id}/observer/civilization/catalogue` — sorted pinned
  finalized boundaries for history navigation.
- `GET /v1/simulations/{run_id}/observer/civilization/overlays` — analytical or
  selected-owner layers at an exact finalized boundary `B`.
- `GET /v1/simulations/{run_id}/observer/civilization/markers` — post-event
  boundary markers with explicit missing intervals.

They require `objective_inspection` for objective evidence and
`subjective_debug` for subjective/analytical evidence, use
`observer-civilization-*-v1` schemas, and return explicit availability states
instead of nearest/zero data. See [Godot civilization overlays](godot-civilization-overlays.md).

## Demographic and generation projections

`observer-demographics-v1` and `observer-generation-markers-v1` are independent
GET sidecars; they do not widen `observer-protocol-v1` frames or stream
envelopes. Both require `objective_inspection` and return `Cache-Control:
no-store`.

Demographics accepts optional `tick`, `through_sequence`, `section`
(`agents|cohorts|generations`), `agent_id`, `after_agent_id`,
`after_group_key`, and `limit` (default 100, maximum 200 and no more than the
API page ceiling). Only the selected section carries rows; scalar living,
admitted, dead, and maximum-generation totals always cover the whole resolved
roster. Continuations require an explicit `tick` and an opaque group
continuation binds the section, tick, and sequence. Unknown or duplicate query
keys are rejected with `invalid_observer_query`. Selecting an exact `agent_id`
does not depend on previously loaded roster pages. Responses are capped at
1 MiB of UTF-8; an oversize page fails closed with
`observer_demographics_response_too_large` instead of dropping rows. Feature-off runs
return `availability="unavailable"`, `reason_code="lifecycle_disabled"`, and
`population=null`; an active empty channel returns complete zero totals.

Generation markers require a full boundary `tick` (no `through_sequence`) and
optional `from_tick`, `to_tick`, `after_generation_index`, and `limit`; window
bounds must satisfy `0 <= from_tick <= to_tick <= tick`. Each
marker is the first successful admission in a calendar generation: founders
seek tick 0, later generations seek `first_entry_tick + 1`. Markers never mean
pedigree depth or a scheduled birth. A full frame that still carries an
event-resume cursor uses `world.tick` as the full boundary; only
`world.tick == after_tick` is a genuine prefix.

When the exact stored runner configuration needed to reconstruct historical
lifecycle metadata is unavailable or invalid, the demographic route returns a
safe `503` (`observer_replay_context_unavailable` or
`observer_replay_context_invalid`) instead of guessing live state. Demographics
are objective projection data; kinship comes from lineage APIs and care comes
from committed feed/transport events. They are not biological birth, affection,
caregiver status, or inheritance authority.

## Live and replay

A live frame uses `scene_at_tick` with no target, which is the durable head. A `tick` query builds a new frame from a fresh replay to that tick. Seeking does not append events and does not change the clock. A tick past the high water returns the existing unreachable replay status.

The snapshot `next_tick` is the replay cursor. Events folded for a tick-only target have `event.tick` strictly before that cursor. That tick-only query is unchanged: `world.tick` is the requested tick, and omitting `tick` is still the live head.

`through_sequence` is optional and requires `tick`. The fold includes every committed event with `(event.tick, event.sequence) <= (tick, through_sequence)`. It is a read-only prefix of that tick: the server does not write a snapshot and does not keep the restored engine. A shorter prefix keeps the start-of-tick clock and revision, while still showing the occupancy, items, resources, weather, and life status those events produced. When the prefix is the whole tick, the frame matches `GET .../state?tick={event_tick + 1}`, including `world.tick`.

`through_sequence` without `tick` is `incomplete_event_cursor`. A pair past the durable head is `cursor_ahead_of_high_water`. A pair that is not a committed event is `observer_event_not_found`. There is no inverse event. Playback speed is never a query parameter. These reads do not change the run.

## Reconnect

The socket authenticates like the inspection stream: capability `objective_inspection`, subprotocol `palimpsest.v1`, no query-string credential. It polls the ordered event journal. It does not subscribe to `StreamFanout`.

The first envelope is `hello` (manifest, current frame, cursor). Later envelopes are `event`, `tick` when the high water moves, `heartbeat`, and `completion`. A client text frame returns `rejected` with `client_mutation_rejected` and does not change the run. A full subscriber queue disconnects that client and does not block tick commit. Queue size and catch-up batch size come from `PALIMPSEST_OBSERVER_STREAM_QUEUE_SIZE` / `PALIMPSEST_OBSERVER_CATCHUP_PAGE_SIZE` (defaults preserve short-run behavior). One slow observer never stalls siblings or the runner.

Optional additive GET filters on `.../observer/events`: `agent_id`, `event_type` (semantic or domain kind), `location_id`, and `catch_up=true` for multi-page reconnect catch-up within `api_max_page_size`. Protocol remains `observer-protocol-v1`. Tick ranges that exceed `api_max_page_size` fail closed with `tick_range_exceeds_maximum`.

A client that missed events loads `GET .../observer/events` for the exclusive gap (optionally with `catch_up=true`), then resumes the socket at the last event it applied. The next session does not repeat those events. Presentation coalescing (high-speed tick envelope merge / motion skip) lives only in Godot / observer projection — scientific event pages and the WS journal stay complete.

## Regions and journey presentation

Enabled frames add optional `region_id`/`region_label` to assigned locations and
a closed `journey` to participating agents. A journey includes its ID,
participants, endpoints, start/due/deadline ticks, and phase `preparing` or
`capacity_wait`. Off-channel/absent values are omitted from these additions.
Agents keep their authoritative origin `location_id` until arrival.

Semantic types `JOURNEY_STARTED`, `JOURNEY_ARRIVED`, and `JOURNEY_ENDED` extend
the catalog to 72 under `observer-protocol-v1`. Start events carry a journey;
all three carry participant IDs. The client updates each participant once,
clears journey state at arrival/end, and retains legacy movement handling.
Frames are folded state: replacing a frame or seeking backward does not replay
its historical events or trigger a live arrival animation.

Godot draws visual-only region envelopes around location rectangles and marks
busy travellers **at origin**. No authoritative mid-edge coordinate exists.
Camera, layout, and animation never change graph edges, route cost, or world
hashes. Researcher regional population metrics remain analytical; selected-owner
destination evidence remains subjective and must not be merged into objective
frames or another owner's overlay. Missing knowledge is not corrected by the map.

## Layout and privacy

Two catalogs can place the same location at different screen positions. Neighbor ids, life status, holders, and action outcomes stay the ones committed by the engine.

Ordinary manifest, state, event, tick, run, and stream payloads have no relationship, memory, belief, goal, emotion, utterance, or terminology field. Relationship dimension scores are available only on the researcher route, and only when subjective debug is enabled. That route copies stored dimension values and drops evidence rows. Subjective labels use layer `subjective_labels` from the live `owner_runtime_checkpoint` path: each row keeps objective id/display beside the agent's closed label token, `label_source="agent_perspective"`, and closed `strength_band` (`candidate` / `low` / `mid` / `high`). Objective `display_name` is never silently replaced. Optional `tick=` fails closed with `labels_unavailable_at_tick` unless it matches the live head. When debug is off the response is `debug_disabled`.

Causal explanation of a selected event uses the separate research debugger surface (`subjective_debug`); see [Research causal debugger](research-causal-debugger.md) and [Godot observer](godot-observer.md#causal-debugger).

## Bounded playback and catch-up

Godot keeps one in-flight request plus one desired playback target, one staged
frame and bounded civilization request/cache/byte counters. A new seek cancels
older work by epoch/serial; stale overlays cannot replace a newer cursor, and
timed-out or missing layers become typed `unavailable` states.

Reconnect catch-up continues by exclusive `(tick, sequence)` pages. A full page
is a continuation, not EOF; state refresh happens only after a short, empty or
non-advancing page. Stalled consumers fall behind without blocking simulation
commit. LOD/coalescing changes presentation only: the committed semantic digest
and event cursor path stay identical across full, reduced, snap and aggregate
modes. Observer history GETs are `no-store`. See
[Long-horizon scalability](long-horizon-scalability.md).

## See also

- [Physical simulation](physical-simulation.md#discrete-regional-journeys)
- [Experiments](experiments.md#experiment-ay-regional-migration)
- [Godot observer](godot-observer.md)
- [Godot civilization overlays](godot-civilization-overlays.md)


## `CONTACT_RECORDED`

Neutral contact is semantic type 73. Public facts expose the contact location
and sorted participant/present IDs only; origin-region identity is omitted.
Participants see themselves as targets and living agents already present see
the occurrence as witnesses. Non-present agents receive nothing. The Godot
client registers the type in `KNOWN_TYPES`, routes it as an activity event, and
does not gain any write authority.

## Travel-network route status (V4-17)

The Godot infrastructure layer maps objective route status onto existing
objective infrastructure styling: open routes use the edge style, restricted
routes the damaged style, and closed routes the destroyed style. Unknown status
falls back to neutral. No new overlay kind, evidence class, or write path is
added.

## Trade overlay (V4-18)

Four analytical overlay layers present a published trade-network snapshot:
`trade_corridors`, `trade_major_locations`, `trade_cross_society`, and
`trade_coverage`. Corridors and network rows are analytical presentation only;
major and trade-post locations use distinct markers; cross-society links render
only when both society anchors resolve to known locations. Payloads containing
economic valuation, money, planning, allocation, quota, composite, or ordering
fields are rejected as a whole rather than partially rendered. Enabling the
corridor layer also fetches the read-only summary, and every trade fetch forwards
the overlay's currently selected `window_index` when one is set. The overlay never
advances the simulation.

Current catalog: 275 metric families; 45 commands; 73 observer semantic types; Alembic `0017`.

## V4 representations (V4-55)

`observer-protocol-v1` remains the only base protocol. `/version` additively
advertises the `v4_representations` capability and
`observer-v4-representations-v1`; the payload is implementation metadata only
and never reports a run's capture state or credentials. `observer-protocol-v2`
stays reserved.

Read one closed pair with:

```text
GET /v1/simulations/{run_id}/observer/representations/{channel}/{family}
```

| Channel | Family | Gate | Source |
|---|---|---|---|
| `OBJECTIVE` | `infrastructure` | objective inspection | verified historical replay |
| `OBJECTIVE` | `routes` | objective inspection | verified historical replay |
| `OBJECTIVE` | `ecological-state` | objective inspection | verified historical replay |
| `OBJECTIVE` | `disease-researcher-state` | subjective debug | verified historical replay, aggregate only |
| `SUBJECTIVE` | `representatives` | subjective debug | retained publication |
| `SUBJECTIVE` | `agreements` | subjective debug | retained publication |
| `SUBJECTIVE` | `disputes` | subjective debug | retained publication |
| `SUBJECTIVE` | `scientific-models` | subjective debug | retained publication + evidence anchor |
| `ANALYTICAL` | `organizations` | subjective debug | retained publication |
| `ANALYTICAL` | `trade` | subjective debug | retained publication + evidence anchor |
| `ANALYTICAL` | `supply-networks` | subjective debug | retained publication + evidence anchor |
| `ANALYTICAL` | `macro-society-analytics` | subjective debug | retained publication |

Channels never merge. Disease counts are objective facts but use the debug gate
and are excluded from the Godot path. Hidden committed events can never be named
through the three ordinary objective families: the response is the same
`observer_event_not_found` as a nonexistent target.

### Cursors and coverage

`tick` selects a full boundary or, with `through_sequence`, an inclusive event
prefix. A last-event request keeps its requested pair and resolves to the next
full boundary. Omitting `tick` reads the verified head. Retained families serve
only full publication boundaries; an unfinished prefix is
`outside_coverage/boundary_not_retained`.

Coverage is `available`, `disabled`, `not_captured`, or `outside_coverage`.
Objective folds use `objective_fold`; retained artifacts use
`retained_publication`. A partial event prefix is not known-empty. An unavailable
page never attests absence, and a publication that marks a missing evidence lane
cannot attest zero rows.

### Limits and failures

Defaults: 50 rows, hard maximum 100 rows, 256 KiB canonical response bytes, keys
of at most 256 ASCII characters. Continuations require the returned `revision`
and use the row key as `after_key`; a pinned but changed source is
`409 observer_v4_revision_mismatch`. Saturation returns
`503 observer_overloaded` immediately. Other closed codes:
`invalid_observer_v4_query` (400), `observer_v4_representation_unknown` (404),
`observer_v4_source_invalid` (503), and `observer_v4_read_budget` (503).
Successful and mapped error responses are `Cache-Control: no-store`.

### Evidence anchors

Trade, supply-network, and scientific-model publications serve only when a
verified `observer-evidence-anchor-v1` binds the publication digest to a
completed-run boundary and predecessor commit. Legacy publications without an
anchor remain available through their existing endpoints but are
`outside_coverage/unprovable_as_of` here. Anchors and source digests never enter
the wire.

### Trusted anchor publication

`experiments.observer_v4_anchor_publication` exposes programmatic completed-run
entry points for trade networks, supply chains, and scientific models. Each one
accepts the native `SimulationRunnerResult`, the run-control repository, a
read-only `ReplayService`, the existing opt-in publisher, and the store root. It
requires a `COMPLETED` run with no lease, matching terminal `ticks_committed`,
and a pinned contiguous commit chain ending at the journal head. It then reads
the committed event range in bounded pages, publishes through the native
composer, and writes the anchor after the publication commit. A zero-tick
bootstrap remains seekable but cannot supply an anchor.

## Historical map (V4-57)

The Godot observer can pin a completed run range and scrub by exact tick,
admitted generation, or a researcher-defined/default 32-boundary period. Every
history seek is a tick-only `state?tick=` read: generation markers use their
server `seek_tick`, periods use their first inclusive boundary, and repeated
seeks to the same boundary reproduce the same accepted frame. The pinned head
(`/observer/run` `tick`) advances only through an explicit refresh; the live
head poll cannot move it. Entry pauses replay, closes the live socket, and
always proves the cursor with one tick-only seek. Prefix frames are never used
as full boundaries.

History rendering reads the accepted frame for population, structures, and
active journeys. Travelers stay at their folded origin; destination occupancy
is never invented. Optional lanes preserve their own provenance:

- objective infrastructure and migration overlays;
- analytical settlements, institutions, and technology overlays;
- trade at the last fully elapsed 32-tick window, pinned to the run head;
- organization first observation at exact `B` (not founding);
- fragmentation edges for an explicit 64-hex snapshot digest;
- owner-qualified `SUBJECTIVE` institution transition markers.

Trade uses the additive `window_index` selector (`32*(window_index+1) <= tick`).
Organization lineage accepts `first_seen_boundary` at or before `as_of`.
Civilization transitions accept a 32-aligned `target_window_start`. Each
selector participates in its own revision/cursor fingerprint only when supplied;
legacy queries and bytes are unchanged.

Major-event markers page the existing events route with paired inclusive
`from_tick`/`to_tick` (maximum 32 ticks). The success body returns
`event_window: {from_tick, to_tick}` so a genuinely empty restricted page is
distinguishable from a legacy server that ignored the selectors. A receipt at
`T` navigates to the finalized boundary `T+1`; markers never enter state
rendering. Category filters apply locally to the loaded page. When a bounded
window holds more receipts than one page, the client requests
`include_scan_cursor=true`; the reply then returns a `scan_cursor` equal to the
last visible `(tick, sequence)`, and Next resumes inside the same confirmed
window. A legacy reply without the window echo, a nonadvancing cursor, or a
cursor outside the window fails closed.

Societal fragmentation first reads `/civilization-analytics/windows` with
`through_tick=B` and a pinned snapshot continuation. `/transitions` is queried
only when both closing 32-tick windows are `matched` with complete coverage;
an unreachable window slot stays partial and never implies that no
fragmentation occurred.


## Diplomacy and conflict sidecar (V4-58)

Two authenticated GETs serve the presentation projection:

```text
GET /v1/simulations/{run_id}/observer/diplomacy-conflict?family=…&tick=…
GET /v1/simulations/{run_id}/observer/diplomacy-conflict/{family}/{row_id}/lineage
```

The overview accepts `through_sequence`, `cursor`, `revision`, and `limit`;
lineage additionally requires the overview `revision` and a selectable family
(`border_agreements`, `diplomatic_agreements`, `treaties`, `ceasefires`,
`organized_conflict`). Route blockages require objective inspection; every other
family requires subjective debug and fails closed before a reader lookup.

Families keep one authority each. Objective route facts come from the verified
V4 fold and include only `closed` status. Retained subjective and analytical
families require an exact full boundary; a prefix returns
`outside_coverage` except for objective routes and clipped diplomatic deliveries.
The final event of tick `T` is accepted as boundary `T+1`. A proved boundary and
the resolved cursor are reported separately. Unavailable replies have a null
revision, no rows, and no cursor.

`PALIMPSEST_OBSERVER_DIPLOMACY_CONFLICT_ROOT` selects the optional evidence
store. `PALIMPSEST_OBSERVER_DIPLOMACY_CONFLICT_CURSOR_KEY` (at least 32 UTF-8
bytes) signs purpose-bound continuations; without it paging is unavailable.
`experiments.observer_diplomacy_conflict_publication` exposes the explicit
`publish_observer_diplomacy_conflict_evidence` composition entry point. There is
no implicit capture, backfill, or runner field.

Evidence retains only bounded identifiers: a finalized boundary and predecessor
commit hash, per-source publication/digest anchors, closed link kinds, and exact
`(event_id, tick, sequence)` occurrences. It stores no speech text, owner
payload, coordinate, or hidden event. Native treaty version links remain
available without an occurrence; legacy border agreement lineage is not
fabricated.


## Research-mode sidecar (V4-60)

One authenticated GET serves the three researcher modes:

```text
GET /v1/simulations/{run_id}/observer/research-modes?family=…&boundary=…&window_start=…&limit=…&revision=…&after_key=…
```

`family` is required. Snapshot families accept only `boundary` and continuation
keys: `science_hypotheses`, `science_models`, `science_diffusion`,
`science_theories`, and `epidemic_infections`. History families additionally
accept `window_start` and read the half-open receipt window
`[window_start, boundary)`: `epidemic_symptoms`, `epidemic_spread`,
`ecology_changes`, and `ecology_disasters`. The default window is
`max(0, boundary - 32)` and a request may not exceed 32 ticks. There is no
implicit latest boundary; an unproved boundary is `boundary_unavailable`.

Authorization is selected by family before any source read. Ecology families
use `OBJECTIVE_INSPECTION`. Retained science and epidemic families require an
enabled `SUBJECTIVE_DEBUG`; inspection alone cannot distinguish missing from
populated restricted evidence. The ordinary experiment-occurrence lane is the
bounded `/observer/events` read with
`event_type=experiment_resolved` and paired tick bounds; it uses inspection.

Retained science families read one native publication and require an exact
`observer-evidence-anchor-v1` proof for the requested boundary. Models reuse the
existing `spub-{boundary:010d}` anchor. Hypothesis, diffusion and theory anchors
are written under
`<native-root>/<run>/observer-research-mode-anchors/<family>/<boundary>.json`
by the explicit completed-run publishers in
`experiments.observer_v4_anchor_publication`. A missing anchor or evicted native
artifact is `boundary_unavailable`; invalid identity, digest or predecessor is a
409 integrity conflict. A present anchor never falls back to another boundary.

Rows are closed allowlists and never contain propositions, speech text,
forecast values, source event IDs or coordinates. `epidemic_infections` exposes
body phase plus an exact accepted location when the body is placed; transit is
unplaced. `epidemic_symptoms` reports net onset/end/removal transitions and
`epidemic_spread` reports per-tick new-latent, activation and immunity counts.
There are no source-to-target transmission edges. Ecology changes keep
depletion, recovery, capacity damage and pressure distinct; `ecology_disasters`
excludes `epidemic_surge` entirely. Hidden disease/surge receipts are filtered
before stable row IDs and revisions are computed.

Pages are bounded to 25 rows and 256 KiB. `revision` is bound to run, family,
boundary/window, limit and the authorized projection; `after_key` must name a
row in the same scope. An over-budget verified window returns
`observer_research_budget_exceeded` with no rows. All responses and restricted
errors use `Cache-Control: no-store`.

The signed artefacts are opt-in and programmatic. There is no implicit capture,
backfill, runner field, event, replay codec, migration or new capability flag.

## Institution-explorer sidecar (V4-61)

Two authenticated GETs serve a default-closed organization/institution explorer:

```text
GET /v1/simulations/{run_id}/observer/institutions
GET /v1/simulations/{run_id}/observer/institutions/{organization_id}/occurrences/{row_id}
```

The first accepts `family=boundaries|organizations|membership|roles|resources|procedures|decisions|lineage|disputes_rules|agreements|timeline`.
`boundaries` takes no boundary or selector. `organizations` requires only
`boundary` and optional `revision`. Every other family requires `boundary`,
`organization_id`, and `revision`; `timeline` optionally accepts `lane` from the
eight stored families. Pages hold at most 25 rows and 256 KiB and return a signed
purpose-bound `next_cursor`. Boundary continuations pin a digest of the public
boundary rows, so an old continuation after a new boundary is published returns
`409 observer_institutions_directory_stale`; malformed, expired or cross-scope
cursors return 400. Both routes require `SUBJECTIVE_DEBUG`, use only header
credentials, and send `Cache-Control: no-store` on success and error responses.

Evidence is produced only by the explicit programmatic
`research_runner.observer_institutions_composition.publish_observer_institutions`.
It accepts one completed `SimulationRunnerResult`, verifies the terminal
finalized receipt against the durable `TickJournalRepository` commit at `B-1`,
builds native organization, dispute, formal-rule, diplomacy and bounded event
reads, and writes one immutable publication per exact boundary through
`persistence.observer_institutions_filesystem`. The filesystem store keeps a
validated index, digest-named bodies, an intent slot, a per-run writer lock,
32-boundary retention and a 64 MiB quota. Runtime execution and ordinary
observer endpoints never publish this sidecar.

The verified boundary must match `ObserverReadService.resolve_v4_history`'s full
proof, including the predecessor commit hash. Uncaptured boundaries return
`unavailable/not_captured`; an unreachable or mismatched boundary is a 409, and
a corrupt or unreadable backing store is
`503 observer_institutions_source_invalid`.
Organization membership, roles, resources, procedures and decisions come from
the candidate's native publication. Analytical lineage keeps split/merge
junctions; owner-declared lineage is labeled separately. Disputes, rule
references, resolutions and agreements appear only when a same-owner typed
authority reference resolves uniquely to the candidate. Case status is shown as
attributed report state: `open`/`contested`/`reopened` are current,
`apparently_resolved`/`withdrawn`/`expired` are not current, and no status is a
verdict or moral finding.

An occurrence target is available only when the stored row has an exact committed
witness and the ordinary observer can display that event. List rows never expose
a witness bit, witness-derived dates or event-scan counts; hidden and absent
witnesses produce the same list response. The target response returns only
`tick`, `sequence`, `event_type`, and `after_boundary`.

## Culture and knowledge sidecar (V4-62)

`GET /v1/simulations/{run_id}/observer/culture-knowledge` serves one bounded,
revision-pinned section from a verified culture publication. The route is
default-closed: it attaches only when
`PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_ROOT` and
`PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY` (at least 32 UTF-8 bytes)
are configured and `ObserverReadService` is available. `/version` advertises
`observer-culture-knowledge-v1` whenever the service is attached, so objective
discovery works without debug credentials.

The seven closed families are `technology_diffusion`, `scientific_models`,
`cultural_narratives`, `vocabulary`, `ideology_like_clusters`,
`religion_like_clusters`, and `institutional_norms`. Views are `objective`,
`researcher`, and `agent`; `agent` requires an exact `owner_id`. Sections are
`boundaries`, `traits`, `distribution`, and `lineage`. `objective` requires
`OBJECTIVE_INSPECTION`; `researcher` and `agent` require `SUBJECTIVE_DEBUG`.
Agent-visible credentials grant no retained private rows.

Rows use the closed `observer-culture-publication-v1` contract. Objective rows
are physical observations, owner rows are `SUBJECTIVE`, and detached comparisons
and every macro classification are `ANALYTICAL`. Distribution anchors are typed
`location`/`region` or `agent`/`category`; unknown placements stay unplaced.
Lineage rows carry native provenance and never connect samples by position,
spelling, or time alone. Macro geography aggregates qualified support owners at
an exact window endpoint and strips owner identities.

Each page holds at most 25 rows and 256 KiB, uses a purpose-bound HMAC cursor,
and returns `Cache-Control: no-store`. Revision mismatch returns
`409 observer_culture_revision_changed`; journal mismatch returns
`409 observer_culture_boundary_mismatch`; unknown or unretained scopes return
`404 observer_culture_scope_unavailable`; corrupt or unprovable storage returns
`503 observer_culture_source_invalid`. No live checkpoint fallback or nearby
sample substitution is permitted.

Only the explicit programmatic
`research_runner.observer_culture_knowledge_composition` producer publishes this
sidecar. It captures one ordinary finalized run, verifies every retained sample
with replay, compiles the seven families, and writes the immutable filesystem
artifact after scientific completion. Capture-off runs expose no reconstructed
macro evidence.

## Civilization comparison sidecar (V4-63)

`GET /v1/simulations/{run_id}/observer/comparison` serves a bounded,
revision-pinned comparison catalogue or time series. The route is default-closed:
it attaches only when `PALIMPSEST_OBSERVER_COMPARISON_ROOT` and
`PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY` (at least 32 UTF-8 bytes) are
configured. `/version` advertises `observer-comparison.v1` only while attached.

Every request selects `view=objective|researcher`. A catalogue request accepts
only `view` and optional `revision`; it lists qualified scopes, the closed
indicator registry, native stock strata, applied shock selections, source
digests, and coverage. A series request requires `revision`, `scope`, `family`,
`indicator`, `start`, and `end`, plus `stratum` for stock indicators and `shock`
for resilience. Bounds are absolute closing/basis ticks in `[start,end)` and may
span at most 4,096 ticks. Pages hold at most 64 samples and 256 KiB and use a
purpose-bound HMAC continuation.

The eight families are `population`, `institutions`, `economy`, `technology`,
`scientific_models`, `culture`, `resource_sustainability`, and `resilience`.
Values keep native units: bodies, owner concepts, exchange occurrences, owner
technique pairs, forecast counts, owner/trait pairs, stock tenths by native
resource kind/unit, and shock-relative retained bodies or per-mille retention.
Stock quantity and effective capacity are separate series, explicitly a stock
trajectory rather than a sustainability verdict. No composite score, ranking,
winner, or generated normalization exists.

`objective` requires `OBJECTIVE_INSPECTION` and exposes only run scope plus
population, completed exchanges, managed stocks, and objective shock retention.
`researcher` requires `SUBJECTIVE_DEBUG` and exposes the full pinned catalogue,
including qualified `msoc-` candidate scopes. Each pane is authorized
independently; a successful objective read conveys nothing about a researcher
pane and never consults or invalidates the researcher projection. Candidate IDs
are native comparison identities pinned by run and revision; they are never
linked across gaps or substituted from another publication.

Only the explicit programmatic
`research_runner.observer_comparison_composition.run_and_publish_observer_comparison`
producer publishes this artifact. It captures fixed 32-tick native windows,
verifies sampled boundaries and the durable head with replay, composes the eight
families, and writes independent objective and researcher projections. Capture
off uses the ordinary entrypoint and creates no comparison artifact.

### V4-63 qualification receipt (2026-12-06)

Executed in the implementation session:

- `uv run pytest` over the comparison contract, publication, filesystem, capture,
  API, architecture, and real finalized-run integration files: 38 passed.
- `uv run ruff check src tests`, `uv run mypy src`, and `uv run lint-imports`:
  all clean; 25 import contracts kept.
- Pinned Godot `4.7.2-stable` editor pass and
  `res://tests/run_protocol.gd`: 83 suites passed, `failed=0`, no script errors.
- Docker image `palimpsest-api:v463` built from the pinned Web export; the
  Compose/Playwright comparison lane passed against the real image: two seeded
  finalized runs, objective and researcher values, shared catalogue/series reads,
  open **Compare** workspace, and no observer-state request on open.
- The dense exported-Web lane used 5,000 bodies and 2,000 static icons at
  1280x800 CSS pixels and DPR 1 against
  `palimpsest-api:v463-fix` (built from the pinned export). On the reference
  hardware renderer (Chromium headless, ANGLE/GL, Xvfb 1280x800x24),
  state-to-render adoption was **0.66-0.70 s** (target 5.0 s), and steady 2 s
  requestAnimationFrame p95 was **16.7 ms** closed and **16.8 ms** with the
  Compare workspace open (target 50 ms), with no long tasks and a 16.8 ms
  maximum interval. The matched static far-view frame measured **1,174** map
  draw calls per frame against **7,276** on the parent Web export at the same
  viewport and dense state (ratio **0.161**, gate at most 0.5).
- The same lane under headless SwiftShader is **not a responsiveness host**:
  the dense frame measured 216.7-266.6 ms p95 (416.6 ms maximum), and even a
  five-agent real run measured 166.6 ms p95 with every interval near 166.7 ms.
  The earlier 112 ms receipt was that software/headless cadence artifact, not a
  dense-rendering result. SwiftShader results are reported as an unqualified
  software floor and are excluded from the responsiveness gate.
- A same-origin qualification server drives an ordered WebSocket trace
  (paced envelopes, exact cursor evidence) instead of a mocked transport. Three
  ten-second repetitions at 1,040-1,041 delivered events/s accepted all **31,500
  burst events** (41,300 cumulative) with exact final cursors and digests,
  converged in **under 0.1 ms** after the final receipt, and held a **16.7 ms**
  RAF p95 with no long tasks. Scripted zoom acknowledgements during a
  1,242-events/s burst measured **74.5 ms** p95. The Compare-open burst accepted
  another 4,200 events at 1,040/s with the same 16.7 ms RAF p95.
- The matched static far-view frame measured **1,365** draw calls per frame
  against **7,276** on the parent export (ratio **0.188**, gate at most 0.5).
  The pinned Godot structural suite covers the 128-event/4 ms drain budgets,
  the 200-row event-log tail constant, and cluster-layer bounds. Paused-buffer
  overflow with HTTP catch-up and forced reconnect are replayed by the dense
  browser lane; dense-seek and repeated-toggle soak parity remain structural.
- The qualifying client changes are presentation-only: activity effects are
  skipped for bodies without a token, playback policy is cached per
  speed/pending pair, per-event debug prints were removed, sidecar
  invalidation is coalesced once per frame, accepted-event evidence is logged
  about ten times per second, and the event-log tail redraws on a bounded
  100 ms budget. The 128-event/4 ms per-frame drain budget is unchanged.

The Docker export and comparison browser lanes are qualified for this receipt.

Post-verification correction (2026-12-06): candidate-absent windows now emit
`candidate_absent` instead of a complete zero, pre-shock retention uses the last
captured boundary before the shock tick, Compare stays closed when
`observer-comparison.v1` is not advertised, and agent LOD publishes a staged
256-row/3 ms render plan. Focused comparison unit/architecture tests passed
(45), the pinned headless Godot suite reported `failed=0`, and the Docker Web
export built. The dense browser lane was re-run against
`palimpsest-api:v463fix2`; it passed paused-buffer overflow with HTTP catch-up
and a forced reconnect with exact cursor continuity (42,000 accepted events).
State adoption was **2.09 s**, closed RAF p95 **16.7 ms**, Compare-open RAF p95
**16.7 ms**, and the far view measured **1,172** draw calls per frame. Dense-seek
and repeated-toggle soak parity remain covered by the pinned structural session
and render suites rather than this browser lane. The comparison browser lane
drives different-run, same-run and shared-time-bound reads; the family-tab walk,
denied researcher pane, held-response repaint and a candidate-producing browser
fixture are accepted structural/API coverage, not browser-qualified.
