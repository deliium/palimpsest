# Phase 3: Verify existing entry points, measure work, and document

Plan: [index.md](index.md)  
Tasks: 7–9  
Depends on: Phase 2 / Tasks 4–6

## Objective

Exercise canonical configs through real callers, prove less expensive cognition in a bounded comparison, and document capabilities and limitations accurately.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/api/durable_runner.py`, `src/api/simulation_manager.py`, `src/api/observer_replay_context.py` | durable factory, `_maybe_rehydrate`, posted config hash and schema validation | A cold factory has only run-control and objective state; wire identity is distinct from the effective durable config hash. |
| `src/simulation/branch_service.py` | `apply_research_intervention`, child run-control config | Objective branch metadata must preserve both opt-ins and the wire version. |
| `src/experiments/matrix_serialization.py`, `src/experiments/matrix_expand.py`, `src/experiments/matrix_schema.py` | inline runner configs, factor rewrite and copy | Matrix treatment identity includes canonical runner bytes; factor selection still uses the domain version. |
| `tests/unit/test_cognitive_lod_experiment.py`, `tests/benchmarks/test_v4_population_scale.py`, `docs/v4-population-scale.md` | matched seed/identity and prior measured envelope | Count work separately from trajectory and don't generalize controlled reductions into capacity claims. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/api/durable_runner.py`, `src/api/simulation_manager.py` | Modify | Prevent config-only cold execution after an event-driven objective commit; use existing recovery-required reason. |
| `src/simulation/runner.py` | Modify | Guard fresh durable construction before creating providers or bootstrap state. |
| `tests/unit/test_api_simulation_routes.py`, `tests/unit/test_simulation_branch_run_control.py`, `tests/unit/test_observer_population_replay.py`, `tests/unit/test_experiment_matrix_resume.py` | Extend | Prove use of v65 bytes, base version selection, and identity in existing callers. |
| `tests/integration/test_runner_finalization_recovery.py` | Extend | Verify durable fresh run and cold-start guard, including an objective commit ahead of published run-control progress. |
| `tests/unit/test_event_driven_cognition_experiment.py` | Create | Paired native/opt-in count proof and deterministic twins. |
| `docs/event-driven-cognition.md`, `docs/configuration.md`, `docs/cognitive-lod.md`, `README.md` | Create/modify | Document the opt-in, composition, limits, and measured results via `$aif-docs`. |

## Task 7: Verify config flow and fail closed on cold resume

**Intent.** Exercise the same config users submit, keep scientific identity, and prevent partial history from being mistaken for a fresh run.

1. In `api.durable_runner.make_durable_runner_factory`, reject config-only construction if a v65 record has nonzero control progress. Put the journal guard in `SimulationRunner.from_config` on the enabled durable path, immediately after resolving run ID and validating repositories and before providers or `create_run`, so direct callers are covered too. Use `TickJournalRepository.get_tick_commit(run_id, Tick(0))`: a committed tick 0 blocks even if control still says zero; unreadable journal must fail closed. Use a typed construction reason mapped to `finalization_recovery_required`; do not rewrite the posted payload or compare its digest with effective bytes after forcing durability. `from_fork_checkpoint` remains the separate complete-checkpoint entry point.
2. Gate `SimulationManager.start` (including its READY shortcut), `tick`, and background `run` on the shared `_maybe_rehydrate` check for cold v65 handles. Start checks before transitioning READY. For `tick`/`run`, preflight after claiming the execution lease and before STARTING/RUNNING; on recovery-required failure release the lease and return conflict without scheduling a job or advancing progress. Keep the existing path for other schemas and injected tick executors. If a live attempt yields `FINALIZATION_RECOVERY_REQUIRED`, single-step must use the same pause/release semantics as `_run_until_stop` rather than marking COMPLETED; only call same-process recovery via the runner's exact staged attempt. Create retries for an unchanged stored payload remain idempotent status reads. For v65-related config replacement in `configure`, reject changing the treatment on a run with a committed tick, even if stored progress is stale; before tick 0, invalidate any stale cached runner after successful replacement so the next execution cannot use old bytes.
3. Post canonical v65 bytes, posted SHA-256 and the wire label through the existing API paths; replay projection must still use the domain base. Keep v64 behavior and API/protocol identity. Verify objective-only child record derivation keeps the scheduler and any LOD config, writes v65, and does not claim to produce a subjective checkpoint. Verify a real inline matrix config survives domain factor expansion and rejects resuming a cell under a changed scheduler fingerprint. No new matrix factors, routes, schema labels for results, or alternate provider/model tier.

**Tests, acceptance and verification.** Extend `tests/unit/test_api_simulation_routes.py` for fresh, cached and cold `/start`, `/tick`, and `/run`, lease cleanup, and reconfiguration without stale-runner reuse. Run `uv run pytest tests/unit/test_api_simulation_routes.py tests/unit/test_simulation_branch_run_control.py tests/unit/test_observer_population_replay.py tests/unit/test_experiment_matrix_resume.py tests/unit/test_compatibility_matrix.py` plus Task 5's disposable-DB recovery command. Verify direct durable construction rejects stale-zero progress after journal commit, single-step pauses rather than completes on recovery-required, and objective replay succeeds independently.

