# Phase 3: Durable decision replay and archives

Plan: [index.md](index.md)  
Tasks: 4–5  
Depends on: Tasks 1–3

## Objective

Persist each selected schedule decision atomically with its physical tick and read it back exactly, including idle ticks, from live or archived history.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/simulation/service.py` | `PersistentSimulationService.resolve_tick` | Drafts candidate, binds checkpoint, verifies durable commit, then applies live. |
| `src/persistence/sqlalchemy.py` | `append_tick`, `_build_tick_commit`, `_commits_equivalent`, `_tick_commit_orm` | One locked atomic commit; ordinary event rows and checkpoint already share the transaction. |
| `src/simulation/journal.py` | `compute_commit_hash`, `StreamedTickCommitVerifier`, `_decode_tick_commit` | Every commit producer and replay verifier must agree without rehashing legacy history. |
| `src/simulation/replay.py` | `_iter_verified_batches`, `_iter_commit_range` | Verified pages require a left anchor; the current helper accumulates all commits and assumes the normal 100-record page size. |
| `src/simulation/branch_service.py` | `create_research_fork`, `materialize_objective_fork`, `rematerialize_tick_append` | The high-level fork has the parent runner config; the current materializer creates the child before checking individual parent payloads. |
| `src/simulation/history_archive.py`, `src/persistence/history_archive_filesystem.py` | `COMMIT_SEGMENT_BYTES`, `_commit_lane`, `FilesystemHistoryArchiveReader` | Commit segments use the existing persistence codec; the 512 KiB default is smaller than the proposed receipt ceiling. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/{persistence,journal,service,runner,replay,branch_service,compatibility}.py` | Modify | Wire the optional decision through append, replay, verification and forks; extend compatibility. |
| `src/simulation/history_archive.py`, `src/persistence/history_archive_filesystem.py` | Modify | Fit max-size scheduler records under default archive settings and retain strict explicit limits. |
| `src/persistence/{orm,sqlalchemy,readers}.py` | Modify | Store and read canonical decision bytes atomically. |
| `alembic/versions/0018_scheduler_tick_decision.py` | Create | Add the nullable, bounded receipt column to the tick primary-key row. |
| `tests/unit/test_hierarchical_scheduler_replay.py`, `tests/integration/test_hierarchical_scheduler_journal.py` | Create | Golden legacy hashes, exact replay, fork/archive, corruption and atomicity. |
| `tests/{unit/test_alembic_head_pin.py,unit/test_v4_migration_plan.py,architecture/test_v4_architecture_invariants.py,integration/test_migrations.py}` | Modify | Distinguish new live head from historical 0017 assertions; audit other active head assertions by symbol. |

## Task 4: Commit scheduler decisions atomically

### Intent

Prevent a crash from separating a physical commit from its scheduling decision, even when there are no commands or owner finalization rows.

### Implementation Steps

1. Add optional typed `scheduler_decision` fields to `TickAppendRequest` and `TickCommit` in `src/simulation/persistence.py`; require exact decision tick match. In `_commit_tick`, forward the staged decision to `PersistentSimulationService.resolve_tick`; preserve non-scheduler call shapes. Bind the scheduler expectation at both `PersistentSimulationService` construction sites in `runner.py` from the accepted runner config: presence and matching schedule/calendar are mandatory on enabled writes and a decision is forbidden on legacy writes through the service. Check this before candidate preparation or append. The service binds the expected commit/checkpoint and verifies the returned decision and commit identity before applying the candidate.
2. Add Alembic `0018` (`down_revision = "0017"`): nullable `tick_commits.scheduler_decision` `BYTEA`, no default, no backfill, check `octet_length` from 1 through 1 MiB when present. Use the existing `(run_id, tick)` primary key for indexed reads. Refuse downgrade while any non-null row exists; lock against concurrent writers before checking and dropping the column. Otherwise dropping the column restores the legacy schema. Update `ALEMBIC_HEAD_REVISION` and active assertions (including users of the default head in `simulation.migration_plan`); retain historical checks for 0017's HNSW work. The durable persistence requirement justifies the additive migration: observation cues cannot be reconstructed reliably, and current owner-scoped pending rows do not cover quiet or zero-owner commits.
3. Extend the hash document in `compute_commit_hash` only when a decision is present with `scheduler_decision_sha256` of the canonical receipt bytes. Keep legacy hash preimages and objective event `payload_hash` unchanged. Use the same helper in the service, SQL builder, streamed verifier, and branch rehasher. Persist bytes in the existing append transaction; decode/validate on read. Include typed decision equality in idempotency and same-tick conflicts. An interrupted caller after live apply can recover only against the staged receipt and verified applied result; an append response lost before live apply leaves any committed receipt readable but fences continuation. Migrate before deploying code that maps the column; do not enable durable v67 in an earlier commit.
4. In `journal.py`, write a distinct `tick_commit_scheduler_v1` record tag with the old exact data keys plus mandatory `scheduler_decision` (the structured canonical document). Extend the tag decoder/expected-type lookup to map both tags to `TickCommit`, with strict key sets. The old tag is emitted byte-for-byte only when absent. The physical event schemas, snapshot codecs, pending-finalization codecs, and world fold remain as before.

