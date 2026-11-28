# Persistence and Deterministic Replay

[← Long-horizon scalability](long-horizon-scalability.md) · [Back to README](../README.md) · [Cognitive level of detail →](cognitive-lod.md)

## Boundaries

- `simulation` owns immutable DTOs, repository **ports**, journal codecs, `PersistentSimulationService`, and `ReplayService`.
- `persistence` implements simulation repository ports, the owner-scoped `MemoryService`, and the durable `SubjectiveStateService` with async SQLAlchemy. It may import public `simulation` contracts, public `memory` and `social` facades, and generic `infrastructure`.
- Domain packages and `simulation` never import SQLAlchemy. `infrastructure` stays domain-neutral.
- Memory and subjective adapters must not import `world.events`, private world authority, event ORM classes, or replay readers.
- `analysis` may read subjective memory evidence and objective events independently for drift metrics; that join is never available to memory/cognition/runtime APIs.

## Objective history

Authoritative history is the ordered stream of replay-capable `WorldEvent` records plus per-tick commit rows (including eventless ticks). Payloads store committed effects, not instructions to re-run current rules. Subjective episodic memory, reconstruction provenance, semantic beliefs, directed relationships, and transmission provenance live in separate tables (Alembic `0005`/`0006`/`0007`/`0008`) and are never joined into objective replay. LLM transcripts remain outside both streams; cognition replay still needs recorded provider responses or stubs.

## Episodic memory (subjective)

- `MemoryTrace` is a fragmentary structured record (concepts, entity mentions, relations, context, salience, confidence, provenance). It is not a chat transcript and does not require a sentence.
- Normal services bind `MemoryScope(run_id, owner_id)` via `persistence.create_memory_service(...)`. There is no unscoped admin API.
- Structured filters reduce candidates before optional pgvector cosine scoring. Retrieval works without embeddings.
- Scoring uses a versioned `MemoryScoringPolicy` with quantized scores and tie-break `score DESC, created_tick DESC, memory_id ASC` shared by Python and SQL adapters.
- Decay/forgetting use explicit simulation ticks only (no wall clocks). Soft-forget excludes traces from retrieval; V1 does not hard-delete.
- Reconstructive recall (`MemoryService.recall`) returns `ReconstructedMemory`; optional reconsolidation appends provenance without mutating source content. See [Memory reconstruction](memory-reconstruction.md).
- Domain serialization uses type `episodic_memory_trace` (`trace_version=1`) plus reconstruction/lineage codecs. Legacy `memory_trace` / arbitrary `content` payloads are rejected.
- Safe log fields: operation, run/owner/reconstruction IDs, tick, policy version, enabled components, candidate/result/update/reconsolidation counts, stable reason codes. Never log fragments, narratives, query text, vectors, communications, or SQL parameters.

## Reconstruction provenance (`0006`)

| Table | Role | Mutability |
| --- | --- | --- |
| `memory_reconstructions` | Reconstruction records (policy/prompt metadata + payload hash) | Append-only trigger |
| `memory_reconstruction_sources` | Ordered source edges per reconstruction | Append-only trigger |
| `memory_derivation_sources` | Derived trace → parents + producing reconstruction (incl. `supersedes_memory_id` backfill) | Append-only trigger |
| Fragment tables | Concept/entity/relation rows | Append-only trigger |
| `memory_traces` | Trace content vs access/forget metadata | **Selective** content immutability; access/forgetting still mutable |

All of the above are listed in `SUBJECTIVE_MEMORY_TABLES` and are **outside** `AUTHORITATIVE_TABLES` / objective replay. No objective-event foreign key. Atomic `MemoryMutationBatch` applies reconstruction + edges + optional derived trace + access receipts in one transaction (in-memory and PostgreSQL).

## Subjective agent models (`0007`)

| Table | Role | Mutability |
| --- | --- | --- |
| `semantic_beliefs` | Owner-scoped canonical claims + activation state | Mutable header; content keyed by revisions |
| `semantic_belief_revisions` | Append-only revision history (confidence, policy, tick) | Append-only trigger |
| `semantic_belief_evidence` | Support/contradiction rows referencing `memory_traces` | Append-only trigger |
| `directed_relationships` | Independent `source_id → target_id` profiles | Mutable header |
| `relationship_revisions` | Append-only per-profile revision history | Append-only trigger |
| `relationship_dimension_evidence` | Per-dimension evidence with opaque memory refs | Append-only trigger |
| `subjective_operations` | Idempotent owner-scoped batch receipts | Insert for new ops; conflict on reuse |

