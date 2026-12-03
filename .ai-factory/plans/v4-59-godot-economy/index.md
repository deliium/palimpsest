<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-59 Godot Economy and Infrastructure

Mode: ultra  
Branch: main  
Created: 2026-12-02  
Plan ID: `v4-59-godot-economy`

## Original Request

v4-59 Godot economy infrastructure

Naming requirement:

Use `v4-59-godot-economy`.

Implement rich overlays for:

- infrastructure
    
- route quality
    
- trade flows
    
- supply dependencies
    
- market-like locations
    
- resource flows
    
- production chains
    
- credit/debt networks where researcher-visible
    
- inequality metrics
    

Allow selecting a resource/product and showing its flow through the world.

Trade line width/intensity must be analytical presentation, not simulation state.

Add time-window controls.

## Settings

- Testing: yes
- Logging: verbose, metadata-only
- Docs: yes (mandatory `$aif-docs` checkpoint)
- Git: stay on `main`; plan ID uses the explicitly requested slug.

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"  
Rationale: the requested economy view is the presentation and detached composition work described by M8; it does not close M8 or claim a new capability flag.

## Requirements Reconciliation

Authority: Original Request defines deliverables; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define authority and compatibility; executable contracts define available evidence. Repository roadmap and documentation give scope and precedent. No task-specific research artifact exists.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Objective infrastructure/route quality with inspection only, at accepted full frame; independent of research store and window controls. | Original Request; `src/simulation/observer_v4_facts.py`, `docs/observer.md` — V4 representations | Real capture-off Web run shows objective glyphs without credit/catalog requests. |
| Debug-authorized research with exact provenance and native semantics. Credit is owner-attributed claims in a separate off-map graph; inequality reports aggregates with native sample and null rules. | `.ai-factory/ARCHITECTURE.md` — authority boundaries; native credit/inequality models and routes | Inspection token denied before reads; debug succeeds when evidence exists; insufficient sample differs from observed zero. |
| Trade class totals and named resources/products are different lanes. Named paths count observed item movement under exact creation lineage. No inferred routes, throughput, net-stock proxy, or cross-family opaque token joins. | Original Request; `docs/trade-networks.md` — taxonomy and derivation; `src/analysis/trade_networks_events.py` | Two products of the same item kind select different rows; local/unknown lineage stays separate; reverse directions and units are checked. |
| Supply, production and market-like locations retain source semantics. Abstract graph edges are inspectable; a site or link needs exact placeable evidence. | `src/analysis/supply_chain_graph.py`; `src/experiments/supply_chain_publication.py`; `src/simulation/market_institutions_models.py` | Chain references use native edge IDs, not ambiguous stage IDs; wrong namespace stays unplaced; trade post alone does not produce a market marker. |
| Default window is last fully elapsed 32 ticks; manual windows clip only at a verified **terminal head**. Live full frame uses its own cutoff; history uses pinned head and last acknowledged frame. Native analysis adapters distinguish inclusive tick parameters from market window indices. | Original Request; `docs/observer.md` — historical map; `src/analysis/market_institutions_analysis.py`; `src/simulation/replay.py` — `head` | 31/32/64 and short terminal 70; a valid earlier commit on a nonterminal run cannot produce a short window; older elapsed history, delayed stale response and failed seek preserve display scope. |
| Trade intensity is a stable local draw function of analytical count. All discrete controls and credentials are memory-only. | Original Request; `.ai-factory/ARCHITECTURE.md` — objective authority and read-only clients | Same count yields the same width/alpha across windows/pages; accepted frame, route quality, replay and command state are unmodified. |
| Coverage, captured empty, missing proof, unavailable source, forbidden and truncated results stay distinguishable. Decoder work keeps its shared read slot even if a requester disconnects. | `docs/observer.md` — V4 representations and diplomacy/conflict sidecar; `src/api/app.py` — API error headers; `src/api/observer_admission.py` | Canonical payload mutation, bad proof/cursor, missing publication versus missing lane, 403/409/503, valid empty and cancellation holding admission are tested separately. |

## Architecture and Decisions

