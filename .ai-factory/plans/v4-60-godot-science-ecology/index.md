<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-60 Godot Science, Epidemic, and Ecology

Mode: ultra  
Branch: main  
Created: 2026-12-03

## Original Request
v4-60 Godot science epidemic ecology

Naming requirement:

Use `v4-60-godot-science-ecology`.

Implement researcher modes for:

SCIENCE  
EPIDEMIC  
ECOLOGY

Science mode:

- hypothesis/model distribution
    
- experiment locations
    
- knowledge diffusion
    
- competing theory support
    

Epidemic researcher mode:

- objective infection state
    
- symptom events
    
- spread history
    

Agent-perspective mode must NOT reveal objective infections unknown to that agent.

Ecology mode:

- renewable resource levels
    
- depletion
    
- recovery
    
- environmental degradation
    
- disaster effects
    

Add historical playback.

## Settings
- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage
Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Adds Godot inspection and historical playback for three already owned V4 research domains, building on the V4 observer and historical map work.

## Requirements Reconciliation

The Original Request defines the deliverables. `.ai-factory/ARCHITECTURE.md` (authority, package boundaries, versioned extensions) and `.ai-factory/RULES.md` constrain implementation. Domain and observer docs refine interpretation and availability. The roadmap supplies milestone context. Existing exclusion of disease from ordinary presentation remains in force; the new requirement is met by a separately authorized researcher sidecar.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Objective session with inspection; select `SCIENCE` without debug | Original Request; `docs/observer.md` — observer events and capabilities | The bounded event GET filters the exact domain kind before paging. Inspect a real `scientific_hypotheses@1` trial in a dense window; calibration with the same semantic type and events outside the window stay excluded. |
| `SCIENCE` with debug at an exact proved publication; earlier, partial or uncaptured boundary | `docs/scientific-hypotheses.md`, `docs/scientific-models.md`, `docs/science-diffusion.md`, `docs/competing-theories.md` — snapshots, coverage and provenance | Native published runs expose owner/model distribution, hypothesis contexts and detached relationships; compare anchored and unanchored earlier boundaries. Unplaced is distinct from absent. |
| `EPIDEMIC` with a researcher inspection session and debug; denied or disabled channel | Original Request; `docs/disease-mechanics.md` — private state and observer contract; `docs/observer.md` — V4 representations | Real `disease_mechanics@1` history: accepted phases, net symptom changes and spread counts. Debug-off/inspection-only requests have no private rows; a channel-on empty history differs from disabled. |
| Agent perspective, even with debug already configured, painted epidemic data, and queued or delayed privileged reads | Original Request; `docs/disease-mechanics.md` — owner cue projection; `docs/godot-observer.md` — perspective limits | Prove the real browser first draws epidemic evidence; switch perspective while a second read is pending, clear immediately, cancel research-only transport work, and ignore late results. Switch owners and inspect ordinary frame/event responses for hidden infection leakage. |
| `ECOLOGY` with inspection; managed stocks and disaster history may be independently unavailable | Original Request; `docs/ecological-resources.md`, `docs/overexploitation.md`, `docs/disasters.md` — committed effects and opt-in channels | Show frame quantity even without managed facts, with renewable status only when proved. Verify exact stock changes and `disasters@1` control vs applied shock. Hidden surge receipts cannot change ecology rows or their keys. |
| Full acknowledged boundary, event prefix, pending/failed seek, or pinned-history autoplay | `docs/godot-observer.md` — Historical map mode; `docs/observer.md` — bounded selectors | Only a full accepted boundary can load sidecars; use the historical map's accepted tick. Reject nonfinal prefixes and stale pages, exercise backward playback and stop at pinned head. |
| Older server, offline, credential replacement, source replacement, or absent capture | `docs/godot-observer.md` — optional capability and continuation behavior; architecture — credentials and optional channels | Unsupported/offline emits zero feature traffic; change in credentials or revision clears affected data. No persisted mode/rows/credentials; only existing durable run and optional detached native publications/anchors. |

## Architecture and Decisions