All of the above are listed in `SUBJECTIVE_AGENT_TABLES` and are **outside** `AUTHORITATIVE_TABLES`. Belief evidence FKs target `memory_traces`, never `world_events`. `Alice → Bob` and `Bob → Alice` persist independently. Durable commits go through `persistence.create_subjective_state_service(...)` (one transaction with episodic mutations). Subjective-v1 codecs live under `simulation` and remain separate from schema-v1 legacy `belief` / `relationship` decoding.

Relationship dimensions are only: trust, fear, affection, debt, respect, resentment, familiarity, dependency. No friend/enemy/leader/group/morality/culture labels are stored.

## Versions

Canonical taxonomy (write version, accepted restore set, bump trigger, owner,
V1 fixture impact) lives in `simulation.compatibility.COMPATIBILITY_MATRIX`.
Contributor summary:

| Constant | Role |
| --- | --- |
| Event schema audit v1 | Decode/export only; not authoritative replay |
| Event schema replay v2 | Legacy projector (inventory transfers) |
| Event schema replay v3 | Physical runs; effect-complete + causes (readable; no fabricated occurrence context) |
| Event schema replay v4 | Causes + occurrence context for perception audiences |
| Event schema replay v5 | Default write when lifecycle/artifacts/dynamics/production channels are off |
| Event schema replay v6–v8 | Production / dynamics / artifacts write pairs (see priority below) |
| Event schema replay v9 | Lifecycle channel write (`AgentCreated`, `AgentEnteredWorld`, `LifecycleStageChanged`); accepts lower-channel detail kinds |
| Event schema replay v10 | New-agent provenance write (`AgentInitializationRecorded` after `AgentCreated`, before `AgentEnteredWorld`); accepts lower-channel kinds |
| Event schema replay v11–v20 | Kinship, care, durable-record, repository, experimentation, succession, commitment, valuation, exchange, collective-project, and public-good write pairs (see priority below) |
| Event schema replay v21 | Regions/migration channel (`JourneyStarted`/`JourneyArrived`/`JourneyEnded`) |
| Event schema replay v22 | Cultural contact channel (`ContactRecorded`, replayable no-op) on the regions substrate |
| `PROJECTOR_VERSION` | Private world projector compatibility (`v2` write; accept `v1`/`v2`) |
| `PERSISTENCE_CODEC_VERSION` | Canonical JSON codec for manifests/snapshots/commits (`v2` default write; accept `v1`…`v20`) |
| Persistence codec v6 | Pairs with event schema 9 when lifecycle channel is active without new-agent provenance; restores `lifecycle_records` |
| Persistence codec v7 | Pairs with event schema 10 when `new_agent_provenance_active`; restores `lifecycle_records` |
| Persistence codec v19 | Pairs with event schema 21 when regions/migration is active |
| Persistence codec v20 | Pairs with event schema 22 when cultural contact is active; carries v19 snapshot payloads plus contact event details |
| Derivation v1 / v2 / v3 | Deterministic ID/stream derivation (v2 includes rules fingerprint) |
| Subjective codec v1 | Semantic beliefs, relationship profiles, mutation receipts (non-authoritative) |
| Runner config | Write `runner-config-v4` when all V3 flags and roots are off; accept `v1`…`v46` decode; `v44` = regions/migration root; `v45` = v44 root ∪ required `cultural_contact`; `v46` = active v44/v45 root with per-agent `symbolic_language_mode` only (no new root sibling) |
| Alembic head | Pin **`0017`** (V4-01 adds no migration; see [V4 migration sequence](v4-migration-sequence.md)) — hybrid memory retrieve shortlist readiness (HNSW deferred: untyped `vector` column); prior `0016` event filter indexes and `0015` branch lineage remain; V2/V3 capability flags, lifecycle, and new-agent init stay runner JSON / event+snapshot payloads (no `0018` in v3-03) |

`SimulationRunnerResult` exports owner-ordered `terminology_ledgers`,
`symbolic_ledgers`, and `initial_lifecycle_records` as detached tuples. These
exports are analysis evidence only; they are not serialized into the runner
result document, event journal, replay, or codec. Disabled modes export empty
tuples. `runner-config-v46` adds only per-agent `symbolic_language_mode`; it does not
change replay, the codec, Alembic head `0017`, or the authoritative tables.

