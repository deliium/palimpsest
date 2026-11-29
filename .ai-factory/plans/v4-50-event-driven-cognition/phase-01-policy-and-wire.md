# Phase 1: Wake policy and wire contract

Plan: [index.md](index.md)  
Tasks: 1–3  
Depends on: none

## Objective

Define a deterministic, owner-safe wake decision and a versioned opt-in that can be tested without a runner or provider.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner_models.py`, `src/simulation/runner_serialization.py`, `src/simulation/compatibility.py` | `SimulationRunnerConfig`, `wire_schema_version`, v64 encode/decode | Wire wrappers preserve the domain schema and independent channel/replay selection. |
| `src/world/observations.py`, `src/world/_perception.py` | `Observation`, `ObservedSelf`, `ObservedOccurrence`, `ObservedCommunication`, `ObservationAudienceRole`, `_copy_prior_events` | Redacted observations plus prior-tick delivery provenance are sufficient for screening. |
| `src/agents/cognition/motivation.py`, `src/agents/cognition/reflection.py`, `src/agents/cognition/fidelity.py` | physiological pressures, native elapsed trigger and gap, `reflection_suppressed` | Need pressures use a 0–100 body scale; reflection scheduling must respect native and fidelity policy. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/event_driven_cognition.py` | Create | Frozen spec, closed wake reasons, compact state and pure selection. |
| `src/simulation/runner_models.py`, `src/simulation/runner_serialization.py`, `src/simulation/compatibility.py` | Modify | Exact v65 wrapper, supported versions and fingerprint participation. |
| `src/agents/cognition/loop.py`, `src/agents/cognition/reflection.py` | Modify | Share the native elapsed/gap calculation and expose a narrow read-only due query. |
| `tests/unit/test_event_driven_cognition_config.py`, `tests/unit/test_event_driven_cognition_policy.py` | Create | Wire, privacy, trigger and cadence cases. |
| `tests/unit/test_migration_displacement_activation.py` | Modify | Correct the stale wire/domain assertion while preserving the displacement-specific pins. |

## Task 1: Add the opt-in runner envelope

**Intent.** Keep default experiment and replay identities intact; opting in must change config and cognition fingerprints.

1. Add frozen `EventDrivenCognitionSpec` with exact integer defaults `max_idle_ticks=16`, `urgent_need_threshold=75`, `critical_health_threshold=35`. Allow `max_idle_ticks` in `[1,1024]` and thresholds in `[1,99]`, rejecting bool, float and strings. There are no rules authored as expressions, cue/owner overrides or new capability flags.
2. Append `event_driven_cognition: EventDrivenCognitionSpec | None = None` to `SimulationRunnerConfig`. Add `RUNNER_SCHEMA_VERSION_V65` as accepted **wire-only**. `schema_version` remains the innermost domain version; `wire_schema_version` selects v65 before checking v64. Do not make v65 a domain accepted version or a default write.
3. In `encode_runner_config`, encode v65 as exactly `{"schema_version":"runner-config-v65","base_config":<canonical domain config>,"event_driven_cognition":{"max_idle_ticks":16,"urgent_need_threshold":75,"critical_health_threshold":35}}`, with a second exact keyset that adds `cognitive_lod` as a sibling using the existing v64 LOD object codec. Omit that key when absent; reject `null`. Validate both v64 and v65 `base_config.schema_version` against the accepted **domain** set before decoding. Reject nesting of any wire wrapper, unknown versions, duplicate/extra/missing keys, and invalid scalar types. Follow the existing `RunnerSerializationError` boundary with field paths and safe reason codes.
4. Follow v64's identity handling: canonical config/stochastic and owner-cognition identity remain in their current roles; config and cognition hashes include the new scheduler policy, including its version; stochastic/comparison identity is not derived anew from the switch. Verify accepted/advertised wire version lists and existing diagnostics, and ensure base-selected replay and finalization pairs stay the same.

