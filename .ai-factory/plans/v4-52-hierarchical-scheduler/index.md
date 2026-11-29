<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-52 Hierarchical Scheduler

Mode: ultra  
Branch: main  
Created: 2026-11-29  
Identifier: `v4-52-hierarchical-scheduler`

## Original Request

v4-52 hierarchical scheduler

Naming requirement:

Use `v4-52-hierarchical-scheduler`.

Implement multiple scheduling frequencies.

Example:

every tick:  
physical state

event-driven:  
important cognition

periodic:  
routine cognition

less frequent:  
reflection

coarse interval:  
heavy analytics

Make schedules configurable and deterministic where applicable.

Ensure replay preserves trigger decisions.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"  
Rationale: V4-52 extends M8's explicit cognition scheduling treatments while keeping physical authority and detached analytics separate.

## Requirements Reconciliation

Authority: the original request defines scope; root rules and `.ai-factory/ARCHITECTURE.md` define trust, compatibility, and persistence boundaries. V4-50/51 docs specify baseline behavior; the v67 contract refines the opted-in path. M8 is roadmap context, not a change to the behavioral contract.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Scheduler absent: existing configurations, write pairs, hashes and behavior remain intact. Present: mandatory v65 wake policy, exact accepted base; optional LOD and routine policy in any existing supported combination. API validation and cold-continuation checks use the explicit stateful wire version. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract and V4-49–51 seams; `src/api/simulation_manager.py` — `_STATEFUL_WIRE_VERSIONS` | Tasks 1, 3, 4, 7: fingerprint fixtures, stateful preflight, fresh durable write, and V1/V2 gates. |
| Physics advances every tick, including empty submissions. Screen important cues from the current redacted view. Idle means no owner invocation. | Original Request; `docs/event-driven-cognition.md` — idle and wake behavior | Task 2: all-idle and mixed/terminal lifecycle runs. |
| Routine due without other reasons invokes one path; v66 may shortcut only with qualifying evidence. Otherwise use ordinary cognition. A coincident event, disruption, reflection wake or idle backstop takes the ordinary path once. | Original Request; `docs/routine-policies.md` — escalation and composition | Tasks 2–3: collisions, misses, ordinary learning, combined wake cursor. |
| Infrequent reflection requires calendar admission plus native mode/LOD rules. Off-slot events cannot run reflection. On-slot contextual reflection checks still apply to already-invoked owners; elapsed-native reflection can wake an owner. Misaligned MEDIUM schedules do not create catch-up work. | Original Request; `docs/cognitive-lod.md` — levels; `docs/event-driven-cognition.md` — scheduled reflection | Tasks 1–2: positive/negative provider path, disabled mode, LOW, aligned and misaligned MEDIUM. |
| Coarse slots are positive finalized boundaries. Recorded due flags are independent of optional detached computation; only complete, bounded windows run work. A committed but unfinalized tick does not enter analytics. | Original Request; `.ai-factory/ARCHITECTURE.md` — analysis and publication boundaries | Tasks 5–6: replay no recomputation; cancellation/recovery, due work, and scientific parity. |
| In-process retry/fork needs complete owner state and proven live application. Durable replay reads exact decisions relative to pinned journal anchors without requiring subjective resume. Forks with scheduler evidence verify the prefix before child creation and retain its bytes under child commits. | Original Request; `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract, V4-50/51; `src/simulation/branch_service.py` — `create_research_fork` | Tasks 3–5: distinct commit/apply failures, bounded range verification, archive cap, verified prefix, missing/corrupt evidence. |
| The proven need is keyed durable retrieval of one decision per commit, including ticks with no owner rows. Use the existing tick primary key and same transaction, preserving legacy nulls. | `.ai-factory/ROADMAP.md` — M8 scaffolding migration guard; `.ai-factory/ARCHITECTURE.md` — Requirements for later changes | Task 4: `0017`→`0018` upgrade, rollback, exact old hashes and guarded downgrade. |

## Architecture and Decisions

- `SimulationRunner` schedules; `WorldEngine` alone admits and commits. Example periods 4/16/64 tick slots drive routine cognition, native reflection eligibility, and heavy analytics. Event-input wake and physical ticks remain independent.
- `runner-config-v67` is opt-in and keeps the base's version choices. `scheduler-tick-decision-v1` captures closed scheduling reasons, actual dispatch class, reflection admission, and analytics due. It contains no raw inputs or subjective outputs.
- SQL journal append binds each decision in the same transaction. The scheduler-tagged commit variant binds its digest; old commits keep exact bytes and hashes. New Alembic `0018` is an explicit rollout requirement. No new world event, command, observer semantic, pending/result codec, HTTP surface, or metric family.
- Actual analytics is a detached experiment entry point over finalized windows. A workload's outcome is separate from a replayed scheduling decision. No cold subjective restart is inferred from physical history.
- Baseline dependency: the existing V4-51 routine-policy work was present in the working tree at planning time. Execute against that baseline; this bundle does not change or finalize it.

## Phase Index

1. [Phase 1: Configuration and decision contract](phase-01-contract.md) — Task 1
2. [Phase 2: Live dispatch and checkpoint continuity](phase-02-dispatch.md) — Tasks 2–3
3. [Phase 3: Durable decision replay and archives](phase-03-replay.md) — Tasks 4–5
4. [Phase 4: Detached analytics and qualification](phase-04-analytics-and-verification.md) — Tasks 6–7

## Cross-Phase Dependencies

- Task 2 depends on Task 1 for calendaring, reasons and the receipt type.
- Task 4 depends on Tasks 1–3 for canonical validated decisions from the staged attempt.
- Task 6 depends on Task 3 for finalized live receipts; the detached workload needs no journal replay.
- Task 7 depends on Tasks 5 and 6 to qualify both verified replay and actual analytics. Within the earlier phases, Task 3 follows Task 2 and Task 5 follows Task 4.

## Tasks

### Phase 1: Configuration and decision contract

- [x] Task 1: Define the v67 schedule and receipt ([details](phase-01-contract.md#task-1-define-the-v67-schedule-and-receipt))

### Phase 2: Live dispatch and checkpoint continuity

- [x] Task 2: Dispatch the live lanes ([details](phase-02-dispatch.md#task-2-dispatch-the-live-lanes)) (depends on 1)
- [x] Task 3: Preserve live continuity and in-memory decisions ([details](phase-02-dispatch.md#task-3-preserve-live-continuity-and-in-memory-decisions)) (depends on 2)

### Phase 3: Durable decision replay and archives

- [x] Task 4: Commit scheduler decisions atomically ([details](phase-03-replay.md#task-4-commit-scheduler-decisions-atomically)) (depends on 1–3)
- [x] Task 5: Read exact decisions through replay and forks ([details](phase-03-replay.md#task-5-read-exact-decisions-through-replay-and-forks)) (depends on 4)

### Phase 4: Detached analytics and qualification

- [x] Task 6: Run coarse analytics outside simulation ([details](phase-04-analytics-and-verification.md#task-6-run-coarse-analytics-outside-simulation)) (depends on 3)
- [x] Task 7: Qualify and document the scheduler ([details](phase-04-analytics-and-verification.md#task-7-qualify-and-document-the-scheduler)) (depends on 5, 6)

## Commit Plan

- **Commit 1** (after Tasks 1–3): `feat(simulation): schedule cognition with deterministic tick cadences` — v67 durable execution remains gated.
- **Commit 2** (after Tasks 4–7): `feat(replay): persist and verify scheduler decisions` — enable durable v67 together with write, read, and fork coverage; include coarse analytics and docs.

## Definition of Done

- The five lanes work through normal entry points. Idle and collision cases preserve one physical commit and at most one invocation per live owner.
- Recorded scheduler decisions verify across retries, archive and objective replay, and fork-prefix copies. Missing enabled evidence fails explicitly; legacy data still decodes unchanged.
- Config docs, example, migration and replay workflow are usable. Focused, regression, static and persistence qualification report their actual results. No capacity or timing certification is implied.