- `v4-60-godot-science-ecology` is a default-closed, read-only workspace. One active mode shares `Session`'s accepted full frame and existing replay authority. Historical stepping and Play/Pause use the pinned history head and verified tick seeks. Default receipt window is `[max(0, B-32), B)` at accepted boundary `B`.
- Reuse ordinary experiment events with a narrowly extended bounded selector and reuse `OBJECTIVE/ecological-state`; add one capability-advertised GET `observer/research-modes` for the remaining closed families. HTTP checks the correct inspection or debug capability before source reads. Agent perspective synchronously clears the workspace and cancels its dedicated HTTP lane without touching other observer reads.
- Keep map marks tied to explicit placement and distinguish declared hypothesis context from experiment occurrence. Published model owner tokens, diffusion and theory support remain inspectable off-map. Exact retained publications stop at proved coverage; historical playback exposes gaps instead of reconstructing missing science beliefs.
- Epidemic history contains only recorded net state transitions of the abstract simulation. There are no recorded source-to-target transmission links. Do not infer hidden infections from death, visible cues, contact or missing data. The new view does not change what any agent can observe.
- Ecology distinguishes available amount, effective capacity, damage, depletion/recovery and verified disaster effects. Keep the legacy private receipt kinds out of ordinary event/frame/stream projections. The ecology sidecar never returns disease-surge information.
- Preserve `/v1`, `palimpsest.v1`, `observer-protocol-v1`, frame and semantic contracts, writer/replay/result/runner versions, metrics catalog, Alembic `0018` and pinned Godot `4.7.2-stable`. Add only read APIs, detached anchor metadata written by explicit scientific publication, and presentation changes. Release the capability and client together; older servers remain usable.

## Phase Index

1. [Phase 1: Research-mode contract and science evidence](phase-01-contract-science.md) — Tasks 1–2
2. [Phase 2: Verified epidemic and ecology projections](phase-02-replay-projections.md) — Tasks 3–4
3. [Phase 3: Godot modes and historical playback](phase-03-godot-playback.md) — Tasks 5–7
4. [Phase 4: Release verification and documentation](phase-04-verification.md) — Tasks 8–9

## Cross-Phase Dependencies

- Task 2 depends on Task 1's sidecar contract and auth.
- Task 3 depends on Task 1's restricted lane contract; Task 4 uses the bounded verified window from Task 3 and Task 1's objective gate.
- Task 5 depends on Tasks 1–4 for available wire contracts; Task 6 depends on Task 5's scoped reducer and clears. Task 7 depends on Tasks 5–6 for accepted-scope requests and presentation.
- Task 8 depends on Task 7 for browser-ready history and on the source fixtures from Tasks 2–4. Task 9 records the implementation and Task 8's qualification.

## Tasks

