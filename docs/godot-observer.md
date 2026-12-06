# Godot observer

[← Read-only observer](observer.md) · [Back to README](../README.md) · [Godot civilization overlays →](godot-civilization-overlays.md)

The Godot observer is a read-only 2D presentation of a running world. It lives in `clients/godot-observer/` and is not a Python package. Simulation code does not import it. The published API serves the already-exported files at `/` and does not import the client.

Opening the client, moving the camera, or changing playback speed does not change seeds, event ids, or `exact_trajectory_hash`.

## Target

Reference editor and export binary: Godot 4.7.2 stable. The project is 2D, GL Compatibility (`gl_compatibility` on desktop and mobile). The committed export preset is Web, with thread support off. The client uses `HTTPRequest` and `WebSocketPeer` only.

## What it reads

HTTP GET only:

- `/v1/simulations/{run_id}/observer/manifest`
- `/v1/simulations/{run_id}/observer/state`
- `/v1/simulations/{run_id}/observer/events` with optional `agent_id`, `event_type`, `location_id` (and resume cursors)
- `/v1/simulations/{run_id}/observer/run`
- `/v1/simulations/{run_id}/observer/ticks`
- `/v1/simulations/{run_id}/branches` / `branch` / `branch/fork-point` (lineage GETs; `objective_inspection`)
- `/v1/simulations/{run_id}/observer/agents/{agent_id}/labels` (SUBJECTIVE perspective; `subjective_debug`)
- `/v1/simulations/{run_id}/observer/agents/{agent_id}/relationships` (SUBJECTIVE; `subjective_debug`)
- `/v1/simulations/{run_id}/observer/agents/{agent_id}/narrative-hops` (SUBJECTIVE ledger hops; `subjective_debug`)
- `/v1/simulations/{run_id}/observer/communication-strategy-audit` (ANALYTICAL research/debug; `subjective_debug`)
- `/v1/simulations/{run_id}/debugger/events/{event_id}/causal-trace` (research causal debugger; `subjective_debug`)
- `/v1/simulations/{run_id}/debugger/causal-trace?tick=&sequence=` (alternate address; `subjective_debug`)
- `/v1/simulations/{run_id}/metrics` then `/metrics/{metric_set_id}/{family}` (ANALYTICAL catalog discovery; `objective_inspection`)

It also opens `/v1/simulations/{run_id}/observer/stream` and never sends a text or binary WebSocket payload. Protocol `observer-protocol-v1` is required. A different `protocol_version` is shown as `unsupported_observer_protocol` and is not applied.

Manifest and run envelopes always carry `run_id`. Optional fork fields (`parent_run_id`, `fork_tick`, `intervention_summary`, `branch_id`) appear on research branch children only — unknown keys are ignored. Branch navigation replaces the active `ObserverSource` (close stream, clear world/log/timeline marks, bootstrap the other `run_id`). There is **no** dual-world viewport or simultaneous fold of two runs in the client. The client never creates forks (`POST .../branches`) from Godot.

## Evidence classes

Every researcher overlay marker carries exactly one class: **OBJECTIVE**, **SUBJECTIVE**, or **ANALYTICAL**. The overlay legend (default off) toggles researcher layers and shows those badges. Inferred groups, norms, conventions, reputation aggregates, and strategy categories never paint as objective zone ownership.

## V2 physical visuals

The client parses `world.structures` and paints kind / integrity / stored-quantity cues at location anchors. Production semantic types (`RESOURCE_HARVESTED`, `CRAFT_STARTED`, `ITEM_CRAFTED`, `STRUCTURE_BUILT`, `STRUCTURE_REPAIRED`, `ITEM_STORED`) have dedicated effect actions and log phrases. Lifecycle / kinship / care / contact types (`AGENT_CREATED`, `AGENT_ENTERED_WORLD`, `AGENT_INITIALIZED`, `LIFECYCLE_STAGE_CHANGED`, `KINSHIP_EDGE_RECORDED`, `AGENT_FED`, `AGENT_TRANSPORTED`, `CONTACT_RECORDED`) are recognized for log routing. Objective population/lifecycle/kinship/care chrome
and evidence-labeled mentorship links are now available from the generational
researcher controls described below. `CONTACT_RECORDED` is presentation-only: it carries location and participant/present IDs, grants no write authority, and adds no new layout. Tool-like item kinds use local theme mapping. Season / weather / band / hazard / depleted paints come from frame refresh; scarcity outlines use objective quantity (`0` depleted; soft scarce cue for small positive quantities).

## Generational researcher controls

The published runtime image serves a prebuilt Web export; researchers do not
install Godot or rebuild the client. Open the observer with `?run_id=<run_id>`
and use the top-level **Credentials** panel to enter the inspection credential
and, when authorized, the separate debug credential. Values stay in memory only,
are cleared from the masked fields after **Apply**, and are never written to
ProjectSettings, files, browser storage, query strings, screenshots, or logs.
**Forget** clears both and origin changes clear them automatically.

The default-off **Population** control opens the generational panel without
requiring an agent selection. It shows exact living/admitted/dead totals and the
backend stage rows (with a truncation marker), Objective cursor/revision chrome,
and its own paged Agents/Cohorts/Generations sections with explicit **Load more**
buttons. Totals always come from the backend; the client never sums one loaded
page. A selected agent may be outside the cached roster, in which case an exact
agent request loads that row independently.

**Generation**, **Cohort**, and **Age/stage** overlays badge location-based
tokens with server labels. Dead tokens keep the death cross and show the last
recorded stage with age unavailable (`n/a`). Missing or loading rows show
unknown, never generation 0. **Kinship** and **Caregiving** are separate
objective layers: kinship links come only from backend genealogy edges and care
rows/links come from committed `AGENT_FED`/`AGENT_TRANSPORTED` events in the
loaded window. Arrivals are labeled “arrival/admitted” and deduplicated per body
and tick; they are not biological births.

