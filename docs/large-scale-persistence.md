[Long-horizon scalability](long-horizon-scalability.md) · [V4 Live-Population Baseline](v4-population-scale.md) · [Back to README](../README.md) · [Development](development.md)

# Large-Scale Persistence (V4-54)

V4-54 measures and bounds eight local persistence and research surfaces. It
adds no world mechanic, capability flag, event/snapshot schema, result codec,
API protocol version, external service, or SQL migration. The measured
conclusion is **keep the local modular monolith**: PostgreSQL/pgvector, the
filesystem archive and the process-local matrix/Observer consumers. No
distributed infrastructure was introduced.

## Scope and authority

Only local cost behavior changed:

- durable journal commit staging and lost-reply classification;
- bounded replay event reads merged across commit pages;
- owner-scoped memory hydration binds and unpinned inspection keysets;
- dead-owner cohort retirement;
- social-graph revision selection and relationship inspection keysets;
- organization-lineage decoded publication reuse;
- matrix worker dispatch;
- Observer admission, lightweight head reads and lossless filtered scans.

Authoritative history stays append-only. Snapshots, commits, events, archived
copies, revisions and published artifacts are never rewritten or deleted.
Retirement releases process memory only; the archive remains a verified
copy-only tier.

## Qualification method

The frozen harness is `tests/benchmarks/v4_large_scale_persistence.py` with the
opt-in lane runner in `tests/benchmarks/test_v4_large_scale_persistence.py`.
Every lane declares its primary measure and required companions before a
candidate is measured. Promotion requires:

- exact parity of objective, ordered-sequence, result and stable-output digests;
- at least 10% median primary improvement per matched fixture/seed;
- at most 5% regression on every required companion;
- at least three matched repetitions and 30 warm samples for query lanes.

A candidate that fails the gate is **rejected** and its optimization is not
retained (or, where the change is independently required for boundedness,
only that bounded behavior is kept and documented as unqualified).

The measured pair used a fresh disposable database per invocation, seeds 23,
47 and 89, five matched repetitions, 30 warm samples per query lane, Python
3.12.14, SQLAlchemy 2.0.52, PostgreSQL 17 with pgvector, and an `en_US.utf8`
database. Baseline and candidate runs alternated order within each repetition.
Source digests: baseline `9c45a2c57d259aa6…`, candidate `057fc3e194baaf09…`,
harness `6206c5525dec6411…`. The envelope is a three-seed, five-repetition
result for the listed fixtures, not a universal capacity claim.

| Surface | Outcome | Primary measure | Result | Retained change |
| --- | --- | --- | --- | --- |
| Event persistence | qualified | `journal_hash_ms` per commit | +44.5% | Reuse ordered event hashes for the tick payload; flush before commit dispatch |
| Snapshots | rejected | `snapshot_write_ms` | +1.0% (< 10%) | None; explicit projection batching was not applied because ORM flush already emits batched inserts |
| Memories | rejected | `memory_hydration_ms` | +4.3% (< 10%) | Array-bind and inspection-pushdown trials reverted; original hydration and in-Python page path retained |
| Dead-agent cold history | rejected | `cold_lookup_ms` | +1.0% (< 10%) | Legacy linear archive lookup retained; cohort retirement kept as an independent correctness/roster change |
| Social graphs | qualified | `graph_build_ms` | +45.1% | One-pass revision selection; fork-state history indexing |
| Institutional history | qualified | `institution_read_ms` | +47.3% | Two-entry, digest-keyed decoded publication cache with physical byte verification on every read |
| Experiment batches | qualified | `matrix_task_peak` | +75.0% | Fixed worker set over the ordered pending iterator |
| Observer events | rejected | `observer_db_reads_per_block` | 0.0% | Bounded admission kept independently; lightweight head read kept only after parity checks |

Parity held on every lane. The rejected lanes are retained as measured
evidence, not as passes.

## Snapshot cadence

`test_checkpoint_cadences_measure_identical_histories` measures identical
600-tick histories at cadence off, 32 and 100 (single-agent fixture):

