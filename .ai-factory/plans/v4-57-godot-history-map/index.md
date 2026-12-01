<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-57 Godot Historical Map

Mode: ultra  
Branch: main  
Created: 2026-11-30  
Identifier: `v4-57-godot-history-map`

## Original Request
v4-57 historical map

Naming requirement:

Use `v4-57-godot-history-map`.

Create a full historical-map mode using existing replay.

Allow researchers to scrub:

tick  
generation  
historical period

Visualize over time:

- settlement growth/decline
    
- infrastructure
    
- migration
    
- population
    
- trade routes
    
- organization emergence
    
- institutional changes
    
- technology spread
    
- societal fragmentation
    

Add configurable major-event markers.

Historical rendering must reconstruct actual observer states, not invent interpolated simulation history.

## Settings

- Testing: yes
- Logging: verbose (metadata only)
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: This is historical presentation over V4 evidence and ordinary replay; it follows the V4-55 observer and V4-56 multiscale work and does not close M8.

## Requirements Reconciliation

Authority: The Original Request sets feature scope. `.ai-factory/RULES.md` and
`.ai-factory/ARCHITECTURE.md` constrain authority, privacy and replay
compatibility. The existing observer routes and their implementation establish
the meaning of a frame, event or publication. The roadmap sets milestone scope.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Tick, admitted generation and researcher-defined or fixed historical period all seek the same integer full boundary. A generation comes from an admitted marker; a historical period is a navigational range. | Original Request; `docs/observer.md` §§ Demographic and generation projections, Historical state and seek | Tasks 1–2, 7–8: three independent controls, sparse generations, 0/head, real exact observer comparison. |
| History mode with a full frame, true prefix, advancing live head, missing seek, replaced source, or credential change. Only a matching tick-only replay reply can replace the map. History owns reauthorization without starting a live connection. | Original Request; `src/api/observer_service.py` exact history resolution; `clients/godot-observer/scripts/net/session.gd` seek, epoch and credential lifecycle | Tasks 2, 7–8: mode entry, stale/canceled completion, retry, credential rotation/removal, exit and durable published replay. |
| Inspection authorizes exact population, occupancy comparison, structures and migration; optional objective assets/receipts remain separate, with no destination count during a journey. | `docs/godot-civilization-overlays.md` §§ Evidence classes, What each visualization means; `docs/observer.md` §§ V4 representations, Historical state and seek | Tasks 3–4, 6–8: replay parity, capture-off canvas, missing placement, exact anchor and bounded maps. |
| With authorized captured evidence, draw settlements, trade routes, organization emergence, institutional change, technology spread and societal fragmentation only at proved cuts or explicitly labeled windows. Select trade, first observations and fragmentation before paging. | `docs/godot-civilization-overlays.md` §§ HTTP sidecars, Historical playback; `docs/observer.md` § V4 representations; `src/api/routes/organization.py` historical lineage; `src/api/routes/civilization_analytics.py` transitions | Tasks 3–4, 6–8: typed positives, preceding pages outside scope, cursor mismatch, early versus closed windows, gaps and unplaced evidence. |
| Configurable marker categories come from visible receipts. A receipt at `T` can jump to `T+1`; users can page across dense windows without increasing retained rows. Existing inclusive event seeks remain available outside history. | Original Request; `docs/observer.md` §§ Routes, Historical state and seek; `src/api/observer_service.py` and `src/observer/version.py` | Tasks 5, 7–9: filter toggles, echoed bounds, cursor/EOF, hidden event exclusion and real event→boundary proof. |
| Same pinned, prebuilt Godot Web observer; additive selectors on existing read routes. No simulation writer, new protocol, new capability, or science schema. | `.ai-factory/ARCHITECTURE.md` §§ Objective authority and runtime, Versioned Extension Contract; `clients/godot-observer/export/pins.env` | Tasks 4–5, 7–9: legacy route and cursor parity, existing regressions, image attestation and required Chromium file. |

## Architecture and Decisions

- **Exact accepted world first.** Use the existing `Session` and `WorldView`,
  tick-only historical state, current layout and one camera. Show requested
  and displayed ticks separately. Pin the durable run head for selectors,
  and advance it only via an explicit refresh. No intermediate world states,
  incrementally applied prefix events, or invented path/occupancy geometry.
- **Three selector axes, one seek.** The default named-period alternative is
  a deterministic 32-boundary grid; custom labels and bounds live only in the
  current history session. Generation labels and seek targets come from
  admitted-generation markers, including founder tick 0.
