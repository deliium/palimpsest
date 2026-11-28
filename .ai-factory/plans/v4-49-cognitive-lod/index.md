<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: v4-49-cognitive-lod

Mode: ultra  
Branch: main  
Created: 2026-11-28

## Original Request

v4-49 cognitive level of detail

Naming requirement:

Use `v4-49-cognitive-lod`.

Implement configurable cognitive fidelity levels.

Example conceptual levels:

HIGH  
MEDIUM  
LOW

High-fidelity agents may use:

- rich recall
    
- ToM
    
- reflection
    
- multi-step imagination
    
- stronger LLM
    

Lower fidelity may use:

- reduced recall
    
- less frequent cognition
    
- deterministic policies
    
- cheaper model calls
    

Transitions must not arbitrarily rewrite personality, memory or beliefs.

Preserve agent continuity.

Track active fidelity level for research.

## Settings

- Testing: yes
- Logging: verbose (existing safe diagnostics; added capture diagnostics are bounded and metadata-only)
- Docs: yes (mandatory `$aif-docs` checkpoint)

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Cognitive LOD adds a controlled execution treatment while preserving M8's authority and read-model boundaries; this plan does not close M8.

## Requirements Reconciliation

Authority: The Original Request defines the feature. `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` constrain authority, ownership, and versioning; executable schemas define accepted base combinations. `.ai-factory/ROADMAP.md` sets milestone direction. `docs/v4-population-scale.md` records the baseline and does not specify LOD runtime policy. Its exact scientific parity criterion applies to optimization claims, while varying fidelity here is a declared treatment; exact parity is required for the disabled and explicit-HIGH controls and for capture on/off.

| Decision / supported combination | Source and section | Verification evidence |
|---|---|---|
| Bare config preserves native execution and wire identity; explicit HIGH preserves native execution and gains a distinct config fingerprint. V64 wraps an accepted base without granting channels it lacks; run-control metadata uses the wire version, while feature selection uses the base version. | Original Request; architecture, Versioned Extension Contract; `src/simulation/branch_service.py` — `write_child_run_control_record`; `src/api/simulation_manager.py` — config version warning | Golden codec fixtures, native J deep, v55 and v63 fixtures, child run-control and Observer replay-context tests. |
| Default schedule plus founder overrides; new admissions follow the default. Every eligible owner gets an ordinary tick. Only expanded work is cadenced. | Original Request; architecture, Objective authority and runtime / Important V3 seams | Mixed level/cadence, newborn/death, normal submissions, and held-state tests. |
| Lower levels cap both reference and reconstructive recall, including destination selection. HIGH can use the run's configured LLM subject to native policy and budget; lower tiers use deterministic paths. | Original Request; architecture, LLM and outer composition; `src/simulation/runner.py` — `_memory_retriever_for` | Real observation/retrieval requests, stage counts, budget intersection, recorded-call tests. |
| Changes in either direction retain the same owner runtime, stores and identity. Fork/recovery continue at the absolute tick under existing support. | Original Request; project axioms; architecture, Subjective checkpoints | Stateful HIGH→LOW→MEDIUM→HIGH, same-config fork, failure/recovery, and no owner-reset tests. |
| Capture is optional and records levels only for fully finalized invocations. Engine commit extent, native finalized extent, and exact captured tick coverage are separate; pending/recovered ticks may lack verified fidelity evidence. | Original Request; architecture, Dependency Rules and V4-47 seam; `src/simulation/runner.py` — `_finalize_and_acknowledge`, `recover_pending_finalizations` | Finalization/crash/quota tests and capture isolation under fixed identity. |
| Baseline shortcomings remain visible; no optimization or population-capacity claim from treatment runs. | `docs/v4-population-scale.md` — measured results and architecture decision | Matched owner-tick denominators, native control and sealed-baseline provenance. |

## Architecture and Decisions

- Fidelity is a versioned experimental input, selected from immutable level schedules by absolute observation tick. No load-based adaptation or operator mutation during a run. A lower tier changes the work an invocation performs, without replacing the agent or its state. Existing time-based policies still see the real tick.
- Use `runner-config-v64` only as an outer wire envelope around an exact accepted base config. Keep existing event/replay, result, pending-finalization, observer, capability flag, metric catalog and migration contracts.
- Provider selection v1 is permission to use the existing run model on HIGH and deterministic execution on MEDIUM/LOW. This provides a no-model-call cheaper path; no second provider/model tier and no automatic model substitution on a recording miss.

