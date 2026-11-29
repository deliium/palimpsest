# Phase 4: Qualify and document routine execution

Plan: [index.md](index.md)  
Tasks: 7–8  
Depends on: Phase 3 / Task 6

## Objective

Demonstrate avoided work in ordinary execution, prove that escalation still reaches the native decision path, and document supported combinations and limits.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `tests/unit/test_event_driven_cognition_experiment.py` | `test_matched_quiet_work_reduction` | Same-seed comparisons count real stage calls and compare normalized twin trajectories. |
| `tests/unit/test_cognitive_lod_experiment.py` | Real experiment configuration and runner result comparison | Existing configuration/fingerprint parity pattern. |
| `src/experiments/reference_scenario.py` | `build_reference_scenario` | Existing first-party configuration for compatibility verification. |
| `src/world/production.py`, `src/simulation/runner_models.py` | `example_production_catalog`, recipe outputs, `WorldScenarioSpec` | Production fixtures can use normal recipes and bootstrap a shelter through `Build`; the scenario DTO does not seed structures. |
| `docs/event-driven-cognition.md` | When an owner wakes; Fidelity, continuity, and recovery | Public contract the new treatment composes with. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/unit/test_routine_policies_experiment.py` | Create | Matched comparisons and post-learning perturbations through the real runner. |
| `docs/routine-policies.md` | Create via `$aif-docs` | Configuration, policy scope, precedence, continuity and measured counts. |
| `README.md`, `AGENTS.md`, `docs/configuration.md`, `docs/cognitive-lod.md`, `docs/event-driven-cognition.md` | Modify via `$aif-docs` | Targeted discovery and version/composition updates. |
| `.ai-factory/ARCHITECTURE.md`, `.ai-factory/DESCRIPTION.md`, `.ai-factory/ROADMAP.md` | Modify at implementation close | Record the landed seam, actual verification, and M8 linkage without closing M8. Preserve concurrent V4-50 edits. |

## Task 7: Measure avoided work and escalation

### Intent

Show the switch changes real work and still reacts on the first eligible observation.

### Implementation Steps

1. Build a one-owner, two-location commute fixture with one return exit at each location, no goals or hazards, and low stable needs over a 32-tick horizon. Pin the seed and all world/roster/provider settings across three runs: native and two routine-enabled twins. Follow the deterministic planner fixture pattern in `test_event_driven_cognition_experiment.py`, returning the observed adjacent `Move` from the native planning stage on those calls. Use normal perception, commands, admission, resolution and runner config. The fixture must not seed routine state or replace an effective command.
2. Count actual native high-cost stage entries omitted by Phase 2 and routine actions reaching finalization. Verify equal committed horizons, nonzero routine actions, strictly fewer expensive calls, and equal normalized hashes plus equal reason counts between treatment twins; report measured counts only. Run a v7 `ProspectiveImaginationMode.LLM_ASSISTED` case with trained move keys and native/HIGH fidelity. Spy on the actual prospective ranking provider call in `ImaginationEngine`: assert a rich invocation with a usable rollout calls it and a routine hit does not. Separate provider calls in shared preparation/finalization from the skipped stage.
3. Run each of the five escalation classes against already-qualified owner state. Deliver the disturbance through ordinary owner observations, a delivered communication, a goal transition, or the actor's effective resolution as appropriate. Assert the initial disturbance is the sole changed cue where fixtures permit; assert rich-path entry at the first observable eligible tick, no stale routine resubmission, and independent behavior for an owner from whom the cue was redacted. Verify requalification after failure and a quiet V4-50 idle interval followed by a delivered wake.
4. Round-trip a runner config from `build_reference_scenario` through v66, verify exact base serialization and optional sibling identities, and run the existing no-feature reference regression gate. Do not use the reference scenario's intervention machinery to manufacture routine evidence.
5. Prove first eligibility and at least one witnessed shortcut completion per command in a real runner, using the commute fixture for `Move` and separately parameterized ordinary training for `Harvest`, `Repair`, `Eat`, and `Sleep`. Use v13 production configuration and supported owner recipe beliefs for the production cases. Give harvest a colocated positive stock and the existing one-tick wood recipe with deterministic success in the fixture. For repair, use ordinary `Build` to create one low-integrity shelter, then keep it below full integrity after three repairs (e.g. initial integrity `0.1`, repair delta `0.2`) with enough correctly typed held materials. For eating, provide distinct held FOOD items and wait on the native path for hunger to regain eligibility; for sleeping, wait for fatigue to regain eligibility and ensure next-tick net fatigue decreases. Pin fixture physiology so competing needs remain below the veto and all required confirmations fit in 128 ticks. The fixture planner may select ordinary training commands; no result injection, monkeypatching admission, or routine checkpoint seeding. Check both the finalized shortcut and its real next-observation witness so a planner or owner-projection mismatch cannot pass on metadata alone.

### Contracts, errors, and logging

- Only complete finalized boundaries count. An aborted tick is neither a routine success nor avoided work. An idle V4-50 owner is not a routine execution.
- Assert that one DEBUG aggregate per enabled finalized tick contains counts/closed reason codes only, including when no owner executes a routine; capture log output with and without DEBUG and compare treated trajectory hashes. No run-level timing/scale claim or new semantic counter schema.

### Tests, acceptance, and verification

- `uv run pytest -q tests/unit/test_routine_policies_experiment.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py`
- Acceptance: every advertised command qualifies and completes via the real runner; planner-stage work decreases in the commute comparison, both twins agree, all five disruptions reach native cognition, and established regression gates remain green with the feature off.

## Task 8: Document the supported treatment

### Implementation Steps

1. Complete the mandatory `$aif-docs` checkpoint. Document v66 exact layout and programmatic construction; list supported command forms, evidence thresholds and exclusions; show what happens under each combination of scheduling, LOD, and routines. Define “richer” as the ordinary configured decision path at the owner’s existing fidelity.
2. Document recovery and checkpoint boundaries, ordinary admission/failure, no automatic transferable routine state, and the exact test commands and observed counts. Label unexecuted or inconclusive checks accurately.
3. Update only affected compatibility pins and the M8 progress note after verification. Add links to the feature page without rewriting historical documentation.

### Contracts, errors, and logging

- Preserve legacy examples and report v66 as an optional outer envelope. Explain fail-closed reasons in the relevant config/recovery sections and only metadata-safe aggregate logs.

### Tests, acceptance, and verification

- `uv run --frozen --python 3.12.14 pytest`
- `uv run ruff check src tests`
- `uv run ruff format --check src tests`
- `uv run mypy src tests`
- `uv run lint-imports`
- Acceptance: coverage-enabled verification recorded, relative links and example key sets checked against the serializer, legacy default behavior preserved. Use the focused durable recovery command from Phase 3 and report any environment-gated checks separately.

## Phase Risks and Mitigations

- A test spy can mistake avoided invocations for avoided work. Count stage entries and provider requests independently of routine-resolution counts.
- Equal treatment horizons do not imply equal scientific outcomes. Compare deterministic twins within each treatment and report trajectories separately from work measurements.

## Phase Completion Checklist

- All tests and evidence listed above are recorded, with any unavailable lanes identified.
- Update Tasks 7–8 in [index.md](index.md) only after verification.
