# Phase 3: Commit and restore routine history safely

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phase 2 / Task 4

## Objective

Integrate routine screening, outcome learning, and observability with the ordinary runner tick and proven recovery boundaries.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/simulation/runner.py` | `run_tick`, `_EventDrivenAttempt`, `_complete_event_driven_attempt`, `_recover_event_driven_attempt`, `_publish_finalized_tick` | V4-50 handles sparse commits, live attempt proof, acknowledgments, and checkpoint publication. |
| `src/simulation/lifecycle.py`, `src/simulation/engine.py` | `ActionSubmission`, `ActionResolution`, `WorldEngine` submission enumeration | Submissions have no request IDs; engine resolutions carry their input ordinal. |
| `src/simulation/run_control.py`, `src/simulation/fork_checkpoint.py` | `RunnerRuntimeCheckpoint`, `rebase_runtime_checkpoint`, `fork_state_digest` | Process-local history can be stored and integrity-bound without an objective codec. |
| `src/api/simulation_manager.py`, `src/api/durable_runner.py` | `_validate_event_driven_wire`, version-dependent cold/changed-config guards | v66 must not bypass V4-50 protections. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/runner.py` | Modify | Extend existing staged live attempt, screen before the idle decision, and publish once. |
| `src/simulation/run_control.py`, `src/simulation/fork_checkpoint.py` | Modify | Optional bounded routine checkpoint and enabled-only digest contribution. |
| `src/api/simulation_manager.py`, `src/api/durable_runner.py` | Modify | Strict wire metadata check and live/cold control protection for v66. |
| `tests/unit/test_routine_policies_runner.py`, `tests/unit/test_routine_policies_checkpoints.py` | Create | Scheduling precedence and continuity proofs. |
| `tests/unit/test_api_simulation_routes.py`, `tests/unit/test_simulation_branch_run_control.py`, `tests/unit/test_experiment_matrix_resume.py`, `tests/unit/test_observer_population_replay.py`, `tests/integration/test_runner_finalization_recovery.py` | Modify | Exercise actual config consumers and durable recovery. |

## Task 5: Stage routine state at the tick boundary

### Intent and implementation steps

1. Generalize the existing `_EventDrivenAttempt` and associated recovery helpers into a stateful cognition attempt used when the scheduler or the routine sidecar is enabled. Preserve optional scheduler fields and its existing wake counts and log contract, including v65 without routines. Add a staged owner map, staged candidate/attempt provenance, and closed-reason counters. Abort cleanup discards them; never copy staged data into the committed map from exception handlers.
2. Within `run_tick`, use only the per-owner `observation_for` result, current owner goals, and native scheduled-reflection due query at the assigned LOD. Before confirming or invalidating the latest attempt, compute whether the owner has a relevant routine: three recent successes at the current origin, an outstanding routine attempt, or a queued routine-result veto. Screen and confirm that previous attempt before the V4-50 idle decision even when the owner would idle. Only a relevant routine's fresh wake cues from Task 3 augment the scheduler; an existing veto on its own is insufficient. Count additional wakes separately from native wake reasons. If neither scheduler nor routine wakes the owner, only the staged screening cursor advances. Already-awake owners take the rich path for any veto. Without scheduler, screen every ordinary invocation. Newly prepared goal conflict can veto a shortcut without creating a second invocation.
3. After `bind_effective_command`, compare `pending.submission.command` with the prepared proposal. For each unchanged attempt keep its submission ordinal (`len(submissions)` before append), tick, owner, and exact bound command in runner-only staging. Against the exact applied `TickResult`, index resolutions by ordinal once and require one row with matching tick, owner and command. Do not derive request IDs or match by owner alone. `APPLIED` creates an outstanding attempt for next-observation corroboration; a missing, mismatched, duplicate or non-applied resolution invalidates the affected key and queues an unexpected-result signal. Only a shortcut signal can independently qualify as a relevant routine. If a downstream hook transforms the routine proposal, attribute neither success nor training to the replacement; invalidate the key and queue a routine-result veto. Consume it only in the staged map on the next screening. Advance the streak only for finalized shortcut invocations; reset it on finalized rich invocations. Idle screenings may confirm yesterday's attempt, never create today's attempt. Remove dead/retired owner state; new owners begin empty.
4. Use `_complete_event_driven_attempt`'s completion tail for both normal and recovered calls. Compute receipt-derived updates once from the exact applied result into staging, using a separate completion bit so re-entering after an acknowledgment failure cannot increment a streak twice. After `_finalize_and_acknowledge`, finalized receipt/publication, and successful `_finish_tick_boundary`, swap the committed map and clear the attempt in the same synchronous tail as wake-state publication; emit the aggregate there. While an attempt is unresolved, reject runtime/fork checkpoint export. Preserve the V4-50 block on unprovable publication, the native rollback/ack logic and pending codec, and normal empty-submission engine commits.

### Errors and logging