**Tests, acceptance and verification.** `uv run pytest tests/unit/test_event_driven_cognition_config.py tests/unit/test_cognitive_lod_config.py tests/unit/test_compatibility_matrix.py tests/unit/test_migration_displacement_activation.py` must pass. Wrap the existing `tests/unit/test_simulation_runner_e2e.py::_config` and the existing v55 fixture from `test_cognitive_lod_config.py`; verify round-trip bytes, plain/v64 stability, malformed nesting, independent wire/base versions and config/cognition digest changes while stochastic identity is held constant. `test_no_runner_v57_or_new_flag_key_exists` already asserts the v64 constant is absent; replace this stale version pin with behavioral assertions that v64/v65 are accepted wire versions but neither is a valid domain version. Preserve the test's closed capability and displacement assertions. Error logs contain field names and codes only.

## Task 2: Define deterministic owner wake signals

**Intent.** Turn the user-requested event classes into a small, auditable policy. Observe transitions at every tick, including idle ones.

1. Define closed `WakeReason` in this reporting order: `first_observation`, `threat`, `urgent_drive`, `social_interaction`, `important_observation`, `goal_transition`, `environmental_change`, `scheduled_reflection`, `max_idle`, `self_unavailable`. Return every matching reason once in that order; an empty tuple means idle. Reasons are metadata, not inputs to any cognition strategy. One live owner gets at most one invocation at its current observation tick, even when multiple reasons match.
2. Define frozen `OwnerWakeState` and a pure `plan_owner_wake` that accepts the spec, a public owner `Observation`, that owner's compact goal status projection, a positive scheduled-reflection interval or `None` (Task 3), and optional prior state. Return reasons and a candidate next state. Retain last screened tick, last invocation tick, last scheduled-reflection probe tick and only the preceding screening signature listed below. Goals use a canonical tuple of `(GoalId, GoalStatus)` sorted by ID, including added/removed goals and ignoring descriptions, confidence, progress and evidence. Keep no observation, messages, raw events, foreign owner data, or unbounded event-ID set. A first observation wakes and seeds the comparison state. If self body is absent, emit `self_unavailable` and take the ordinary runtime path; record the self portion of the signature as unknown. Skip body-to-body comparisons until two successive observations have a self body, but still process other available cues.
3. Use the following exact policy; `previous` means the preceding finalized observation of the same owner. A predicate whose input is unavailable does not match, except for the explicit `self_unavailable` reason; still evaluate non-body predicates from available fields. Treat source provenance as current only when `source_tick == observation.tick - 1`. Use a closed set of event type strings matching `WorldEvent.event_type` (`details.kind`) and the redacted audience. Death is handled by the runner before this function.

   | Reason | Predicate |
   |---|---|
   | `urgent_drive` | Any own hunger/thirst/fatigue `>= urgent_need_threshold`, or health `<= critical_health_threshold`. Level-triggered: keep waking while urgent, with no cooldown or suppression. |
   | `threat` | Fresh `attack` occurrence with role `TARGET` or `WITNESS`, including a miss; own health fell by at least 5 since previous; or at least one newly visible local `hazard_kinds` member. A disappeared hazard is an environment change only. |
   | `social_interaction` | Fresh `Observation.communications` row addressed to `observation.observer_id` by another entity, or projected `give`, `help`, `feed`, or `transport` occurrence with `TARGET` role. A projected occurrence with `success is False` is excluded; absent success on these committed effect kinds is valid. No unaddressed, overheard or self-sent communication wake. |
   | `important_observation` | Fresh own `journey_arrived` or `journey_ended` (actor or target); fresh visible `died` with `WITNESS` or `TARGET`; symptom cue first becomes `unwell`; or own location or lifecycle stage changes since previous. |
   | `goal_transition` | The canonical owner goal status tuple changes since previous. Native objective goal evaluation still runs after every finalized tick; a resulting owner goal change can wake at the following tick. No search through goal history. |
   | `environmental_change` | Since previous, weather condition, season, temperature band, local hazard-kind set, or set of visible `ResourceKind` with any positive quantity changes. Cadenced day phase, exact quantities, visibility floats, general revision churn and routine `needs_applied` are deliberately excluded. Use canonical closed-kind sets, not item names/IDs. |
   | `scheduled_reflection` | Task 3 reports a due native elapsed opportunity in an allowed fidelity. |
   | `max_idle` | `tick - last_invocation_tick >= max_idle_ticks`, measured in absolute ticks. A wake resets this timer after its tick finalizes; no backfill for missed ticks. |

