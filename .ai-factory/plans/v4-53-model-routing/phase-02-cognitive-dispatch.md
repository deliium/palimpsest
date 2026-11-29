# Phase 2: Cognitive dispatch

Plan: [index.md](index.md)  
Tasks: 3  
Depends on: Tasks 1–2

## Objective

Exercise every routing task through an actual bounded cognitive call, respecting the producer’s normal eligibility and validation.

## Current-Code Evidence

| Path | Seam |
|---|---|
| `src/simulation/runner.py` | `_cognition_config_for` initializes native policies; `build_cognitive_loop` is called on initial construction, mid-run owner admission and restore/fork. `_llm_assisted_provider_bound` currently covers live/record/cache/replay; preserve the off-path fake restriction. `run_tick` aborts pending owner work on `AgentRuntimeError` before objective commit. |
| `src/simulation/agent_runtime.py` | `prepare_observation` and `bind_effective_command` delimit the provider-backed cognitive work before pending finalization. |
| `src/agents/cognition/{configuration,loop}.py` | `build_cognitive_loop`, `CognitiveLoop.prepare`, `_planner_options`, `_plan_reflection`; the shared `world_model_provider` is not runner-bound and also serves unrelated selectors. `BudgetGuardedProvider` is used in `prepare`. |
| `src/agents/cognition/{theory_of_mind_selection,teaching_selection,imagination,prospective_selection,reflection}.py` | Existing strict selection/candidate gates and component literals; no new model-generated command. |
| `src/agents/cognition/{deliberation,institutional_memory_actions}.py` | `CommandPlanner.plan` decorates an already chosen command with at most one institutional-memory use. `_active_entries` and `_newest` define ownership and deterministic choice. |
| `src/agents/cognition/{fidelity,routine_policies}.py` | `uses_provider` and the existing severe-health boundary (25 on native health scale); routine shortcuts bypass FUTURES/PLANNING. |

## Files to Change

| Path | Action |
|---|---|
| `src/simulation/runner.py`, `src/agents/cognition/{configuration,loop}.py` | Inject a separate routed-task provider and enabled-task set through all three loop construction paths. |
| `src/agents/cognition/{imagination,prospective_selection}.py` | Reuse the prospective selector with a distinct critical component when eligible. |
| `src/agents/cognition/{deliberation,institutional_memory_actions}.py`, `src/agents/cognition/institutional_selection.py` | Extract ranked local candidates and add a bounded structured selector. |
| `src/llm/prompts/institutional_memory_selection/v1/`, `src/llm/prompts/loader.py` | Add a versioned selector prompt using the existing resource format and registration path. |
| `src/llm/{routing,recording/provider}.py`, `src/simulation/{runner,agent_runtime}.py` | Bring up the pre-commit integrity guard for routed exact replay independently of trace sampling. |
| `pyproject.toml`, `tests/unit/test_llm_prompts.py` | Register the narrow Pydantic-via-LLM selector exception and verify packaged prompt identity/rendering. |
| `tests/unit/test_model_routing_cognitive_dispatch.py`, `tests/unit/test_llm_request_components.py` | Prove eligibility, independence and fallback; extend the pinned component contract. |

## Task 3: Bind the five tasks to bounded cognitive producers

### Intent

Provide useful routing for routine social reasoning, planning, reflection, institutional reasoning and exceptional high-stakes planning using five named tasks.

### Implementation Steps