**Checkpoint write-pair priority:** `cultural_contact_active` →
`(replay-v22, codec v20)`; else `regions_migration_active` →
`(replay-v21, codec v19)`; else public goods → `(v20, v18)`; else collective
projects → `(v19, v17)`; else resource exchange → `(v18, v16)`; else subjective
valuation → `(v18, v15)`; else structured commitments → `(v17, v14)`; else
possession succession → `(v16, v13)`; else bounded experimentation → `(v15,
v12)`; else knowledge repositories → `(v14, v11)`; else durable records →
`(v13, v10)`; else dependency care → `(v12, v9)`; else kinship → `(v11, v8)`;
else `new_agent_provenance_active` → `(v10, v7)`; else lifecycle on → `(v9,
v6)`; else artifacts → `(v8, v5)`; else dynamics → `(v7, v4)`; else production
→ `(v6, v3)`; else → `(replay-v5, v2)`.

Runs never mix replay schema versions. Legacy schema-v1 audit events remain decodable for export but must not enter the authoritative log. Alembic revision `0004` persists SQL cause/occurrence columns so restored engines reproduce the same next observation as live engines (eventful and eventless prior windows). Revision `0005` adds owner-scoped episodic memory tables. Revision `0006` adds reconstruction/derivation provenance with selective immutability. Revision `0007` adds semantic belief and directed relationship tables. Revision `0008` adds communicated transmission metadata and testimony-factor columns. Observation codecs round-trip every field and provenance type with exact keys.

## Append-only store

Alembic revision `0002` creates experiments, experiment_runs, simulation_runs, tick_commits, world_events, world_snapshots, and normalized snapshot projection tables. Revision `0003_physical_simulation_state` adds physical-rules columns on runs and normalized topology/capacity/kind/load/regen fields on snapshot projections (weather is condition-only). Triggers reject `UPDATE`/`DELETE`/`TRUNCATE` on authoritative tables. Runtime roles should omit mutation privileges beyond `INSERT`/`SELECT`. Subjective reconstruction tables use their own append-only / selective triggers and are not part of that authoritative set.

## Durable tick window

1. Prepare a detached candidate on `WorldEngine` (live state unchanged).
2. Append tick commit + events (+ optional snapshot) in one PostgreSQL transaction with advisory lock, predecessor checks, idempotency key, and commit-hash chain.
3. Finalize by swapping the in-memory snapshot only after commit success.

Adapter failure before commit leaves the engine unchanged. Crash after commit is recovered by replaying persisted history. Subjective reconsolidation commits are separate memory-service transactions and cannot alter objective hashes.

## Replay

`ReplayService` loads a run, selects a verified checkpoint at or before the target tick, validates versions and commit continuity, folds subsequent events, and accounts for eventless ticks via `committed_through_tick`. Recovery at the durable head is `CONTINUATION` (may `open_durable`); earlier targets are `READONLY`. Subjective reconstructions do not participate in objective replay folding. Exact LLM reconstructive recall still requires recorded responses or deterministic stubs.

## Experiment records (`0010`)

Append-only `experiment_definitions`, `experiment_assignments`, and `experiment_results` store versioned fingerprints and one immutable final result per assigned run. Adapter: `persistence.create_experiment_record_repository(...)`. These tables use the same `reject_history_mutation` update/delete/truncate triggers as authoritative history but are experiment-framework records (not folded into objective world replay). See [Experiments](experiments.md).

## Run control and scientific evidence (`0011` / `0012`)

- **`0011_v1_run_control`:** canonical runner configuration V2, lifecycle transitions, execution leases/heartbeats, experiment assignment reconciliation.
- **`0012_v1_scientific_evidence`:** append-only goal revisions, action resolutions, claim-level truth specs, evidence manifests, metric-set lifecycle + immutable metric documents, unified stream/outbox with one monotonic per-run cursor.

## Cognition execution trace (`0013`)

- **`0013_v2_cognition_trace`:** append-only `cognition_trace_invocations` outside `AUTHORITATIVE_TABLES` / `EvidenceManifest` / objective high-water. Indexed for inspection: `(run_id, tick)` and `(run_id, agent_id, tick)`. Payload is `cognition-trace-v1` codec bytes + content hash; FK to `simulation_runs` RESTRICT.
- Factory: `persistence.create_cognition_trace_repository(...)`. Composition injects SQLAlchemy only when tracing is enabled + durable; otherwise Null / in-memory.
- Optional default-off soft stop-append caps (`PALIMPSEST_COGNITION_TRACE_SOFT_CAP_INVOCATIONS` / `..._BYTES`) fail-soft with `soft_cap_reached` and never `DELETE` prior rows. Read-only `export_cognition_trace_invocations` copies pages for offline archival only.
- Not folded into objective replay; stream-outbox / manifest integration is deferred. HTTP read routes are deferred — use `CognitionTraceRepository` ports.

