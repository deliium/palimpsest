# Phase 2: Execute fidelity changes through the same owner runtime

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1

## Objective

Reduce real cognition work on the configured ticks, while preserving ordinary observation, command admission, evidence collection and subjective finalization on every live-owner tick.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner.py`, `src/simulation/agent_runtime.py` | `run_tick`, `_sync_mid_run_population_entries`, `from_fork_checkpoint`, `prepare_observation`, `bind_effective_command` | All normal owners already share one prepare/bind/finalize path. |
| `src/agents/cognition/loop.py` | `prepare`, `complete`, `_effective_prospective_policy`, `_prepare_theory_of_mind`, `_rank_counterfactuals`, `_plan_reflection`, `_plan_offline_consolidation` | Relevant expensive work spans both prepare and complete; `_rank_counterfactuals` can rebind a null provider. |
| `src/agents/cognition/memory.py`, `src/memory/reconstruction.py` | `ReferenceMemoryRetriever.retrieve`, `ScopedMemoryRetriever.retrieve`, `MemoryRecallOrchestrator.recall` | `_memory_retriever_for` uses both retrievers; the reference and V2 modes can make a second, regional request. |
| `src/simulation/agent_runtime.py`, `src/agents/cognition/theory_of_mind.py` | `_commit_theory_of_mind`, `update_theory_of_mind` | `None` keeps the prior model with no new mind audit; limiting stored hypotheses would evict evidence. |
| `src/agents/cognition/imagination.py` | `ImaginationEngine.imagine` | The existing no-prospective route retains ordinary affordance evaluation and clears the prospective audit. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/runner.py`, `src/simulation/agent_runtime.py`, `src/agents/cognition/models.py` | Modify | Resolve and carry one invocation-scoped directive; no owner-state payload change. |
| `src/agents/cognition/loop.py`, `src/agents/cognition/memory.py` | Modify | Apply channel gates and caps at the work boundary. |
| `src/memory/models.py`, `src/memory/reconstruction.py` | Modify | Add explicit local deterministic-reconstruction request option. |
| `tests/unit/test_cognitive_lod_pipeline.py`, `tests/unit/test_cognitive_lod_continuity.py` | Create | Stage, provider, transition, admission, durable-recovery and parity tests. |

## Task 3: Pass the directive and reduce recall at the source

1. Build one resolver in the shared `SimulationRunner` constructor. In `run_tick`, resolve against the engine observation tick and `runtime.agent_id` before calling `AgentRuntime.prepare_observation`. Use the original call shape when disabled. Add an optional keyword to `prepare_observation` and append a default-`None` field to `CognitiveLoopInput`. Validate its exact type and pass the same frozen input already held by `CognitiveLoopProposal` to complete. Never write level into `InternalAgentState`, a subjective snapshot, a command, or a checkpoint.
2. Apply the lower cap before creating `MemoryRetrieveRequest` in **both** `ReferenceMemoryRetriever.retrieve` and `ScopedMemoryRetriever.retrieve`. Use the lesser of the tier cap and native request bound; in scoped recall also intersect with `max_source_traces` and bound that policy field. In the reference destination lane, subtract local returned hits. In the scoped destination lane, subtract the cardinality of the union of local evidence-source and access-receipt IDs. `MemoryService.retrieve` produces one receipt per returned hit and the recall orchestrator preserves them even if V2 source selection keeps fewer traces. Query the destination only with positive remaining capacity; retain existing order, deduplication, access/lineage effects and request IDs. This bounds returned/touched traces across both lanes; it does not cap candidate scanning or truncate stored memories or beliefs. Keep the legacy/HIGH destination formula and existing cognitive-budget post-retrieval semantics unchanged.
3. Add default-false `deterministic_reconstruction` to `MemoryRecallRequest`. Set it for both lower-tier recall requests and also clear `allow_provider` in the derived reconstruction policy. In `MemoryRecallOrchestrator.recall`, preserve the existing V2 dynamics branch; in the ordinary branch explicitly select the existing `DeterministicMemoryReconstructor` when forced. Preserve existing generation/reconsolidation IDs, validated evidence and append-only reconsolidation. Do not rely on a custom configured provider honoring a prompt-level flag.

**Failure and logging:** Invalid directives fail before cognitive work. Preserve ordinary provider errors, lifecycle validation and owner-safe logs. No per-recall fidelity logging.

**Evidence and acceptance:** Parameterize real runner recall for `REFERENCE`, `RECONSTRUCTIVE`, and `RECONSTRUCTIVE_V2`; cover local-only and a valid region-aware configuration for each native destination-capable mode. Include no local hits, saturated local capacity, and V2 with fewer selected than touched sources. Assert actual backend request limits, distinct touch receipts and source counts: LOW combined cap 1, MEDIUM due/between cap 4/2, each further limited by native request/policy bounds. Neither lower level calls the configured reconstruction provider. Verify with `uv run pytest tests/unit/test_cognitive_lod_pipeline.py -k recall`.

