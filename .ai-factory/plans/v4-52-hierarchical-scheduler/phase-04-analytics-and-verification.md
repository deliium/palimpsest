# Phase 4: Detached analytics and qualification

Plan: [index.md](index.md)  
Tasks: 6–7  
Depends on: Task 3 for Task 6; Tasks 5 and 6 for Task 7

## Objective

Execute analytics only at eligible finalized boundaries and qualify the full live, recovery, replay, and analytics workflow.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/experiments/civilization_benchmark_execution.py` | `execute_stepped_benchmark_runner` | Initializes and advances the normal runner; terminal observers run after `finish_run`. |
| `src/simulation/runner.py` | `run`, `run_tick`, `finish_run`, `recover_pending_finalizations` | `ABORTED` can represent an open attempt, which cannot be passed off as a finished run; recovery placeholders are not evidence. |
| `src/experiments/cognitive_lod_capture.py` | `run_with_cognitive_lod_capture` | Bounded capture, explicit coverage and scientific-result isolation. |
| `src/analysis/` | Detached analytical packages | Calculations consume exports and cannot influence runner state. |
| `docs/{development,configuration}.md` | Verification and supported envelope patterns | Existing command, config and migration documentation surfaces. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/hierarchical_scheduler.py` | Create | Pure detached window rollup with a frozen result. |
| `src/experiments/hierarchical_scheduler_capture.py` | Create | Outer stepped composition, bounded windows and failure receipts. |
| `tests/unit/test_hierarchical_scheduler_analytics.py` | Create | Due/absent/failing work and parity. |
| `tests/architecture/test_hierarchical_scheduler_boundaries.py` | Create | Authority and dependency isolation assertions. |
| `docs/hierarchical-scheduler.md` | Create | Schedule, replay, examples and limits. |
| `docs/{configuration,development}.md`, `README.md`, `.ai-factory/{ARCHITECTURE,DESCRIPTION,ROADMAP}.md`, `AGENTS.md` | Modify | Link the documentation and update active (not historical) compatibility and roadmap status at the documentation checkpoint. |

## Task 6: Run coarse analytics outside simulation

### Intent

Give heavy work a configurable actual execution cadence without output feedback, in a normal research-run composition.

### Implementation Steps

1. In `src/experiments/hierarchical_scheduler_capture.py`, add programmatic `run_with_hierarchical_scheduler_analytics(runner, *, workload=build_scheduler_window_summary)`. Require v67 and a fresh boundary at 0; caller owns the runner. Follow `execute_stepped_benchmark_runner`'s initialize → `run_tick()` → `finish_run()` lifecycle and native stop semantics; do not keep a second list of all attempts. If `run_tick` raises, propagate it. If a receipt reports `FINALIZATION_RECOVERY_REQUIRED`, raise the runner's existing recovery-required error before calling `finish_run` or entering the workload. For other aborts, use native `run()`'s stop reason or `AUTHORITY_FAILURE` fallback; never enqueue an aborted receipt. Leave explicit recovery to the caller. Only a `FINALIZED` receipt with a matching non-null decision is evidence; a no-attempt recovery placeholder is not evidence.
2. Buffer immutable decisions for only the current `[B - analytics_interval_ticks, B)` window. Enforce an 8 MiB canonical input byte budget. At a due `B`, require exact continuous coverage, a matching schedule fingerprint and the recorded `analytics_due` bit. Deduplicate a repeated finalized receipt by absolute tick and exact decision bytes; conflicting duplicates or gaps invalidate only the current window. Invoke the workload once with a frozen `SchedulerAnalyticsWindow`; discard the window afterward. Missing coverage → `unavailable`; budget exceedance → `input_limit`. On a finalized nonfailure terminal tick, call `finish_run` before dispatching due work; skip work for cancellation or a fatal stop (use `is_failure_stop_reason`). Never synthesize a terminal result after unhandled cancellation. No initial call, catch-up burst, retry, partial terminal window, or workload on replay. Cap retained output at 1,024 latest due-window rows and report the number of evicted rows.
3. In `src/analysis/hierarchical_scheduler.py`, add pure `build_scheduler_window_summary(window)`: counts by dispatch and closed wake reason, distinct owners, number of quiet ticks (no invoked owners), and number of reflection-allowed rows, all canonically ordered. `workload` accepts only the detached window and must return the frozen bounded `SchedulerAnalyticsSummary` of that shape with the same range/identity; programmatic callers may substitute equivalent detached computation and supply no mutable runtime inputs. Invoke it only in the composition layer. Return the native `SimulationRunnerResult` plus an in-process `hierarchical-scheduler-analytics-report-v1` with bounded ordered rows (`computed`, `unavailable`, `input_limit`, `workload_failed`), configured interval and evicted count. No catalog registration or serialization into a scientific result.

### Required Interfaces and Contracts

Due markers exist for all v67 runs, even without analytics composition; execution happens only in the explicitly installed experiment composition. A workload neither invokes cognition nor feeds decisions, stop selectors, checkpoints, or authority. Workload failure cannot change the simulation result or future slots. Process-local report failure statuses describe dispatch, not committed decision accuracy.