## Research branch lineage (`0015`)

- **`0015_simulation_branches`:** control-plane genealogy (`parent_run_id`, `child_run_id`, `fork_tick`, intervention fingerprint/canonical, `branch_id`) **outside** `AUTHORITATIVE_TABLES`. Forking rematerializes a child journal under a new `run_id` and never rewrites parent history. Default seed stream **inherits** parent `stochastic_identity` unless intervention kind `alternate_seed_stream` is selected.
- Factory: `persistence.create_branch_lineage_repository(...)`. Observer manifests stay on `observer-protocol-v1` with required `run_id` plus optional fork fields.

## Long-run snapshot cadence and indexes (`0016` / `0017`)

- **Write-time sparseness only.** `world_snapshots` and snapshot projection tables are authoritative and **DELETE-rejected**. Bound snapshot storage by enabling `RunnerCheckpointPolicy` with a positive `cadence_ticks` (helpers: `long_run_checkpoint_policy` / `long_run_persistence_spec` for 100 / 500 / 1000). Do **not** implement in-DB snapshot GC. Optional offline **export copies** of snapshot payloads are allowed; copies never authorize deleting live append-only rows.
- Short-run default remains checkpoints **off** (bootstrap snapshot only). Seek uses `ix_world_snapshots_run_next_tick` via nearest verified snapshot at-or-before the target, then folds events.
- **`0016_long_run_event_indexes`:** additive indexes `ix_world_events_run_event_type`, `ix_world_events_run_actor_id`, `ix_world_events_run_target_id` for run-scoped observer filters. PK `(run_id, tick, sequence)` continues to serve keyset pages. No authoritative column semantics change; append-only triggers unchanged.
- **`0017_memory_embedding_hnsw`:** documents hybrid retrieve readiness. HNSW/IVFFlat are **not** created yet because `memory_traces.embedding` is untyped `vector` (fixed `vector(N)` required for ANN indexes). Runtime still shortlists via SQL cosine distance + `LIMIT` when `query_embedding` is set, then `rank_traces`. `PALIMPSEST_MEMORY_RETRIEVE_MAX_CANDIDATES` (default 4096) caps SQL materialization before ranking.

Migration head is `0017`. V2/V3 capability flags are **not** Alembic columns — they are carried only inside canonical runner-config JSON stored in existing `run_control.config_payload` (`0011`). V3 scaffolding does **not** add `0018`; do not invent indexed V3 flag columns without a later justified plan. Tests may target only databases whose name contains `palimpsest_test`; Alembic receives the validated URL directly and fails closed on conflicting ambient URLs.

## Dispute-resolution publication store

`dispute-resolution-store-v1` is an append-only filesystem store, separate from
SQL, objective replay, and the owner-local cognition ledger.

| Path | Role |
| --- | --- |
| `state.json` | Store schema plus per-publication run, generated tick, snapshot digest, and byte count |
| `publications/<disp-pub-…>.json` | Immutable `dispute-resolution-snapshot-v1` payload |
| `.publish.lock` | Process lock around the atomic commit point |

Publication writes the payload to `publications/.<publication_id>.tmp`, fsyncs
it, renames it atomically, then atomically rewrites `state.json` while holding
`.publish.lock`. Publication quotas default to 16 stored publications and
8 MiB per artifact; an exceeded publication or cumulative byte quota fails
closed with `dispute_quota_exceeded`, and an oversized snapshot fails with
`dispute_size_limit`. A duplicate publication id with different bytes is
refused with `dispute_publication_exists`; identical bytes are idempotent.
Digest mismatch and invalid state fail closed. Reads verify the publication
digest and never mutate files. See
[Disputes](disputes.md).

## Copy-only cold history

`persistence` cold export is an explicit copy, not a tier that rewrites source
history:

- Objective events, commits and snapshots are exported into content-addressed
  segments with pinned verified durable heads, exact split-tick coverage and
  sorted event/snapshot indexes.
- Publication uses one atomic run-state reference; verification checks object
  hashes, coverage and sampled replay. Tampered, missing or conflicting objects
  fail closed.
- The read-only archive adapter implements bounded runs/journal/snapshot ports.
  Append attempts fail closed and archives are never used as automatic SQL
  failover or durable subjective restart.
- Export/verify do not mutate source tables. Append-only triggers remain in
  force for authoritative events, commits, snapshots, scientific evidence,
  outbox and cognition traces.

