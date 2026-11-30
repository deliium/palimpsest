<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-55 Observer Protocol

Mode: ultra  
Branch: `main`  
Created: 2026-11-30  
Plan ID: `v4-55-observer-protocol`

## Original Request

v4-55 observer protocol

Naming requirement:

Use `v4-55-observer-protocol`.

Extend the existing versioned read-only Observer Protocol for V4.

Support representations for:

- organizations
    
- representatives
    
- agreements
    
- disputes
    
- infrastructure
    
- routes
    
- trade
    
- supply networks
    
- disease researcher state
    
- ecological state
    
- scientific models
    
- macro-society analytics
    

Maintain strict channels:

OBJECTIVE  
SUBJECTIVE  
ANALYTICAL

Godot must never infer hidden subjective knowledge from researcher payloads.

Preserve replay and arbitrary historical seek.

## Settings

- Testing: yes
- Logging: verbose, metadata only
- Docs: yes (mandatory `aif-docs` checkpoint)

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"  
Rationale: Extends read-only V4 presentation while preserving objective authority, epistemic separation, and replay.

## Requirements Reconciliation

Authority: Original Request governs scope and naming; `AGENTS.md`, `.ai-factory/RULES.md`, `.ai-factory/rules/base.md`, and `.ai-factory/ARCHITECTURE.md` govern boundaries. Existing codecs, replay behavior, and source store contracts govern compatibility and what can be proved historically. Roadmap is directional. The current source files and compatibility gate take precedence over historical counts in `.ai-factory/DESCRIPTION.md`; V4-55 changes none of those counts or writers.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Existing v1 client/server contract remains valid; optional discovery + new GET are the only wire changes. | Original Request; `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract; `src/observer/capabilities.py`; `docs/observer.md` — Live and replay. | Tasks 2, 7–9: legacy key/byte fixtures, v1 reconnect and mixed-version cases. |
| `OBJECTIVE` infrastructure/routes/ecology use inspection; `OBJECTIVE` disease uses debug even though the returned summary is objective; `SUBJECTIVE` and `ANALYTICAL` use debug. Unsupported cross-family/channel combinations never dispatch. | Original Request; `src/api/security.py`; `docs/disease-mechanics.md` — Perception and reads. Gate is distinct from evidence classification. | Tasks 4, 6–8: allow/deny matrix, no source reads before authorization, no researcher route or payload on the Godot path. |
| Objective at head, explicit boundary or inclusive event prefix: use the verified read-only fold without continuation policy. For ordinary inspection only observer-visible event prefixes can be named; a permitted last event aliases the next full boundary. Legacy seek keeps its existing behavior. | Original Request; `docs/observer.md` — Live and replay; `docs/ecological-resources.md` and `docs/disease-mechanics.md` — Perception and reads, Persistence and replay; `src/observer/adapt.py` — hidden event set. | Tasks 3–4, 7, 9: real checkpoints and event prefixes; hidden/missing parity; restart and seek parity; unchanged journal/snapshot hashes. |
| Retained research is available at a provable publication boundary only. Nonfinal prefixes, uncaptured ticks and unverifiable old publications have explicit gaps. Partial capture is distinct from known empty. | Original Request; `.ai-factory/ARCHITECTURE.md` — versioned extension and analysis boundaries; `docs/trade-networks.md`, `docs/supply-chains.md`, `docs/scientific-models.md` — snapshot/read contracts. This refines historical seek without fabricating uncaptured owner state. | Tasks 5–7: real encoded artifacts, terminal/window labels, adversarial later data, corruption, and capture coverage tests. |
| Authorized paging pins run, channel, family, resolved cursor and verified source revision. A changed or unavailable pinned source is a conflict; private commit hashes stay internal. | Existing observer and civilization cursor/seek discipline; `src/api/observer_admission.py`; `clients/godot-observer/scripts/net/session.gd`. | Tasks 1, 6, 8: concurrent publication/head, missing pinned source, cancellation, bounded reads and pages. |
| Godot renders only the three authorized objective projections in a separate panel. Research payloads cannot enter its V4 source, parser, frame, reducer, selected-agent perspective or caches. | Original Request; `.ai-factory/ARCHITECTURE.md` — Dependency Rules and LLM and outer composition; `docs/godot-observer.md` — authority split. | Tasks 7–9: differential client fixture, injected late/misrouted payloads, browser request assertions. |

## Architecture and Decisions

- `observer-protocol-v1` remains the default/only base protocol. Advertise additive `observer-v4-representations-v1`; reserve `observer-protocol-v2`, leave `palimpsest.v1`, `/v1`, v1 frames/events/WebSockets, journal, result/runner versions, semantic events and Alembic head unchanged.
- Serve only `GET /v1/simulations/{run_id}/observer/representations/{channel}/{family}`. Three disjoint channels with a closed family registry, pair-specific schema and authorization even for continuations. No endpoint for cross-channel inference or bulk merging. Discovery is implementation metadata, never a run's capture/credential status.
- Four `OBJECTIVE` projections: infrastructure, effective routes, ecological state and restricted aggregate disease researcher state. Four `SUBJECTIVE`: representatives, agreements, disputes and scientific model inventories. Four `ANALYTICAL`: organization candidates, trade, supply networks and macro-society window summaries.
- Objective facts use authoritative historic replay; retained research uses verified publications at retained boundaries only. Replay cannot recover uncaptured private beliefs. Trade, supply networks, and scientific models need digest-bound publication proofs because the legacy labels do not certify the input cutoff. Protected rows never become v1 frames or knowledge.
- Reuse V4-54 admission semantics with a separate V4 read pool using the existing configured cap, and use the verified replay paths. V4-54 changes were present in the working tree during planning; before implementation, confirm the baseline is available and run the targeted regression lanes. Keep those changes intact.

## Phase Index

1. [Versioned contract and discovery](phase-01-contract.md) — Tasks 1–2
2. [Objective projections from verified historical state](phase-02-objective-replay.md) — Tasks 3–4
3. [Retained subjective and analytical representations](phase-03-retained-evidence.md) — Task 5
4. [Read-only API composition and access gates](phase-04-api-composition.md) — Tasks 6–7
5. [Godot objective presentation and release verification](phase-05-godot-and-verification.md) — Tasks 8–9

## Cross-Phase Dependencies

- Task 2 depends on 1 for stable wire identifiers; only Task 6 activates discovery.
- Task 3 depends on the wire contract (1), independently of discovery (2). Task 4 depends on restored selected-fact extraction (3).
- Task 5 depends on the representation, scope and coverage contract (1) and consumes the cursor-only detached boundary proof (3).
- Task 6 depends on 2–5 for discovery, objective and retained producers. Task 7 exercises its assembled paths.
- Task 8 depends on 6–7 for the stable GET and privacy semantics. Task 9 depends on 8 and all preceding verification surfaces.

## Tasks

### Phase 1: Versioned contract and discovery

- [x] Task 1: Define closed representation and cursor contracts ([details](phase-01-contract.md#task-1-define-closed-representation-and-cursor-contracts)).
- [x] Task 2: Advertise the extension without renegotiating v1 ([details](phase-01-contract.md#task-2-advertise-the-extension-without-renegotiating-v1)) (depends on 1).

### Phase 2: Objective projections from verified historical state

- [x] Task 3: Extend the detached replay seam ([details](phase-02-objective-replay.md#task-3-extend-the-detached-replay-seam)) (depends on 1).
- [x] Task 4: Implement the four objective allowlists ([details](phase-02-objective-replay.md#task-4-implement-the-four-objective-allowlists)) (depends on 3).

### Phase 3: Retained subjective and analytical representations

- [ ] Task 5: Project the eight research families at proved boundaries ([details](phase-03-retained-evidence.md#task-5-project-the-eight-research-families-at-proved-boundaries)) (depends on 1, 3).

### Phase 4: Read-only API composition and access gates

- [x] Task 6: Wire the versioned GET and read service ([details](phase-04-api-composition.md#task-6-wire-the-versioned-get-and-read-service)) (depends on 2–5).
- [x] Task 7: Prove noninterference and legacy compatibility ([details](phase-04-api-composition.md#task-7-prove-noninterference-and-legacy-compatibility)) (depends on 6).

### Phase 5: Godot objective presentation and release verification

- [x] Task 8: Render only authorized ordinary objective facts in Godot ([details](phase-05-godot-and-verification.md#task-8-render-only-authorized-ordinary-objective-facts-in-godot)) (depends on 6–7).
- [ ] Task 9: Qualify durable seek and document the extension ([details](phase-05-godot-and-verification.md#task-9-qualify-durable-seek-and-document-the-extension)) (depends on 8).

## Commit Plan

- After Tasks 1–4: `feat(observer): define V4 representations and verified replay projections`
- After Tasks 5–9: `feat(observer): serve isolated V4 representations with historical playback`

## Definition of Done

- All twelve named representations work through the normal authenticated observer GET with closed scope-specific schemas and explicit coverage.
- Godot remains a read-only observer, with no acquisition or inference of protected V4 researcher knowledge; legacy playback is unaffected by whether the extension is offered or used.
- Objective replay remains exact for arbitrary retained ticks and supported event prefixes. Research publications appear only at justified retained boundaries; known gaps do not break seek or silently widen visibility.
- Unit/architecture/static checks, durable replay, pinned Godot, and browser acceptance are recorded with real results, plus the mandatory docs checkpoint.
