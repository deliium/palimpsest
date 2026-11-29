# Phase 2: Define and run the bounded owner policy

Plan: [index.md](index.md)  
Tasks: 2–4  
Depends on: Phase 1 / Task 1

## Objective

Derive familiar choices from an owner's own repeated actions and observable results. One routine hit can replace expensive deliberation, with the same native bookkeeping and ordinary admission.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/world/actions.py`, `src/world/observations.py` | Five closed command forms; `ObservedSelf`, `ObservedOccurrence`, `VisibleExit` | The policy uses existing command DTOs and redacted observation fields. |
| `src/agents/cognition/production.py` | `compile_production_command`, `_command_for_recipe` | Exact-recipe selection exists, but the public compiler logs decisions and can return `Wait`. |
| `src/world/_perception.py`, `src/world/events.py` | `_public_facts_for_role`, `_other_entity_for_role`, event target projection | Actor receipts expose exact target and recipe for harvest/repair and the consumed item for eat. |
| `src/agents/cognition/goal_manager.py` | `COMPETES_WITH`, current focus/suspension | A competing goal can exist before a status changes. |
| `src/agents/cognition/loop.py` | `CognitiveLoop.prepare`, stages 6–9; `complete` | A narrow decision branch preserves both earlier preparation and effective-command finalization. |
| `src/agents/cognition/models.py`, `src/agents/cognition/trace.py` | Typed proposal artifacts; trace stage rows | Downstream consumers need valid artifacts and honest stage coverage. |
| `src/simulation/event_driven_cognition.py` | `plan_owner_wake` and scheduled reflection | Reuse existing owner-visible semantics without importing simulation into cognition. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/agents/cognition/routine_policies.py` | Create | Immutable bounded state, action evidence, deterministic proposal and escalation decisions. |
| `src/agents/cognition/production.py` | Modify | Share silent exact-recipe grounding while preserving native planner return values and logging. |
| `src/agents/cognition/loop.py`, `src/agents/cognition/models.py`, `src/agents/cognition/trace.py` | Modify | Optional owner-only directive, bypass provenance, and honest native trace projection. |
| `src/simulation/runner.py`, `src/simulation/agent_runtime.py` | Modify | Determine the audited composition and pass the owner directive (complete lifecycle in Phase 3). |
| `tests/unit/test_routine_policies_policy.py`, `tests/unit/test_routine_policies_pipeline.py`, `tests/architecture/test_routine_policies_boundaries.py` | Create | Evidence, work, inputs and noninterference. |

## Task 2: Recognize familiar actions from owner evidence

### Intent and implementation steps

1. In `agents.cognition.routine_policies` introduce frozen `RoutineOwnerState`, `RoutineKey`, `RoutineAttempt`, and `RoutineContext`, and pure helpers to screen an observation, confirm a prior attempt, and resolve a candidate. Owner IDs and absolute ticks must agree at every transition. State holds at most eight keys per owner, one previous compact observation signature, one outstanding attempt, and the count of consecutive routine invocations. No observation object, event body, request ID, testimony text, graph, or raw storage reference is retained. Use immutable values suitable for checkpoint equality and canonical digesting.
2. Key candidates by action class, exact origin location, and action-specific selector below. Store up to the three latest distinct native successes per key, including observed context, goal focus and accepted intention label/direction. A key qualifies only after three confirmations whose source ticks are in `[current_tick - 128, current_tick)`, and at least one of those confirmations has the current structural context and focus. Use that matching confirmation's most recent label/direction. Routine successes do not renew training. On overflow evict the least-recently confirmed key, breaking ties by stable `(kind, location, selector)` order; expire out-of-window entries before deciding. No randomized ranking, shared seeds, configuration-supplied targets, transfer, or cross-owner corroboration.
3. Stage an attempt only from an ordinary proposal whose final effective command is identical to the original, and that meets the same action-specific preconditions as a candidate. Require an ordinary `APPLIED` resolution for that owner's command plus the next consecutive owner observation. The applied bit is an own admission acknowledgment, not a proof of success. Match fresh actor-projected occurrence(s) by prior tick, own actor and action kind, plus relevant target/recipe where projected and corroboration below. Require exactly one matching occurrence. For a missing or ambiguous witness, report unknown and do not qualify; if that attempt was routine, treat unknown as a reason to fall back, without calling it a verified failure. Non-applied or explicit miss invalidates that key immediately. A confirmed routine hit retains the key without adding training evidence.
4. Compile at most one ordinary immutable command, subject to present owner preconditions. If two distinct keys are eligible, escalate as an ambiguous/competing choice. Multiple held FOOD items for the same eating key are resolved by stable item ID order. Compilation never admits or executes the command.

| Key / existing command | Current grounding | Next-observation confirmation |
|---|---|---|
| Origin + destination / `Move(destination_id)` | Same observed adjacent exit, no active journey, no advertised journey duration, and route status absent or `open`. | Actor `move` to destination and own observed location is the destination. A departure without arrival is insufficient. |
| Origin + recipe + resource / `Harvest(recipe_id, resource_id)` | Fresh positive visible quantity; silent exact-recipe grounding returns the same command. | Actor `resource_harvested`; `public_facts["recipe_id"]` and `other_entity_id` match the submitted recipe and resource, with `success=True`. |
| Origin + recipe + structure / `Repair(recipe_id, structure_id)` | Damaged visible target; silent exact-recipe grounding returns the same command with the currently held inputs. | Actor `structure_repaired`; `public_facts["recipe_id"]` and `other_entity_id` match the submitted recipe and structure, with `success=True`; visible target integrity rose. |
| Origin + FOOD kind / `Eat(item_id)` | Hunger at least 35; target is in own inventory and visible as `HELD_BY_SELF` FOOD; no exact-item memorization across attempts. | Actor `eat` with `other_entity_id` equal to the submitted item, which must be absent from own inventory on the next observation. |
| Origin / `Sleep()` | Fatigue at least 35; not traveling. | Actor `sleep`; observed own fatigue decreased from the attempt. |

Share the supported-belief check and `_command_for_recipe` through a silent helper in `production.py` for exact-recipe grounding. Return a closed `unsupported` or `no_target` miss alongside the optional command; keep the native compiler's existing `Wait`/`None` distinction and log reasons at its caller boundary. Do not inspect the authoritative catalog or infer materials from reports. Match `actor_id` to `ObservedSelf.entity_id`, not the runtime `AgentId`, with `ACTOR` role and `provenance.source_tick == attempt.tick`. Missing target/recipe, ambiguous rows, or missing corroboration are unknown. For harvest, a matched `success=False` is an explicit miss. Fixed v1 covers immediate, local actions only.

### Errors and logging

- Missing body, overflow, stale observation interval, or ambiguous projected receipt takes the ordinary path; no second command. Known rejection and unconfirmed outcome are distinct closed reason codes. Helpers emit no per-owner payload logs.

### Tests, acceptance, and verification

- `uv run pytest -q tests/unit/test_routine_policies_policy.py tests/unit/test_perception_event_isolation.py tests/unit/test_production_resolution.py tests/unit/physical/test_action_effects.py`
- Cover all five forms: unwitnessed history, 2 vs 3 native successes, different target/location, different held FOOD IDs, expired/stable tie eviction, sparse observation, stale/witness-only receipt, APPLIED miss, rejection, no effect, and no refresh from repeated shortcut hits. Acceptance: legal candidates are derived only from bounded, correctly attributed evidence; no raw or foreign data changes them.
- Use real owner projections to pin exact receipt fields; deliberately use distinct body and agent IDs. Prove routine recipe probes emit no production-selection logs and the native compiler's existing logs and return values are unchanged.

## Task 3: Escalate on disruption

### Implementation steps

1. Screen prior-attempt evidence first, then compute the following gates in deterministic reason order: `unexpected_result`, `danger`, `social_input`, `novel_observation`, `goal_conflict`, `reflection_due`, `refresh_due`, followed by miss/ambiguity. Retain all matching closed reasons for counting. A hard gate vetoes the shortcut, and an awake owner runs the ordinary decision path once on this observation. An unresolved prior routine result retires its key and vetoes this tick; requalification starts from zero. An unrelated rich command does not reset other keys.
2. Use `Observation` only for external cues. Danger: fresh observed attack as actor/target/witness (including a miss), fresh observed death, any currently visible hazard, new `unwell`, own health at most 25 or a drop of at least five. Social: any fresh addressed communication from another actor or fresh visible opposition/hostility occurrence. Treat incoming speech conservatively as reason to inspect, never classify the statement as true or use a conflict keyword oracle.
3. Use a bounded structural signature: location ID, weather condition, season, temperature band, visible hazard kinds, positive resource `(id, kind)` set, visible exits `(destination, public status)` set, local structure `(id, kind)` set, visible other body IDs, and non-held item kinds. Check raw collection lengths before filtering; cap each at 32 and occurrences/communications at 64. Overflow is an unqualified context that takes the rich path (and triggers `novel_observation` for a relevant routine owner), never a truncated view. Compare against the previous finalized observation at the same location when available and the witnessed key context. Do not count exact quantity/integrity, day-phase/revision churn, cheap physiology changes, own inventory identities, or successful movement between already learned origin contexts as novelty. One observation cannot establish familiarity at an unseen location.
4. Compare the sorted own ACTIVE/SUSPENDED `(goal ID, status)` set before preparation to the prior finalized observation (same 32-entry bound). Compare `GoalBoard.foci_ids` against the learned focus and check `COMPETES_WITH` relations in either direction between active goals. Multiple foci, a changed focus or viable set, explicit competition, or unclear pairing takes the native path. Candidate training and selection must agree on the focus ID (or both have no focus). Any hunger, thirst or fatigue at least 75 vetoes all routines; at lower levels a different need at least 35 vetoes a nonmatching routine (`Eat` addresses hunger, `Sleep` fatigue; no shortcut addresses thirst), and equally eligible candidates fall back. A native scheduled-reflection due tick uses rich cognition. After four consecutive routine invocations force one rich invocation, then reset the streak on that invocation's finalized boundary. Idle ticks neither increment nor reset the streak.
5. Return separately the current-observation shortcut vetoes and the additional V4-50 wake cues. An extra wake requires a fresh result signal, attack/death/hostility occurrence or addressed delivery, a newly visible hazard or symptom, a fresh health drop or crossing into critical health, a changed structural signature that is novel for a relevant routine, newly overflowing input, or a change in the pre-preparation viable goal set/competition relations. Compare transitions with the preceding finalized observation, including idle ticks; store bounded goal-relation pairs and the overflow bit in the compact signature. A steady hazard, unchanged competing goals, or sustained novelty still vetoes shortcuts when awake but adds no wake. V4-50's own urgency and other original reasons still apply. New cues discovered in preparation only veto the shortcut.

### Errors, acceptance, and verification

- A first observation, missing continuity, inactive/dead body, or unsupported data cannot qualify a shortcut. No fallback invokes the pipeline twice or reveals why a private condition exists.
- `uv run pytest -q tests/unit/test_routine_policies_policy.py tests/unit/test_goal_conflict_scenarios.py tests/unit/test_event_driven_cognition_policy.py`
- Test the five requested classes independently, boundary thresholds, opposed and change-only competing goals, expected travel vs unlearned context, exclusions from novelty, provider-free policy, and bounded refresh. Acceptance: an owner reacts to what it can observe, with no response driven by hidden facts or another owner's evidence.

## Task 4: Run the shortcut inside native cognition

### Implementation steps

1. `SimulationRunner` passes an optional frozen owner directive through `AgentRuntime.prepare_observation` into `CognitiveLoopInput`. No directive or state allocation on feature-off paths; preserve existing call shape when absent. First version executes shortcuts on audited exact base versions v4, v5, v6, v7, v13 and v22 with V2/V3/V4 flags off. Compare each `AgentCognitionSpec` against its default after normalizing only memory mode, imagination mode, drive overrides, consolidation, reflection, prospective mode, production knowledge/catalog, and cognitive budget mode/limits; unreviewed non-default strategies take the rich path. This protects specialized social, science, and decision policies whose work belongs inside stages 6–9. The envelope remains valid on other bases. Explicit proposal-replacement arbiters with routines fail early before tick work; no replacement training.
2. In `CognitiveLoop.prepare`, retain native stages 0–5 and shared owner processing through credit relationship preparation. Immediately before `_effective_prospective_policy`, evaluate a candidate using current own observation, prepared goal board and recipe beliefs. If eligible, create empty `PossibleFutures` and `MotivationEvaluation` at confidence zero, a zero-confidence `SelectedIntention` carrying the prior native closed label/direction and no future/motive/appraisal references, and a zero-confidence `ActionPlan` containing the compiled command. Mark the prepared proposal with optional routine selection provenance; do not create synthetic futures, scores or stage traces. Otherwise run native stages 6–9 and their existing dependencies in order.
3. Rejoin at `require_agent_command`; preserve downstream hooks, normal proposal binding, effective-command finalization, budgets, LOD and objective admission. Before returning a native proposal, derive optional `RoutineAttempt` evidence using the prepared owner goal board, observation, and recipe beliefs; return that bounded metadata to the runner alongside the optional routine marker. Do not pass a recipe ledger to the runner or train if binding/downstream hooks change the proposed command. Keep component records only for actual executions with native ordinals (including memory update).
4. Carry a boolean from proposal to `CognitiveLoopResult` so `project_cognition_trace_stages` explicitly marks `IMAGINED_FUTURES`, `SELECTED_INTENTION`, and `PLANNED_ACTION` unavailable with existing status `UNAVAILABLE` and safe reason `routine_policy`; never let `_project_planned_action` infer a completed native planning stage from the result on that path. The scientific trace's fixed order and schema stay intact, and ordinary objective command evidence still shows the action. Shared recall, provider work and reflection retain native rules; skipped stages are neither invoked nor charged.
5. Verify the real trace adapter in `src/simulation/cognition_trace.py::maybe_append_cognition_trace` and the existing result counters: `AgentRuntime.bind_effective_command` derives `PendingRuntimeFinalization.has_futures_boundary` from the actual records and `SimulationRunner._record_finalized_tick` consumes it. A finalized routine increments `cognition_invocations`, but neither `imagination_evaluations` nor `imagined_future_count`. Assert shared perception, recall-access updates, goal and emotion transitions, memory update and ordinary finalization through the runtime; for routine `Sleep`, also assert native enabled consolidation still runs. A trace unavailable stage carries no fabricated confidence or provider metadata.

### Errors, acceptance, and verification

- Unknown or absent inputs take the rich path. Native stage failures retain native lifecycle behavior. No routine log before commit; never substitute `Wait` on failure.
- `uv run pytest -q tests/unit/test_routine_policies_pipeline.py tests/unit/test_cognitive_loop.py tests/unit/test_cognitive_lod_pipeline.py tests/architecture/test_routine_policies_boundaries.py tests/architecture/test_cognitive_loop_isolation.py`
- Cover one genuine hit with four stages bypassed and complete bookkeeping; each escalation with exactly one rich invocation; LOW/MEDIUM/HIGH, budget and due-reflection compatibility; unsupported mode fallback; successful and rejected effective commands, and trace shape. Enforce no imports from world internals, simulation, analysis or outer adapters into the pure policy.

## Phase Risks and Mitigations

- Treating an admission as proof would reinforce failed work. Require fresh owner corroboration before counting any native success.
- A delayed effect or a richer optional strategy must not be quietly skipped. Limit v1 command forms and composition as specified; use the rich path whenever evidence is incomplete.

## Phase Completion Checklist

- Owner evidence tests, legitimate shortcut and fallback, and trace/boundary checks pass.
- Update Tasks 2–4 in [index.md](index.md) only after verification.
