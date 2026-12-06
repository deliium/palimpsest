# Phase 4: CLI and qualification

Plan: [index.md](index.md)
Tasks: 7–8
Depends on: Tasks 1–6

## Objective
Make V4 statistical studies runnable from the standard research CLI and verify them using native mechanism fixtures.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/research_runner/cli.py` | `build_parser`, `main`, `_configure_logging` | Existing `palimpsest-matrix` dispatch |
| `tests/unit/test_experiment_matrix_resume.py`, `tests/unit/test_experiment_matrix_runner.py`, `tests/unit/test_matrix_metric_summary.py` | Resume, ordinary matrix runtime and v1 summary | Existing contracts to preserve |
| `tests/integration/test_scientific_models_runner.py` | Native bounded experimentation with production catalog | Real fixture reference for qualification |
| `.ai-factory/ARCHITECTURE.md`, `docs/development.md`, `docs/experiments.md` | Dependencies, test commands, research documentation | Scope and verification conventions |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/research_runner/cli.py` | Modify | Register the `statistical` command family |
| `src/research_runner/statistical_experiment_cli.py` | Create | Arguments, dispatch, metadata and stable exit behavior |
| `tests/unit/test_statistical_experiment_cli.py` | Create | CLI contract and error paths |
| `tests/integration/test_statistical_experiments.py` | Create | Production CLI and native-run qualification without DB/network |
| `tests/architecture/test_statistical_experiment_boundaries.py` | Create | Dependencies, detached analysis and authority guards |
| `docs/statistical-experiments.md`, `docs/experiments.md`, `docs/development.md`, `README.md` | Create / modify | Focused researcher workflow, commands, methods and links |

## Task 7: Expose the statistical workflow in the CLI

### Intent
Give operators one reproducible way to discover, run, inspect and report study designs.

### Implementation Steps
1. Register `add_statistical_experiment_parser(subparsers)` from `research_runner.statistical_experiment_cli` using `build_parser` in the current CLI. Use the current logging configuration and normal dispatch. Add:
   - `palimpsest-matrix statistical presets`: print canonical JSON descriptors with preset IDs, control and allowed levels, horizon, endpoint and unit.
   - `palimpsest-matrix statistical run --spec SPEC --root ROOT [--code-revision REV]`: decode and preflight the file, freeze a fresh study and execute it. Refuse to replace an existing manifest.
   - `palimpsest-matrix statistical resume --root ROOT [--code-revision REV]`: reconstruct using the frozen request and verify live provenance before dispatch.
   - `palimpsest-matrix statistical status --root ROOT`: verify manifest and ledger and print disposition and per-reason counts with no runner or same-environment requirement.
   - `palimpsest-matrix statistical report --root ROOT [--code-revision REV]`: validate retained evidence and numeric provenance, then publish the exact verified snapshot report without bootstrapping a world. Return report path, study digest and provisional/final status.
2. Keep stdout bounded machine-readable JSON. Exclude free-form reason details from status and logs; they appear in the report. Keep existing top-level help/commands compatible. Exit `0` when the requested operation succeeds, including reasoned exclusions and provisional reports; exit `2` for invalid input, busy root, provenance or integrity failures; exit `1` for operational I/O failures or unexpected execution exceptions that leave the study resumable; exit `130` for interruption. Keep diagnostics on stderr with safe error codes.

### Required Interfaces and Contracts
Only `run`/`resume` construct worlds. All root operations use the store lock. `report` creates only report artifacts; status is read-only apart from taking the lock in an existing study.