| Active level | Expanded cadence within level segment | Recall source cap (due / between) | Prospective branch × depth cap | ToM / reflection / provider |
|---|---|---|---|---|
| HIGH | Every tick | Native | Native | Native modes, caps, triggers and provider. |
| MEDIUM | Every second tick | 4 / 2 | 4 × 2 when due; ordinary non-prospective imagination between | Up to two distinct new ToM cue subjects and native-triggered deterministic reflection when due; between passes hold ToM and skip reflection. Hold the separate epistemic attributions on all MEDIUM ticks. Provider off. |
| LOW | Every fourth tick | 1 / 1 | 2 × 1 when due; ordinary non-prospective imagination between | Hold ToM; skip reflection; provider off. |

All caps are upper bounds intersected with native limits; prospective horizon also stays within the effective depth for lower tiers. Lower levels suppress retrospective counterfactual generation. Every live, eligible owner still interprets the current observation, uses ordinary deterministic affordances and admission, and finalizes genuine owner evidence. There is no schedule-induced replay or eviction of memories, beliefs, or relationships.

## Phase Index

1. [Phase 1: Version and resolve fidelity schedules](phase-01-config.md) — Tasks 1–2
2. [Phase 2: Execute fidelity changes through the same owner runtime](phase-02-cognition.md) — Tasks 3–4
3. [Phase 3: Track active fidelity as finalized research evidence](phase-03-research.md) — Tasks 5–6
4. [Phase 4: Qualify continuity, work reduction and reproducibility](phase-04-verify.md) — Tasks 7–8

## Cross-Phase Dependencies

- Task 3 uses Task 2's validated runner config and Task 1's resolver. Task 4 uses the invocation directive passed by Task 3.
- Task 5 captures the actually applied directive from Task 4's ordinary execution path. Task 6 composes its finalized rows.
- Task 7 consumes the treatment and report contracts. Task 8 documents and verifies the delivered contracts and evidence.

## Tasks

### Phase 1: Version and resolve fidelity schedules

- [x] Task 1: Define closed levels and schedules ([details](phase-01-config.md#task-1-define-closed-levels-and-schedules))
- [x] Task 2: Encode the opt-in runner envelope ([details](phase-01-config.md#task-2-encode-the-opt-in-runner-envelope)) (depends on 1)

### Phase 2: Execute fidelity changes through the same owner runtime

- [x] Task 3: Pass the directive and reduce recall at the source ([details](phase-02-cognition.md#task-3-pass-the-directive-and-reduce-recall-at-the-source)) (depends on 1, 2)
- [x] Task 4: Gate expanded work and preserve owner continuity ([details](phase-02-cognition.md#task-4-gate-expanded-work-and-preserve-owner-continuity)) (depends on 3)

### Phase 3: Track active fidelity as finalized research evidence

- [x] Task 5: Capture finalized owner level rows ([details](phase-03-research.md#task-5-capture-finalized-owner-level-rows)) (depends on 4)
- [x] Task 6: Expose a bounded detached fidelity report ([details](phase-03-research.md#task-6-expose-a-bounded-detached-fidelity-report)) (depends on 5)

### Phase 4: Qualify continuity, work reduction and reproducibility

- [x] Task 7: Compare deterministic twins and matched fidelity arms ([details](phase-04-verify.md#task-7-compare-deterministic-twins-and-matched-fidelity-arms)) (depends on 4, 6)
- [x] Task 8: Document the contract and pass release gates ([details](phase-04-verify.md#task-8-document-the-contract-and-pass-release-gates)) (depends on 7)

## Commit Plan

- **Commit 1** (after Tasks 1–4): `feat(cognition): add deterministic cognitive fidelity schedules`
- **Commit 2** (after Tasks 5–8): `feat(research): report cognitive fidelity at finalized ticks`

## Definition of Done

- Legacy runs keep exact config encoding and scientific behavior; explicit HIGH matches native cognition.
- Every configured live invocation uses a reproducible level, and lower tiers demonstrably reduce actual work.
- Level changes preserve owner continuity; existing journals, checkpoints and authority boundaries remain valid.
- A researcher can obtain a bounded finalized report with active levels, observed transitions, and explicit coverage limits.
- Verification distinguishes parity controls from treatment differences and reports baseline or environment limitations without qualifying capacity.