### Required Interfaces and Contracts

`NULL` means legacy commit when no scheduler contract is expected. V67 requires one decision on every committed tick; it does not mean finalization completed. The decision has no FK to subjective rows and does not grant world authority. An identical retry returns the existing commit; a divergent receipt for the same tick or idempotency key is a conflict even with identical objective events.

### Requirement Evidence

Original request requires preserved trigger decisions; `.ai-factory/ARCHITECTURE.md` “Requirements for later changes” permits a proven persistence/indexed-inspection need. `.ai-factory/ROADMAP.md` M8 restriction on speculative migrations is satisfied by the append-only indexed replay requirement; historical 0017 runs are neither rewritten nor backfilled.

### Error Handling and Logging

Invalid bytes, mismatched tick/hash, write errors, conflicts, or returned receipt mismatch follow the existing commit rejection/fencing path. DEBUG records decision presence, tick and row count; WARN/ERROR records stable conflict/persistence codes. Do not log bytes, owners, or SQL exception payloads.

### Tests

Unit: golden legacy encode/hash, strict new tag, invalid/mutated descriptor and extra keys. With the real service and an injected repository, contrast rollback before commit, lost response after SQL commit but before service apply, and cancellation of the caller while the shielded service finishes applying. A missing/divergent receipt must not advance live pointers; recovered live application emits the exact staged decision with no second invocation. PostgreSQL: advance 0017→0018 with pre-existing rows; verify bytes/hash unchanged; write ordinary, zero-submission and empty-owner scheduler ticks via a fresh v67 runner. Prove rollback, exact retry equality and conflict on a single edited reason. Test the guarded downgrade and the safe empty downgrade using disposable DB fixtures.

### Acceptance Criteria

