# Phase 3: Opt-in composition and documentation

Plan: [index.md](index.md)
Tasks: 6–7
Depends on: Phase 1 / Task 3; Phase 2 / Task 5

## Objective
Expose one usable in-process research entry point and verify that capture and profile choice do not change scientific execution.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/ideology_like_systems_capture.py` | `_run_and_collect`, `run_with_ideology_like_systems_capture` | Existing bounded collector, scientific abort/cancellation precedence and post-finish terminal sample. Reuse patterns; do not import its feature-specific private wrapper. |
| `src/simulation/runner.py` | `initialize_finalized_boundary`, `run`, `run_tick`, `finish_run` | Normal lifecycle and stop outcomes; the wrapper must use the same sequence of scientific operations. |
| `tests/unit/test_ideology_like_systems_runner.py`, `tests/architecture/test_ideology_like_systems_boundaries.py` | Real deterministic runner and static separation checks | Test parity using unchanged entry points and trusted deterministic policies. |
| `tests/unit/test_ideology_like_systems_capture.py`, `tests/unit/test_cultural_evidence_capture.py` | `_BaselineSink`, `test_capture_preserves_baseline_sink_publication_count` | Existing sink parity test preinitializes both copies. Here also compare an ordinary, never-preinitialized control to catch a difference caused by wrapper startup. |
| `src/experiments/reference_scenario.py`, `src/experiments/catalog.py`, `src/experiments/social_conventions_scenario.py` | `build_reference_scenario`, `base_runner_config_from_scenario`, `experiment_y_social_conventions`, `social_conventions_scenario` | Existing fixtures for default capture parity and a native recurring convention control. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/religion_like_systems_capture.py` | Create | Public async opt-in composition; enforce capture caps and produce report only after successful finish. |
| `tests/unit/test_religion_like_capture.py`, `tests/unit/test_religion_like_runner.py` | Create | Lifecycle, failure isolation, real deterministic scientific parity and native convention checks. |
| `tests/architecture/test_religion_like_boundaries.py` | Create | Read-only research integration checks and scope pins. |
| `docs/religion-like-systems.md`, `docs/development.md`, `README.md` | Create / modify | Required documentation checkpoint: usage, methods, limitations and verification links. |

## Task 6: Compose capture and report without affecting execution

### Intent
Make a researcher-defined study usable from ordinary Python experiment composition while isolating capture failures.

### Implementation Steps
1. Add `async def run_with_religion_like_systems_capture(runner: SimulationRunner, *, capture: bool = False, study: ReligionLikeStudy | None = None) -> ReligionLikeCaptureResult`. Result is frozen/slotted: `result: SimulationRunnerResult`, `status`, `reason_code`, and `report | None`. By default call ordinary `await runner.run()` exactly once, without validating or reading the supplied study and without exporting any boundary. Reject non-bool `capture`. When enabled, require validated exact `ReligionLikeStudy` before any runner action.
2. Capture supports finite exact `max_ticks` in `[32,512]`, zero committed/engine ticks and empty engine history. Use the runner's usual freshness semantics; if caller has only initialized boundary zero it may be sampled again idempotently. A valid study on an unsupported but otherwise runnable runner delegates to its ordinary `run()` behavior, reporting `unsupported` on successful return. Do not introduce resume or recovery logic or suppress an ordinary runner failure.
3. Initialize boundary zero with `initialize_finalized_boundary()` outside the capture failure handler: it starts owner runtimes and invokes existing initial-publication hooks. Do not install, replace or re-drive any sink from the wrapper; let the runner's publication guards handle preinitialized runs and the first `run_tick()`. For supported runs, follow `run()`'s `run_tick` and stop fallback exactly, with no added command, arbiter, hook, or stop selector. Export each nonterminal boundary after successful finalization. Export terminal evidence once, only after `finish_run(stop_reason)` returns successfully and scientific abort/cancellation have been ruled out. Require exact next boundary tick and matching run/study identity. Place only export/validation/charge and final report-building calls inside their respective analytical exception handlers. An exception from initialization, `run()`, `run_tick()` or `finish_run()` propagates through its original path; raised task cancellation propagates everywhere.
4. Before appending, charge each detached frame using Task 1's `ReligionLikeBoundary.capture_charge()`. Cap cumulative accepted frames at 131,072 atomics and 16 MiB of per-frame canonical UTF-8 bytes, without committing counters on rejection. The Phase 1 per-boundary scan cap applies first. Corrupt sampled evidence, export readiness failure, quota overflow or unexpected analytics sampling errors seal at last accepted boundary while normal scientific execution continues. On baseline failure, seal with no frames; never restart capture at a later boundary. Do not call the exporter again once sealed. Keep only closed reason codes.
5. Status derivation for supported capture: scientific abort/failure or runner `CANCELLED` → `unavailable`, discard the analytical prefix; fewer than 33 trusted boundaries → `unavailable` with `short_run` or the first seal reason; one or more full windows and a sealed prefix short of run final tick → `partial` plus report; otherwise → `available` plus report. Available refers to report availability, regardless of per-profile partial evidence; trailing ticks alone do not make capture partial. Build the report only after successful scientific finish; analytics exceptions produce `report_error` with no report, and the identical scientific result. No report or raw capture is written to disk.