| Cadence | Snapshots | Seek p95 | Run time |
| --- | --- | --- | --- |
| bootstrap only | 1 | 207.984 ms | 11,670.57 ms |
| 32 | 19 | 7.825 ms | 12,024.47 ms |
| 100 | 7 | 25.356 ms | 11,807.88 ms |

Cadence 32 is the smallest tested cadence whose seek/write tradeoff is useful
for this fixture (about 3% run overhead for a ~26× seek reduction). The default
remains bootstrap-only; cadence is opt-in through `RunnerCheckpointPolicy`.
Every old and new snapshot is retained. Projection inserts were measured as
already batched by the ORM multi-row flush, so no explicit batch loop was
added; a projection-row count regression would still fail the paired gate.

## Backpressure and failure semantics

- **Observer HTTP events.** `PALIMPSEST_OBSERVER_MAX_CONCURRENT_READS`
  (default 2) and `PALIMPSEST_OBSERVER_MAX_STREAM_SESSIONS` (default 16) admit
  immediately or fail; there is no waiter queue. A saturated HTTP read returns
  `503` with code `observer_overloaded`. Authenticate and validate cursor inputs
  before taking a permit.
- **Observer WebSocket.** Saturation before upgrade is a Starlette handshake
  denial (HTTP 403). After upgrade, saturation, queue overflow or a stalled
  send (10 s bound) closes with `1013`. Unsent events remain in the journal; a
  reconnect resumes from the client's last delivered occurrence, never from the
  producer's last enqueued occurrence.
- **Filtered scans.** A filtered response advances only for examined visible
  source rows. `include_scan_cursor=true` adds an opt-in `scan_cursor`
  (`after_tick`, `after_sequence`) when the 64-page budget ends with possible
  remaining history, even when zero rows matched. Legacy requests omit the
  field entirely. Hidden-event keys are never exposed.
- **Matrix.** In-memory batches run `min(max_concurrency, pending)` workers;
  durable batches remain serial. Fail-fast stops new dispatch while an
  already-started attempt completes through its normal transitions. Cancellation
  and unexpected worker failure cancel and await siblings, then re-raise the
  original exception type; no `ExceptionGroup` and no leaked tasks. Restart and
  resume reuse verified completions and never re-execute a valid cell.
- **Durable commits.** Rows are flushed before the commit is dispatched. A
  failure before dispatch keeps its definite error path. After dispatch, only a
  positive server rejection is definite; invalidated connections, transport
  failures and unknown driver errors raise `DurableCommitAmbiguity` and fence
  the writer. Cancellation before the append does not fence; cancellation once
  the append was entered fences conservatively. Recovery uses exact pinned
  journal evidence; unsupported subjective cold recovery remains
  recovery-required.
- **Memory inspection.** Unpinned memory and relationship pages push the keyset
  into SQL only on code-point-ordered databases and only for metadata.
  Manifest-pinned high-water pages and semantic-belief pages retain the
  existing in-Python path. If a deployment collation is not verified, the
  original path is used.

## Keep-local decision

The retained design was compared against the sealed pre-optimization baseline
under the same fixtures, database budget and harness. The measured evidence
covers commit hash CPU, journal append latency, snapshot write/read, owner
memory hydration, archive lookup, relationship/graph work, organization-lineage
decode, matrix scheduling and Observer read work. No external queue, broker,
distributed cache or microservice was needed to reach these results. A measured
ceiling is not by itself a capacity shortfall: no predeclared service target was
supplied that the local design failed, so the decision remains local. Revisit
only against an explicit workload requirement, not an inferred one.

## Explicit limits

- Seeds 23/47/89 with five alternated repetitions and the 32-founder/64-tick
  population fixture were executed. The 128-founder and dense 100k lanes were
  not rerun here.
- The archive binary-search, memory array-bind and memory inspection-pushdown
  trials failed the gate and were reverted; the linear reader, original memory
  hydration and in-Python memory page path remain in production. The
  relationship metadata pushdown is kept because it is collation-gated and
  parity-checked, not because it claims a separate speedup.