Every opted-in applied commit authenticates one exact scheduling decision. Failed writes leave neither a tick nor a decision. Prior histories remain readable and unchanged.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_replay.py tests/unit/test_alembic_head_pin.py tests/unit/test_v4_migration_plan.py` and `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m integration -q tests/integration/test_hierarchical_scheduler_journal.py tests/integration/test_tick_journal.py tests/integration/test_migrations.py` — pass with coverage enabled on a disposable `palimpsest_test` database. A skipped DB lane is unexecuted, not a durability pass.

## Task 5: Read exact decisions through replay and forks

### Intent

Make replay reproduce scheduling evidence without invoking cognition, analytics, or external providers.

### Implementation Steps

1. Add programmatic `ReplayService.scheduler_decisions(run_id, *, start_tick, end_tick_exclusive, config)` yielding ordered `(CommitHash, SchedulerTickDecision)` pairs from a verified half-open range. Require a v67 config and existing run; validate exact nonnegative integer bounds, `start <= end <= pinned_head.next_tick`; an empty valid range yields nothing. Anchor tick 0 at the verified bootstrap revision and its null predecessor; for a nonzero start use the exact same-run commit at `start - 1` for predecessor hash and resulting revision. When ending at the pinned head, compare the final commit to its pinned hash; when ending earlier, check the immediate successor's back-link and base revision. This authenticates the range relative to trusted journal anchors, without claiming to reverify the unrequested prefix. Reject gaps, bad digests, missing or wrong-schedule receipts. A suffix's final anchor check is part of stream completion. No new HTTP/WebSocket surface.
2. Reuse existing keyset iteration and `StreamedTickCommitVerifier`, feeding event pages without materializing per-tick event tuples for this read. Cap scheduler commit pages at four rows and retain only the current page, rolling predecessor/revision, and counters. Do not call `_iter_verified_batches` with a growing `last_commits` list; for ordinary bounded objective replay, replace that list's append with retention of the latest commit only and use the small commit page for scheduler-bearing history. Traverse the requested commits independently of any newer objective snapshot. Never infer missing data or invoke policy.
3. In `create_research_fork`, pass the expected parent runner config (already available) to `materialize_objective_fork`. For scheduler-bearing forks, preflight the complete prefix from tick 0 through `fork_tick - 1` against that config and the bounded verifier before `create_run`; a zero-length prefix is valid. Then use a second bounded read of the immutable prefix for rematerialization, checking identical provenance via the verified/pinned prefix endpoint and rechecking each copied receipt. `rematerialize_tick_append` copies canonical decision bytes unchanged; the child hash binds the new run ID and predecessor and the branch lineage identifies the inherited extent. Feed the digest to the fork snapshot binder. A direct objective-only call without a supplied scheduler expectation must not claim scheduler-prefix completeness; if it encounters scheduler records require the parent v67 config before writing the child. Subsequent child decisions require complete live continuation.
4. In `history_archive.py`, raise the default `COMMIT_SEGMENT_BYTES` to 2 MiB so a maximum-sized scheduler receipt plus the tagged commit envelope fits. Keep explicit caller limits and the reader hard ceiling. An undersized custom limit rejects atomically through `_commit_lane`; preserve prior sealed bytes and old archive readability, even if newly produced segments have different partitioning. Add no receipt content to existing objective/public projection serializers.

### Required Interfaces and Contracts

Replay exposes decisions for committed ticks, independent of the objective fold and whether subjective finalization was later verified. Legacy objective replay needs no v67 config. A streamed range is authoritative only for records verified so far; callers must exhaust it before asserting complete range coverage. Process-local replay and durable replay agree on the exact receipt bytes when both can prove the tick.

### Requirement Evidence

Original request's replay clause; `.ai-factory/ARCHITECTURE.md` observer/analysis boundaries and append-only history; V4-50 continuity distinction in `docs/event-driven-cognition.md`.

### Error Handling and Logging

Fail closed with stable range/gap/integrity/schedule codes; DEBUG range bounds and counts, WARN rejected verification code and tick only. No fallback to idle, no policy recomputation, and no publication from unverified records.

### Tests

Compare exact canonical bytes for in-memory/durable twins (same config and identity), full verified paging vs snapshot-backed objective replay, confirmed recovery vs uninterrupted execution, and parent/child prefix. Exercise zero-length, nonzero interior, and head-aligned ranges, corrupt/missing anchors, page-size and no-history-retention assertions, and concurrent append past the pinned head. Test a corrupt late prefix decision leaves no child manifest; a zero-prefix v67 fork copies none. Round-trip a >512 KiB valid near-ceiling decision under default archive settings and reject it with a smaller explicit budget without publishing; verify an existing legacy archive plus separate v67 archive.

### Acceptance Criteria

Exact decisions are available for any committed v67 tick through journal, archive and inherited prefix; objective replay yields the same world, and unavailable schedule evidence is explicit.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_replay.py tests/unit/test_simulation_branch_fork.py tests/unit/test_history_archive.py` and `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m integration -q tests/integration/test_hierarchical_scheduler_journal.py tests/integration/test_history_archive.py` — pass with coverage enabled.

## Phase Risks and Mitigations

- Adding a hash field to legacy commits would invalidate checkpoints and archives: pin old bytes and old preimages through the same production encoders.
- Commit and finalization are different boundaries: expose replayed due decisions, and let Task 6 accept only finalized coverage for actual analytics.

## Phase Completion Checklist

- Tasks 4–5 acceptance and verification pass; update their checkboxes in `index.md`.
