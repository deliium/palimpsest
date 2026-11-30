# Phase 2: Durable journal and snapshots

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Tasks 1–2

## Objective

Reduce redundant journal work and qualify snapshot cadence while preserving atomic, ordered, replayable writes.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `src/simulation/service.py` | `PersistentSimulationService.resolve_tick`, `DurableCommitAmbiguity` | Builds/verifies candidate, then swaps engine state; ambiguous writes fence the writer |
| `src/persistence/sqlalchemy.py` | `SqlAlchemyTickJournalRepository.append_tick`, `_build_tick_commit`, `_insert_snapshot_graph`, `_load_snapshot_graph` | Per-run lock, exact retry checks and one transaction; snapshot canonical bytes and normalized projections |
| `src/simulation/journal.py`, `src/simulation/replay.py` | `hash_tick_events`, `hash_tick_payload`, `ReplayService._iter_verified_batches` | Existing digest contract; verifier currently reads event pages per tick |
| `src/simulation/runner.py`, `src/simulation/runner_models.py` | `_commit_tick`, `RunnerCheckpointPolicy` | Cadence is opt-in; bootstrap-only default |
| `src/simulation/runner.py` | `_settle_event_driven_commit`, `recover_pending_finalizations` | Attempt-aware runs shield the commit; the ordinary path and service cancellation need their own verification |
| `docs/long-horizon-scalability.md` | Checkpoint cadence pair | Existing 600-tick sweep: cadence 100 used seven snapshots, 70 ms seek vs 717 ms bootstrap-only in that workload |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/journal.py`, `src/simulation/service.py`, `src/persistence/sqlalchemy.py` | Modify | Hash reuse and conservative lost-ack classification in the adapter |
| `src/simulation/replay.py` | Modify | Merge bounded event and commit pages using existing keyset ports |
| `src/simulation/runner.py` | Modify if required by the recovery tests | Preserve durable pending-owner recovery and report an unknown attempt without inventing subjective continuation |
| `tests/unit/test_replay_bounded_reads.py`, `tests/unit/test_persistent_simulation_service.py`, `tests/unit/test_hierarchical_scheduler_replay.py` | Extend | Codec parity, bounds, failure and fencing regressions |
| `tests/integration/test_replay_bounded_reads.py`, `tests/integration/test_long_run_checkpoints.py` | Extend | Real PostgreSQL faults, parity and snapshot measurements |

## Task 3: Optimize the atomic journal path

### Intent

Reduce SQL work or serialization cost without adding asynchronous write queues or changing transaction meaning.

### Implementation Steps

1. In `append_tick`, retain the advisory lock, exact by-key/by-tick retry behavior, predecessor check and one write transaction. Explicitly flush staged rows before dispatching `commit()` so pre-commit failures retain current definite error paths. After dispatch, classify failure as definite only when the driver positively reports a server rejection; otherwise map DB/transport failures to `DurableCommitAmbiguity`. Never infer rollback from an invalidated connection or a failed cleanup. At `PersistentSimulationService.resolve_tick`, catch `CancelledError` separately: cancellation during the preliminary read does not fence, but once `append_tick` was entered and until its receipt is applied, conservatively fence and re-raise cancellation. Keep the scheduler's shielded settlement behavior. On either runner path, retain durable owner commands and never mark them aborted or acknowledge them from a fenced or unverified head. Recover only through exact pinned journal evidence and existing supported replay/finalization modes. An unprovable or unsupported cold subjective recovery remains recovery-required.
2. Trial one hash optimization: split payload hash construction into a helper in `simulation.journal` consuming the already computed ordered event hashes and the unchanged payload metadata. Preserve the current raw-event helper for existing callers and golden vectors; use the new path in `resolve_tick` and `_build_tick_commit`, each with its own independently computed ordered hashes. Publish an aggregate commit-byte/hash comparison including legacy and scheduler versions.
3. Trial one read optimization in the keyset verifier: for each bounded commit page, open one ordered event iterator over that page’s inclusive first/last tick bounds (translate to the port’s existing range convention). Pull bounded event pages lazily and merge against ascending commits, keeping one page and at most one tick’s event buffer. Compare the next event’s tick even for zero-event commits; reject rows outside verified coverage, missing/extra rows, gaps, bad hashes, wrong sequence, and nonprogressing cursors. Verify an entire tick before yielding it. Keep the legacy adapter path if either keyset port is unavailable; do not remove total replay history residency or truncate a single large tick. Measure SQL statement count plus bytes/RSS separately from the hash trial.

### Required Interfaces and Contracts

- Same service and repository ports, commit and event bytes, idempotency behavior, outbox and snapshot boundaries, and `0018` scheduler receipt semantics. Caller awaits the durable append; one commit in flight per run through existing ownership/locking. No multiple-tick commit batching.
- Promote each performance trial separately under Task 2; land the verified lost-ack correction independently.

### Error Handling and Logging

Keep existing closed codes for conflict and corruption; use the ambiguity error and safe run/tick identifiers for lost replies. Record aggregated pages, rows and lock/wait spans in profiling; no payload or SQL bind logging.

### Tests

Inject definite failure before flush and after flush before commit, a lost response after a real PostgreSQL commit, and cancellation both before append and while the returned receipt is withheld. Exercise the ordinary durable runner and the shielded scheduler path with the pending repository: assert exact objective head/receipt, unresolved commands preserved, no premature owner ack, no second append while fenced, and supported recovery once the journal is verified. Cover legacy and scheduler hashes, tick-split pages, sparse/dense and eventless histories, unexpected zero-tick rows, corrupt anchors, limits and same-run competing writers.

### Acceptance Criteria

Verified hashes and observable replay are byte-identical across qualified candidates; any uncertain write fences until recovery; the retained candidate beats its predeclared baseline.

### Verification

`uv run pytest tests/unit/test_persistent_simulation_service.py tests/unit/test_replay_bounded_reads.py tests/unit/test_runner_finalization.py tests/unit/test_hierarchical_scheduler_replay.py` and `uv run pytest -m integration tests/integration/test_replay_bounded_reads.py` on disposable PostgreSQL.

## Task 4: Qualify snapshot cadence and projection writes

### Intent

Reduce checkpoint cost or seek distance without changing snapshot authority or defaults.

### Implementation Steps

1. Extend the existing PostgreSQL cadence fixture to include bootstrap-only, 32 and 100; capture commits, maximum replay distance, canonical bytes, projection insert statements/rows, write latency, lock scope, snapshot load and seek percentiles. Use both the real passing smoke fixture and the existing dense objective fixture that meets Task 2; report separate results.
2. If snapshot normalized inserts are measured as a material cost (at least 10% of checkpoint write span), trial fixed-size batches of up to 500 rows per normalized table inside `_insert_snapshot_graph`. Keep the existing parent flush, FK-dependent table order and canonical payload/anchor verification; construct batches from the same ordered projection iterables. Keep the original path if round trips are already batched or the trial fails the paired gate. Do not alter `_load_snapshot_graph`’s canonical verification or substitute normalized rows for the source of truth.
3. Publish the smallest measured cadence whose seek and write tradeoff is useful for each fixture as an explicit deployment recommendation, alongside all measured alternatives. Leave bootstrap-only default unchanged. Retain every old and new snapshot.

### Required Interfaces and Contracts

- Current checkpoint policy and persisted format, existing nearest-at-or-before index, historical/off-by-one and manifest anchor semantics. No background snapshots, deletion, new schema, or cold subjective resume.

### Error Handling and Logging

A failed projection insert aborts the whole checkpoint tick. Record only bounded operation/cadence/count metadata and closed failure codes.

### Tests

Verify canonical event and projection identity across cadences, normalized row parity, exact snapshot bytes at matching ticks, restore across checkpoint boundaries, mid-batch rollback, and corrupt canonical payload failure.

### Acceptance Criteria

Measured cadence/seek/write tradeoffs are reproducible; any retained projection batching is atomic, parity-checked and qualified.

### Verification

`uv run pytest -m integration tests/integration/test_replay_bounded_reads.py` and `uv run pytest -m "integration and scale" tests/integration/test_long_run_checkpoints.py::test_checkpoint_cadences_measure_identical_histories`.

## Phase Risks and Mitigations

- Range reads may hide orphan rows if eventless commits are skipped; verify the full covered event stream, including empty ticks.
- A rolled-back local transaction after losing the reply cannot prove the database did not commit; fence instead of advancing or blindly retrying.

## Phase Completion Checklist

- Journal and snapshot parity, rollback, and qualification receipts are recorded.
- Mark Tasks 3–4 in `index.md` after their checks pass.