- The opt-in observation-parity probe reproduced the documented live/replay
  observation divergence at ticks 32 and 64 on the 32-founder/64-tick fixture.
  It records only a status and boundary labels; it does not fail the arm or
  invalidate unrelated lanes, and the objective journal parity gate still
  passed for every qualified lane.
- The Observer head/read-work optimization did not demonstrate a primary
  improvement under the chosen metric. Bounded admission and lossless scan
  cursor behavior are retained independently and verified.
- Fourteen unit tests already fail on the untouched baseline revision (docs pin
  guards, a cognitive stage-order test, and two runner/provider fixtures). They
  are unrelated to V4-54 and are not counted as passes.
- The benchmark is opt-in and metadata-only. It records no payloads, prompts,
  embeddings, credentials or DSNs.

## Reproduce

Use a disposable PostgreSQL database whose name contains `palimpsest_test`.
Each arm creates and migrates its own fresh database.

```bash
PALIMPSEST_TEST_DATABASE_URL=postgresql+asyncpg://…/palimpsest_test \
PALIMPSEST_V4_PERSISTENCE_BENCH=1 \
PALIMPSEST_V4_PERSISTENCE_VARIANT=baseline \
PALIMPSEST_V4_PERSISTENCE_SEEDS=23 \
PALIMPSEST_V4_PERSISTENCE_REPETITIONS=3 \
PALIMPSEST_SCALE_BENCH_OUTPUT=/tmp/opencode/v4-54-baseline \
uv run --frozen pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_large_scale_persistence.py -q

# Repeat in the candidate worktree with VARIANT=candidate and a separate output.
uv run --frozen python -m tests.benchmarks.v4_large_scale_persistence compare \
  /tmp/opencode/v4-54-baseline/baseline.json \
  /tmp/opencode/v4-54-candidate/candidate.json
```

The comparison CLI exits `0` only when every lane qualifies, `1` for a
rejected/incomplete/unexecuted lane, and `2` for invalid or untraceable input.

The sealed receipt alternated baseline and candidate invocations within each
repetition. Use `PALIMPSEST_V4_PERSISTENCE_REPETITION_INDEX` to run one
fixture/seed/repetition pair per process, then merge each arm:

```bash
uv run --frozen python -m tests.benchmarks.v4_large_scale_persistence merge \
  /tmp/opencode/v4-54-baseline.json \
  /tmp/opencode/v4-54-baseline-s23-r0/baseline.json \
  /tmp/opencode/v4-54-baseline-s23-r1/baseline.json
```

The opt-in live/replay observation probe is subprocess-isolated:

```bash
PALIMPSEST_V4_PERSISTENCE_BENCH=1 \
uv run --frozen pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_observation_parity_probe.py -q
```

Cadence receipt:

```bash
PALIMPSEST_SCALE_BENCH_OUTPUT=/tmp/opencode/v4-54-cadence \
uv run --frozen pytest -m 'integration and scale' \
  'tests/integration/test_long_run_checkpoints.py::test_checkpoint_cadences_measure_identical_histories' -q
```

## Operations and rollback

- Original events, commits, snapshots, archive copies, revisions and published
  artifacts are never deleted or rewritten. The archive is an explicit verified
  copy; corruption fails closed with `history_archive_corrupt`.
- Memory and relationship inspection rollback is a code revert: the original
  in-Python paths remain for pinned and non-code-point deployments.
- The organization-lineage cache is discardable and rebuildable; it verifies
  physical bytes on every request and never serves stale data after a change.
- Snapshot cadence rollback is configuration only (`checkpoint.enabled=false`
  or a larger cadence); no migration is required.
- Observer admission limits are process-local settings; restart resets active
  counters. Overload is surfaced, never silently dropped.
- Archive diagnostics: run the history verifier CLI and inspect the manifest
  digest/lane errors; never edit archived objects in place.

## See also

- [Long-horizon scalability](long-horizon-scalability.md)
- [V4 Live-Population Baseline](v4-population-scale.md)
- [Persistence](persistence.md)
- [Observer](observer.md)
- [Development](development.md)
