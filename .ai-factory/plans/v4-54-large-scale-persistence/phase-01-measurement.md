# Phase 1: Baseline and correctness oracles

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Make admission to each optimization lane reproducible and falsifiable before changing production paths.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `docs/v4-population-scale.md` | Cost centers and follow-up criteria | 4,008 statements on the durable smoke profile; reported observation divergence, 128-founder candidate rejection, and one-change comparison thresholds |
| `docs/long-horizon-scalability.md` | Measured envelope and query latency | Existing 10k envelope, dense 100k incompleteness, and bounded archive/query fixtures |
| `tests/benchmarks/test_long_run_scale.py` | `test_durable_long_run_scale_baseline` | Existing disposable PostgreSQL durable workload |
| `tests/benchmarks/test_v4_population_scale.py` | `test_population_scale` | Profile supervision and exact durable/live observation oracle |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/benchmarks/test_v4_large_scale_persistence.py` | Create | Opt-in baseline/candidate benchmark entrypoint and lane runners |
| `tests/unit/test_v4_large_scale_persistence_evidence.py` | Create | Gate, parity, report and fixture tests independent of PostgreSQL |
| `tests/benchmarks/v4_large_scale_persistence.py` | Create | Benchmark-only counters, paired comparison, and safe artifact encoder |
| `tests/integration/test_scaled_world_persistence.py` | Extend | Lock independent live/restored observation and journal parity checks to a small real durable case |

## Task 1: Seal baseline evidence

### Intent

Separate journal, snapshot, memory, history, and consumer costs rather than drawing a capacity conclusion from an inclusive tick profile.

### Implementation Steps

1. Build the suite by reusing existing scale fixtures and disposable PostgreSQL setup. Use the 32-founder/64-tick seed-23 fixture as smoke; add the same fixture at seeds 47 and 89 for durable pairs. Measure matched checkpoint cadences independently (off and 32); use direct reproducible 10k/100k-event or revision fixtures for storage/query scale without equating them with 10k/100k-tick populated runs. Exercise hot and archived history; observe late selective and unfiltered pages, reader/write contention, slow subscribers, and matrices at 1 and 4 workers (durable remains 1). Use 128-founder and dense 100k runs only as separately reported qualification attempts.
2. Instrument stage timing and counts outside domain behavior: SQL round trips and rows, statements/commit, event bytes and ordering, snapshot encode/write/load/replay spans, memory candidates and ordered results, archive reads/bytes, graph revision rows decoded, institutional pages, matrix tasks/manifest writes, Observer read pages, queue high-water/disconnects, and worker RSS. Record pool checkout wait and peak connections alongside service timings. Capture cold and warm separately; use fresh namespaces per pair, exclude warmup, collect at least 30 requests for warm query p95 per repetition and three matched repetitions. Alternate baseline/candidate order on the same host/database budget and record source identity, dependencies/runtime, fixture and comparison IDs, iteration counts, timing/RSS and configured timeouts.
3. Commit the benchmark harness and its fixture definitions before production edits. Run the same frozen harness in separate baseline and candidate worktrees derived from that point. For later trials, both sides include the accepted prerequisite changes; their only production delta is the named candidate. Use `PALIMPSEST_SCALE_BENCH_OUTPUT` for reports (test temporary directory by default) and a benchmark-only `PALIMPSEST_V4_PERSISTENCE_VARIANT=baseline|candidate` label; the label must not switch production behavior. Run base/candidate in alternating order within each repetition. Seal a pair manifest with actual revision/source digest, harness digest, lock/runtime identity, workload identities, clean namespace policy, and artifact digests. Give each trial a fresh output directory. Pass the two report paths explicitly to `python -m tests.benchmarks.v4_large_scale_persistence compare BASELINE_JSON CANDIDATE_JSON`; reject missing, duplicated or mismatched pair keys rather than intersecting partial reports.
4. Persist outcomes and cost denominators. Use `unexecuted` for a missing prerequisite with no attempt, `tested_incomplete` for a failed/timed-out attempt or missing required samples, `rejected` for failed parity or thresholds on a complete pair, and `qualified` only when both pass. Distinguish a measured zero from a missing sample.

### Required Interfaces and Contracts

- Benchmark lanes: `events`, `snapshots`, `memories`, `cold_history`, `social_graphs`, `institutional_history`, `matrix`, `observer`; each has baseline and optionally candidate samples keyed by fixture, seed, and repetition.
- Benchmark configuration and instrumentation are outside runner schema and never affect commands, ordering, seed identities, or committed bytes. No payloads, trace content, credentials or DSNs in reports.

### Error Handling and Logging

Log per-lane start/end and bounded counters at DEBUG; emit one WARN for an incomplete lane, with revision, fixture, and reason. Stop workers on timeout and retain completed evidence.

### Tests

Unit-test missing, zero, non-finite and partial samples, unstable fixture identity, and report round trip. Reuse durable baseline and population scale tests for real fixtures; no timings as unit assertions.

### Acceptance Criteria

One reproducible command records baselines or explicit lane failures for all eight surfaces with enough metadata to repeat valid comparisons.

### Verification

`uv run pytest tests/unit/test_v4_large_scale_persistence_evidence.py` and `uv run pytest -m "integration and scale" tests/benchmarks/test_v4_large_scale_persistence.py tests/benchmarks/test_long_run_scale.py` with `PALIMPSEST_TEST_DATABASE_URL` configured for a disposable database. Run the new benchmark with the phase's variant/output settings in each worktree, then use `uv run python -m tests.benchmarks.v4_large_scale_persistence compare BASELINE_JSON CANDIDATE_JSON`.

## Task 2: Gate promotion on exact parity and matched comparison

### Intent

Avoid treating loss of data or a previously divergent oracle as a speedup.

### Implementation Steps

1. Compare canonical committed events, hashes, outbox cursors, checkpoint anchors and scheduler receipts, recovered pending finalization, ordered memory scores with existing quantization, and live-versus-restored observations at non-checkpoint/checkpoint boundaries. Compare complete ordered archive/read-model results and matrix artifact identities; compare Observer cursors, visible events and terminal frames, with replay after slow-consumer disconnect.
2. Reproduce the documented SQL observation mismatch on the smallest feasible existing generational fixture across admission and checkpoint boundaries; capture only differing field classes and digests. Record it separately from a candidate regression. A failing real baseline blocks qualification for the affected combination; use a smaller real passing fixture for independently valid lanes. Leave the 128-founder cognitive candidate limit and unrelated pre-existing replay algorithm defects for separately scoped work unless the chosen optimization itself introduces a regression.
3. Declare the primary metric, companion metrics, direction, required fixture/seed pairs, and minimum sample count before running the candidate. For a lower-is-better metric compute the per-pair improvement as `(baseline - candidate) / baseline` for a positive baseline; invert the numerator for higher-is-better. Take the median over the matched repetitions per required fixture/seed, with at least 10% primary improvement and at most 5% regression on each required companion. A zero primary baseline cannot demonstrate relative improvement; for a zero companion baseline require no adverse movement, and treat zero-to-zero as unchanged. Reject non-finite values and invalid denominators; do not pool latency samples across fixtures or skip a failed required pair. Implement deterministic bounded-admission and correctness tests separately; if a performance candidate fails, ship only independently verified bounds/correctness changes or retain the original path and document the trial.

### Required Interfaces and Contracts

- Baseline/candidate comparisons use the same fixtures, data volumes, modes and workload; threshold values are plan acceptance criteria, not runtime settings.
- No approximation, candidate truncation, relaxed oracle, or disabled coverage to obtain a pass.

### Error Handling and Logging

Record `parity_mismatch`, `baseline_unverified`, or `performance_gate_failed` with safe lane, fixture and field/metric identifiers. Keep divergent artifacts for inspection under the test output location.

### Tests

Test exact threshold boundaries, both metric directions, missing and duplicate pairs, zero baseline, harness/source identity mismatch, immutable-history corruption, observation-only divergence, sequence drift and false empty/complete classification. Run a real SQL capture/replay parity case with eventless ticks and at least two snapshot boundaries.

### Acceptance Criteria

A speedup without parity or a comparison missing evidence always fails qualification; a documented independent baseline failure is visible and does not invalidate unrelated verified lanes.

### Verification

`uv run pytest tests/unit/test_v4_large_scale_persistence_evidence.py` and `uv run pytest -m integration tests/integration/test_scaled_world_persistence.py`.

## Phase Risks and Mitigations

- Inclusive spans double-count nested work; report both stage scope and denominators.
- Thin prefixes or extinct populations hide live write cost; identify final population and qualifying measured window explicitly.

## Phase Completion Checklist

- Baseline artifact and qualifying fixture identities are captured before performance edits.
- Parity tests pass and any independent known divergence has a reproducible receipt.
- Update only the corresponding task checkboxes in `index.md`.