1. Pass `routed_task_provider` and a frozen set of configured tasks into `build_cognitive_loop` and `CognitiveLoop`; default unset. Do not assign it to `world_model_provider`. In `prepare`, put the routed provider through the existing shared per-tick `BudgetGuardedProvider` when enforced, using the same ledger as other eligible calls. Pass it only at the call sites below. Set no new LLM-assisted mode automatically. Use the routed deterministic fake only when routing and the applicable producer mode/policy are explicit; preserve existing fake behavior for unrouted consumers.
2. **Routine social:** opt in only when its task override is configured and provider fidelity is allowed. At the runner's per-owner cognition config builder, set `allow_provider=True` on the ToM policy only for owners with `advanced_social_inference`; do the same on `TeachingClaimPolicy` only when the existing teaching mode is enabled. The explicit route authorizes selection within those already-enabled producers because the stock runner's policies default to provider-off. Keep all existing owner/context and candidate checks in `select_theory_of_mind_hypotheses` and `select_teaching_act`. Use their results in the ordinary social/teaching pipeline. Leave ordinary speech rendering, relationship updates and deterministic communication unchanged. Do not enable provider use in production, competence, counterfactuals, or the world model as a side effect.
3. **Planning and critical:** pass the routed provider to `ImaginationEngine` only for an existing provider-assisted prospective policy, with normal budget/fidelity checks. For the planning override use `prospective`. When a critical override exists, use `critical_prospective` instead for an already-eligible call with at least two unpruned transitions and owner-visible body health at or below 25 **and** a newly visible previous-tick `attack` occurrence with the owner as `TARGET`. Read only the redacted observation; missing health or evidence is noncritical. Evaluate after the existing rollout; replace one call rather than adding another; use the unchanged prompt, validation, and collapse behavior. If only critical is configured, make no new ordinary prospective call outside that narrow gate. No new persistent cooldown or wake signal. Do not route after a shortcut has bypassed FUTURES.
4. **Reflection:** retain `LLMReflectionSelector` in `CognitiveLoop._plan_reflection` and route its existing component. Respect scheduler reflection-slot permission, native mode and trigger/candidate checks, and LOD. No forced reflection or bypass of its existing deterministic fallback.
5. **Institutional reasoning:** use `CommandPlanner.plan` at the existing institutional-memory action seam, only when the route is explicitly set, institutional-memory mode is enabled, provider fidelity and budget allow the call, and an already-selected `Talk`, `Tell`, or empty `Inscribe` is eligible for the existing decorator. Share candidate generation with `select_institutional_memory_use`: reuse active/nonignored channel-attached owner entries, newest-first `(acquisition_tick, entry_id)`, capped at eight. Reuse the existing selection kind and fallback winner. If there are at least two eligible entries, submit per-call ordinal IDs, closed binding/selection kinds and acquisition-age ticks only; do not include entry IDs, free-form labels, fact content, marks, or another owner's data. Use a strict `InstitutionalMemorySelectionOutput` with one required `candidate_id` and a 48-output-token request ceiling. Membership-check the returned ordinal and map it back to one original candidate. The existing decorators, use receipts and durable/admission gates remain downstream. With no candidates, a single candidate, ineligible command, invalid output, provider failure or budget rejection, retain the existing deterministic path exactly. Expose an internal selector outcome (`selected`, `skipped`, `fallback`) for the controlled experiment harness.
6. **Exact replay:** only for routed `REPLAY` with `REQUIRED` exactness, open an invocation-local guard around each existing prepare/complete await. The recorder marks the active guard on `RoutedReplayIntegrityError` *before* raising it; the guard stores only a failure bit, resets in `finally`, and cannot be consulted by cognition. Before returning a proposal or creating pending finalization, map a marked guard to the existing `AgentRuntimeError(COGNITION_FAILED)` so the tick executes its pre-commit abort path even if a selector caught the error and returned a fallback. Guard all recorder calls within those awaits, including base-model recall. Explicitly distinguish a valid replay hit subsequently rejected by a selector (ordinary deterministic fallback) from an incompatible recording (abort). Do not bind the guard to trace sampling or publication. Offline consolidation occurs outside this pre-commit scope and retains its existing behavior; do not imply that the guard verifies post-commit consolidation or cold subjective resume.
7. Use `src/llm/prompts/loader.py`'s `_REGISTERED_PROMPTS` and the existing `manifest.json` and template pattern. Add the exact `agents.cognition.institutional_selection -> llm` exception in `domain_must_not_import_pydantic`, scoped like the existing prospective and teaching selectors. Keep routing values and guard imports free of Pydantic and HTTP where possible; if the import graph traverses the typed LLM facade from a new domain/runner module, use only an exact permitted edge for that boundary. Do not weaken the broader contract or import Pydantic in cognition.

### Required Interfaces and Contracts

- Critical and planning are mutually exclusive for one prospective ranking. All sampling, wake, scheduling and skip decisions remain owned by existing policies. Social pre-planning selection can still be eligible before a routine shortcut; FUTURES/PLANNING-only calls cannot execute after the shortcut.
- The institutional selector can only choose an evidenced owner-local entry for an existing declared action. The model cannot create an institution, modify authority, choose a recipient, or write any ledger directly.
- When routing is off, preserve current provider invocation counts, commands, objective history and trace bytes. In particular, accepted assisted prospective modes with no bound provider still use their legacy fallback.

### Error Handling and Logging

Preserve existing structured validation and safe selector fallback reasons. Log only task, stage, candidate count and a closed skip/selection/fallback code; avoid candidate data or model-provided text. Do not swallow cancellation.

### Tests and Verification

`uv run pytest tests/unit/test_model_routing_cognitive_dispatch.py tests/unit/test_llm_request_components.py tests/unit/test_llm_prompts.py tests/unit/test_v2_scientific_invariants.py -q` and `uv run lint-imports`.

Use distinct model labels and adapter transport stubs for the actual selector schemas. Assert actual sends from a normal runner path for all five: visible counterpart with eligible ToM/teaching candidates, ordinary and severe fresh-target prospective fixtures, due reflection with a provenanced candidate, and two owner-local institutional entries on a qualifying command. Include reconstituted/admitted owner coverage. Compare ordinary/critical requests except local component; cover chronic low health without a fresh occurrence, unrelated attack, single candidate, wrong institutional ID, wrong owner, skipped LOD/wake/reflection slot, shortcut, and budget exhaustion. With reflection-only routing, confirm no new planning/social/institutional calls. Check the validated choice affects only the existing candidate selection; confirm normal engine admission still applies. With tracing disabled, inject missing planning and missing reflection records in separate exact replay tests. Prove no pending owner finalization or new engine/journal commit survives, including after another owner staged work earlier in the tick. Repeat a valid replay hit with a foreign selector ID and a live request error; both retain existing selector fallback. Verify profiler settings cannot activate unsupported domain-base combinations.

### Acceptance Criteria

Configured routes are exercised through actual cognitive consumers, with an observable model choice per eligible call and no unsolicited provider or world-authority path.

## Phase Risks and Mitigations

- Binding the existing shared provider broadly would activate unrelated selectors. Inject and use a separate task-only dependency.
- Routing could accidentally make an idle tick or shortcut perform extra planning. Prove no call in the bypassed stage, and test restrictive LOD and budget before dispatch.

## Phase Completion Checklist

- Verify Task 3 across the runner, selectors and existing scientific invariants before checking it in `index.md`.
