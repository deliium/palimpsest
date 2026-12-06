# Phase 2: Execution and exclusion ledger

Plan: [index.md](index.md)
Tasks: 3–4
Depends on: Tasks 1–2

## Objective
Run the frozen roster with the normal simulation lifecycle and retain one auditable disposition for every planned assignment.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/matrix_runner.py` | `run_one_assignment` | Fresh runner pattern; matrix helper eagerly collects unrelated metrics and has no commons boundary sink |
| `src/simulation/runner.py`, `src/simulation/engine.py` | `SimulationRunner.from_config`, `run`, `detached_objective_facts`, `export_events` | Ordinary lifecycle and detached reads |
| `src/simulation/runner_models.py`, `src/simulation/models.py` | `FinalizedTickReceipt.event_count`, `ExportMetadata` | A genuinely empty endpoint can be distinguished from truncated export evidence |
| `src/experiments/commons_governance_capture.py` | `run_with_commons_governance_capture`, `CommonsGovernanceCaptureResult` | Shared exact-window capture for both arms |
| `src/experiments/matrix_manifest.py` | `FilesystemMatrixManifestStore.has_valid_completion_fingerprints` | Precedent for resume, but not suitable as proof of a scalar observation |
| `src/research_runner/composition.py` | `resolve_package_version`, `resolve_code_revision` | Existing execution provenance inputs |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/statistical_execution.py` | Create | Execute one frozen assignment and map finalized evidence into a scalar or reason |
| `src/experiments/statistical_ledger.py` | Create | Detached disposition and verified snapshot contracts shared by the store and report builder |
| `src/research_runner/statistical_experiment_store.py` | Create | Local versioned immutable manifests, attempts and evidence |
| `src/research_runner/statistical_experiment_composition.py` | Create | Provenance, start/resume loop and exclusion policy |
| `tests/unit/test_statistical_experiment_execution.py`, `tests/unit/test_statistical_experiment_store.py` | Create | Coverage, state transitions, locking and strict adoption tests |

## Task 3: Execute one finalized assignment

### Intent
Apply native admission and finalization, then distinguish true zero outcomes from missing or unqualified evidence.

### Implementation Steps
1. Export `execute_statistical_assignment(assignment, endpoint, expected_config_fingerprint)` from `experiments.statistical_execution`. Verify the bound config before construction. Use a fresh `async with await SimulationRunner.from_config(...)`; do not install arbiters, inject commands, or change provider/network settings. Before the first tick, verify boundary zero and retain `objective_projection_hash(runner.final_objective_projection())` as a body projection witness; the exact scenario and config proof remains in Task 1. Adoption and reporting compare all available witnesses for the same numeric seed across arms, including runs later excluded for endpoint reasons. A disagreement fails the study as a matching integrity error.
2. Require `RunnerStopReasonCode.MAX_TICKS`, `ticks_committed == horizon`, matching result run ID and finalized receipt ticks exactly `[0, horizon)` with no gaps or duplicates for every endpoint. For science and market, call `await runner.run()` and then read `runner.engine.export_events()` while still open. Check export metadata against the assignment (run ID, seed, stochastic identity and derivation version) and require each `WorldEvent.run_id` to match; mismatch is an integrity failure. For every receipt tick compare `event_count` to the full number of exported occurrences at that tick, before filtering; use exact integer `WorldEvent.tick` and `sequence` and require unique occurrences and no event outside the finalized window. Count only matching typed `WorldEvent.details` (`ExperimentResolved` or `ExchangeCompleted`). An empty endpoint count is zero only after these checks.
3. For commons and the ecology sweep call `run_with_commons_governance_capture(runner, stock_ids=(SHARED_POOL_STOCK_ID,))` instead of a separate `run()`. Require the same horizon and matching run. Select the `objective_sustainability` lane with `COMPLETE` and expected/usable equal to horizon, and the one stock row with `covered_stock_ticks == horizon` and a finite non-null `mean_end_stock_over_baseline`. Ignore subjective/welfare coverage for this endpoint; social inapplicability is expected when governance is off. Missing, partial, non-finite, or invalid evidence never yields zero.
4. Return detached `StatisticalRunOutcome` with run ID, config fingerprint, stop code/tick count when available, initial body witness when available, and either the typed scalar with endpoint and coverage counts or an exclusion code. Check event counts are exact non-negative integers and stock ratios finite non-negative. Persist no raw events, actors, owner ledgers, logs, or provider payloads.

### Required Interfaces and Contracts
Success requires the fixed finalized horizon; no doubling of runs for capture. Inclusion eligibility is defined before observing the scalar; never exclude a zero, outlier, extinction at complete horizon, or uninteresting trajectory.

