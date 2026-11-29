# Phase 2: Live dispatch and checkpoint continuity

Plan: [index.md](index.md)  
Tasks: 2–3  
Depends on: Task 1

## Objective

Run physical ticks independently, arbitrate each live owner once, and retain exact scheduling provenance across process-local retry and fork.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/simulation/runner.py` | `_EventDrivenAttempt`, `run_tick`, `_commit_tick` | Observation screening precedes staging and objective commit; a quiet tick commits empty submissions. |
| `src/simulation/event_driven_cognition.py` | `plan_owner_wake` | Updates its last-invoked cursor only for native reasons; new periodic and disruption wakes must update the combined cursor. |
| `src/agents/cognition/loop.py` | `CognitiveLoop.prepare`, `_plan_reflection`, `scheduled_reflection_interval_if_due` | Shortcut selection and reflection execution are separate points; gating the wake probe alone is insufficient. |
| `src/simulation/fork_checkpoint.py` | `fork_state_digest` | Existing v66 routine sidecar has a digest; v67 additionally needs the relevant wake state bound. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/{runner,agent_runtime,event_driven_cognition,runner_models}.py` | Modify | Stage one decision per tick; forward owner-local directives and expose the finalized receipt in memory. |
| `src/agents/cognition/{models,loop,routine_policies}.py` | Modify | Gate native reflection and shortcut selection on separate default-preserving booleans. |
| `src/simulation/{run_control,fork_checkpoint}.py` | Modify | Validate and seal complete v67 continuation; keep previous checkpoint digests unchanged. |
| `src/api/{simulation_manager,durable_runner}.py` | Modify | Include v67 in the existing stateful-wire checks; enable the fresh durable runner only with Task 4. |
| `tests/unit/test_hierarchical_scheduler_{runner,checkpoints}.py` | Create | Calendar collisions, retention, retry, fork and lifecycle coverage. |

## Task 2: Dispatch the live lanes

### Intent

Give event, routine, and reflection work distinct clocks without changing the engine or inventing synthetic idle actions.

### Implementation Steps

1. In `SimulationRunner.run_tick`, at the existing runtime observation loop, compute the two observation calendars and the analytics slot once from the absolute tick. Preserve retirement and terminal filtering, evaluate each live redacted observation and current LOD once, and keep V4-51 corroboration/screening before the idle branch. Probe `AgentRuntime.scheduled_reflection_interval_if_due` only on reflection slots for v67; pass its answer into the existing `plan_owner_wake` rate limiter. Merge native reasons, `routine_due` on a periodic slot, and each qualifying `routine:<cue>`. No reason → no prepare, submission, or subjective finalization; still retain an idle row.
2. First observation, important events, disruptions, idle backstop, or native scheduled reflection all invoke ordinary cognition once. A routine slot invokes at least ordinary cognition; only a **routine-only** invocation outside an eligible reflection slot can try the native v66 shortcut. Add default-true `shortcut_allowed` to `RoutineDirective` and gate only the selection branch in `CognitiveLoop.prepare`; still pass the directive to preserve learning and corroboration on ordinary cognition. An unavailable, unsupported, or vetoed shortcut falls back once, with no additional invocation and no relaxation of v66 eligibility. Read `prepared.proposal.routine_policy` for the actual dispatch row even if an intervention later replaces its proposed command.
3. Carry a default-true `reflection_allowed` through `AgentRuntime.prepare_observation` into `CognitiveLoopInput`; for v67 set it true only on an ordinary invocation in a reflection slot with native reflection enabled and current fidelity allowing it. Share the native eligibility check across the probe, scheduler and `_plan_reflection`. Gate `_plan_reflection` before budgets, candidate building, and provider calls; leave native elapsed/contextual/min-gap/budget logic and sleep consolidation intact. Do not queue catch-up after an LOD-suppressed slot. Context alone does not wake an idle owner for reflection. When scheduled reflection wakes an idle owner, it runs the ordinary pipeline and can submit one command as today.
4. For v67, after selecting any real invocation, stage `OwnerWakeState.last_invocation_tick=t`, regardless of source. Preserve `last_screened_tick`, probe state, and the prior screened comparison signature. Never publish staged values on prepare failure. Stage the sorted receipt before `_commit_tick` (before persisting pending writes); never accept any unrecorded submission. Enforce the receipt cap and uniqueness prior to commit; check live projected owner count before preparing any owner. Commit through the existing single path with zero or more submissions, preserve physics and finalization ordering.

### Required Interfaces and Contracts

For v67: quiet+off-slot → idle; quiet+routine due → ordinary or eligible shortcut; important+routine or any reflection wake → ordinary exactly once; off-slot ordinary wake → no reflection; on-slot ordinary with native mode/LOD eligible → native reflection may still decline. Living new entrants receive first-observation wake in addition to any slots. Terminal owners removed before screening are excluded. The envelope-off path keeps existing V4-50/51 reflection and shortcut behavior and call shapes.

### Requirement Evidence

Original request's physical/event/periodic/less-frequent lanes; `docs/event-driven-cognition.md` idle and wake semantics; `docs/routine-policies.md` evidence and escalation; `docs/cognitive-lod.md` reflection suppression and native ordering. V67 deliberately changes arbitration only for its opted-in runs.

### Error Handling and Logging

