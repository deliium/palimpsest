# Phase 3: Measure and qualify the baseline

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phase 1 and Phase 2

## Objective

Run the unchanged production paths at increasing live populations; publish a reproducible envelope whose claims follow from completed, equivalent runs and stated resource and service limits.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `tests/benchmarks/v3_support.py` | `SupportStatus`, `MIN_VERIFIED_REPETITIONS`, `MIN_WARM_QUERY_SAMPLES` | Precedent for failed-attempt accounting and evidence-qualified reports. The old envelope measures tick horizon, not active population. |
| `tests/benchmarks/v3_supervisor.py` | `run_scale_worker`, process-group termination and RSS measurement | Reuse supervised lifecycle patterns; a killed run cannot claim the last in-flight tick. |
| `docs/long-horizon-scalability.md` | Verified Envelope, Provenance | The prior generational 100k result ended extinct; it cannot qualify a population tier here. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/benchmarks/test_v4_population_scale.py` | Extend | Drive the frozen matrix in isolated workers; seal attempts, including failures and skips. |
| `tests/benchmarks/v4_population_envelope.py` | Create | Validate attempts, apply qualification rules, and emit canonical `v4-population-scale-envelope-v1` JSON. |
| `tests/unit/test_v4_population_scale.py` | Extend | Exercise the envelope independently of hardware and database availability. |

## Task 5: Implement measured target qualification

### Intent

Freeze a deterministic qualification function before the sweep so both tier escalation and the final report apply the same rules.

### Implementation Steps

1. Validate each cell before aggregation. Require completed same-seed reference/profiled pairs for all three seeds, exact parity, a full finalized horizon, intact measurement, and both Phase 1 floors in each measured tick. Only reference runs are judged on performance thresholds; a failed required profiled attempt still leaves parity unverified. Require the Phase 2 Observer/analytics coverage and complete native evidence in the research lane. Treat unrelated LLM, SQL-memory and small fixture diagnostics separately; their failure cannot veto or qualify a capacity cell.
2. With `W=32`, use resolved ticks `W..H-1` (ending boundaries `W+1..H`); no early-stop window or partial samples substitute. Per seed, divide exactly `H-W` and the completed-owner decision count from that same window by summed tick-service seconds (include research callbacks, exclude qualification probes). Also report end-to-end worker wall time separately. Record nearest-rank tick p50/p95, stage/endpoint sample counts, worker RSS peak, artifact bytes, and event/SQL/owner work counts. Report founder N, the required floor and the observed minimum of each live/active series; N alone is a fixture label, never a claim that N simultaneously stayed active. Freeze reference evaluation budgets: tick p95 ≤ 1,000 ms and measured worker peak RSS ≤ 3 GiB; research also requires warm p95 ≤ 250 ms separately for Observer state, analytics summary and analytics windows (at least 30 valid warm calls each), and ≤ 60 s for successful terminal detached analytics build/encode/first publication, excluding read probes. Publish per-seed results and worst seed p95. For profiler overhead divide profiled/reference summed service time for the **same seed and tick window**; flag >1.10. No overhead ratio is emitted on missing or mismatched data.
3. Assign `qualified` only when all required pairs pass. Assign `unverified` if no required worker entered measurement (e.g. missing DB, all setup failures or not reached); retain any setup-failure causes. Otherwise, if a pair, capability, required reading (including RSS), or threshold is missing or fails, assign `tested_incomplete` and preserve all seed/mode reasons, including mixed failures and skips. Keep attempt status separate from tier status. Select the largest consecutively qualified tier starting at 128 per lane, or `null` if 128 did not qualify. Report the first nonqualifying tier, its measured/unmeasured reasons and the observed sustained floors. Never combine backend, provider or capture modes in one claim.

### Required Interfaces and Contracts

- Add `evaluate_tier(attempts)` for pure in-sweep evaluation. Add `build_envelope(manifest_path: Path) -> dict[str, object]` and `python -m tests.benchmarks.v4_population_envelope MANIFEST OUTPUT` for sealed evidence. `build_envelope` verifies the manifest plus referenced artifact digests and calls the same evaluator. Reject unknown versions, mixed provenance, duplicates, malformed numbers, mismatched fingerprints and artifact references outside the manifest root.
- A larger tier may be explored without a smaller one in a separate run, but never promoted into the consecutive envelope. Output is a derived immutable artifact, never a runner input.

### Requirement Evidence

Original Request — scale targets from measured performance; `docs/v4-scale.md` — scale budget declarations are not capacity; `.ai-factory/ARCHITECTURE.md` — detached metrics cannot feed decisions.

### Error Handling and Logging

Emit a safe validation code and nonzero exit for invalid evidence. INFO: envelope digest and tier counts. WARN: failed threshold, missing lanes or overhead flag with numeric scope only.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/unit/test_v4_population_scale.py -q --cov --cov-report=term`: cover nearest-rank, a single floor/threshold breach, missing RSS, a measured reference with a timed-out profiled twin, unavailable-database setup, mixed completed/skipped seeds, digest mismatch, warm query under-sampling and mismatched timing windows. A diagnostic timeout must leave an otherwise qualified cell qualified.
- Confirm the in-sweep and sealed evaluators produce matching tier statuses for a known test artifact. Task 6 verifies actual measured results.

## Task 6: Run and seal the pre-optimization matrix