Selecting a token reveals the independent lineage tabs Parents, Children,
Teachers, Students, Knowledge, and Mentorship. Rows are clickable backend
references; Back returns through the bounded in-session navigation stack.
Teacher/student and mentorship claims remain subjective or analytical evidence,
and participant/knowledge-graph cards retain their owner and coverage labels.
Attempt-only cards are grouped separately from learning evidence. Load more is
explicit; scan-limited, partial coverage, missing exact capture boundary,
restricted debug, and cursor-gone states are shown rather than treated as an
empty society. Clicking a generation marker seeks the committed post-admission
full-boundary tick; ordinary event marks still seek event prefixes. Live events
mark accepted demographic summaries stale until the next state frame, and
backward seeks clear transient arrival/care chrome. Capture screenshots only
after credential fields are cleared.

## Civilization overlays

The packed **Civilization** panel adds default-off, evidence-labeled overlays for
regions/routes, location counts, settlement candidates, migration, completed-
exchange trade, projects/public goods, repositories/records, culture,
technology, groups, and institutions. The independent timeline tracks
movement/population context, analytical settlements, knowledge
acquisition/diffusion, and institution evidence. Controls expose loading,
complete-empty, ready, partial/truncated, stale, unavailable, restricted, and
error states with safe reasons; no unavailable layer is treated as zero.

All requests are GET sidecars under
`/v1/simulations/{run_id}/observer/civilization/{map,catalogue,overlays,markers}`.
They use memory-only inspection/debug credentials, exact finalized boundaries,
purpose-specific cursors, and publication pins. Recorded-boundaries-only
playback advances between pinned catalogue boundaries; ordinary objective
playback is unchanged. High-speed tiers simplify drawing without dropping
scientific state. See [Godot civilization overlays](godot-civilization-overlays.md)
for category rules, availability semantics, the optional read-only deployment,
and the exact verification handoff.

## Perspective limits

Selected-agent perspective loads only SUBJECTIVE projections: labels, relationships, territorial claims, and narrative-ledger hops when toggled. `GET .../agents/{id}/observation` returns counts-only (`AgentVisibleOut`) and is not used as a known-artifact payload. Clearing perspective removes SUBJECTIVE layers. ANALYTICAL overlays stay independent researcher toggles.

## Communication ordinary vs research

Ordinary speech bubbles show semantic type + other agent id, optionally `declared_confidence_band`, with distinct styles for talk / ask / tell. They never show deception or other audit categories even when the research payload is loaded. Opt-in `communication_strategy_audit` (ANALYTICAL) may show per-event research categories beside the event id; aggregate `communication_strategy@1` rates are summary-only via metric catalog discovery.

## Narrative hops vs lineage metric

Alice→Bob→Carol hops come from the SUBJECTIVE narrative-ledger projection (`carrier_agent_ids`, locations, parents, opaque event ids). A SUBJECTIVE narrative selector picks a variant id; the event log marks matching `source_event_id` / `last_communication_id` lines already in the loaded window. No content tokens or fingerprints as labels. `cultural_narrative_lineage@1` is ANALYTICAL aggregate detectors only and must not invent speaker order.

## Metric catalog discovery

Analytical overlays call `GET .../metrics`, pick the newest catalog entry that lists the family, then `GET .../metrics/{metric_set_id}/{family}`. Empty catalog or missing family → empty overlay + `overlay_unavailable`.

## Performance

At high speed (`>= 8x` or dense pending motions) the client snaps motion, coalesces trivial same-entity activity marks, caps concurrent speech bubbles, and skips nonessential pulses while keeping reducer state correct.

An optional perspective control can fetch SUBJECTIVE layers for one agent; primary captions keep researcher identity. The client does not reconstruct memories, beliefs, goals, emotions, or utterance text locally. Causal explanation uses the server debugger payload only (see [Research causal debugger](research-causal-debugger.md)).

## Causal debugger

Select an event log line and press **Why?** to `GET` the causal-trace route with the session token header. Godot is render + navigate only: it never assembles causality, invents stages, or shows private CoT / prompts / utterance / memory / belief text. Presentation labels live in the client (`debugger_labels.gd`) and must not be read as chain-of-thought. Multi-graph analysis and matrices live in the [Research UI](research-ui.md) (`/research/`), not this panel.

Outbound **Research UI** navigation uses `ResearchUiLink` (`scripts/protocol/research_ui_link.gd`): Web opens via `JavaScriptBridge`, desktop via `OS.shell_open`, logging `research_ui_link_opened`. The Why? panel exposes a **Research UI** button (`view=traces`). Research UI may embed the Observer in a same-origin iframe and falls back to a new tab on bootstrap failure — no shared mutable store.

HTTP `403` / missing `subjective_debug` uses the same `overlay_unavailable` pattern as narrative overlays — never an empty chain presented as “no cognition”.

### Compact strip (default)

The inspector opens compact: eight researcher-facing cells with locked status rollup over their child wire nodes (`available` wins; else `truncated` → `failed` → `skipped` → `unavailable`, with one contributing `reason_code`):

| Compact | Wire `stage_code` sources |
| --- | --- |
| Observed | `observation` |
| Remembered | `relevant_memories`, `reconstruction` |
| Believed | `beliefs`, `theory_of_mind` |
| Felt | `emotional_state` |
| Wanted | `goals` |
| Expected | `imagined_futures`, `counterfactuals` |
| Decided | `selected_intention` |
| Acted | `action` |

Supporting nodes (`situation_model`, `budget_summary`) stay secondary — never in the compact strip.

**Expected** chrome: use artifact kind `counterfactual` when any Expected child is a non-`unavailable` `counterfactuals` stage, or when CF id_refs / selection codes (`counterfactual` / `cf_*`) appear; otherwise `imagination`.