- Draw physical infrastructure and route quality from the existing authorized V4 objective GETs. Add a separate default-closed Godot economy workspace with independent toggles; legacy overlays retain their behavior.
- Reuse native economy analyses in opt-in `experiments` composition over one completed durable run with a verified tick-zero event prefix. Reuse the replay batch verifier in a single bounded pass; publish one immutable `observer-economy-evidence-v1` artifact with a stored digest checked separately on read. Native schemas and capture-off objective lanes remain available. Document unavailable prefixes and explicit producer setup.
- Add one GET-only `observer-economy-v1` read contract under `/v1`, with seven research lanes and a selector catalogue, protected by debug authorization. The API compares the artifact anchor to the unleased completed run and durable head, filters the chosen elapsed window and returns bounded revision-pinned pages. Retrospective classifications are labeled with the publication boundary and never represented as historical owner state.
- Put map placement, transfer styling, and UI scope in Godot. The view requires exact locations; abstract and opaque endpoints stay in details. No geography is inferred from credit or inequality.
- Keep `WorldEngine`, cognition, command/event sets, runner/result writes, replay codecs, base observer frames, metric catalogue, Alembic and `observer-protocol-v1` unchanged. Resolve exact supported versions through executable contracts rather than older documentation counts.

## Phase Index

1. [Phase 1: Detached economy evidence](phase-01-evidence.md) — Tasks 1–3
2. [Phase 2: Authorized read contract](phase-02-reads.md) — Tasks 4–5
3. [Phase 3: Godot economy controls, reads, and rendering](phase-03-godot.md) — Tasks 6–8
4. [Phase 4: End-to-end qualification and documentation](phase-04-qualification.md) — Tasks 9–10

## Cross-Phase Dependencies

- Task 3 needs Tasks 1 and 2 for immutable storage and exact named-flow rows.
- Task 4 needs Task 3 for the proven revision; Task 5 exposes the resulting service.
- Task 6 needs Tasks 4 and 5 for transport; Tasks 7 and 8 use its validated model and scope. Task 8 integrates Task 7.
- Task 9 needs Tasks 3, 5 and 8 to exercise the production path. Task 10 documents that verified contract and qualification status.

## Tasks

### Phase 1: Detached economy evidence

- [x] Task 1: Define and store the economy evidence publication ([details](phase-01-evidence.md#task-1-define-and-store-the-economy-evidence-publication))
- [x] Task 2: Derive named resource and product flows from committed observations ([details](phase-01-evidence.md#task-2-derive-named-resource-and-product-flows-from-committed-observations)) (depends on 1)
- [ ] Task 3: Compose one verified completed-run publication ([details](phase-01-evidence.md#task-3-compose-one-verified-completed-run-publication)) (depends on 1, 2)

### Phase 2: Authorized read contract

- [ ] Task 4: Resolve a verified economy window and project bounded pages ([details](phase-02-reads.md#task-4-resolve-a-verified-economy-window-and-project-bounded-pages)) (depends on 3)
- [ ] Task 5: Expose capability and wire production composition ([details](phase-02-reads.md#task-5-expose-capability-and-wire-production-composition)) (depends on 4)

### Phase 3: Godot economy controls, reads, and rendering

- [ ] Task 6: Add a strict client parser and bounded read slot ([details](phase-03-godot.md#task-6-add-a-strict-client-parser-and-bounded-read-slot)) (depends on 4, 5)
- [ ] Task 7: Render placeable evidence and preserve analytical meaning ([details](phase-03-godot.md#task-7-render-placeable-evidence-and-preserve-analytical-meaning)) (depends on 6)
- [ ] Task 8: Add Economy UI and synchronize it with accepted live and historical scope ([details](phase-03-godot.md#task-8-add-economy-ui-and-synchronize-it-with-accepted-live-and-historical-scope)) (depends on 6, 7)

### Phase 4: End-to-end qualification and documentation

- [ ] Task 9: Prove real artifact and browser behavior ([details](phase-04-qualification.md#task-9-prove-real-artifact-and-browser-behavior)) (depends on 3, 5, 8)
- [ ] Task 10: Document the controls, exact evidence contract, and rollout ([details](phase-04-qualification.md#task-10-document-the-controls-exact-evidence-contract-and-rollout)) (depends on 9)

## Commit Plan

- **Commit 1** (Tasks 1–5): `feat(observer): publish and serve verified economy windows`
- **Commit 2** (Tasks 6–10): `feat(godot): render economy overlays and named resource flows`

## Definition of Done

- All nine lanes have independent controls and visible authority, time, units and coverage; a researcher can select an exact resource/product and see its placeable evidence.
- Objective reads work with inspection alone. Research access, evidence anchors and cursor bounds are enforced independently of presentation.
- Window changes, stale replies and transfer intensity affect only the view. Default-off behavior and existing simulation, replay and observer contracts pass regression checks.
- Required docs and source-matched verification receipts distinguish executed successes and any unexecuted qualification lanes.
