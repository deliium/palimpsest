<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: Godot civilization comparison and rendering performance

Mode: ultra  
Plan ID: `v4-63-godot-comparison-performance`  
Branch: `main` (plan branch creation disabled)  
Created: 2026-12-05

## Original Request

v4-63 Godot civilization comparison

Naming requirement:

Use `v4-63-godot-comparison-performance`.

Implement side-by-side researcher comparison of macro-societies/runs.

Compare over time:

- population
    
- institutions
    
- economy
    
- technology
    
- scientific models
    
- culture
    
- resource sustainability
    
- resilience
    

Do not present gameplay scoreboards.

Add rendering LOD for large worlds:

- agent aggregation at distant zoom
    
- event clustering
    
- reduced animation
    
- batched icons
    
- selective labels
    

Ensure thousands of observer entities/events do not freeze the browser.

Preserve zero-install Web deployment.

## Settings

- Testing: yes
- Logging: verbose, bounded metadata only
- Docs: yes; mandatory `$aif-docs` checkpoint

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Detached historical comparison and browser presentation performance extend the Godot research work while preserving world authority and observer compatibility.

## Requirements Reconciliation

Authority: Original Request defines the feature; `.ai-factory/RULES.md`, `AGENTS.md` and `.ai-factory/ARCHITECTURE.md` govern boundaries. Existing native evidence contracts refine what is measurable and who can read it. The roadmap identifies the milestone; it does not turn prior in-progress benchmark thresholds into feature requirements. The thresholds in this plan are proposed acceptance targets.

| Decision / supported combination | Source and rule | Verification evidence |
|---|---|---|
| Run/run, candidate/candidate in one or two runs, and mixed scopes side by side | Original Request; `src/simulation/macro_society_models.py` and `src/analysis/macro_society_identity.py`. Qualify candidate IDs by run/revision; use fixed complete native windows and do not link across gaps. Pin each operand and use independent axes for incompatible scopes/methods/units. | Tasks 2, 4–6, 10: overlapping and changing cohorts; empty and unverified windows; unlike horizons and mixed scopes. |
| Eight historical families, each independently interpretable | Original Request; `docs/civilization-analytics.md`, `docs/scientific-models.md`, `docs/overexploitation.md`, `docs/societal-resilience.md`, and current observer evidence contracts distinguish facts, owner claims and analytical observations. No score, rank, inferred truth or forced full coverage. | Tasks 1–2, 6, 10: per-family values, exact clocks, coverage, null/zero, incompatible units, native retained inputs. |
| Inspection-only, debug-enabled, mixed views, selected agent | `src/api/security.py:require_http_capability` uses one deployment-wide capability per request; `src/api/routes/observer_culture.py` selects by view. Keep separate revision catalogues; objective sees permitted run-level aggregates, researcher requires debug. Entering an agent perspective closes and clears the tool. | Tasks 1, 3–6, 10: separate tokens, objective revision independence, no denied lookup, held callback after access loss, no observer seek. |
| Near/far × normal/dense, live/replay, selected/unselected | Original Request; `world_view.gd` presentation detail; `docs/godot-observer.md` Web and navigation contracts. Rendering budgets apply after canonical acceptance and preserve identifier lookup and exact history. | Tasks 7–9, 11: semantic digest/cursor parity, exact selection, hard caps, matched draw calls and burst timings. |
| Prebuilt zero-install Web remains the default | Original Request; `docs/godot-observer.md` Web export; pinned Compatibility preset with threads off. Comparison opt-in; presentation LOD works regardless of store or credentials. | Tasks 10–12: pinned export, default-off compatibility and fresh-browser Compose lanes. |

## Architecture and Decisions

- New comparison artifacts are explicitly published from finalized, verified evidence in `experiments`. `simulation` owns neutral contracts, `analysis` pure folds, `persistence` immutable storage, and API bounded authorized reads. No history recomputation on GET, SQL migration, new metric family, simulation flag, generated score, or cross-run identity match.
- Two independent same-origin HTTP slots feed a default-closed workspace. Each pins a view-specific revision, loading one indicator on a shared tick block, or a selected shock-relative comparison. Preserve native units, provenance and gaps. No new WebSocket or observer cursor coupling.
- Map LOD uses bounded indexes, presentation-only aggregation, event clusters, animation budgets, reusable icon batches and label budgets. Accepted models, event reduction, history navigation, and perspective restrictions remain independent.
- Keep `observer-protocol-v1`, `palimpsest.v1`, existing `/v1` contracts, Alembic `0018`, established writers, and pinned Godot `4.7.2-stable` Web export. The optional route is additive. Exact version pins come from executable compatibility gates; historic prose counts are not current pins.
- Test an exported Web workload of 5,000 bodies, 2,000 icons and 10,000 receipts, alongside independent real durable research and authorization lanes. These workload budgets are not results.