## Task 8: Prove work reduction and wake responsiveness

**Intent.** Measure native expensive operations avoided and keep any changed trajectories visible.

1. Add a deterministic paired test using `SimulationRunner.from_config` and the existing fake provider infrastructure. Hold seed, stochastic identity, owner roster, native policy and stop horizon constant. Construct `PhysicalRules` from `default_physical_rules()` via `replace`, with `weather_period_ticks=64` and test-only metabolism of 1 for hunger/thirst/fatigue; use zero initial needs, temperate exposure, no optional environment/lifecycle channels, no scheduled reflection and no social or goal cues. Default thirst increases by 3/tick, which would contaminate this comparison. Use a deterministic cognition strategy choosing ordinary `Wait` on invocation, not the intervention arbiter. With 8 owners, 32 finalized ticks and `max_idle_ticks=8`, assert native `8 × 32 = 256` versus event-driven `8 × 4 = 32` at ticks 0, 8, 16 and 24. Assert the quiet cue preconditions in the same fixture and keep production thresholds unchanged.
2. Count actual calls at the preparation, recall and provider boundaries using test spies/counters; at minimum prove 224 preparations and 224 recall-stage entries avoided, and use a provider-assisted test policy/fixture to prove zero calls during deliberately idle windows plus nonzero calls when awake. Cross-check `CognitionCounters` against observed calls. Assert native objective ticks and finalization counts, report invocation denominator and all-idle ticks, and record objective events/actions as outcomes; do not compare hashes across treatments as an equivalence gate.
3. Add a second matched fixture with one controlled committed stimulus while the recipient is idle. Assert next-observation wake, exact single recipient invocation even with multiple reasons, and no delay from cadence or LOD. Run treatment twins with different run IDs via existing replica-normalized evidence. For combined v65 + LOD, verify captured empty-owner frames and per-owner gaps: an owner's HIGH at tick 0 and LOW at tick 2 with a valid empty frame at tick 1 are full tick coverage but zero observed transitions for that owner. A missing frame remains a true capture gap. Verify wake decisions and work counts are independent of debug logging and optional sinks.
4. Emit one DEBUG aggregate per finalized enabled tick (`tick`, `observed_live_count`, `woken_count`, `idle_count`, counts by closed reason). Do not add a per-owner log stream, new report format or metric-catalog entry; phase-2 capture and result versions stay intact. Use the V4-48 suite for optional diagnostics only. A throughput or capacity claim requires a separate properly qualified workload.

**Tests, acceptance and verification.** `uv run pytest tests/unit/test_event_driven_cognition_experiment.py tests/unit/test_cognitive_lod_experiment.py`. Assert exact controlled counts and no false gap in finalized tick coverage. Static verification with `uv run --frozen --python 3.12.14`: `ruff check src tests`, `mypy src tests`, and `lint-imports`. Regression gates: `uv run --frozen --python 3.12.14 pytest tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/architecture` and then `uv run --frozen --python 3.12.14 pytest` with coverage enabled. Record actual numbers and failed/unexecuted lanes separately.

## Task 9: Document use, treatment differences, and supported limits

**Intent.** Give experiment authors a reproducible interpretation of the behavior and version scope.

1. Run `$aif-docs` at the required documentation checkpoint. Add `docs/event-driven-cognition.md` with runnable `dataclasses.replace` opt-in and both exact v65 JSON shapes; explain the wake predicates, clock, inclusive thresholds, maximum idle period, next-tick response semantics, no submission on an idle tick, and autonomous world progress. Explain that absent spec preserves default behavior.
2. Describe LOD-before-invocation selection versus fidelity during invocation, eligible native reflection opportunities, owner store continuity, observation costs, durable and process-local restore limits, and the explicit intervention-arbiter incompatibility. Describe capture only for actual invocations and the meaning of counts on all-idle ticks. Link the page from `README.md`, `docs/configuration.md` and `docs/cognitive-lod.md`.
3. Record successful and unexecuted test lanes and measured controlled workload results; state that skipped actions may change trajectories and busy worlds can wake everyone. Keep append-only history, existing compatibility pins and M8 status; do not rewrite historical V4-48 capacity evidence.

**Acceptance and verification.** Check relative documentation links and run the documented config round-trip example against `encode_runner_config` and `decode_runner_config`. Compare example numbers to Task 8 logs. Docs and example output contain no owner payloads or secrets.

## Phase Risks and Mitigations

- A config fingerprint mismatch after a durable override can invalidate otherwise correct replay; keep posted and effective identity distinct.
- Apparent savings can hide partially completed ticks; require equal horizons and report finalized denominators.
- Existing V4 capacity diagnostics do not prove general throughput. Keep all reported gains scoped to the measured fixture.

## Phase Completion Checklist

- Tasks 7–9 meet their acceptance criteria, and environmental blockers/unexecuted lanes are recorded accurately.
- Update only the corresponding checkboxes in `index.md`.