Header shows `availability`, `ambiguity`, `address.agent_id`, tick/sequence/`event_id` — not a raw wire dump.

### Expanded artifacts

**Expand** reveals the full ordered researcher chain in server `RESEARCHER_CHAIN_SEQUENCE` order (**Emotion before Goals**):

Observation → Memories → Reconstructed memory → Beliefs → Emotion → Goals → Theory of Mind → Imagined futures → Counterfactuals → Intention → Action

Rows show status, counts, command/intention codes, and id-ref counts only.

### Artifact-kind chrome

Closed presentation kinds distinguish objective vs subjective content so imagination/counterfactual rows never look like world facts: `objective_event`, `observation`, `memory`, `belief`, `imagination`, `counterfactual`, `analytical_inference`. Legend copy marks non-objective kinds as structured artifacts, not ground truth.

### Seek vs Provenance

Dual affordances — never combined in one click:

1. **Seek** (Seek button or activate a row with `observer_focus`) — seek `(tick, sequence)` / highlight `event_id`; panel stays open; primary causal-trace payload stays stashed.
2. **Provenance** (Provenance button, or right-click shortcut, when a mapped `id_ref` exists) — `GET …/debugger/lineage/{kind}/{id}?owner_id=…` with `owner_id` from `address.agent_id` only (never guessed from display names). Unmapped wire kinds WARN `unmapped_debugger_id_ref` and skip. Missing `owner_id` WARNs `owner_id_missing` and skips. Secondary pane lists entry id / status / optional `observer_focus` only.

| Wire `id_ref` kind | Lineage `kind` |
| --- | --- |
| `memory` | `memory_derivation` |
| `belief` / `semantic_belief` | `belief_evidence` |
| `goal` | `goal_ancestry` |
| prediction / CF subject ids | `prediction` |

**Back** / return-to-decision pops a navigation stack (depth ≤8) and restores the stashed primary payload, clearing the secondary pane.

Metadata-only logs (examples): `why_requested`, `debugger_opened`, `seek_from_debugger`, `debugger_nav_push`, `debugger_return_to_decision`, `owner_id_missing`.

Deep-link / web query params (credential-free; UI “event N” = `sequence`):

| Param | Required | Notes |
| --- | --- | --- |
| `run_id` | yes | Starts the session |
| `tick` | for event focus | Non-negative int |
| `event_id` / `event` | preferred | Opaque id |
| `sequence` | with tick when known | Intra-tick sequence |
| `agent_id` / `agent` | optional | Perspective hint |
| `debugger` | optional | `1` / `causal` opens the debugger after seek |

Query keys such as `token` / `api_key` are rejected (`query_string_secret`).

## Same-origin setup

URL code joins an origin string and a path. On a Web export the origin is `window.location.origin`, and `GET /version` fills the status strip. Off Web, a configured `palimpsest/observer_origin` loads that origin's `/version`. With no origin the strip uses the protocol constant `observer-protocol-v1`, the export engine `4.7.2-stable`, the application version from `build-info.json` when the export wrote it, and revision `unknown`.

The four status lines are application version, protocol, export engine, and backend revision. A bad manifest, frame, or known event shows `unsupported_observer_protocol` and is not applied. The log line is `[observer.protocol] parse_failed reason_code=unsupported_observer_protocol`.

