<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-50 Event-Driven Cognition

Mode: ultra  
Branch: main  
Created: 2026-11-29

## Original Request

v4-50 event driven cognition

Naming requirement:

Use `v4-50-event-driven-cognition`.

Stop requiring every agent to perform expensive cognition every tick.

Trigger cognition from events such as:

- important observation
    
- urgent drive threshold
    
- social interaction
    
- threat
    
- goal transition
    
- scheduled reflection
    
- environmental change
    

Maintain lightweight physiological/world updates every tick as needed.

Ensure inactive agents can still respond when important events occur.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Coordinates with V4-49 as a separately opt-in runtime execution treatment that preserves open-ended civilization authority boundaries; this plan does not close the milestone.

## Requirements Reconciliation

Authority: the Original Request sets scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` set trust and version boundaries. Existing contracts govern legacy behavior; `docs/cognitive-lod.md` describes LOD-only behavior and remains correct whenever event-driven cognition is off. The roadmap scopes the milestone and does not define a detailed wake policy. No active research artifact supplied requirements.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Bare or LOD-only config: invoke the same owners as today, preserve bytes and hashes. Enabled: v65 holds an exact base and optional LOD sibling, with independent base channel/replay selection. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract; `docs/cognitive-lod.md` — Versioning | Tasks 1, 7: existing native and v55 configs, canonical v64, both v65 keysets, legacy golden and malformed-wire cases. |
| Live owner with a fresh cue wakes on the current observation; numerous reasons coalesce. Quiet owners stay registered without proposing or submitting; a fully idle world still ticks. | Original Request; `.ai-factory/RULES.md` — Axioms; `.ai-factory/ARCHITECTURE.md` — Objective authority and runtime | Tasks 2, 4, 8: reason table, next observable tick response, owner-only data, real zero-submission updates and measured avoided work. |
| Enabled with LOD: urgency/events wake at any fidelity; scheduled reflection only wakes when native elapsed/gap and fidelity allow it. The resulting invocation receives the ordinary LOD directive. | Original Request; `.ai-factory/ARCHITECTURE.md` — V4-49 cognitive level-of-detail seam; `docs/cognitive-lod.md` — Levels | Tasks 3–5: disabled/LOW/MEDIUM/HIGH, no-op reflection pacing, empty finalized LOD frame. |
| Fresh admissions wake once at first observation; death follows native terminal semantics; goal transitions can change outside owner cognition. | Original Request; `.ai-factory/ARCHITECTURE.md` — Important V3 seams and objective authority | Task 4: admission, autonomous journey/physiology, death, goal status and stop-policy tests. |
| Mixed or all-idle durable commits are journaled; same-runner recovery requires the exact applied result. A journal append can precede engine advancement, so a live cursor alone cannot prove rollback. Fully finalized checkpoints preserve owner cursors; objective-only history cannot recover subjective scheduling. | `.ai-factory/ARCHITECTURE.md` — Requirements for later changes; `docs/cognitive-lod.md` — Continuity; `src/simulation/service.py` — `PersistentSimulationService.resolve_tick` | Tasks 5–7: lost append/ack replies, empty and mixed ticks, recent admission and unobserved death at restore, cold start/step/run with stale cursor, read-only replay. |

## Architecture and Decisions

- `SimulationRunner` screens each owner's ordinary redacted tick-start observation before costly preparation. The same owner runtime still owns cognition and subjective state. The `WorldEngine` still opens and commits every tick using ordinary ordered submissions, including an empty tuple.
- Wake classification is deterministic, with seven user-requested event classes, initial wake and a bounded idle backstop. No wake-work cap delays urgent/social cues. Decisions cannot access private world events, another owner's snapshot, analysis, or presentation. This reduces cognition work; it does not remove the current per-tick observation projection cost.
- Opt-in is `EventDrivenCognitionSpec` on the existing runner config, outer `runner-config-v65`; default runner/result writes stay v4/v2. Keep existing command, event, replay/codec, observer/API, capability, metric-catalog, and Alembic identities. No idle synthetic actions or subjective writes. Independently configured objective goal checks still run every finalized tick.
- Support bare/native execution, LOD-only, event-driven only, and event-driven plus LOD. Arbitrary proposal-replacement arbiters fail closed when event-driven execution is enabled; same-config process-local checkpoints/forks and objective-only replay keep their separate contracts.
- A controlled comparison must demonstrate skipped preparations and real recall work, retained wake responsiveness, and equal completed horizon. Actions and behavior can diverge across treatments; this is not a new V4 population capacity qualification.

## Phase Index

1. [Phase 1: Wake policy and wire contract](phase-01-policy-and-wire.md) — Tasks 1–3
2. [Phase 2: Sparse owner execution and continuity](phase-02-runner-and-recovery.md) — Tasks 4–6
3. [Phase 3: Verify existing entry points, measure work, and document](phase-03-qualification-and-docs.md) — Tasks 7–9

## Cross-Phase Dependencies

- Task 4 consumes the frozen config, selector, and native due-query contracts from Tasks 1–3.
- Tasks 5–6 build on staged sparse execution; complete-boundary checkpoints depend on the recovery guard.
- Task 7 depends on Task 6 for supported restore semantics; Task 8 depends on Tasks 4–5 for real invocation and finalized-tick counts and Task 7 for verifying the combined config through supported entry points before reporting coverage.
- Task 9 documents the final contracts and evidence from Tasks 7–8.

## Tasks

### Phase 1: Wake policy and wire contract

- [x] Task 1: Add the opt-in runner envelope ([details](phase-01-policy-and-wire.md#task-1-add-the-opt-in-runner-envelope))
- [x] Task 2: Define deterministic owner wake signals ([details](phase-01-policy-and-wire.md#task-2-define-deterministic-owner-wake-signals)) (depends on 1)
- [x] Task 3: Expose the native scheduled-reflection due query ([details](phase-01-policy-and-wire.md#task-3-expose-the-native-scheduled-reflection-due-query)) (depends on 2)

### Phase 2: Sparse owner execution and continuity

- [x] Task 4: Gate full cognition at the runner entry point ([details](phase-02-runner-and-recovery.md#task-4-gate-full-cognition-at-the-runner-entry-point)) (depends on 1, 2, 3)
- [x] Task 5: Recover sparse and zero-owner tick boundaries ([details](phase-02-runner-and-recovery.md#task-5-recover-sparse-and-zero-owner-tick-boundaries)) (depends on 4)
- [x] Task 6: Preserve the scheduler at supported checkpoint and fork boundaries ([details](phase-02-runner-and-recovery.md#task-6-preserve-the-scheduler-at-supported-checkpoint-and-fork-boundaries)) (depends on 5)

### Phase 3: Verify existing entry points, measure work, and document

- [x] Task 7: Verify config flow and fail closed on cold resume ([details](phase-03-qualification-and-docs.md#task-7-verify-config-flow-and-fail-closed-on-cold-resume)) (depends on 6)
- [x] Task 8: Prove work reduction and wake responsiveness ([details](phase-03-qualification-and-docs.md#task-8-prove-work-reduction-and-wake-responsiveness)) (depends on 4, 5, 7)
- [x] Task 9: Document use, treatment differences, and supported limits ([details](phase-03-qualification-and-docs.md#task-9-document-use-treatment-differences-and-supported-limits)) (depends on 7, 8)

## Commit Plan

- **Commit 1** (after tasks 1–3): `feat: define deterministic cognition wake policy and v65 config`
- **Commit 2** (after tasks 4–6): `feat: schedule cognition from owner-visible events in the runner`
- **Commit 3** (after tasks 7–9): `test: qualify event-driven cognition and document its limits`

## Verification

- Controlled eight-owner comparison: 32 finalized ticks in both arms,
  256 versus 32 actual preparations and recall-stage entries, 768 versus 544
  committed events, and 28 all-idle ticks in the opt-in arm. The opt-in arm
  recorded eight `first_observation` and 24 `max_idle` wakes.
- Focused runner, wire, LOD, replay, branch, matrix, and API suite: 180 passed.
  V1/V2 regression and architecture gates: 849 passed, one skipped. The
  48 feature tests also passed with coverage enabled.
- Disposable PostgreSQL/pgvector finalization integration: four passed,
  including the durable factory, mixed and empty ticks, and stale-zero cold
  execution guards.
- Ruff and all 25 import contracts passed. Repository-wide mypy reports the
  same 269 diagnostics as `HEAD`; no new diagnostics.
- Full default pytest run with coverage: 14,077 passed, five skipped,
  12 failed, and 79% overall coverage. Ten failures were reproduced on
  pristine `HEAD` (stale V4-45 documentation and v64 schema assertions).
  The import-linter subprocess and wheel smoke tests failed in the temporary
  parallel-test environment and both passed in the standard project environment.
- The documentation example, both JSON shapes, and the new relative links
  passed. Compose/browser, Godot, and capacity lanes were not run.

## Definition of Done

- A quiet live owner skips expensive cognition, stays registered, and can respond at the first observation containing an important cue; all seven requested trigger classes and starvation protection have tests.
- A zero-submission tick still progresses and finalizes the objective simulation; a committed cue does not create another action round in the same tick.
- Real runner tests prove lower invocation and recall counts and no provider work for idle owners, plus supported checkpoint, recovery and wire compatibility.
- Required regression and documentation checkpoints are complete, with any environment-gated lanes explicitly identified in verification.