- Emit one DEBUG `routine_policies_tick_finalized` aggregate: finalized tick, eligible invocation count, shortcut count, rich fallback count, and closed escalation-reason counts. Keep idle and unsupported owners out of shortcut/eligible counts. No target or goal IDs, names, raw observations, decisions, or text. Logging and counting cannot change behavior.

### Tests, acceptance, and verification

- `uv run pytest -q tests/unit/test_routine_policies_runner.py tests/unit/test_event_driven_cognition_runner.py tests/unit/test_runner_finalization.py`
- Test native-only, routines-only, both with and without LOD, V4-50 quiet idle with an outstanding corroboration, ordinary max-idle wake eligible for a shortcut, urgent escalation at LOW, unrelated idle owners unaffected, death and feature-off path. Fault injection before objective commit must preserve the old map; rejection or a failed/unknown next observation must not replay a stale action. Acceptance: one engine commit and at most one ordinary owner submission per tick, with no unfinalized routine state or double application.
- Add a mixed tick where an idle owner shifts the submitted ordinals from roster ordinals; reject wrong command/owner and duplicate receipt matches. In the combined treatment, a new hazard or goal conflict wakes once; on the next unchanged tick a quiet owner stays idle unless a native scheduler reason applies.

## Task 6: Verify checkpoints, durable control, and entry points

### Implementation steps

1. Extend `RunnerRuntimeCheckpoint` with optional frozen routine payload (`policy_id`, finalized boundary, canonical owner/key rows). Validate presence symmetry with the spec, exact configuration identity, boundary/revision, eligible roster and owner/key uniqueness, order, caps and chronological ranges before swapping the live map. At a boundary the previous observation may be at most boundary minus one; an outstanding attempt or queued veto belongs to that prior tick. Export is forbidden during an unresolved live attempt. Match native death/retirement handling; do not require rows for owners that have never been screened. Add an explicit sorted primitive projection to `fork_state_digest` when routine state exists; leave absent-sidecar digest bytes unchanged. Same-config fork rebasing changes run identity, never owner evidence or ticks.
2. Update API create/config replacement to validate both v65/v66 transports against declared version and shared codec. Preserve opaque payload support for legacy injected executors; reject mismatched actual/declarative v65/v66 versions even when declared legacy. Extend the changed-config guard and `_needs_event_driven_preflight` in `simulation_manager.py` for both wire versions, and use the decoded stateful configuration in `durable_runner.py`, runner construction, and the execution path that assigns `handle.recover_interrupted_tick`. A routine-only runner reporting recovery-required must set that latch so the next control request calls `recover_pending_finalizations`; retain the proven-precommit-abort retry behavior. Fresh tick-zero runs are allowed only when durable objective/pending evidence establishes no prior committed tick. Cold objective-only execution fails with `finalization_recovery_required` after a committed tick, including a journal head ahead of tick-zero run control. v66 remains readable through objective replay and restore context.
3. Verify canonical wire version and config/hash persist through run creation, branch metadata and matrix resume. Ensure no analytical or observer read model obtains routine owner state. Add no SQL migration, sidecar storage API, pending-field change, or new objective replay pair.

### Errors and logging

- Reject invalid checkpoint and fork identity before mutation. Use existing metadata-safe conflict/error shapes with bounded reasons. No missing-history fallback that changes how a previously started run behaves.

### Tests, acceptance, and verification

- `uv run pytest -q tests/unit/test_routine_policies_checkpoints.py tests/unit/test_event_driven_cognition_checkpoints.py tests/unit/test_runner_fork_checkpoint.py tests/unit/test_api_simulation_routes.py tests/unit/test_simulation_branch_run_control.py tests/unit/test_experiment_matrix_resume.py tests/unit/test_observer_population_replay.py`
- `uv run pytest -m integration -q tests/integration/test_runner_finalization_recovery.py`
- Check same-config fork and restore twins with an outstanding witnessed action, stale/mismatched/corrupt/over-cap checkpoint rejection, idle and mixed ticks, lost objective append/ack replies, acknowledgement retry without double learning, cold `start`/`step`/`run` denial, and readable objective history. Exercise routines alone and combined with v65/LOD, and run existing v65 recovery tests unchanged. Acceptance: native checkpoint identity is preserved when absent; enabled continuation is exact where supported and fails closed where live evidence is missing.
- Exercise routine-only live recovery through `SimulationManager`: the first step returns recovery-required, the next step on the retained handle invokes recovery once and finalizes the original attempt; another case proves an aborted precommit attempt retries the same tick after rollback. Keep the cold guard as a separate test with no retained handle.

## Phase Risks and Mitigations

- A journal append can complete before live engine advancement. Positive journal evidence alone cannot prove a complete result or safe precommit abort; preserve V4-50's exact-match requirement.
- Polling every active owner's private store would negate savings. Screen redacted observations and the existing lightweight owner goal view, without opening a snapshot for idle owners.

## Phase Completion Checklist

- State transition and continuity tests pass and env-gated outcomes are recorded.
- Update Tasks 5–6 in [index.md](index.md) only after verification.
