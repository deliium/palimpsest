<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-45 Ideology-Like Systems

Mode: ultra  
Branch: main  
Created: 2026-11-27

## Original Request
v4-45 ideology analytics

Naming requirement:

Use `v4-45-ideology-like-systems`.

Do NOT create an Ideology domain type that controls behavior.

Develop analytical detection of coherent socially transmitted belief clusters involving themes such as:

- legitimate authority
    
- resource distribution
    
- group identity
    
- acceptable behavior
    
- social organization
    

Measure:

coherence  
social clustering  
persistence  
transmission  
change

Use underlying Belief objects as source evidence.

## Settings

- Testing: yes
- Logging: verbose (sparse, metadata-only DEBUG at the capture boundary)
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: V4-45 is detached composition over existing beliefs; it does not add a runtime capability or close the milestone.

## Requirements Reconciliation

Authority: Original Request sets scope and naming; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` govern authority and compatibility. `.ai-factory/ROADMAP.md` provides milestone alignment, not an algorithm. Use the architecture’s current V4-44 baseline over the historical counts elsewhere in the roadmap.

| Decision / supported combination | Source and rationale | Verification evidence |
|---|---|---|
| Read native `Belief` and `SemanticBelief`; no `Ideology` domain type, behavior controller, or claims synthesized from other entities. | Original Request; `src/memory/models.py::Belief` and `src/memory/beliefs.py::SemanticBeliefHistory` refine the available source shapes. | Tasks 1, 2, 6: exact native rows, lineage ownership, no reverse imports. |
| Read commit-facing `SubjectiveOwnerBundle` services, even when a custom bundle replaces construction-time handles. Reject foreign scope and bound both read work and retention. | `src/simulation/subjective_state.py::SubjectiveOwnerBundle`; `src/simulation/runner.py::RunnerDependencyFactories.create_subjective_bundle`. | Tasks 1–2: custom bundle, receipt integrity, cumulative read budgets. |
| Retain known-empty, shared-only, uptake-supported and unknown evidence separately; an observed delivery requires an exact receiver revision/support join to qualify as uptake. Deduplicate roots after scoring individual deliveries. | Original Request; architecture “Memory, testimony, and subjective concepts”; `src/agents/cognition/communication.py::_select_belief_utterance` emits an opaque reference on the generic path. | Tasks 3, 4, 6: complete-empty vs unobserved, relay with later uptake, one count per root, uncertain and right-censored cases. |
| Full observation yields five separate measures. Legacy-only input can yield structural/temporal measures; missing owner coverage or absent history affects only applicable denominators or transitions. | Original Request; native legacy snapshots lack typed history and stance; finalized boundary exports preserve objective/subjective separation. | Tasks 1–4: literal legacy source, partial covered cohorts, signed contact contrast, and no continuity across gaps. |
| Default-off and unsupported modes delegate to ordinary execution. Supported capture finishes with the native stop reason; a returned `CANCELLED` result and a raised `CancelledError` are distinct. | Architecture “Versioned Extension Contract”; `src/simulation/runner.py::run`, `run_tick`; `src/simulation/runner_models.py::is_failure_stop_reason`. | Tasks 5, 6: shipped 48-tick reference parity, capture failure twin, cancellation cases, native uptake fixture. |

## Architecture and Decisions

- Trusted programmatic analysis: `simulation` projects native evidence at guarded boundaries; `experiments` opts into capture and builds a report only after successful execution; `analysis` works on detached rows. No global registry, ideology label taxonomy, inference callback, or per-agent mode.
- Use an explicit versioned researcher codebook: exact native belief identities map to the five requested themes via context-qualified issue and value IDs. Ordinary descriptive events, free-form speech and opaque sender belief references do not confer endorsements.
- Detect overlapping cross-theme cores per 32-tick window. Report coherence, structured social contact concentration, evidence-linked transmission, persistence across complete windows, and changes to claim content and holders as separate panels. A detectable shared core is not automatically socially transmitted.
- Output is a typed in-process report, `ideology-like-systems-report-v1`. No store, route, CLI/UI, metric catalog change, replay or pending codec change, schema migration, capability flag, or new optional dependency. Baseline remains default runner/result v4/v2, latest feature runner v63, Alembic `0017`, `/v1`, `observer-protocol-v1`, 45 commands, 73 observer semantics and 275 metric families.

## Phase Index

1. [Phase 1: Belief evidence](phase-01-belief-evidence.md) — Tasks 1–2
2. [Phase 2: Clusters and measures](phase-02-clusters-and-measures.md) — Tasks 3–4
3. [Phase 3: Opt-in report](phase-03-opt-in-report.md) — Tasks 5–6

## Cross-Phase Dependencies

- Task 2 depends on Task 1 for codebook and normalized evidence DTOs.
- Task 3 depends on Tasks 1 and 2 for the boundary contract and actual owner/contact coverage.
- Task 4 depends on Tasks 2 and 3 for exact evidence joins and window cores.
- Task 5 depends on Tasks 2 and 4 for capture and post-run report assembly.
- Task 6 depends on Task 5 for the actual opt-in research entry point.

## Tasks

### Phase 1: Belief evidence

- [x] Task 1: Define exact claim coding and detached evidence ([details](phase-01-belief-evidence.md#task-1-define-exact-claim-coding-and-detached-evidence))
- [x] Task 2: Export a narrow finalized-boundary witness ([details](phase-01-belief-evidence.md#task-2-export-a-narrow-finalized-boundary-witness)) (depends on 1)

### Phase 2: Clusters and measures

- [x] Task 3: Detect coherent shared cores and measure social clustering ([details](phase-02-clusters-and-measures.md#task-3-detect-coherent-shared-cores-and-measure-social-clustering)) (depends on 1, 2)
- [x] Task 4: Measure transmission persistence and change ([details](phase-02-clusters-and-measures.md#task-4-measure-transmission-persistence-and-change)) (depends on 2, 3)

### Phase 3: Opt-in report

- [x] Task 5: Compose bounded analysis after ordinary execution ([details](phase-03-opt-in-report.md#task-5-compose-bounded-analysis-after-ordinary-execution)) (depends on 2, 4)
- [x] Task 6: Qualify both the mechanism and its limits ([details](phase-03-opt-in-report.md#task-6-qualify-both-the-mechanism-and-its-limits)) (depends on 5)

## Commit Plan

- **Commit 1** (after Tasks 1–3): `feat: capture native belief evidence and detect shared cores`
- **Commit 2** (after Tasks 4–6): `feat: report ideology-like belief dynamics from finalized runs`

## Definition of Done

- Every detected core can be traced to native owner-scoped belief records. The five requested themes are supported, and all five measures expose their evidence and coverage.
- Tests distinguish an evidence-linked uptake from shared content, delivered speech, reinforcement and missing evidence. Default run outputs and scientific invariants are unchanged.
- Documentation spells out researcher coding, bounded finalized observation, and interpretation limits. No blocking planning questions remain.