### Error Handling and Logging
Map fatal stops to `runner_non_success` with closed native stop code, nonfatal wrong-stop or short horizon to `incomplete_horizon`, capture/receipt gaps or event-count shortfalls to `missing_endpoint_evidence`, duplicate or out-of-window event evidence and invalid scalars to `invalid_endpoint_evidence`. Fail the operation on identity errors. Handle a returned `CANCELLED` stop and a raised `CancelledError` as interruption, leaving the attempt resumable. An unexpected exception during construction, execution, or collection fails the operation with a safe `execution_error` and leaves the latest `running` row for resumption. Never turn an arbitrary exception into a terminal exclusion; do not persist or print its text or traceback. Log run ID, endpoint ID, coverage counts, and safe reason code only.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_execution.py`: fixture-backed evidence mapping for true zero and real count, incomplete horizon and failed stop, wrong run/config/seed, unexpected occurrence tick, a deleted event in an otherwise finalized export, a duplicate occurrence, and complete versus partial stock coverage. Verify path only runs once and all stock arms select the same stock ID. Task 8 verifies native captures and tick-zero equality on real runners.

## Task 4: Persist the roster and run dispositions

### Intent
Keep verified included/excluded decisions immutable across retries and make absence, pending work, and corruption distinguishable.

### Implementation Steps
1. In composition resolve package version and an explicit `--code-revision` or `PALIMPSEST_CODE_REVISION` using existing helpers. Require a 7–64 hexadecimal revision token for execution, record Python version plus installed NumPy/SciPy versions in frozen provenance, and require exact provenance and re-frozen manifest for resume. Document the supplied revision is operator-declared and runs should come from that clean revision. Reports recompute with matching provenance and never load the runner.
2. Store one study under the user-provided root; use `manifest.json`, `cells/<frozen-run-id>.json`, `reports/` and `.lock`. Use one non-blocking POSIX `flock` context per public root operation, Linux/native local POSIX only; lock never unlinks or resets. Use the same descriptor to hold the lock through verification and writing. `run` may initialize the layout under the lock; `resume`, `status`, and `report` never initialize a missing study. Publish by fsync of same-directory `.pending-<final-basename>`, atomic rename under the lock and directory fsync. Recognize only scratch names derived from allowed targets; read-only operations ignore them, writers may clear stale regular scratch files under the lock before reuse, and malformed names or symlinks fail closed. Never decode or adopt a scratch file. If interrupted during initial publication with no manifest and no published cell/report data, `run --spec` may start again; if manifest is present use `resume`. No overwrite of a manifest, terminal row, or published report. Use canonical bounded reads (manifest/report ≤2 MiB, each cell ≤16 KiB); reject duplicate keys, unsafe path/symlink artifacts and undocumented keys. A digest envelope over each disposition body binds it to the manifest digest, run key, config fingerprint and endpoint revision. Before skip, verify all invariants against the frozen roster; corruption is never treated as absence. Document these checksums as integrity checks in a trusted research directory.
3. `statistical-study-cell-v1` has an attempt count and `running`, `included`, or `excluded` state. No file means `pending` (or virtual `excluded/protocol_exclusion` when the design predeclared it; never execute it). Under the study lock persist `running` before dispatch, then write immutable `included` or `excluded` with its reason and safe run metadata. After a lost process the next lock owner reports any `running` row as `interrupted`; on `resume`, replace it with the next `running` attempt and run from tick zero under the same stable run identity. Completed terminal rows are never retried in the same design; no implicit retry on an ordinary failure. User cancellation leaves the row `running`. A missing, busy, or corrupted study is an operational failure, not a scientific exclusion.
4. Run sequentially in roster order, continuing after a normally excluded cell. Preverify all retained rows and witnessed per-seed matches before further dispatch, and verify a new witness against earlier matched arms before sealing. Leave the current attempt resumable on interruption, unexpected error, or failed seal; preserve any already-published terminal result. Snapshot reads derive exactly one disposition per roster row, computing counts from those rows. Export immutable `StatisticalLedgerSnapshot` and disposition DTOs from `experiments.statistical_ledger`; the store populates them after validation and Task 6 consumes them without importing `research_runner`. Avoid holding world objects after each cell.

### Required Interfaces and Contracts
Expose `run_study`, `resume_study`, `read_ledger` in `research_runner` composition/store. The strict reader validates state-specific fields after validating the digest: `running` carries only identity plus a positive attempt and never a scalar; `included` requires `MAX_TICKS`, complete endpoint-appropriate horizon coverage, a bootstrap witness and a correctly typed scalar; `excluded` has no scalar and requires a reason allowed for its coverage and stop fields. Protocol exclusions are virtual and derive their mandatory detail from the frozen manifest; reject any persisted cell for such a run. `pending` and `interrupted` are not terminal exclusions. Publish no free-form failure strings.

### Error Handling and Logging
Integrity, incompatibility, lock and I/O errors fail closed before skip or publication. Log manifest digest prefix, run ID, attempt transition, safe reason and counts. Do not log custom exclusion detail.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_store.py`: independent-process lock contention; retry under same ID after cancellation or unexpected exception; resume skips verified terminals; reject invalid JSON, hash, identity, extra cell files, symlinks or attempted overwrite. Exercise interruption after scratch fsync before manifest rename and after cell rename before writer exit. Verify legitimate scratch is ignored and recoverable, provenance mismatch and protocol exclusion never dispatch, and remaining cells run after a terminal exclusion.

## Phase Risks and Mitigations
- Crash after an in-memory run but before terminal publication: replay the same frozen assignment from tick zero; do not adopt a partial in-memory result.
- Asymmetric technical failure: retain its exact reason and seed rather than manufacturing a comparison.

## Phase Completion Checklist
Both tasks meet acceptance criteria, focused tests pass with coverage enabled, and only `index.md` tracks progress.
