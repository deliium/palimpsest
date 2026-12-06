<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-65 Causal Interventions

Mode: ultra  
Branch: `main`  
Created: 2026-12-06  
Plan ID: `v4-65-causal-interventions`

## Original Request

v4-65 causal interventions

Naming requirement:

Use `v4-65-causal-interventions`.

Extend forked replay for controlled V4 interventions.

Examples:

- destroy archive
    
- remove mediator
    
- close route
    
- introduce disease
    
- change one information record
    
- remove infrastructure
    
- alter institution membership
    
- preserve/destroy technology source
    

Track:

parent run  
fork point  
intervention  
child run

Support ensembles of matched intervention/control branches.

Keep researcher interventions distinct from in-world actions.

## Settings

- Testing: yes
- Logging: verbose (metadata only)
- Docs: yes
- Git: existing checkout; automatic branch creation disabled

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: controlled research composition over owned V4 mechanisms extends the research workflow without creating a new live-world capability. The roadmap's restriction on future presentation/composition feeding cognition still applies: the researcher receipt and results never feed cognition; ordinary observations may reflect the deliberately different child world.

## Requirements Reconciliation

Authority: the explicit feature request controls scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` control authority and compatibility. `docs/historical-contingency.md` and `docs/statistical-experiments.md` refine fork and inference guarantees. The existing BN replacement of ordinary commands is retained as its own protocol; V4-65 is a separate treatment boundary. No independent AI Factory research artifact was used.

| Supported input or combination | Decision / persisted result | Source and verification |
|---|---|---|
| Finalized trusted prefix, no-op control and one or more eligible sibling treatments | Seal one prefix per seed, use the same `F`, `H`, exact scientific config, stochastic identity and owner checkpoint. Persist parent, fork point, payload fingerprint and child in each receipt; do not edit parent history. | Request; `docs/historical-contingency.md` — Lineage and resume; Tasks 1–3 and 8. |
| Archive loss, record replacement, technology-source preservation or destruction | Child-local physical changes use native custody and record semantics; record continuity, owner uptake and performability are independent. | `.ai-factory/ARCHITECTURE.md` — Memory, testimony, and subjective concepts; native record/repository fixtures and Task 4. |
| Membership change | Grant or revoke one existing physical access eligibility in a restricted repository fixture. Actual organization/institution membership remains owner-scoped; the fixture is a participation proxy with explicit provenance. | `.ai-factory/ARCHITECTURE.md` — Subjective concepts; `src/world/_rules.py` — `_repository_access_check`; Tasks 4 and 7. |
| Mediator removal, route closure, simulated disease introduction, infrastructure loss | Terminal loss of one qualified actor, one-tick edge pulse, one abstract latent condition, or one by-ID asset tombstone, respectively. No agent command, speech, invented authority, or backdated native event. | Request; `.ai-factory/RULES.md` — Axioms; native V4 channels; Task 5. |
| Missing/mismatched target or evidence; interrupted execution | Record explicit ineligible, unavailable, invalid-proof or partial disposition against the planned assignment; target failure does not discard valid siblings. Adopt verified completions; resume only absent/unstarted branches with the same prefix proof. | `docs/historical-contingency.md` — Artifact tree and Lineage and resume; Task 6 publication-stage interruption tests. |
| Fully settled or provisional ensemble; zero/one/multiple independent matched seeds | Match by exact sealed parent/fork and numeric seed. Recompute each primary endpoint from retained evidence before comparison; report descriptive values with one seed and intervals with at least two; suppress provisional inference. | `docs/historical-contingency.md` — Inference and `docs/statistical-experiments.md` — paired inference; Tasks 7–9, including rehashed scalar tampering. |
| Legacy API forks, BN jobs, V4-64 jobs, offline fixture runner | V4-65 is a new `research_runner` CLI family and separately typed provenance. Retain legacy payloads, runner/result schemas, event writers, route/protocol identities and Alembic `0018`. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract; Task 9 regressions. |

## Architecture and Decisions

- V1 starts from registered deterministic-fake fixtures at a fully finalized `F`. Complete owner state is carried in process and reconstructed from the exact common prefix on eligible resume. Arbitrary existing historical runs, nested and adaptive forks, multi-intervention arms, live/recorded provider carry, and full subjective restart are out of scope.
- The verified parent prefix covers `[0,F)`. A separate, replay-verifiable research boundary describes the only exogenous change. A child retains a standalone native objective base at `F` plus ordinary suffix `[F,H)` and explicit coverage for empty ticks. The treatment is neither in-world testimony nor an ordinary world event; no legacy replay API is asked to silently bridge the boundary.
- Treatment implementation stays in the trusted simulation/world authority; experiments compose and qualify fixtures and compare detached evidence; `research_runner` owns local execution and publication. No new public mutation entry point, global organization roster, capability flag, API route, migration or observer pane.
- Use matched treatment-minus-control, with one independent block per numeric seed. Report actual stochastic channel alignment and distinguish expected divergence after treatment from run-ID confounding.

## Phase Index

1. [Phase 1: Research fork contract](phase-01-fork-contract.md) — Tasks 1–2
2. [Phase 2: Typed boundary treatments](phase-02-boundary-treatments.md) — Tasks 3–5
3. [Phase 3: Matched ensembles and publication](phase-03-ensemble-publication.md) — Tasks 6–8
4. [Phase 4: Compatibility and qualification](phase-04-qualification.md) — Task 9

## Cross-Phase Dependencies

- Task 3 needs Task 2's verified control continuation to establish the only branch discontinuity at treatment.
- Task 6 needs Tasks 3–5's verified boundary receipts and native suffix evidence before it can seal successful completions.
- Task 7 needs the typed effects and completion contract from Tasks 4–6. Task 6 uses a test fold; Task 7 binds real endpoint methods and Task 8 exposes the combined workflow.
- Task 9 uses Task 8's production CLI and all earlier proofs to certify this scope.

## Tasks

### Phase 1: Research fork contract

- [x] Task 1: Freeze study and intervention identities ([details](phase-01-fork-contract.md#task-1-freeze-study-and-intervention-identities))
- [x] Task 2: Create the shared-prefix and no-op child lane ([details](phase-01-fork-contract.md#task-2-create-the-shared-prefix-and-no-op-child-lane)) (depends on 1)

### Phase 2: Typed boundary treatments

- [x] Task 3: Prove the counterfactual boundary and suffix ([details](phase-02-boundary-treatments.md#task-3-prove-the-counterfactual-boundary-and-suffix)) (depends on 2)
- [x] Task 4: Implement physical record and institutional-fixture treatments ([details](phase-02-boundary-treatments.md#task-4-implement-physical-record-and-institutional-fixture-treatments)) (depends on 3)
- [x] Task 5: Implement mediator, route, disease and infrastructure treatments ([details](phase-02-boundary-treatments.md#task-5-implement-mediator-route-disease-and-infrastructure-treatments)) (depends on 3)

### Phase 3: Matched ensembles and publication

- [x] Task 6: Seal lineage and make interrupted runs recoverable ([details](phase-03-ensemble-publication.md#task-6-seal-lineage-and-make-interrupted-runs-recoverable)) (depends on 4, 5)
- [x] Task 7: Build native endpoints and matched comparisons ([details](phase-03-ensemble-publication.md#task-7-build-native-endpoints-and-matched-comparisons)) (depends on 4, 5, 6)
- [x] Task 8: Expose the production CLI ([details](phase-03-ensemble-publication.md#task-8-expose-the-production-cli)) (depends on 6, 7)

### Phase 4: Compatibility and qualification

- [x] Task 9: Qualify the feature and document interpretation ([details](phase-04-qualification.md#task-9-qualify-the-feature-and-document-interpretation)) (depends on 8)

## Commit Plan

- **Commit 1** (after Tasks 1–5): `feat(simulation): add verified researcher fork boundary treatments`
- **Commit 2** (after Tasks 6–9): `feat(research): run and compare matched causal intervention ensembles`

## Definition of Done

- Production CLI executes matched children from replay-verified shared prefixes. Each retained child has parent, fork point, intervention and child identity, plus independently verifiable boundary, suffix and primary endpoint.
- All requested examples have an explicit supported experimental meaning and validation; neither control nor treatment writes fabricated agent actions, knowledge, or membership beliefs.
- Matched output accounts for every planned assignment, distinguishes zero from missing, and keeps inference tied to independent numeric seeds and retained coverage.
- Parent and sibling isolation, no-op parity, interrupted execution, tamper rejection, flags-off and legacy workflow checks pass; the documented production example is reproducible.