### Requirement Evidence

Original request's coarse interval lane; `.ai-factory/ARCHITECTURE.md` separates detached analytics from simulation. V4-47 capture provides the pattern for degrading unavailable source coverage without inventing evidence.

### Error Handling and Logging

Isolate ordinary workload exceptions and bad results into `workload_failed`; do not swallow cancellation or process shutdown. DEBUG boundary, coverage length and status; WARN stable error/limit code and boundary, without exception text or owner rows.

### Tests

Use analytic intervals 8 and 16 in otherwise matched runs. Assert due calls exactly once, including due max-tick and criterion terminal boundaries and a zero-owner window. Cover cancellation before and after an applied tick, failure/abort, raised recovery-required for an open attempt (no `finish_run`/workload), and the collector consuming one genuinely recovered finalized receipt when explicitly supplied, ignoring a no-attempt placeholder and deduplicating equal receipts. Prove a partial terminal window does not run and workload failure/overflow does not suppress later windows. Compare objective events and decisions with an uncomposed twin. Test output cap/eviction and reject altered output range. Check legacy runs reject the optional wrapper but run normally.

### Acceptance Criteria

Analytics executes only on the configured finalized boundaries, records explicit coverage when it cannot run, and leaves native execution and all scheduler decisions identical.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_analytics.py tests/unit/test_cognitive_lod_capture.py tests/unit/test_civilization_analytics_capture.py` — passes with coverage enabled.

## Task 7: Qualify and document the scheduler

### Intent

Verify the actual feature entry points and publish one reproducible guide for configuration, operational rollout, and replay.

### Implementation Steps

1. Add import/authority assertions: `world`, runtime cognition, observer and clients never depend on analytics composition; `analysis` consumes frozen contracts only; no event schema or public route extension, and flag-off gates remain unchanged. Exercise one existing accepted runner artifact wrapped in v67 through initialization, real ticks, recorded decisions, coarse workload, and replay; use a recorded provider or deterministic fake for all deterministic comparisons.
2. Route the mandatory documentation checkpoint through `$aif-docs`. Document the 4/16/64 example with an accepted reflection-enabled base at HIGH or without LOD, mandatory wake/backstop spec and optional V4-51 policy. Show the misaligned MEDIUM variant and the interval-15 alternative, exact first ticks and collision outcomes, physical/work separation, `ReplayService.scheduler_decisions` range anchoring and config inputs, in-memory receipt access and the outer analytics entry point. Explain closed reasons, slot-vs-native reflection, reproducibility with recorded provider outputs, owner/byte/report and archive limits, migration order and non-lossy downgrade rule, durable replay vs cold live continuation, and the lack of capacity/timing qualification. Link from related config/development pages, `README.md` and `AGENTS.md`.
3. Update relevant AI Factory compatibility and M8 landing notes at verification time with observed results only. Verify old config, commit/archives, V1/V2 gates, native wake/routine/LOD tests, and PostgreSQL migration with coverage. Record each unavailable environment-gated lane as unexecuted; do not close M8 or claim a benchmark result.

### Required Interfaces and Contracts

All five scheduling lanes are described with absolute boundary conventions. The only new storage revision is `0018`; command/event/result codec/observer/API identities and metric-catalog size remain unchanged. Reflection can remain disabled in base configs. Trigger replay reproduces recorded decisions; external models are not rerun.

### Requirement Evidence

Original request (all lanes, naming and replay); `.ai-factory/ARCHITECTURE.md` version baselines; `docs/development.md` repo commands; `.ai-factory/config.yaml` mandatory plan tests/docs and verbose logging defaults.

### Error Handling and Logging

Qualification should explicitly exercise safe failure codes for corrupt receipt, incomplete coverage and unsupported live resume. Assert no logged receipt or provider material. Report unexecuted lanes with their missing prerequisites.

### Tests

Run all new focused tests, existing live/replay gates and the real database lane from Phase 3. Check docs commands against the documented example and points at observations 3/15 and boundary 64.

### Acceptance Criteria

A developer can configure and run the example, identify exactly why each owner ran or idled, and verify both live and replay behavior. Regression and architecture gates pass; missing external verification is explicit.

### Verification

- `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_*.py tests/architecture/test_hierarchical_scheduler_boundaries.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py` — passes with coverage enabled.
- `uv run --frozen --python 3.12.14 ruff check src tests`; `uv run --frozen --python 3.12.14 mypy src tests`; `uv run --frozen --python 3.12.14 lint-imports` — pass.
- Full unit and architecture suite and Phase 3 integration commands — pass, or record precisely any environment-gated lane that could not execute.

## Phase Risks and Mitigations

- Scientific execution becomes coupled to optional work: compare both objective and scheduler bytes with the workload disabled and with an injected failure.
- Confuse a replay due marker with a successful calculation: expose separate committed decision and detached computation statuses.

## Phase Completion Checklist

- Tasks 6–7 acceptance and verification pass; complete the docs checkpoint and update their checkboxes in `index.md`.