## Task 4: Gate expanded work and preserve owner continuity

1. In `CognitiveLoop.prepare`, derive gates from the input; absent/HIGH follow existing paths and policy. On MEDIUM/LOW skip provider-assisted selectors for production, competence, teaching, world model and ToM, and make prospective work deterministic (`max_llm_calls=0`, `max_tokens=0`, no provider). Bypass `_rank_counterfactuals` on suppressed ticks: it would recover the configured provider if given `None`. In `_plan_offline_consolidation`, downgrade a configured LLM-assisted Sleep pass to deterministic with `allow_provider=False`; preserve ordinary Sleep qualification. In `_plan_reflection`, return before trigger work if suppressed; for a due MEDIUM pass use the native deterministic mode and force `allow_provider=False` even with an injected policy. Never enable a native-disabled stage. Preserve decision history and leave the reflection cursor untouched on suppressed ticks.
2. On a held ToM tick, return `None` as the tentative model from `_prepare_theory_of_mind`. This leaves the carried model exactly intact through `_commit_theory_of_mind(None, tick)`, avoids a false audit, and prevents a stale decision bias. On MEDIUM due ticks, start from the carried model and admit cues for the first two distinct actionable subjects in native direct-then-recalled order; share the admission loop with existing `try_tom_target()` checks and debit only newly admitted subjects. Preserve subject-less diagnostics, existing hypothesis/history limits and native derived predictions. Skip the separate `update_epistemic_state` pass on MEDIUM so it cannot introduce uncapped new targets or evict held attributions; re-upgrading to HIGH restores native refresh. The two-target limit bounds new cue subjects, not the size of the existing model.
3. Use `_effective_prospective_policy` to apply the native enforced budget and the lower branch/depth/horizon maxima only once before auditing the resulting cap; retain the native timeout path. On non-due ticks pass `None` so `ImaginationEngine` uses native non-prospective affordances and clears its prospective audit. On MEDIUM/LOW clear retrospective invocation scratch (scenario tuple, skip/fallback/call counters), leave retained `CounterfactualState` untouched, and skip `last_counterfactual_audit` export for that invocation. Do not feed carried scenarios into current appraisal or decisions. Carry the gates through prepare, complete and audit export; test the single-call `CognitiveLoop.run` delegation as well as the staged runner path.
4. Keep the rest of `prepare → bind → objective commit → finalize` intact. No forced `Wait`, fake completed decisions, command reuse, missed delivery replay, stores swapped on transition, or changes to initialization/retirement. Preserve any time-based effects triggered by later ordinary cognition; do not synthesize catch-up invocations. Recover existing pending commands without recomputing cognition; after recovery use the next observed absolute tick. Existing deterministic checkpoint forks with the same config derive the same next directive.

**Failure and logging:** Existing exceptions, retry, and fallback semantics apply on genuine attempted work. Suppressed work is not a provider failure; no ignored exceptions or hidden adaptive demotion. Use existing stage diagnostics; no new per-owner hot-path logging.

**Evidence and acceptance:** Test explicit HIGH vs bare native under identical seed/run identity; HIGH→LOW→MEDIUM→HIGH with traces, legacy and semantic beliefs, relationships, goals, ToM and a reflection cursor. Assert stored ToM, attributions and cue cursor are unchanged on held ticks, no new mind audit is emitted, and native HIGH resumes from the held store; verify due MEDIUM with three distinct cues and a tighter one-target budget. Compare other owner state against a controlled expectation allowing ordinary evidenced updates. Test newborn, death, normal observation/command, Sleep and disabled native modes, fork, and pending recovery without re-invocation. Verify with `uv run pytest tests/unit/test_cognitive_lod_pipeline.py tests/unit/test_cognitive_lod_continuity.py tests/unit/test_cognitive_budget.py tests/unit/test_runner_finalization.py`.

## Phase Risks and Mitigations

- Risk: Suppression accidentally resets an optional sidecar or an audit refers to yesterday's work. Mitigation: separate carried state, current outputs and invocation-local audits; verify across a downgrade and re-upgrade on the same runtime.
- Risk: Fewer calls are mistaken for equivalent scientific treatment. Mitigation: phase verification separates exact legacy/HIGH parity from intentional MEDIUM/LOW differences.

## Phase Completion Checklist

- Lower tiers reduce actual backend or strategy work; no changes to physical admission or owner identity.
- Transitions and pre-existing budget/mode combinations pass the focused tests.
- Update Tasks 3–4 in `index.md`.