### Error Handling and Logging
Report argument errors and explicit safe code diagnostics. Avoid printing raw config, exception tracebacks, user exclusion details, or filesystem contents in logs.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_cli.py`: verify discovery, help, precise dispatch, strict spec rejection, lock contention, invalid provenance, interrupt, successful exclusions and no world construction during offline report generation (assert the constructor is never called). Check an existing `aggregate`/`status` invocation remains routable and accepts its existing arguments.

## Task 8: Qualify and document the ensemble workflow

### Intent
Demonstrate the work through production entry points and explain the resulting evidence without a single-world claim.

### Implementation Steps
1. In `tests/integration/test_statistical_experiments.py`, run the real CLI entry point against temporary research roots and native presets. Use the ecological preset with seeds `23,47,89` and levels `"10","20"`: verify all nine cells included with complete stock coverage and matched initial stock, both contrasts retain the same three seeds, and the report's paired differences and ECDF/distance agree with independent calculations from retained values. Compare at least one measured stock scalar to native capture for that assignment. Check the specified fixture exercises the allowance branch (the native `ticks_withdrawal_above_threshold` changes across allowance levels for at least one seed); do not require a positive effect, significant interval, or exact preflight scalar values. Confirm resume dispatches zero cells. Use independent roots under the same revision for a smaller deterministic twin and compare manifest, dispositions and report bytes.
2. Run science with seeds `23,47` at level `"4"`, and market and commons with seeds `23,47` and their `"on"` levels. Assert four included rows per study with complete horizon and paired bootstrap witnesses. Independently inspect native tick-zero detached facts for each arm of a seed (locations, bodies, items, complete resources, registrations); reconcile one event-count outcome per event preset with both the full receipt counts and independently counted typed events, and check representative commons stock coverage. Allow true zero or constant effects. Test one reasoned protocol exclusion together with a retained genuine zero, and one real single-seed batch with `descriptive_only` result and no inferred emergence. Use fresh runners for evidence checks with the frozen assignment identity, and production fixture sources from Task 2.
3. Architecture checks verify `analysis.statistical_experiments` imports neither runner nor outer layers; no new inward imports to statistical modules in simulation, cognition, API, observer or persistence; no engine authority bypass. Run import-linter and existing matrix, version and V1 compatibility tests.
4. Complete the required `$aif-docs` checkpoint. Add a copy-ready `statistical-study-spec-v1` example with `ecology-withdrawal-allowance@1`, levels `"10","20"`, 12 explicit seeds, confidence 0.95 and empty `exclusions`; document adding a frozen `protocol_exclusion` with a reason and how to start a new study for a changed protocol. Show `presets`, `run`, `status`, `resume`, `report` including revision setup and a reduced smoke example. Explain paired mean/interval and seed selection assumptions, provisional suppression, ECDF and Wasserstein distance, standardized effect eligibility, zero variance, shared-control multiplicity, conditional estimates, failure/coverage denominators, immutable report paths, and deterministic-fake/local research limitations. Link the page in `docs/experiments.md` and the README, and record qualified test commands in `docs/development.md`.

### Required Interfaces and Contracts
Qualification proves measured observability and pipeline behavior, not a positive treatment effect. Document exploratory pointwise intervals and “no emergence inference” explicitly. Mark any blocked verification with its actual result.

### Error Handling and Logging
Test technical failures separately from treatment outcomes; no positive results or successful acceptance claims may be fabricated from skipped tests. Documentation examples use no secrets.

### Tests, Acceptance and Verification
- `uv run pytest -q tests/unit/test_statistical_experiment_*.py tests/architecture/test_statistical_experiment_boundaries.py`
- `uv run pytest -m integration -q tests/integration/test_statistical_experiments.py`
- `uv run pytest -q tests/unit/test_experiment_matrix_runner.py tests/unit/test_experiment_matrix_resume.py tests/unit/test_matrix_metric_summary.py tests/unit/test_compatibility_matrix.py tests/unit/test_v1_regression_gate.py`
- `uv run lint-imports`; lint new/changed Python paths with `uv run ruff check` and run `uv run mypy src`. Keep test coverage enabled. Expect zero new boundary or type violations and no changed legacy artifacts.

## Phase Risks and Mitigations
- A deterministic scenario can yield a null treatment contrast; qualification requires valid observations and correct analysis, not significance.
- Current repo work may contain unrelated failures; record them with commands and scope rather than changing unrelated features.

## Phase Completion Checklist
Both tasks meet acceptance criteria, focused and relevant legacy lanes are recorded, documentation is linked, and only `index.md` tracks progress.