### Intent

Make the first experiment an immutable baseline, including failures and instrumentation overhead.

### Implementation Steps

1. Produce a preflight manifest before measurements: source revision and dirty source identity, definitions/fixtures/toolchain, CPU model and allowed cores, OS, RAM/limits, Python, database version/settings where applicable, storage kind, coverage mode, provider composition and resource budgets. Hash relevant tracked and untracked source and harness files from an allowlist without copying their contents or secrets. Record parent pytest coverage explicitly and run worker subprocesses under per-attempt `coverage run`; do not silently compare runs with dissimilar coverage or log modes. Compare fingerprints within each same-lane pair (separate measured treatment fingerprints for intentionally different backends/providers).
2. Run a 32-owner, 64-tick smoke first; then schedule 128, 256, 512, 1,024, and 2,048 requested owners, each for 128 ticks with a first-32-tick warm-up. Freeze the fixture, cadence, modes, seeds `23, 47, 89`, resource budgets and threshold policy before scheduling. Run an isolated `reference` and `profiled` attempt per seed and population/lane, alternating their order by seed position. Run workers serially; create separate fresh backend/output namespaces while retaining identical scientific identity within each pair. Do not use `pytest-xdist` for the measured rows.
3. Default per attempt: 900 s wall limit, 4 GiB worker process-tree RSS limit, 2 GiB artifact quota. Record the actual configured limits, their enforcement, PostgreSQL resource limits separately, and any unsupported resource enforcement. Setup/teardown wall time is separate from run and read-side latency. Sweep core, durable and research lanes independently; run the LLM and SQL-memory diagnostics at 128 and 512, plus the attribution-only existing fixtures specified in Phase 1. Advance within each lane only when the previous tier qualifies under Task 5; mark later rows `unverified:not_reached` after a failed tier. Optional harder trials belong to a separate manifest, with no target promotion across a gap.
4. Keep every attempt in a unique directory with finalized progress, a `measurement_started` marker, terminal status, safe counters, byte sizes and fingerprints. Start the marker immediately before the first timed tick; it is distinct from the first fully finalized heartbeat. Write pair-level parity only after the attempts seal and place it in a separate record keyed by the two attempt digests. Seal the baseline manifest with digests of both artifact classes. Never rewrite an attempt or promote partial work. If a prerequisite is missing, retain the row and reason; if the child cannot return, the supervisor publishes the terminal attempt with its last valid markers.

### Required Interfaces and Contracts

- Opt in with `PALIMPSEST_POP_SCALE=1`; require `PALIMPSEST_POP_SCALE_OUTPUT` (caller-supplied, outside the repo). `PALIMPSEST_POP_SCALE_MODE=smoke|baseline` defaults to `smoke`; changing settings produces a distinct manifest. For SQL use existing `PALIMPSEST_TEST_DATABASE_URL` and the disposable database rules.
- The declared wall budget covers the supervised worker. Publish run, catch-up/query, and detached publication timings separately. Mark RSS budgets as unenforced when detection is unavailable; do not report database RSS as part of worker RSS.

### Requirement Evidence

Original Request — baseline before optimization; `docs/long-horizon-scalability.md` — incomplete and extinct run accounting; `.ai-factory/RULES.md` — fail-closed disposable database tests.

### Error Handling and Logging

Use INFO for cell start/end, DEBUG for aggregate progress, WARN for sanitized stop codes, no output on the hot per-owner path. Keep timeouts, process exits, invalid digests, unavailable budgets, cap/coverage failure and population loss distinct. Keep partial timings diagnostic.

### Tests, Acceptance Criteria, and Verification

- Unit test duplicate attempt IDs, missing heartbeats, no-clobber, unavailable limits, dirty provenance identity, and a skipped next tier.
- Run smoke: `PALIMPSEST_POP_SCALE=1 PALIMPSEST_POP_SCALE_MODE=smoke PALIMPSEST_POP_SCALE_OUTPUT=/tmp/opencode/v4-48-smoke uv run pytest -m 'integration and scale' tests/benchmarks/test_v4_population_scale.py -q --cov --cov-report=term`. Run seed 23 reference/profiled in each available capacity lane, cross-backend and capture-off parity, plus one 32-owner same-config fake/replay pair to prove wiring; do not treat smoke as tier evidence.
- Run baseline with the same command using `PALIMPSEST_POP_SCALE_MODE=baseline` and a fresh `/tmp/opencode/v4-48-baseline` root, on the documented reference environment. Coverage stays enabled. Expect a verified baseline manifest plus explicit incomplete or unverified rows wherever measurement did not qualify. Missing access to the reference DB is a reporting gap, not an acceptable substitute for durable measurements.
- Run `uv run python -m tests.benchmarks.v4_population_envelope /tmp/opencode/v4-48-baseline/manifest.json /tmp/opencode/v4-48-baseline/envelope.json`. A second generation into another fresh file is byte-identical; every claimed target traces to all qualifying attempts.

## Phase Risks and Mitigations

- Saturation, host drift, and instrumentation overhead can masquerade as architecture behavior. Isolate processes, capture provenance, compare matching profiled twins, and publish each missing or out-of-budget lane rather than selectively rerunning failures.

## Phase Completion Checklist

- Pre-optimization artifacts are sealed and qualification is reproducible.
- Required tests pass and the index records completed tasks only after verification.
