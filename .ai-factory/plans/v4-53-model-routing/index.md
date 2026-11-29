<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-53 Model Routing

Mode: ultra  
Branch: `main`  
Created: 2026-11-29  
Plan ID: `v4-53-model-routing`

## Original Request
v4-53 model routing

Naming requirement:

Use `v4-53-model-routing`.

Extend LLMProvider routing by cognitive task.

Allow different configured models for:

- routine social interaction
    
- planning
    
- reflection
    
- institutional reasoning
    
- rare critical decisions
    

Support cost/latency/quality experiments.

Do not hardcode provider names.

Maintain recorded/replayable structured outputs.

Track model selection in cognitive traces.

## Settings

- Testing: yes
- Logging: verbose (closed, metadata-only diagnostics)
- Docs: yes (mandatory `$aif-docs` checkpoint)

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"  
Rationale: Extends the documented V4-49–52 cognition work with a separately configurable provider treatment while preserving physical authority and detached evaluation. This feature does not close M8.

## Requirements Reconciliation

Authority: Original Request defines feature scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define trust, reproducibility and compatibility constraints. The roadmap identifies milestone context. Existing source defines legacy contracts. No research artifact was used.

| Decision / supported combination | Sources | Verification evidence |
|---|---|---|
| Five deployment-configured tasks; absent routing is inert; partial profile applies only when the relevant native producer runs. | Original Request; `.ai-factory/ARCHITECTURE.md` — Key Principles, Versioned Extension Contract | Tasks 1–3: legacy byte parity and actual task calls through assisted modes, gates and default fallback. |
| Selected HTTP model, validated output, reconstructed recorder key and returned metadata agree. Incompatible correlation entries can miss through to the same requested model; a corrupt key entry fails closed. Required exact replay aborts a tick on recording integrity failure during prepare/bind. | Original Request; `docs/llm-providers.md` — Recording / replay layer; `src/llm/recording/{provider,store}.py`; `src/simulation/runner.py` — pre-commit abort path | Tasks 2–3, 6: retry/concurrency, wrong-model/prompt/options collisions, no replay transport, and no pending or objective commit on a miss, even without tracing. |
| Observed routing is permitted in sampled detached traces. It cannot change cognition, cadence, admission or physical replay. | Original Request; `.ai-factory/RULES.md` — Axioms; `.ai-factory/ARCHITECTURE.md` — Key Principles | Task 4: v1/v2 codec and privacy cases; trace independence. |
| Cost, latency and quality are paired research measures with separate provenance, coverage and denominators. Fake/replay do not create live performance measurements. | Original Request; `.ai-factory/ARCHITECTURE.md` — LLM and outer composition | Task 5: frozen rubric and paired inputs, missing data, null pricing, exact replay hit reconciliation. |
| V68 composes with existing LOD, wake, routine and scheduler options subject to their base restrictions. API ingress verifies declared and actual V68 versions; default durable construction supports routed fake only. Feature-envelope selection does not choose a physical or pending codec. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract and V4-52 seam; `src/api/{simulation_manager,durable_runner}.py` | Tasks 1, 3, 6: existing fixture, strict ingress, cold-resume and supported-combination gates, idle ticks, fallback, forks and whole-run record/replay. |

## Architecture and Decisions

- The normal `LLMProvider.generate` and structured schemas remain the boundary. One adapter/client per configured run; task routing selects a model only, from local component identity. Credentials and recording storage stay in composition.
- Route on actual eligible work: routine social ToM/teaching, prospective planning, native reflection, a bounded institutional-memory selection, and a rare critical variant of prospective ranking. Critical selection replaces a planned request rather than creating a second call. Native policies, cadence, budgets, skip behavior and owner scope retain authority.
- `runner-config-v68` is an opt-in outer wire envelope. `cognition-trace-v2` stores bounded logical-call selections; timing and prices belong in `model-routing-report-v1`. Stable physical replay pairs, pending codecs, runner/result defaults, Alembic `0018`, `/v1`, and `observer-protocol-v1` are unchanged.
- In required exact replay, recording integrity is checked before committing an affected cognitive tick. Live provider errors and valid replay outputs rejected by native selectors retain the existing deterministic fallback. The guard is independent of trace sampling and does not attest to post-commit offline consolidation.
- Research comparison holds native eligibility and candidates constant between a one-model baseline and the configured routed profile. It verifies replay hits separately from deterministic fallbacks.

## Phase Index

1. [Phase 1: Provider routing and identity](phase-01-provider-and-identity.md) — Tasks 1–2
2. [Phase 2: Cognitive dispatch](phase-02-cognitive-dispatch.md) — Task 3
3. [Phase 3: Cognition traces](phase-03-cognition-traces.md) — Task 4
4. [Phase 4: Experiments and verification](phase-04-experiments-and-verification.md) — Tasks 5–6

## Cross-Phase Dependencies

- Task 2 needs Task 1 for canonical selection and identity.
- Task 3 needs Tasks 1–2 for immutable policy and the running provider.
- Task 4 needs Tasks 2–3 for actual routed calls and prepare/bind capture.
- Task 5 needs Tasks 1–3 for pinned profiles, recorder verification and real selectors; it never reads traces.
- Task 6 needs Tasks 1–5 for whole-run compatibility and runnable documentation.

## Tasks

### Phase 1: Provider routing and identity

- [x] Task 1: Define the routing profile and runner identity ([details](phase-01-provider-and-identity.md#task-1-define-the-routing-profile-and-runner-identity))
- [x] Task 2: Route transport and structured recordings consistently ([details](phase-01-provider-and-identity.md#task-2-route-transport-and-structured-recordings-consistently)) (depends on 1)

### Phase 2: Cognitive dispatch

- [x] Task 3: Bind the five tasks to bounded cognitive producers ([details](phase-02-cognitive-dispatch.md#task-3-bind-the-five-tasks-to-bounded-cognitive-producers)) (depends on 1, 2)

### Phase 3: Cognition traces

- [x] Task 4: Record model selections in bounded versioned traces ([details](phase-03-cognition-traces.md#task-4-record-model-selections-in-bounded-versioned-traces)) (depends on 2, 3)

### Phase 4: Experiments and verification

- [x] Task 5: Add a paired model-routing experiment workflow ([details](phase-04-experiments-and-verification.md#task-5-add-a-paired-model-routing-experiment-workflow)) (depends on 1–3)
- [x] Task 6: Verify end-to-end compatibility and document usage ([details](phase-04-experiments-and-verification.md#task-6-verify-end-to-end-compatibility-and-document-usage)) (depends on 1–5)

## Commit Plan

- **Commit 1** (Tasks 1–3): `feat(cognition): route structured LLM calls by cognitive task`
- **Commit 2** (Tasks 4–6): `feat(research): trace and benchmark cognitive model routing`

## Definition of Done

- All five configured task routes are observed on real, eligible cognitive calls, with existing admission and deterministic fallback preserved.
- Matching recordings reproduce validated outputs without transport; a required exact replay miss during prepare/bind cannot commit a fallback decision.
- Sampled cognition traces identify effective model choices, retain legacy readability, and remain isolated from execution.
- The paired workflow reports costs, live timing and bounded selection quality with coverage, and passes network-free verification.
- Required regression, architecture and documentation checkpoints are complete; optional lanes run or are explicitly reported.
