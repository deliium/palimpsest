# Phase 4: Qualify continuity, work reduction and reproducibility

Plan: [index.md](index.md)  
Tasks: 7–8  
Depends on: Phases 1–3

## Objective

Demonstrate that fidelity is a controlled treatment, that changed decisions are distinguishable from continuity defects, and that reported savings correspond to measured work.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/experiments/catalog.py` | `experiment_j_prospective` | Native deeper prospective arm provides a real full-cognition control. |
| `src/experiments/generational_comparison_base.py` | `generational_comparison_base` | Native v55 scenario exercises admission during an ordinary run. |
| `tests/benchmarks/v4_population_workloads.py`, `docs/v4-population-scale.md` | `PopulationCell`, `build_population_config`; measured results and architecture decision | V4-48 sealed no qualified tier. The dense candidate-limit failure and durable observation mismatch cannot be bypassed or called resolved. |
| `tests/unit/test_v1_regression_gate.py`, `tests/unit/test_v2_scientific_invariants.py` | Existing gates | Protect off-path V1 and V2 behavior. |
| `tests/unit/test_memory_llm_reconstruction.py`, `tests/unit/test_llm_recording_provider.py`, `tests/integration/test_runner_finalization_recovery.py`, `tests/integration/test_tick_journal.py` | Scripted validated candidate, recording fixtures, crash matrix, `database_resources` | Separate live runner provider behavior and in-memory recovery from actual SQL writes. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/unit/test_cognitive_lod_experiment.py` | Create | Matched-seed native fixture verification and bounded activity comparison. |
| `tests/integration/test_runner_finalization_recovery.py` | Modify | Add one v64 crash/recovery test using actual SQL pending, run and journal ports; retain the existing in-memory crash matrix. |
| `docs/cognitive-lod.md`, `docs/configuration.md`, `README.md`, `.ai-factory/ARCHITECTURE.md`, `.ai-factory/DESCRIPTION.md` | Create / update via docs checkpoint | Usage, versioning, transition semantics, evidence and scope. |

## Task 7: Compare deterministic twins and matched fidelity arms

1. Build `experiment_j_prospective` from the native base used in `tests/unit/test_prospective_imagination_experiment.py` and select `j-deep`. Set a shared 12-tick stop policy before applying LOD. Run bare, explicit HIGH, fixed MEDIUM, fixed LOW and mixed (`0 HIGH, 2 LOW, 6 MEDIUM, 10 HIGH`) schedules with seeds 23, 47 and 89 and equal stochastic identity, roster, scenario and provider within each seed. Reuse the explicit run ID with fresh isolated dependencies for equal-arm parity. Retain an early stop and its attained prefix; the Task 4 controlled transition fixture must independently reach all cadence edges.
2. Compare exact canonical objective events and journal hashes under the same run ID using isolated in-memory journal ports and identical durability options. Compare owner-visible observations, actual submissions, finalized receipts, detached state and scientific audit exports. Compare `build_runner_result_document` while explicitly asserting the only expected differing fields for bare vs HIGH are `config_fingerprint` and `cognition_fingerprint`; compare complete native output for capture off/on on the same arm. Compare deterministic twins under different yields with a fixed/inert budget clock and fake provider; schedule selection itself never depends on yields, while native timed policies remain unchanged. For recovery, encode/decode the actual pending commands from bind, then assert that `recover_pending_finalizations` does not repeat provider calls, commits, or already finalized owner work.
3. Exercise provider use separately through `SimulationRunner.from_config`: use native `MemoryMode.RECONSTRUCTIVE` (V2 dynamics uses a different branch), a retained observable source trace, and a recording provider constructed through `RunnerDependencyFactories`. Reuse the scripted valid recall candidate shape in `tests/unit/test_memory_llm_reconstruction.py` with the fixture's actual source IDs, and record/replay the same HIGH case with an identical provider model and request identity. Assert nonzero HIGH `generate` calls, a validated provider-used reconstruction, a replay hit with no upstream call, and a missing record with no upstream call and the existing deterministic reconstruction fallback. On MEDIUM/LOW, spy at the recording wrapper and transport boundary to prove no call or lookup, rather than counting only successful HTTP/transport calls.
4. Count actual request limits and touched sources, `ImaginationEngine._prospective_futures` rollout work, `update_theory_of_mind` calls, reflection selector/engine work, and normal submissions. Do not use the generic FUTURES-stage count as a proxy for prospective work. Declare the common finalized tick prefix and report per-arm owner-invocation denominators; for reduced-work assertions compare matched owner/tick pairs, excluding no unreported arm and keeping treatment outcome differences separate. Require a positive exercised HIGH path and at least one runtime workload reduction. Run `generational_comparison_base` as a separate v55 case; assert an admitted owner follows the default at its first actual invocation and an existing deterministic fork continues from the correct absolute tick. Treat V4-48 results as context and timing/capacity as unqualified.