## Phase Index

1. [Phase 1: Comparison evidence and publication](phase-01-comparison-evidence.md) — Tasks 1–3
2. [Phase 2: Comparison reads and Godot workspace](phase-02-api-and-workspace.md) — Tasks 4–6
3. [Phase 3: Bounded rendering and event bursts](phase-03-rendering-lod.md) — Tasks 7–9
4. [Phase 4: Browser qualification and handoff](phase-04-qualification.md) — Tasks 10–12

## Cross-Phase Dependencies

- Task 4 uses the contract, producer and immutable reader from Tasks 1–3; Tasks 5–6 then consume its read contract.
- Tasks 7–9 share renderer state/index and may be developed independently of Tasks 1–6; keep changes to `main.gd` narrowly scoped to the relevant signals in each phase.
- Task 10 qualifies the comparison and depends on Tasks 1–6. Task 11 depends on Tasks 7–10 and qualifies dense Web rendering with comparison open and closed. Run local structural suites during Tasks 7–9; their command reference in Phase 4 does not make qualification their prerequisite. Task 12 requires both qualification results.

## Tasks

### Phase 1

- [x] Task 1: Freeze scope, time, and coverage contracts ([details](phase-01-comparison-evidence.md#task-1-freeze-scope-time-and-coverage-contracts))
- [x] Task 2: Compose the eight detached evidence series ([details](phase-01-comparison-evidence.md#task-2-compose-the-eight-detached-evidence-series)) (depends on 1)
- [x] Task 3: Store immutable comparison snapshots ([details](phase-01-comparison-evidence.md#task-3-store-immutable-comparison-snapshots)) (depends on 1, 2)

### Phase 2

- [x] Task 4: Expose bounded authenticated reads ([details](phase-02-api-and-workspace.md#task-4-expose-bounded-authenticated-reads)) (depends on 3)
- [x] Task 5: Implement two bounded Godot request slots ([details](phase-02-api-and-workspace.md#task-5-implement-two-bounded-godot-request-slots)) (depends on 4)
- [x] Task 6: Draw side-by-side researcher time series ([details](phase-02-api-and-workspace.md#task-6-draw-side-by-side-researcher-time-series)) (depends on 5)

### Phase 3

- [x] Task 7: Index accepted frames and apply deterministic agent LOD ([details](phase-03-rendering-lod.md#task-7-index-accepted-frames-and-apply-deterministic-agent-lod))
- [x] Task 8: Batch icons and budget labels/animation ([details](phase-03-rendering-lod.md#task-8-batch-icons-and-budget-labelsanimation)) (depends on 7)
- [x] Task 9: Bound event ingest, clustering, and redraw ([details](phase-03-rendering-lod.md#task-9-bound-event-ingest-clustering-and-redraw)) (depends on 7, 8)

### Phase 4

- [x] Task 10: Qualify exactness and published comparison ([details](phase-04-qualification.md#task-10-qualify-exactness-and-published-comparison)) (depends on 1–6)
- [x] Task 11: Measure Web responsiveness under load ([details](phase-04-qualification.md#task-11-measure-web-responsiveness-under-load)) (depends on 7–10)
- [x] Task 12: Document and reconcile release scope ([details](phase-04-qualification.md#task-12-document-and-reconcile-release-scope)) (depends on 10, 11)

## Commit Plan

- **Commit 1** (Tasks 1–3): `feat(research): publish scoped civilization comparison series`
- **Commit 2** (Tasks 4–6): `feat(observer): add side-by-side civilization comparison`
- **Commit 3** (Tasks 7–9): `perf(observer): bound dense rendering and event presentation`
- **Commit 4** (Tasks 10–12): `test(observer): qualify civilization comparison on the Web`

## Definition of Done

- The exported observer compares two selected run or macro-society histories in all eight domains, with native provenance, units and explicit gaps, and without a gameplay scoreboard.
- Render aggregation, clustered events, reduced animation, batched icons and selective labels pass structural tests and the end-to-end dense Web gates for responsiveness and exactness.
- The pinned ordinary prebuilt Web deployment, replay and perspective/access boundaries pass their regression lanes; docs record what was actually tested.