```bash
uv run palimpsest-matrix history-export --run-id <run_id> --output <dir>
uv run palimpsest-matrix history-verify --archive <dir> --full
```

See [Long-horizon scalability](long-horizon-scalability.md).

## Logging

Safe fields: run ID, tick/revision, record counts, version strings, hash prefixes, stable error codes, perception reason codes, reconstruction IDs, policy versions, reconsolidation counts, belief/relationship operation IDs and dimension-change counts. Never log seeds, full configs, event payloads, observation bodies, communication text, snapshot bodies, DSNs, SQL parameters, memories, belief claims/values, relationship assessments, reconstructions/narratives, embeddings, or random draws. Control verbosity with `PALIMPSEST_LOG_LEVEL`.

## Integration tests

Set `PALIMPSEST_TEST_DATABASE_URL` to a disposable database, then:

```bash
uv run --frozen --python 3.12.14 pytest -m integration tests/integration
```

## See also

- [Memory reconstruction](memory-reconstruction.md)
- [Physical simulation](physical-simulation.md)
- [Simulation runner](simulation-runner.md)
- [Experiments](experiments.md)
- [Architecture](architecture.md)
- [Development](development.md)


## Translation ledger export

`SimulationRunnerResult.translation_ledgers` carries owner-ordered translation
ledgers when the mode is enabled. Ledgers stay out of event/replay/codec
documents, and the write pair remains `replay-v22`/codec `v20`. New agents start
with an empty translation ledger, and restore/fork preserves the owner ledger
attachment without exposing raw foreign tokens in analysis documents.

## Cultural narrative ledger export

`SimulationRunnerResult.cultural_narrative_ledgers` exports owner-ordered
owner-scoped narrative ledgers after finalization. Disabled owners contribute
nothing. The field carries witnesses, opaque record references, transitions,
source-loss state, and themes through the existing runtime checkpoint and
subjective snapshot paths without a new store, table, codec, or migration.

The versioned runner result document is unchanged; the tuple is available to
detached analysis and researcher tooling only. Event/replay/codec documents and
Alembic head `0017` are unaffected.

## Travel-network checkpoints (V4-17)

Travel-network runs write event schema **27** / codec **`v25`**. Codec `v25` is
cumulative over v21: it carries infrastructure rows, optional regions/journeys,
and bounded `travel_network` route rows. Route rows are required under v25 (an
empty tuple is valid for an edgeless world) and rejected under v21. Old v21 and
v19 checkpoints remain decodable. Alembic head stays **0017**.

Current catalog: 275 metric families; 45 commands; 73 observer semantic types; Alembic `0017`.

## Scientific replication siblings

`replication-state-v1` and `scientific-experiment-state-v1` are private pending-finalization v2 records. Published research uses `scientific-replication-snapshot-v1` / `scientific-replication-store-v1`. Pending v2 is not a world replay codec; legacy v1 bytes remain unchanged.

## Measurement state (V4-29)

Active measurement runs use `EVENT_SCHEMA_REPLAY_V28` and persistence codec
`v26`; the v26 snapshot is the v25 superset plus mandatory
`instrument_states` and `measurement_references` arrays. Measurement-bearing
domain values use envelope schema 2. Pending subjective recovery uses
`finalization-command-v3` with `measurement-state-v1`; v1 and v2 remain
decodable with their original bytes. See
[Measurement instruments](measurement-instruments.md).

## Scientific-model codecs (V4-30)

`scientific-model-state-v1` is the strict owner-safe checkpoint codec for
predictive state. Pending subjective transitions use `finalization-command-v4`,
which requires non-null predictive state while keeping replication/experiment
correlated and measurement optional. v1/v2/v3 payloads are unchanged and forbid
predictive state. Runtime checkpoints and forks carry the committed ledger and
its digest. `scientific-models-snapshot-v1` and `scientific-models-store-v1` are
independent publication versions stored outside SQL. See
[Scientific models](scientific-models.md).

## Medical-belief codec (V4-35)

`medical-beliefs-state-v1` is the strict owner-safe checkpoint codec for the
subjective medical ledger. Pending transitions use `finalization-command-v6`,
which adds exactly `medical_beliefs_state` to the v5 keyset while allowing
science, measurement, and competing-theory candidates to remain null. Runtime
checkpoints carry the committed ledger and fork integrity includes its digest
only when present. Medical recovery is a pending transition, not full durable
subjective restart. Disease replay remains event 24 / codec `v22` and Alembic
stays `0017`. See [Medical beliefs](medical-beliefs.md).