### Phase 1: Research-mode contract and science evidence
- [x] Task 1: Define the bounded research sidecar ([details](phase-01-contract-science.md#task-1-define-the-bounded-research-sidecar))
- [x] Task 2: Project retained science lanes ([details](phase-01-contract-science.md#task-2-project-retained-science-lanes)) (depends on 1)

### Phase 2: Verified epidemic and ecology projections
- [x] Task 3: Read objective epidemic history behind the debug gate ([details](phase-02-replay-projections.md#task-3-read-objective-epidemic-history-behind-the-debug-gate)) (depends on 1)
- [x] Task 4: Read stock change and disaster effects ([details](phase-02-replay-projections.md#task-4-read-stock-change-and-disaster-effects)) (depends on 1, 3)

### Phase 3: Godot modes and historical playback
- [x] Task 5: Build the gated Godot reader and perspective boundary ([details](phase-03-godot-playback.md#task-5-build-the-gated-godot-reader-and-perspective-boundary)) (depends on 1, 2, 3, 4)
- [x] Task 6: Add the three researcher views ([details](phase-03-godot-playback.md#task-6-add-the-three-researcher-views)) (depends on 5)
- [x] Task 7: Integrate history controls and existing objective sources ([details](phase-03-godot-playback.md#task-7-integrate-history-controls-and-existing-objective-sources)) (depends on 5, 6)

### Phase 4: Release verification and documentation
- [x] Task 8: Qualify the real Web observer ([details](phase-04-verification.md#task-8-qualify-the-real-web-observer)) (depends on 2, 3, 4, 7)
- [x] Task 9: Document modes and close the verification gates ([details](phase-04-verification.md#task-9-document-modes-and-close-the-verification-gates)) (depends on 8)

## Commit Plan

- **Commit 1** (after tasks 1–4): `feat(observer): add verified science epidemic and ecology reads`
- **Commit 2** (after tasks 5–9): `feat(godot): add researcher modes and historical playback`

## Definition of Done

- Study locations, science distribution/diffusion/support, restricted infection/symptoms/spread, and stock/depletion/recovery/degradation/disaster effects are visible from real native sources wherever covered.
- Historical playback moves only over acknowledged full boundaries; views show exact tick, authorization, capture/coverage, and placement limits. No privileged evidence or requests survive an agent-perspective transition.
- Required Python, architecture, integration, pinned Godot headless, exported browser and documentation checks pass with results recorded.

## Verification Receipt

Executed locally on 2026-12-04:

- Python targeted unit/contract lanes: `52 passed`
  (`tests/unit/test_journal_v26_environment_round_trip.py`,
  `test_journal_v22_round_trip.py`, `test_observer_research_modes.py`,
  `test_persistence_contracts.py`, `test_presentation_static.py`,
  `test_observer_api.py`).
- `ruff check src tests`: clean. Mypy on changed Python modules: clean.
- Pinned Godot `4.7.2-stable` editor import: no script parse errors.
- Pinned Godot `4.7.2-stable` protocol suite: `godot_protocol_tests failed=0`,
  including `test_research_modes_source.gd` (fresh and stale replies plus
  concurrent families), `test_research_modes_view.gd`,
  `test_research_modes_panel.gd`, and `test_research_occurrences_source.gd`.
- Web export: `docker build --target observer-export --output
  type=local,dest=/tmp/opencode/v4-60-observer-web .` completed with the pinned
  editor and export templates: 10 files, 41,495,874 bytes.
- Compose/Playwright on the current runtime image
  (`palimpsest-api:v460-task8`), all four v460 lanes pass:
  `test_v460_research_modes_authorization_and_history`,
  `test_v460_browser_research_modes_open_and_request`,
  `test_v460_browser_research_modes_history`, and
  `test_v460_browser_research_modes_agent_isolation`.
  The history lane seeds all four retained science families at a proved
  boundary, starts a reference-layout ecology/disaster run, draws SCIENCE and
  ECOLOGY evidence, performs a reverse seek (8 -> 2), plays forward, and stops
  at the pinned head. The isolation lane starts a 32-tick reference-layout
  disease run, paints EPIDEMIC evidence, holds the `epidemic_spread` request at
  browser transport while the other families paint, switches to an agent
  perspective, proves the workspace clears without research repaint, aborts the
  held response, and switches owners. Inspection and agent-visible credentials
  are rejected by the restricted lane directly.
- PostgreSQL durable integration: disease, ecology, and overexploitation
  durable replay lanes pass against a disposable `palimpsest_test` database;
  overexploitation unit lanes `75 passed`. The durable test now performs the
  two withdrawals required by the documented pressure transition.

Required source fixes found by qualification:

- `RunCreateRequest` now accepts the exact active V3/V4 write pairs instead of
  only the legacy replay-v5 pair, so durable disease/ecology/disaster runs can
  be created.
- Snapshot encoding permits optional infrastructure rows on codec `v22`/`v23`,
  and persistence decoding accepts production/environment details at event
  schemas 24-26.
- The Godot transport now allows one latest-wins request per family instead of
  cancelling sibling families; snapshot families omit `window_start`.
- The research panel keeps Play/Pause reachable, does not disable playback for
  an in-flight fetch, and hides the stale research-focus overlay so perspective
  controls remain clickable.

Still in progress:

- The full PostgreSQL lane (`pytest -m integration`, which also selects the
  scale-marked scenarios) was started after the focused receipt above. It had
  not finished when Commit 2 was prepared. Remaining Compose acceptance modules
  were not run.

This receipt qualifies the v4-60 browser/export lanes and the targeted
integration fixes. It does not claim full release certification or close M8.