- **Three evidence classes.** Objective replay facts remain available without
  capture. Historical publications retain their own cutoff, revision, source
  and coverage. The optional trade corridor and fragmentation panels use
  published closed windows; organization first observation does not imply
  founding. Scope, placement or publication gaps stay visible and unplaced
  evidence stays inspectable. See [the nine-channel contract](phase-02-evidence.md#task-4-attach-all-nine-channels-with-explicit-temporal-meaning).
- **Read-only and bounded.** One coalesced frame seek, one isolated sidecar
  slot, bounded requests and draw caps. Add paired event-window selectors to
  the existing observer event GET; page within that confirmed interval.
  Add exact selectors ahead of pagination to three existing research reads.
  Preserve legacy queries, and reuse existing replay, publication and authorization.
  No new event, snapshot, result, runner, protocol, database or artifact writer.
- **Qualification.** Use a real durable full-coverage run with a positive
  retained migration read, a separate capture-off browser run, and headless
  coverage-gap and gated-evidence race fixtures. Register and run new suites
  in the phase that introduces them.

## Phase Index

1. [Phase 1: Exact replay timeline and navigation](phase-01-timeline.md) — Tasks 1–2
2. [Phase 2: Replay-derived facts and retained evidence](phase-02-evidence.md) — Tasks 3–4
3. [Phase 3: Markers and rendering](phase-03-markers-and-rendering.md) — Tasks 5–6
4. [Phase 4: Replay parity, Web acceptance, and documentation](phase-04-acceptance.md) — Tasks 7–9

## Cross-Phase Dependencies

- Task 3 extends Task 1's generation source and consumes the accepted
  boundary from Task 2.
- Task 4 extends Task 3's typed evidence read plan.
- Task 5 uses Task 2's exact seek and Task 3's separate sidecar transport.
- Task 6 draws the exact layers from Task 4 and marker selections from Task 5.
- Tasks 7–9 exercise and document the composed controls, starting with
  headless parity and then qualification of the shipped Web image.

## Tasks

### Phase 1: Exact replay timeline and navigation
- [x] Task 1: Define tick, admitted generation, and historical period selectors ([details](phase-01-timeline.md#task-1-define-tick-admitted-generation-and-historical-period-selectors))
- [x] Task 2: Connect history mode to the accepted-frame playback path ([details](phase-01-timeline.md#task-2-connect-history-mode-to-the-accepted-frame-playback-path)) (depends on 1)

### Phase 2: Replay-derived facts and retained evidence
- [x] Task 3: Assemble objective facts and isolate sidecar reads ([details](phase-02-evidence.md#task-3-assemble-objective-facts-and-isolate-sidecar-reads)) (depends on 1, 2)
- [ ] Task 4: Attach all nine channels with explicit temporal meaning ([details](phase-02-evidence.md#task-4-attach-all-nine-channels-with-explicit-temporal-meaning)) (depends on 3)

### Phase 3: Markers and rendering
- [ ] Task 5: Add configurable major-event markers ([details](phase-03-markers-and-rendering.md#task-5-add-configurable-major-event-markers)) (depends on 2, 3)
- [ ] Task 6: Draw evidence using exact state and spatial anchors ([details](phase-03-markers-and-rendering.md#task-6-draw-evidence-using-exact-state-and-spatial-anchors)) (depends on 4, 5)

### Phase 4: Replay parity, Web acceptance, and documentation
- [ ] Task 7: Prove exact replay and legacy playback parity ([details](phase-04-acceptance.md#task-7-prove-exact-replay-and-legacy-playback-parity)) (depends on 6)
- [ ] Task 8: Qualify the historical map in the prebuilt Godot Web export ([details](phase-04-acceptance.md#task-8-qualify-the-historical-map-in-the-prebuilt-godot-web-export)) (depends on 7)
- [ ] Task 9: Document navigation and evidence semantics ([details](phase-04-acceptance.md#task-9-document-navigation-and-evidence-semantics)) (depends on 8)

## Commit Plan

- **Commit 1** (after Tasks 1–4): `feat(observer): add replay-backed historical timeline and evidence model`
- **Commit 2** (after Tasks 5–9): `feat(observer): render historical map layers and configurable event markers`

## Definition of Done

- Researchers can enter the history map and scrub by tick, admitted generation,
  and historical period. A repeated seek to the same committed boundary draws
  the same exact observer state; camera motion does not change this state.
- All nine layers are independently reachable. Evidence, coverage and
  publication limitations are visible. Configurable markers jump to proved
  post-event boundaries. Inspection-only and uncaptured history are usable.
- Bounded read/seek tests, focused Python replay and compatibility tests,
  pinned Godot headless tests and existing required real-image browser tests
  pass for certification. Unexecuted gates are recorded separately.