4. Compute the current signature in one pass over relevant owner-visible rows; the only retained variable-width state is the existing owner goal list projection and closed-kind sets. Do not build perspectives, query stores, call providers, consult `InboxSource`, use raw `WorldEvent`s, or emit per-cue logs from this module. No budgets or priority caps postpone due owners; deterministic registration ordering is the runner's only execution order.

**Tests, acceptance and verification.** `uv run pytest tests/unit/test_event_driven_cognition_policy.py` must pass explicit cases for every listed reason, routine churn and stale/private/bystander negatives, precise inclusive thresholds, sustained urgency, change versus stable state, goal-progress-only negative, same-tick reason coalescing, exact starvation bound, no signature mutation on evaluation, and input-order invariance of closed sets/goal statuses.

## Task 3: Expose the native scheduled-reflection due query

**Intent.** An inactive owner must be able to reach native reflection without entering expensive cognition first, and scheduling must not force a reflection pass.

1. In `src/agents/cognition/reflection.py` extract `reflection_elapsed_due(tick, cursor, policy)` from `_active_triggers`, retaining the `tick + 1` initial and `tick - last_reflection_tick` subsequent convention. Reuse `_gap_elapsed` and preserve existing significance, failure, and emotion triggers. Add `CognitiveLoop.scheduled_reflection_interval_if_due(*, tick, reflection_cursor, fidelity_directive) -> int | None` in `loop.py`: return `None` for native disabled or `directive.reflection_suppressed`; otherwise return the effective interval only when both elapsed and gap hold. Share the effective reflection policy calculation with native reflection: apply the configured `_cognitive_budget_policy.reflection_interval_ticks` floor only for `CognitionBudgetMode.ENFORCED` and apply the existing LOD provider restriction. The scheduler must not read `_tick_budget_ledger`, which can still be from the previous invocation. Use the carried cursor or equivalent no-prior-reflection calculation. Expose the query through `AgentRuntime` in Task 4 without reading stores or touching accounting.
2. When the due query returns a positive interval, emit `scheduled_reflection` only if no probe has been finalized or `tick - last_scheduled_reflection_probe_tick >= interval`. Stage a probe timestamp for every emitted `scheduled_reflection` reason (including combined reasons) and publish it only at the successful tick boundary. This also spaces retries after a native pass produced no applicable operations, without another read of the reflection result. LOW and between-pass MEDIUM never spend a probe. An urgent/other wake is never blocked by pacing and native reflection may still run normally when permitted.

**Tests, acceptance and verification.** `uv run pytest tests/unit/test_event_driven_cognition_policy.py tests/unit/test_cognitive_lod_pipeline.py` must pass disabled/native, first/subsequent elapsed and minimum-gap boundaries, no-op probe pacing, LOW and both MEDIUM lanes, and promotion from suppression to due. No reflection journals, propositions, or provider responses appear in logs.

## Phase Risks and Mitigations

- A revision/occurrence-driven rule can turn routine simulation churn into nonstop work; use only the table's sources, prove quiet negatives, and publish reason distributions in verification.
- An always-due native reflection cursor can wake every tick; keep probe pacing separate from successful reflection.

## Phase Completion Checklist

- Tasks 1–3 meet their acceptance criteria and focused commands pass.
- Update only the corresponding checkboxes in `index.md`.
