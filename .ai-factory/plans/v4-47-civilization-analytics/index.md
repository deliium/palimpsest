<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: v4-47-civilization-analytics

Mode: ultra
Branch: main
Created: 2026-11-27

## Original Request

v4-47 civilization analytics

Naming requirement:

Use `v4-47-civilization-analytics`.

Combine macro-society, institutional, economic, cultural and demographic history.

Provide researcher-facing historical entities representing candidate civilization-scale systems.

Support:

- emergence
    
- expansion
    
- fragmentation
    
- merger
    
- successor lineages
    
- regional variation
    

These remain analytical constructs.

WorldEngine must never depend on civilization IDs.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes

Logging remains metadata-only; implementation includes the mandatory `$aif-docs` checkpoint.

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"
Rationale: This composes landed V4 and generational history into a read-only analytical surface; it does not close M8.

## Requirements Reconciliation

Authority: Original Request defines functionality and authority limits; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define executable boundaries; the roadmap defines milestone scope. Existing source semantics constrain what a lane can assert. Detection thresholds, lifecycle tie handling, and publication UX below are proposed v1 implementation decisions.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Use all five histories from one run; join at exact committed/finalized boundaries and distinguish supported, partial, unavailable and observed-empty sources. | Original Request; `.ai-factory/ARCHITECTURE.md` — Layer/Module Communication; `docs/cultural-evolution-metrics.md`; `docs/trade-networks.md` | Missing-middle, empty, foreign revision and exact endpoint cases; real-run parity and a controlled positive capture that qualifies and is read through the real store and API. |
| Multi-region candidates require disjoint native roots across three corroborating lanes; show separate demographic, institution, exchange and culture measures for each region. | Original Request; `.ai-factory/ROADMAP.md` — M8 | Native teaching provenance, shared-root exclusion across edges, overlapping memberships and regional denominators; resolve safe witness metadata at the published digest. |
| Emergence, expansion, fragmentation, merger and successor are evidence-qualified historical annotations; incomplete windows do not imply change. | Original Request; `.ai-factory/ARCHITECTURE.md` — V4-41 and V4-46 seams | Known-empty→observed, existing identity growth, split, merge, simultaneous split/merge, successor, gaps and determinism tests. |
| Researcher history is an immutable, opt-in, exact-revision read model. No analytical ID may enter `WorldEngine`, runner decisions, cognition or replay. | Original Request; `.ai-factory/ARCHITECTURE.md` — Dependency Rules and Versioned Extension Contract; `.ai-factory/RULES.md` — Axioms | AST import/field checks, capture-on/off event and state parity, all GET authorization and revision-pinned paging, Svelte stale-load and read-only checks. |

## Architecture and Decisions

- Trust flow: one ordinary finalized run → explicit experiment capture and native source normalization → pure candidate and lineage analysis → neutral versioned snapshot → explicit filesystem publication → authorized GETs → Research UI. Read-side modules use neutral DTOs and the reader port only.
- The v1 policy examines complete 32-tick windows from a bounded fresh run. A multi-region candidate is a connected structure of exact macro-society/region vertices with institutional, exchange and cultural corroboration and an objective occupant base. Candidate entities can overlap. A qualifying link, its scope and coverage, and per-region measurements are visible to researchers; no global label or composite score.
- `civ-` IDs are scoped analytical birth IDs. The transition fold retains ordinary one-to-one continuation IDs and creates fresh identities for successor and split/merge destinations. It neither rewrites older observations nor jumps missing windows. IDs are attribution aids only; they carry no permissions, sovereignty, causal finding or global identity.
- A separate opt-in API/UI surface reads explicitly selected immutable revisions; the existing objective civilization map, legacy endpoints and Godot remain separate. Existing flag ownership, commands, replay, runner/result versions, migration head, metric catalog and observer protocol do not change.
- v1 does not reconstruct owner evidence for historical runs without prior capture, compare identities across runs, or claim population-wide prevalence or long-horizon capacity.

## Phase Index

1. [Phase 1: Aligned historical evidence](phase-01-aligned-evidence.md) — Tasks 1–2
2. [Phase 2: Candidate detection and historical lineage](phase-02-detection-and-lineage.md) — Tasks 3–4
3. [Phase 3: Snapshot and publication](phase-03-snapshot-and-publication.md) — Tasks 5–6
4. [Phase 4: Research API, UI, and authority verification](phase-04-research-surface.md) — Tasks 7–8

## Cross-Phase Dependencies

- Task 3 requires Task 2's exact aligned rows; Task 4 consumes Task 3's candidate detections and coverage.
- Task 5 maps Task 4's history and Task 1's completed-run envelope; Task 6 implements Task 5's detached ports.
- Task 7 reads Task 6's immutable revisions and exercises Task 2's controlled positive fixture through Task 5's publication bridge; Task 8 consumes Task 7's API and verifies all earlier boundaries together.

## Tasks

### Phase 1: Aligned historical evidence

- [x] Task 1: Capture one verified run ([details](phase-01-aligned-evidence.md#task-1-capture-one-verified-run))
- [x] Task 2: Normalize and align five lanes ([details](phase-01-aligned-evidence.md#task-2-normalize-and-align-five-lanes)) (depends on 1)

### Phase 2: Candidate detection and historical lineage

- [x] Task 3: Detect candidates and regional variation ([details](phase-02-detection-and-lineage.md#task-3-detect-candidates-and-regional-variation)) (depends on 2)
- [x] Task 4: Fold historical transitions and successor lineage ([details](phase-02-detection-and-lineage.md#task-4-fold-historical-transitions-and-successor-lineage)) (depends on 3)

### Phase 3: Snapshot and publication

- [x] Task 5: Define canonical snapshot and detached publication bridge ([details](phase-03-snapshot-and-publication.md#task-5-define-canonical-snapshot-and-detached-publication-bridge)) (depends on 1, 4)
- [x] Task 6: Store immutable analytical revisions ([details](phase-03-snapshot-and-publication.md#task-6-store-immutable-analytical-revisions)) (depends on 5)

### Phase 4: Research API, UI, and authority verification

- [x] Task 7: Serve digest-pinned research queries ([details](phase-04-research-surface.md#task-7-serve-digest-pinned-research-queries)) (depends on 2, 6)
- [x] Task 8: Surface research timelines and lock authority boundaries ([details](phase-04-research-surface.md#task-8-surface-research-timelines-and-lock-authority-boundaries)) (depends on 7)

## Commit Plan

- **Commit 1** (Tasks 1–4): `feat(analysis): derive candidate civilization histories from aligned evidence`
- **Commit 2** (Tasks 5–8): `feat(research): publish and inspect civilization analytics revisions`

## Definition of Done

- Exact same-run evidence and the versioned bounded policy explain candidate membership, all requested transitions, and comparable regional variation.
- Missing history never becomes zero, emergence, collapse or cross-gap lineage. Completed verified input and repeated analysis reproduce the same analytical bytes.
- Researchers can publish explicitly and navigate the same digest with authorized, read-only, bounded queries; scope and data limitations are legible in the UI.
- Architecture tests and capture parity prove zero dependency on civilization IDs from engine, cognition, replay or decision-making; compatibility gates and documentation checkpoint are green.
