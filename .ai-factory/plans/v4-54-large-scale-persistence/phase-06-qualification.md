# Phase 6: Qualification and operating envelope

Plan: [index.md](index.md)  
Tasks: 10  
Depends on: Tasks 1–9

## Objective

Publish the measured local operating envelope and the limits of what was verified.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `docs/development.md` | Verification commands | Pinned Python, coverage, disposable Postgres and opt-in integration/browser lanes |
| `docs/long-horizon-scalability.md` | Measured envelopes and operations | Precedent for retaining incomplete/censored attempts and preserving original history |
| `docs/v4-population-scale.md` | Cost centers and qualification | Same-fixture, one-change comparisons and exact parity are already required |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `docs/large-scale-persistence.md` | Create | Record workload shapes, qualification, failure semantics, configuration, and operational rollback |
| `docs/development.md`, `README.md` | Modify | Link the qualification page and give a reproducible benchmark invocation |
| `tests/benchmarks/test_v4_large_scale_persistence.py` | Extend | Run the aggregate final configuration against the sealed comparators |

## Task 10: Qualify the local implementation

### Intent

Finish with reproducible evidence for each requested surface and an explicit decision about distributed infrastructure.

### Implementation Steps

1. After the individual one-change comparisons, pair the final retained configuration against the sealed pre-optimization baseline with the same Task 1 harness, workloads and controls. Run the final paths together under read/write contention, multiple Observer clients, snapshots on/off, archived read traffic and a serial durable matrix. Require exact parity and the 5% companion/no-regression gate for the combined run; do not require an arbitrary aggregate speedup. If the combined run fails, isolate interactions by disabling or reverting one qualified trial at a time, then rerun before claiming qualification. Include interrupted writes, checkpoint boundaries, corrupt derived state, slow-client reconnect, matrix cancellation/resume, and current scheduler receipt/replay tests.
2. Record per surface the predeclared metric, baseline/candidate distributions, denominators, sample count, settings, revision and bounds, and publish only the envelope actually measured. Mark unmet parity/selection gates, deferred candidates, unavailable lanes, extinct/censored and incomplete attempts explicitly. Verify original committed bytes and digests before and after any archive or local side-index action.
3. Through the required documentation checkpoint, document existing checkpoint controls, any admitted local feature or setting, rollback to legacy query paths where applicable, how durable overload is surfaced, how to restart a matrix or reconnect an Observer, and how to diagnose archive corruption. Document that files are verified copies, runtime retirement releases only memory, and original records are retained. Keep existing externally visible protocol versions.
4. Make a keep-local decision with evidence. Explicitly compare measured write rate/tail latency, connections, I/O, storage bytes, queue/RSS, and contention under bounded local PostgreSQL/process/FS designs. A reproducible ceiling is not a capacity shortfall by itself. Escalate only against an explicit workload requirement or service target fixed before the comparison; show the observed gap and the exhausted local alternatives. If no such target is supplied, publish the measured envelope and unknowns, without inferring a requirement or an infrastructure need. The excluded-technology foundation rule still applies.

### Required Interfaces and Contracts

- No deployment-topology change, new runner/event/result protocol, scheduled async durable writes, destructive data migration, or change to owner access. Derived caches are discardable and rebuildable; authoritative history is append-only.
- Document optional controls and observed ceilings, not universal default tuning or a dense-100k claim.

### Error Handling and Logging

Qualification failures retain reproducible metadata without sensitive payloads. Distinguish unexecuted, incomplete, rejected and qualified lanes; a skipped integration prerequisite never implies a pass.

### Tests

Run full default tests plus exact targeted PostgreSQL and benchmark suites. Keep coverage enabled. Run existing Observer clients/browser acceptance if their pinned dependencies are present; otherwise classify the lane as unexecuted.

### Acceptance Criteria

All eight surfaces have evidence and outcomes; every retained performance optimization passes the matched guardrails, with verified boundedness independent of timing. The write, replay, recovery and authorization invariants pass on the real paths they govern.

### Verification

- `uv run --frozen --python 3.12.14 pytest`
- `uv run --frozen --python 3.12.14 ruff check src tests`
- `uv run --frozen --python 3.12.14 mypy src tests`
- `uv run --frozen --python 3.12.14 lint-imports`
- `uv run --frozen --python 3.12.14 pytest -m "integration and scale" tests/benchmarks/test_v4_large_scale_persistence.py tests/benchmarks/test_long_run_scale.py tests/benchmarks/test_observer_scale_scenarios.py` on disposable PostgreSQL.

## Phase Risks and Mitigations

- A single tuned run can hide cross-lane regressions; block rollout on measured combined-path degradation and preserve the one-change receipts.
- Benchmark artifacts can be mistaken for product guarantees; state resources, coverage, incomplete lanes and confidence limits next to each result.

## Phase Completion Checklist

- Report, docs checkpoint, static checks and executed/unexecuted verification receipts are recorded.
- Mark Task 10 in `index.md` after verification.