### Required Interfaces and Contracts
- Statuses: `disabled`, `unsupported`, `unavailable`, `partial`, `available`, `report_error`. Pure builder stays in `analysis`; import it from the experiments composition only. No flag or API/CLI entrypoint.
- Separate wrapper failure codes from scientific stop reason; forward the original runner result unchanged.

### Requirement Evidence
Architecture — Key Principles, dependencies, and V4-45 composition; index reconciliation rows for capture-off/on, invalid input, and unavailability.

### Error Handling and Logging
DEBUG for start, accepted boundary, seal, and successful finish/report. WARN once for unexpected capture/build failures; log only stage, closed reason, run ID, ticks and counts. No selector IDs/values, study digest, witness refs, exception text or traceback. Cancellation (raised task cancellation) propagates; ordinary scientific outcomes are preserved.

### Tests and Verification
In `tests/unit/test_religion_like_capture.py` cover opt-out no export, unsupported fallback, eager invalid-input error, initialize/run/run_tick/finish exceptions propagating, raised task cancellation vs a returned `CANCELLED`, final export after `finish_run`, baseline and midrun exporter failures, exact quota and first byte/atomic overflow, exact prefix, no-window, tail, abort and report exception. Track runner call counts, that no export follows a seal, and result identity. Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_capture.py -q`; expect every state and failure precedence to be exercised.

### Acceptance Criteria
Capture can be enabled with a valid study, but the runner executes its normal scientific path even if the analytical collection fails.

## Task 7: Document use and verify the real runner and boundaries

### Intent
Prove the actual integration, publish a reproducible usage example, and document the limits of interpretation.

### Implementation Steps
1. In `tests/unit/test_religion_like_runner.py`, build three independent 48-tick reference runners using `build_reference_scenario().config` and each bundle's arbiter, exactly as in `test_reference_scenario_off_and_on_twins_match` in `tests/unit/test_ideology_like_systems_runner.py`. Use identical scientific identities on separate in-memory stores. Compare canonical world events, objective state hashes, finalized receipts, effective commands, stop reason, ticks and result document on ordinary vs enabled capture and on distinct criteria under capture. Require one evaluable time window plus 16 trailing captured ticks; with native lanes disabled the report is `available` with `insufficient_coverage`.
2. Repeat reference parity with an existing cultural boundary recorder installed through `set_cultural_boundary_sink` on each twin, following the `_BaselineSink` pattern. Use ordinary `runner.run()` on the control with no explicit initialization; compare ordered published boundary ticks and ensure boundary zero appears exactly once, with no changed scientific receipts. Add a second captured twin that is initialized explicitly before the wrapper, verifying the same recorder output and result. Do not stub publication guards.
3. Exercise existing native convention cognition with the `y-enabled` condition from `social_conventions_scenario(seed=19, max_ticks=32)`. Use `set_intervention_arbiter` to return `Wait()` for Ada, Ben and Cy at their co-located clearing, exercising the `wait` occurrence branch in `social_conventions.py` with admitted commands; set `stop_on_all_agents_terminal=False` and use `MortalityMode.DISABLED` for the test twins. After the first run, read `export_social_convention_ledgers()` and select the lexically first active wait key with at least two distinct retained observed ticks during 0–31; require one to exist. Require at least one retained observed witness whose exact ref resolves to an admitted `Waited` at an earlier committed tick, so the fixture proves the clocks differ. Run the identical seeded twin with that exact selector; use a class-level forwarding spy around `SimulationRunner.export_religion_like_boundary` if inspecting its detached witnesses. Assert the exact `(observation_tick, lineage_ref)` is preserved, at least two observations yield nonzero per-atom support, and there is no system match without structural evidence. Task 4 tests cover the 31→32 window straddle explicitly. Positive eight-lane combinations, split and merge are analytical tests over native typed projections.
4. Add `tests/architecture/test_religion_like_boundaries.py` modeled on V4-45 static checks. Use AST import/reference scans on first-party `src` paths with repository exclusions. The only downstream feature wiring is the inspect-only runner export and experiments composition; assert neither world, cognition, memory, prompts, admission, runner selection, persistence, API nor observer depends on the new analyzer or report. Keep compatibility and V1/V2 gates plus existing V4 invariants. Check version/category/route counts remain unchanged and no `Religion` gameplay API/domain type is introduced.
5. Run mandatory `$aif-docs` checkpoint for a new `docs/religion-like-systems.md` and links from `README.md` and `docs/development.md`. Give a runnable Python example using a native fixture, exact selector key examples and two profiles. Explain required lineage anchors, partial-pair positive versus undetermined results, within-source revision versus composition changes, observation versus event ticks, same-owner association, criteria disagreement, partial and empty evidence, endpoint windows, provenance, same-owner lineage limits, caps and safe metadata. Include a civic ritual/story non-match and a separate analysis-only qualifying example; describe no automated religion diagnosis or real-world claim.

### Required Interfaces and Contracts
- Existing fixtures and commands establish behavior on real entry points. No automatic report persistence, API, UI, metric catalog, or roadmap edit in this task.

### Requirement Evidence
Original Request — exact naming, optional researcher criteria, no predefined gameplay and variation; architecture — authority and compatibility; rules — coverage, Hypothesis where useful and secret-safe logging.

### Error Handling and Logging
Capture-log regression checks assert safe reason codes and counts without private payloads. No new logging in docs or verification helpers; record unsupported environment-gated lanes as unexecuted if relevant.

### Tests and Verification

```bash
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_religion_like_*.py tests/architecture/test_religion_like_boundaries.py
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_compatibility_matrix.py tests/unit/test_alembic_head_pin.py tests/architecture/test_v4_architecture_invariants.py tests/architecture/test_v4_context_registry.py
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src tests
uv run --frozen --python 3.12.14 lint-imports
uv run --frozen --python 3.12.14 pytest
```

Run the example from the new docs in the same pinned environment. Expect paired scientific output identity, unchanged pins, clean static checks and passing default tests with coverage enabled.

### Acceptance Criteria
A researcher can run and interpret the report using documented inputs. The feature is exercised through the real runner and its boundary isolation is executable.

## Phase Risks and Mitigations
- A stop boundary can still have pending subjective work: export the terminal sample only after ordinary `finish_run` and keep the finalized guard.
- A controlled recurring habit can be mistaken for a result about emergence: keep the native mechanism check separate from criteria and report no prevalence or autonomous-emergence claim.

## Phase Completion Checklist
- Tasks 6–7 meet their acceptance criteria and focused/default verification passes.
- Complete the mandatory documentation checkpoint and update only the task ledger in `index.md`.