`./run.sh` prints `INFO startup_ready url=http://127.0.0.1:8080/`. On a Web export, `/?run_id=<id>` fills the run field and starts the session. Optional deep-link params (`tick`, `sequence` / `event_id`, `debugger`) seek and may open the causal debugger after bootstrap — see [Causal debugger](#causal-debugger). The log is `[observer.session] web_run_id_applied run_id=<id>`. The query never carries a token. A URL with no query, or an empty `run_id`, waits for Connect.

Scripts under `clients/godot-observer/scripts/` do not contain a loopback host. There is no second reverse proxy: `/health`, `/version`, `/v1`, and the observer WebSocket stay on the same origin as `index.html`.

## Local token

The HTTP header is `x-palimpsest-token`. The WebSocket subprotocols are `palimpsest.v1` and `palimpsest.token.<token>`. The token is never placed in the query string.

Put a local token in gitignored `clients/godot-observer/override.cfg`:

```ini
[palimpsest]

api_token="replace-me"
observer_origin="https://observer.example"
run_id="run-1"
```

Do not commit that file. `project.godot` leaves `api_token` empty.

## Run id and fixture playback

The run id comes from the field at the top of the window or from `palimpsest/run_id`. Connect loads the manifest, then the current state, then the stream. Folded `frame.events` are history already in `world`. They are not tweened and they are not copied into the live event log.

**Play fixture** applies `clients/godot-observer/fixtures/smoke/reference_session.json` through the same reducer and views. It does not open a socket. V2 coverage stubs live under `fixtures/smoke/v2_mechanics.json` (structures, production events, catalog-miss / narrative-hop / strategy-audit stubs).

## Timeline controls

The playback row is read-only. None of these controls pause, step, or reseed the simulation, and none of them change the run.

| Control | Effect |
| --- | --- |
| Play | While replaying, step forward through committed events. While live, resume applying events that were held during pause. |
| Pause | Stop playback locally. A live run keeps committing. The socket stays open. |
| Previous Event / Next Event | Move one committed `(tick, sequence)`. They do not wrap at the first or latest event. |
| Previous Tick / Next Tick | Land on the last event of the neighboring tick that has events. |
| Jump to Tick | `GET .../state?tick=` for the start of that tick, and focus the first event of that tick when the log page contains it. |
| Jump to Event | `GET .../state?tick=&through_sequence=` for that committed event. |
| Return to Live | Drop the replay buffer, load the unscoped state, and open the socket at the head cursor. |
| `0.25x` `0.5x` `1x` `2x` `4x` `8x` `16x` | Local tween speed only. Slower than `1x` lengthens motion and speech. `8x` and `16x` step a whole tick and skip tweens. Changing speed does not seek and is not sent to the server. |

Going backward requests a reconstructed frame. It does not play a reverse tween.

Status chrome always shows `LIVE` or `REPLAY` (plus paused / behind live when applicable), and distinct `loading` / `seeking` / `switching_run` copy while bootstrap or seek work is in flight. Protocol mismatch keeps reason `unsupported_observer_protocol` and names expected `observer-protocol-v1`.

### Keyboard shortcuts

Shortcuts use InputMap / `_unhandled_input` and do not fire while a text field has focus:

| Key | Action |
| --- | --- |
| Space | Play / pause (local) |
| ← / → | Previous / next event |
| Shift+← / Shift+→ | Previous / next tick |
| L | Return to live |
| F | Toggle follow on the current focus target |
| B | Bookmark the viewed tick |
| `[` / `]` | Previous / next focused event |
| Esc | Clear follow / selection where safe |

## Branch navigation

The branch panel shows the current `run_id`, optional parent / fork tick / intervention summary / `branch_id`, and a paged child list from `GET .../branches` (`after_child_run_id` when `next_cursor` is present). Root runs without lineage show an empty state, not an error. Missing `objective_inspection` surfaces a capability reason code.

| Control | Effect |
| --- | --- |
| Open parent at fork point | `GET .../branch/fork-point`, then clean `switch_run(parent)` and seek to `parent_observer_tick` |
| Open child | `switch_run(child)`; optional seek to that child's fork tick |
| Return to previous run | Pop a session-only stack (depth ≤16) of `{run_id, tick, sequence}` and restore that source |

Each switch tears down the stream, cancels HTTP seeks (queue clear + request epoch), clears world layers / log / timeline marks (not bookmark files), and bootstraps one new source. No occupancy or log lines merge across runs.

## Event log

The log is one bounded page, near 200 lines, replaced on each seek. A line is `tick:sequence type actor target description`. The subject is `target_id` for `AGENT_DIED`, `NEEDS_APPLIED`, and `EXPOSURE_APPLIED`, and `actor_id` otherwise. Labels prefer `agent_id`, then the raw id. Location names prefer `display_name`, then `name`. Clicking a line seeks that event. **Why?** requests the research causal debugger for the selected line. Utterance text is not printed.

Three filters hide loaded lines and do not request another route:

- agent: actor, target, or label
- event type: exact semantic type
- location: origin, destination, or location name

Empty filters show every loaded line.

Selecting an agent (entity id from `world.agents`) or location can also refresh the window via `GET .../events?agent_id=` / `location_id=`. Server-side `agent_id` matches **actor or target** after adapt (so Alice as death/help target is included). Client substring filters remain a secondary aid on the loaded page. Next / previous focused event prefer neighbors inside that window, then bounded GETs / probes (no full-journal reverse scan).

## Focus and follow

Agent focus and location focus may combine in the log filter. **Follow** is mutually exclusive (one camera/UI target): it recenters via `camera_rig.focus_on` only. Follow never pauses the run, never calls simulation control / admission / fork routes, and never changes seeds or event ids. Clearing selection or turning Follow off stops tracking only.

## Timeline markers

The bar shows the viewed event tick and the live tick from `GET .../observer/run`. Configurable category toggles (ProjectSettings / local config) paint marks for death, attack, major weather/environment, artifact creation, structure creation, birth (`AGENT_CREATED` / `AGENT_ENTERED_WORLD` / `AGENT_INITIALIZED`), and synthetic **branch_point** ticks from lineage. Birth marks come only from those protocol types — roster presence is not
invented as birth. A separate default-off **generation** category uses backend
admission markers; clicking one seeks the committed post-admission boundary.
Generation markers are now displayed from `observer-generation-markers-v1`.

Loading strategy: paint first from the bounded log window; optional enrichment runs at most one refresh with ≤3 sequential `event_type` pages; drawn marks cap at 64 (DEBUG when truncated). The client does not scan the whole journal. Clicking a mark seeks that event (branch points use tick-start `state?tick=`).

## Local bookmarks

Researcher bookmarks are **observer metadata only** — not authoritative simulation history. They are never written into journals, snapshots, manifests, evidence exports, or branch lineage.

- Store: `user://observer_bookmarks/<safe_stem>.json` where `safe_stem` is a filesystem-safe encoding of `run_id` (slug + short hash). The JSON body always includes the original `run_id`.
- Fields: `tick`, optional `sequence`, `note`, `created_at_utc` (wall clock for researcher notes — never simulation time).
- UI: add / edit / delete / jump (jump seeks like Jump to Tick/Event).
- Web/HTML5: Godot `user://` persistence; private/incognito sessions may drop bookmarks. No server bookmark API.

## Pause and behind live

Pause does not pause the run. New live events sit in a buffer of at most 256 and are not applied until Play. Event 257 discards that buffer. The status bar shows `behind live` until Return to Live or a successful catch-up. The same status is shown when the viewed event is behind the run head. Return to Live ignores the buffer, reloads the head, and resumes the socket.

A completed seek logs in this shape, with no token:

```text
[observer.session] seek_applied mode=REPLAY tick=4 sequence=1
```

## V2 graphical benchmark fixture

Deterministic `observer-graphical-v2` (see [V2 benchmark suite](v2-benchmark-suite.md)) exercises multi-location movement, resources, communication, exchange, environmental dynamics, production, a terminal event, artifacts, and social transmission. Fixture JSON: `clients/godot-observer/fixtures/observer_graphical_v2.json`. Protocol coverage gap-fills pause/seek/return-to-live/filters/follow/debugger/fork switch without rewriting working controls. Presentation seek/pause must not change simulation outcomes.

Normal researchers use the prebuilt Web export via `./run.sh` — not the Godot editor. Zero-install acceptance is Docker/container + browser only.

## Headless checks

Generational browser acceptance additionally requires a published image and
Playwright. The test producer publishes objective genealogy plus explicitly
constructed native mentorship/knowledge presentation fixtures; those fixtures
prove rendering and API provenance, not spontaneous teaching or successful live
learner cognition. Missing Docker, image, editor, or Playwright is reported as an
unexecuted gate, not as a pass.

Godot protocol tests are outside default pytest. Pytest only checks that the golden JSON still constructs `observer-protocol-v1` values and that the smoke file's unknown type is outside the closed semantic list.

```bash
godot --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

## Logging

`palimpsest/log_level` defaults to `DEBUG` and can be set to `WARN` for a web export without a code edit. Lines look like `[observer.session] bootstrap_ready tick=2`.

These fields stay out of logs:

- token
- seed
- utterance text

Coordinates are not logged at INFO. Relationship scores are not shown or logged.

## See Also

- [Read-only observer](observer.md) — frames, routes, and privacy
- [Godot civilization overlays](godot-civilization-overlays.md) — optional V3 overlays and capture/history
- [Research API](research-api.md) — capabilities, WebSocket cursors, and debug

## Qualified research focus links (V3-42)

Credential-free links may carry the canonical research selection. Godot accepts
run/tick, an event prefix (`tick` + `sequence`), and exactly one focus among
agent, location, institution, narrative or technology. Agent/location focus is
objective frame selection. Research entities additionally carry:

- `entity_source=lineage|civilization`
- `evidence_class=objective|subjective|analytical`
- `native_kind`, lineage `lineage_family`, `lineage_node_key`,
  `lineage_publication_id`
- `civilization_row_id`, `civilization_publication_id`
- `identity_owner` (native identity namespace) and, for subjective scope,
  `owner_id` (API scope owner)

Examples:

```text
/?run_id=run-1&tick=40&institution_id=office-1&entity_source=lineage&lineage_family=office_succession&native_kind=office&owner_id=agent-alice&identity_owner=agent-alice&evidence_class=subjective
/?run_id=run-1&tick=40&institution_id=concept-1&entity_source=civilization&native_kind=concept&civilization_row_id=row-1&owner_id=agent-alice&identity_owner=agent-alice&evidence_class=subjective
/?run_id=run-1&tick=40&technology_id=knowledge-1&entity_source=civilization&native_kind=technology&civilization_row_id=row-2&identity_owner=agent-bob&evidence_class=analytical
```

Rules:

- Tick-only links seek the exact boundary; tick+sequence seeks the committed
  prefix. Focus waits for the requested run bootstrap and matching seek.
- Analytical lineage queries omit API `owner_id` but keep the returned node's
  `identity_owner`. No `publication_id`/`identity_owner` is sent as an
  unsupported lineage query key; publication selection resolves through
  snapshot discovery and exact returned identity checks.
- Subjective institution concepts use civilization overlays, never an invalid
  subjective `institution` lineage query. Office succession uses
  `office_succession` subjective lineage; analytical episodes use `institution`
  lineage without a scope owner.
- Technology content keys are not native knowledge-entry IDs. Diffusion rows keep
  the row ID/content key/source refs; anchors are evidence-at-tick grounding, not
  proof of current residence.
- A missing/ambiguous entity, absent capture or denied credential leaves a
  visible reason in the ResearchFocusPanel. There is no label matching, latest-
  location substitution or global current occupant.
- Prefix-only selection can resolve agent/location, but captured lineage and
  civilization focus shows `finalized_boundary_required` and offers explicit
  full-boundary navigation.
- Outbound Research links preserve source, class, native/identity/scope owners,
  family/row and distinct publication namespaces. Credentials are entered
  independently in each application.

## Border overlay (V4-13)

The `border_*` toggle group displays physical control, border claims, border
agreements, and analytical control patterns. Toggling off clears all border
markers. Payloads with unknown layers or forbidden authority/raw-id fields are
rejected without affecting playback or physics.

## Migration overlay (V4-14)

The `migration_*` toggle group displays objective routes, subjective cause
evidence, analytical waves, and analytical integration outcomes. Toggling off
clears all migration markers. The observer protocol, capabilities, `/version`,
and three-class evidence model remain unchanged. Payloads with unknown layers or
forbidden authority/raw-id fields are rejected without affecting playback or
physics.

Current catalog: 275 metric families; 45 commands; 73 observer semantic types; Alembic `0017`.

## V4 objective panel (V4-55)

The default-closed `V4ObjectivePanel` renders only `OBJECTIVE` infrastructure,
routes, and ecological-state pages. It uses the ordinary inspection credential
already used for playback, a dedicated `HTTPRequest` with a 256 KiB body limit,
a five-second timeout, no redirects, and one in-flight request. Researcher
channels, debug URLs, disease payloads, and cross-channel rows are rejected by
the client parser before any row is drawn. The panel has its own signals and
does not enter frame reduction, the event log, perspective overlays, agent
knowledge, or research caches.

Discovery arrives through the existing `/version` path. Local baked metadata,
a failed `/version`, malformed protocol arrays, or a legacy server keeps the
panel closed. The panel follows accepted playback/seek scopes; an event seek
normalizes to the next full boundary only when the accepted frame advanced, and
a changed scope clears stale rows instead of labelling them current. `Load more`
reuses the accepted revision and continuation key. The pinned Godot suite
includes `tests/test_v4_objective_source.gd`; without the pinned 4.7.2 binary the
client gate is UNEXECUTED.

## Multi-scale navigation (V4-56)

The observer exposes five presentation lenses over the same accepted frame:
**Agent → Location → Settlement → Region → World**. The scale bar is
presentation-only. Switching a lens never seeks, never changes playback,
follow, credentials, the accepted cursor or simulation fidelity. The base
frame is still required at every lens; the lenses add no server aggregate and
no cached full frame.

- **Agent** shows one present body and its individual actor/target event
  receipts. Receipts are filtered by the displayed body `entity_id`, not by a
  separate registration ID. Dead or absent preferred IDs remain available for
  historical back-navigation but no absent body is drawn.
- **Location** prioritizes the local living roster, structures and recent
  visible activity.
- **Settlement** prioritizes population, activity, structures and institutions.
  Settlement is a lens over a selected physical location. When exact retained
  evidence supplies a candidate at that location, the plan adds its analytical
  badge; otherwise the lens says **Settlement view · Location context** and
  candidate evidence is unavailable. A non-candidate location is never renamed
  a settlement, and no candidate is inferred from physical counts.
- **Region** and **World** prioritize migration, trade, major organizations,
  published society claims and curated major events. Macro-society aggregates
  are supplementary analytical rows after those requested priorities.
  Configured regions are layout guides, not sovereignty; macro-society
  aggregates are never geometry.

Use the scale buttons (Tab/Enter reachable), the scope chooser, the
breadcrumb, a location or agent click at fine scales, or a coarse glyph to
drill. `Alt+1`–`Alt+5` select Agent through World without depending on pointer
focus. `Details` expands the bounded, scrollable evidence rows; the panel
starts collapsed above the credentials panel and clips its content. While
expanded it temporarily overlays the lower-left credentials panel, so collapse
it before editing credentials. `Retry` re-runs the unavailable evidence lanes
without a retry storm. `Reframe` re-applies the current scope target. Wheel zoom and
the existing zoom buttons remain optical only and never choose a lens. The
camera transition is interruptible; a manual pan/zoom or a new target cancels
it. Under Region/World, the camera owns the canvas gesture: a press/release
below 8 viewport pixels dispatches the nearest coarse glyph, while a longer
movement pans and suppresses the click. Hidden fine and legacy-overlay handlers
are disabled for the coarse lenses and restore their prior state on drill-in.
Existing follow applies in Agent/Location and is suspended, not disabled, at
coarser lenses.

The existing population profile (`observer-scale-v1` thresholds), playback
rendering LOD and simulation cognition are independent of these lenses.
Lens and scope preferences are memory-only; run/source replacement clears
selections while retaining the chosen lens.

### Evidence reads

Objective events use the existing authenticated observer event GET with
`include_scan_cursor=true` and a 50-row page. Agent filters by the displayed
frame's body `entity_id`; Location and Settlement filter by `location_id`;
Region/World read one unfiltered feed with a recent-tail-first read and an
earlier disjoint span, both bounded by the same four-page budget. A full
boundary `B` shows the recent window ending at `B`; a prefix `(T, S)` further
clips the boundary sequence to `S`. Region filtering uses exact
origin/destination or journey endpoints; missing endpoints remain
World-only/unplaced. Unknown wire event types may still be listed; hidden
objective types are never fabricated. Fixture playback is an explicit offline
scope: it displays the bounded local event metadata returned by the existing
fixture pass with partial history and never starts an HTTP read or a seek.

**Research evidence** is default off and requires the debug credential. It
reads settlement and institution overlays at an exact full boundary, and the
closed `ANALYTICAL` trade / organizations / macro-society pairs only when
`/version` advertises `observer-v4-representations-v1`. V4 lanes continue at
most two pages with the same `revision` and the returned `after_key`; a
changed revision discards the staged rows. Trade selects the highest loaded
single `window_index` and labels it as such. Organizations use
**observed continuity** ranking: `recognized`, `fragmented`, `disputed`,
`partial`, `temporary`, `dissolved`, other statuses, then longest
`last_tick - first_tick`, then organization ID. Organization and
macro-society rows are run-wide and unplaced; institutions keep exact typed
place witnesses separate from unplaced rows. An institution-owner field
switches the institution lane to `SUBJECTIVE` with that explicit `owner_id`;
other owners' rows are never reused. No headquarters or polygon is invented. V4 and claims responses are capped at 256 KiB per page; objective
event responses keep the 1 MiB cap.

**Published claims (not replay as-of)** is a separate default-off Region/World
lookup over the debug-gated `/borders` and `/borders/claims` GETs. It verifies
the publication and digest before and after the bounded claim pages and only
matches location tokens to displayed known locations. A changed publication or
digest discards the staged rows. Unmatched claims stay unplaced; overlapping
claims remain separate rows. There is no fill or sovereignty inference. The
lookup is unavailable on partial prefixes and must be restarted after a cursor
or credential change.

Coverage is always visible per lane: `available`, `partial`, `empty`,
`unavailable`, `restricted`, `disabled`, `not_captured`, or
`outside_coverage`, with the lane's local truncation and unplaced counts.
Pending history never changes a known total to zero. A budget,
authorization or malformed response offers manual retry without a retry storm.
The coarse renderer caps at 160 glyphs, 80 links and 48 labels; each panel
section caps at 25 rows. Those are display limits, not a population or server
capacity claim.

## Historical map mode

**Enter history** pins the current run range and pauses replay. The panel shows
the pinned head, the requested tick, and the displayed tick separately. A failed
or superseded read keeps the last valid map under its original tick; it is never
relabelled as the requested boundary. Plain exit clears history chrome and
leaves the accepted replay paused. Return to live exits history first.

Historical rendering is retained, not interpolated: the `HistoryMapLayer`
redraws only when an acknowledged full boundary or a lane update arrives.
Camera motion changes no glyphs, links, counts, or evidence labels. The layer
caps drawing at 256 glyphs and 128 links and lists every unplaced row in the
panel. Objective, subjective, and analytical rows keep distinct labels.

The nine available layers are settlements, infrastructure, migration,
population, trade, organizations, institutions, technology, and fragmentation.
Population glyph size reflects exact living bodies at the accepted boundary;
travelers remain at their origin. Infrastructure requires an explicit location
or endpoint. Trade and technology links require both typed endpoints. Missing
placement never fabricates a headquarters, destination, hull, route path, or
territory. The **Pin** action stores one accepted occupancy map and shows signed
per-location change against a later displayed boundary; **Unpin** clears it.

Major-event categories start with Population, Environment and
Infrastructure/records enabled; Movement and exchange is opt-in, and every
category can be disabled. While history mode owns the accepted frame, the
legacy multiscale and civilization automatic sidecar reads stay suspended;
returning to live playback refreshes them with their existing preferences.


## Diplomacy and conflict overlays (V4-58)

The **Diplomacy & conflict** button in the multiscale evidence row opens a
default-closed panel. It is available only when `/version` advertises the
`diplomacy_conflict` capability; an older server receives no request.

Four independent border categories have their own toggles and visual language:

- **Claim** — dashed rings for territorial claims; a split marker and
  `disputed` label for retained disputes. Two claims at one location remain
  separate rows and separate marks.
- **Agreement** — double outlines for border and diplomatic agreements, with
  `treaty` or `ceasefire` labels taken from the source subject kind. A
  double link is drawn only when both endpoints are explicit.
- **Physical control** — solid outlined glyphs labelled
  `observed presence/use`. This is never an owner, sovereign, or jurisdiction.
- **Analytical society boundary** — dotted hollow place witnesses only. A
  pattern never becomes a polygon, fill, mutually exclusive society, or
  objective terrain.

Representatives, diplomatic communication, organized conflict, movement
groups, and route blockages are separate family toggles. Only an objective,
verified `closed` route draws the solid `Route closed` crossbar. A ceasefire,
conflict episode, movement wave, or `restricted` route never proves a closure.
Movement waves draw endpoint witnesses only and never a straight connector as a
claimed route.

Coordinates never enter the accepted world. `bloc-` tokens are the first 16 hex
characters of SHA-256 over the location ID; `mdl-` tokens hash
`location|<id>`. Unknown or ambiguous tokens stay selectable in the panel as
unplaced rows. Coincident evidence receives deterministic screen offsets.

Selecting an agreement or conflict opens its lineage inside the panel. A
selection never seeks. **Go to event** is offered only for an ordinary,
verified event and routes through the existing accepted event seek. Version
links remain visible when an event is unavailable; the panel shows one
unresolved bucket and never exposes a hidden event ID or coordinate. A border
agreement without a retained occurrence shows `Event lineage not captured.`

Reads are bounded to one page per family, 25 rows per page, at most four pages
through **More**, and 256 KiB per response. A stale revision, source, boundary,
credential, or selection clears its lane and never repaints. Earlier servers,
offline sessions, missing credentials, and historical-map mode issue no
requests. The panel never owns the camera or changes routes, adjacency,
collisions, or playback.


## Researcher modes (V4-60)

Press **R** or use the research workspace to open a default-closed panel with
**SCIENCE**, **EPIDEMIC** and **ECOLOGY**. The panel is available only when
`/version` advertises `observer-research-modes-v1`; an older server receives no
research traffic.

- **SCIENCE** shows hypothesis and model distribution, experiment origins, and
  off-map diffusion and theory support. A hypothesis condition that exactly
  matches an accepted location is a hollow **declared context** marker. An
  experiment occurrence is a separate solid marker. Neither is proof of a
  causal test.
- **EPIDEMIC** shows latent/active/immune body phases, symptom transitions and a
  per-tick progression series from the restricted objective channel. There are
  no transmission arrows. The mode is unavailable in agent perspective and is
  cleared synchronously, including queued and late reads.
- **ECOLOGY** starts from the accepted frame's resource quantities and units.
  Managed capacity and damage appear only on an exact resource/location match.
  Depletion, recovery, degradation and recorded disaster effects keep separate
  labels; the ecology lane never returns disease-surge information.

Every lane shows its evidence class, accepted boundary, source window and
availability. Unavailable, uncaptured, outside-coverage, partial, loaded and
verified-empty states remain distinct. Rows without an explicit location stay
selectable under **Unplaced**; selection never seeks, moves the camera or
changes the accepted world.

The workspace requests one bounded page per family at the displayed accepted
boundary and at most three **More** continuations. **Play history** and
**Pause history** step only over acknowledged full boundaries using the
existing pinned history head; a failed seek keeps the prior verified tick and
pauses. Changing perspective, credentials, run, mode or protocol clears the
workspace and cancels privileged transport without touching ordinary observer
reads.

Requests are latest-wins **per family**: a slow science lane cannot cancel an
ecology or epidemic sibling. **Play history** stays usable while a page is in
flight, and opening the workspace dismisses a stale research-focus overlay so
the perspective controls remain reachable.

## Organization and institution explorer (V4-61)

Use the **Institutions** toggle in the status bar. The panel opens only when
`/version` advertises `observer-institutions-v1`; an older server receives no
institution traffic. Without a debug credential the panel shows a local
restricted state and issues no request.

The left column lists retained evidence boundaries and organizations. Selecting
a boundary pins **Evidence at boundary B** independently of the accepted world
frame. Selecting an organization opens tabs for **Membership**, **Roles**,
**Resources**, **Procedures**, **Decisions**, **Lineage**, **Disputes & rules**,
**Agreements**, and **Timeline**. Each row shows its evidence class, source,
native tick span and closed payload fields, so disputed membership stays
distinct from normal reports, resource claims stay distinct from verified
custody, and decisions and implementations remain attributed beliefs. A detail
pane repeats the selected row's metadata and payload.

The boundary directory follows signed continuations until it finds the newest
retained boundary at or before the accepted world frame, up to the bounded
32-row directory. Lineage is a directed split/merge drawing with a
keyboard-selectable text equivalent, plus role tracks that draw occupants,
vacancies, contests and gaps at their recorded ticks. No handover is inferred
between observations. Timeline rows include their native display tick and family
and separate committed acts from claims, proposals, responses, apparently
accepted reports and analytical transitions.

Selecting a legal row requests its exact occurrence target. **Jump to event**
appears only for a verified visible target: ordinary mode uses
`seek_event(tick, sequence)` and history mode seeks the full boundary `tick + 1`.
Selecting, browsing tabs, changing lineage and changing the evidence boundary
never seek, start or stop playback. The evidence pin survives ordinary playback
and explicit jumps. Perspective entry, credential change, run change, protocol
loss and panel close clear the workspace synchronously and ignore late replies.

## Culture & Knowledge workspace (V4-62)

The default-closed **Culture & Knowledge** panel opens with the **Culture**
status toggle or the `K` shortcut, and only when `/version` advertises
`observer-culture-knowledge-v1`. It offers the seven families, the
`Objective`, `Researcher`, and `Selected agent` views, an exact sample label,
trait search, evidence badges, a geographic/social distribution split, lineage
inspection, and Play/Pause.

Every visible macro classification reads **ANALYTICAL**. Private researcher
rows read **SUBJECTIVE**; objective executions read **OBJECTIVE**. The map
legend, trait list, social table, lineage inspector, and unplaced section all
carry the same text badge. Unplaced evidence remains in the tables and is never
guessed onto a body or location.

Selecting a trait never seeks. Play starts at the first published sample and
requests only exact full boundaries through the session history wrapper. Same
tick requests that are already displayed complete locally; unrelated seeks are
reported busy and are not overwritten. Each accepted frame waits for its scoped
evidence page and then dwells for 750 ms. A scheduled evidence gap paints no
markers, shows its closed reason, and dwells before continuing. Transport,
revision, or frame failures stop playback until explicit retry.

Opening with a selected perspective forces the culture scope to that owner and
disables researcher-only macro families until perspective exits. Credential,
run, source, layout, revision, and perspective changes clear rows, markers,
selection, and continuations synchronously; late responses are ignored. The
objective base frame is always separate from the attached culture evidence.
While the panel is open, `F` cycles the family, `T` selects the first listed
trait, `P` toggles historical Play, and `L` opens the lineage inspector.

## Civilization comparison workspace (V4-63)

The default-closed **Compare** panel opens from the `Compare` control only when
`/version` advertises `observer-comparison.v1`. It gives two independent
same-origin request slots (A and B), each with a run ID, a `run:` or qualified
`candidate:` scope, and an `objective` or `researcher` view. The two charts share
one absolute time block; changing the block, family, stock stratum, or shock
re-pins both panes.

Each pane draws only accepted sampled values. A missing, partial, unverified,
censored, or off-channel sample is a visible gap, not zero and not an interpolated
point. A complete zero is plotted. The selected-sample detail shows the basis
tick, native unit, source class (`objective`/`subjective`/`analytical`), observed
and denominator counts, and the closed coverage reason. Panes use independent
axes unless the indicator, unit, temporal basis, and scope method match; no
numeric delta, winner styling, badge of superiority, composite normalization, or
treatment-effect wording exists. Paired shock charts keep both native shock
boundaries visible and never claim the shocks are comparable treatments.

Opening the panel never seeks the observer, changes history playback, or moves
the selected map perspective. Closing leaves the current map, stream, and event
selection intact. Disconnect, credentials, source/run replacement, perspective
entry, revision change, and close clear both panes synchronously. Late responses
whose pane generation, run, view, scope, revision, range, or identity no longer
match are ignored. A quick fixed-window LOD planner aggregates distant agents,
keeps selected/followed IDs exact, clusters post-reducer events by tick bucket
and projected cell, batches dense icons, and limits labels and animations; those
presentation plans never alter accepted frames, reducer order, or history.

The V4-63 Godot protocol suite passed on the pinned `4.7.2-stable` headless run
(83 suites, `failed=0`). The Docker Web export and the real-image comparison
browser lane passed. On the reference hardware renderer, the dense
5,000-body/2,000-icon frame adopted state in 0.66-0.70 s and measured
a 16.7 ms steady RAF p95 closed and 16.8 ms with Compare open, plus 1,174 draw
calls per far-view frame against 7,276 on the parent export. Headless SwiftShader
throttles even a five-agent run to about 166.7 ms per frame, so it is reported
as a software floor, not a pass. The ordered 1,040-events-per-second burst runs through a same-origin
qualification server: three ten-second repetitions accepted every event with
exact cursors and digests, converged under 0.1 ms, and held a 16.7 ms RAF p95;
scripted zoom acknowledgements measured 74.5 ms p95. The matched far view used
1,365 draw calls per frame against 7,276 on the parent export (0.188). See
`docs/observer.md`.
The staged render-plan change was re-qualified against
`palimpsest-api:v463fix2`: state adoption measured 2.09 s, closed and
Compare-open RAF p95 were 16.7 ms, and the far view measured 1,172 draw calls
per frame. The same lane passed paused-buffer overflow with HTTP catch-up and a
forced reconnect with exact cursor continuity (42,000 accepted events).
Dense-seek and repeated-toggle soak parity remain covered by the pinned
structural session/render suites. The comparison lane covers different-run,
same-run and shared-time-bound reads; family-tab walking, denied-pane and
held-response paths remain structural/API coverage by explicit acceptance.