**Failure and logging:** Test failures report seed, arm, tick and closed diagnostic codes only. Report missing work, failed arms and unreached horizons explicitly. No live network calls or raw cognition payloads.

**Evidence and acceptance:** Reproducible explicit level/cadence and real work reduction under native authored fixtures; no parity requirement on intentional treatment outcomes. Verify with `uv run pytest tests/unit/test_cognitive_lod_experiment.py tests/unit/test_prospective_imagination_experiment.py tests/unit/test_generational_population_runner.py`.

## Task 8: Document the contract and pass release gates

1. At the mandatory `$aif-docs` checkpoint, show one valid exact v64 envelope shape with a programmatic construction and encoding example using an existing base config. Explain absolute ticks, override replacement, previous-state continuity and no catch-up, per-tier table, existing provider setup/replay policy, research report fields and availability, and the difference between an expanded-due marker and actual stage work.
2. Record unsupported assumptions explicitly: no adaptive load- or proximity-based scheduling, LOD cannot grant a disabled stage, no per-tier model-price assertion, no full subjective restart guarantee beyond existing support, and no new API/persistence authority. Summarize verification including V4-48 limits and residual unexecuted comparisons. Add the docs index link and update AI context documentation via the project workflow. Link delivery to M8 without closing the broader milestone.
3. Extend `tests/integration/test_runner_finalization_recovery.py` with a v64 test using its native `_config` fixture and the `database_resources` pattern in `test_tick_journal.py`. Use SQL run, tick journal, and pending-finalization repositories, `AFTER_OBJECTIVE_COMMIT` crash injection and a level change at tick 1. Assert one durable tick-0 commit, matching pending identity, no extra commit or invocation in recovery, and the new tier on the next ordinary tick. This is live-process pending recovery with SQL ports; do not label it full subjective restart. Run `uv run pytest -m integration tests/integration/test_runner_finalization_recovery.py tests/integration/test_tick_journal.py` with a disposable `PALIMPSEST_TEST_DATABASE_URL`; if unavailable, report the SQL case unexecuted and the in-memory proof separately.
4. Run `uv run pytest tests/unit/test_cognitive_lod_config.py tests/unit/test_cognitive_lod_pipeline.py tests/unit/test_cognitive_lod_continuity.py tests/unit/test_cognitive_lod_capture.py tests/unit/test_cognitive_lod_experiment.py tests/unit/test_compatibility_matrix.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/architecture`, then `uv run lint-imports`, `uv run ruff check src tests` and `uv run mypy src`. Keep configured coverage enabled; confirm each named new test file exists before marking its task complete. Record unexecuted browser/client or scale lanes separately. Check the version allowlists and verify no new objective event/codec, result version, protocol, migration or flag ownership.

**Failure and logging:** Do not weaken a gate, infer an environmental pass or change V4-48's outcome. Record exact failing gate and whether it also fails on the unchanged baseline.

**Evidence and acceptance:** A reader can run the example and obtain a fidelity report, and release checks establish backward compatibility and package-boundary preservation. Verify links in `README.md` and `docs/configuration.md` plus the listed commands.

## Phase Risks and Mitigations

- Risk: Counter reductions are presented as throughput or scientific equivalence. Mitigation: publish conditions, denominators and limits; leave capacity unqualified.

## Phase Completion Checklist

- Deterministic matched-fixture and continuity evidence is recorded.
- Documentation and release gates are checked; skipped lanes are reported.
- Update Tasks 7–8 in `index.md`.