Reject invalid scheduler metadata or oversized decisions without advancing the world. Reuse existing prepare/finalize error handling. Log DEBUG tick, due flags, count per closed reason and dispatch; WARN on rejection with stable code. No owner or cue payload dumps.

### Tests

Drive a quiet multi-agent runner over at least 64 ticks with 4/16/64 and large idle backstop; inject prior-committed communication and a routine disruption on and off slots. Assert engine commits and autonomous effects through idle ticks, one dispatch on collisions, real shortcut hit/miss and ordinary learning, native elapsed reflection when eligible, no off-slot provider reflection, disabled and LOW suppression, and newborn/terminal cases. With the same MEDIUM owner starting at tick 0, assert no reflection admission over at least two interval-16 slots and an eligible interval-15 slot; compare ledger/trace/provider evidence as well as the decision bit. Include max-idle below and above routine cadence to prove the combined cursor correctly resets.

### Acceptance Criteria

Independent lanes obey their clocks, every actual owner dispatch has the exact closed reasons, and physical ticks/admission remain authoritative.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_runner.py tests/unit/test_event_driven_cognition_runner.py tests/unit/test_routine_policies_runner.py tests/unit/test_reflection_runtime.py` — passes with coverage enabled.

## Task 3: Preserve live continuity and in-memory decisions

### Intent

Preserve the exact original decision across interrupted execution and allow deterministic replay from a complete in-process fork.

### Implementation Steps

1. Add the immutable decision to `_EventDrivenAttempt`. Pass it into `_finish_tick_boundary` from `_complete_event_driven_attempt` so the single receipt appended and returned carries it; do not replace the return separately or attach it to `recovery_required()` and no-attempt recovery placeholders. Discard only after the existing abort path proves no objective commit and cleans pending owners. After live apply, a successful recovery uses the same staged bytes, applied result, and next owner ordinal without rescreening. If the objective commit exists but exact live apply cannot be proven, keep the attempt fenced; only journal inspection may expose the decision. Existing in-memory `run_tick()` and `run().attempt_receipts` carry history without an extra store; preserve the serialized result envelope and document that it is summary-only.
2. Extend `_validate_event_driven_checkpoint` and runtime/fork export/import so v67 requires the full existing wake state, complete owner state, and optional routine sidecar at the same finalized boundary. Seal these with a v67-only addition to `fork_state_digest`: canonical ordered owner IDs, each full wake signature/cursor, newly-bound IDs, boundary tick, and schedule fingerprint. Reuse canonical fork-state encoding conventions; include no past work queue or additional calendar cursor because `t` determines all future slots. Reject schedule/cursor/boundary swaps and an open attempt. Do not synthesize first-observation wakes at the child boundary.
3. Register v67 in `simulation_manager._STATEFUL_WIRE_VERSIONS` so `_validate_event_driven_wire`, configuration replacement, and `_needs_event_driven_preflight` all use the existing stateful rules. Keep the durable factory's journal-head guard even when run-control counters lag. Fresh API and programmatic durable v67 execution may only activate after Task 4 attaches the journal write; reject that pairing before opening the tick otherwise. In-memory and complete process-local continuation remain valid; a cold objective history supports inspection only.

### Required Interfaces and Contracts

Only a fully finalized in-memory receipt exposes the decision. The existing checkpoint's absolute boundary and wake/routine/native reflection state determine continuation; no rescheduling of a copied prefix and no inference from submissions.

### Requirement Evidence

Original request's replay requirement; `.ai-factory/ARCHITECTURE.md` V4-50/51 seams distinguish applied commits, finalized cursor state, and objective-only restart.

### Error Handling and Logging

DEBUG staged/applied/finalized state via the existing attempt progress path; WARN on checkpoint mismatch, unprovable apply, or cold continuation using closed codes. Do not log receipt bytes or owner histories.

### Tests

Compare uninterrupted and interrupted/recovered decision bytes for definitive pre-commit rejection followed by retry, crash during finalization, and a lost caller reply after live apply. Verify commit-without-apply separately in Task 4: it must not produce a finalized in-memory receipt. Fork from a quiet tick and after a periodic-only wake with all options enabled; compare the next decisions and objective events (using existing fork normalization). Reject altered cursor/configuration, missing sidecar, pending phase, and cold resume. Extend `test_api_simulation_routes.py` with declared/encoded v67 mismatch in both directions, config replacement after progress, and cold preflight with stale control counters and a progressed objective head; test successful fresh durable start with Task 4.

### Acceptance Criteria

An applied/recovered tick exposes one unchanged finalized decision; a complete fork continues the same cadence and valid cursor, including idle ticks.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_checkpoints.py tests/unit/test_event_driven_cognition_checkpoints.py tests/unit/test_routine_policies_checkpoints.py tests/unit/test_runner_fork_checkpoint.py tests/unit/test_api_simulation_routes.py` — passes with coverage enabled.

## Phase Risks and Mitigations

- Gate only the wake probe and off-slot ordinary cognition still reflects: test the provider/candidate path itself.
- Forget combined invocation state and a periodic-only fork fails cursor validation: assert last-invoked and preparation tick match immediately after the fork boundary.

## Phase Completion Checklist

- Tasks 2–3 acceptance and verification pass; update their checkboxes in `index.md`.
