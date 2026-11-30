"""Opt-in V4-54 large-scale persistence benchmark entrypoint.

Runs one arm (baseline or candidate) of the eight requested surfaces and seals
a report. Compare two arms from separate worktrees with::

    PALIMPSEST_V4_PERSISTENCE_BENCH=1 \\
    PALIMPSEST_V4_PERSISTENCE_VARIANT=baseline \\
    PALIMPSEST_SCALE_BENCH_OUTPUT=/tmp/opencode/v4-54-baseline \\
      uv run pytest -m "integration and scale" \\
      tests/benchmarks/test_v4_large_scale_persistence.py -q

    uv run python -m tests.benchmarks.v4_large_scale_persistence compare \\
      /tmp/opencode/v4-54-baseline/baseline.json \\
      /tmp/opencode/v4-54-candidate/candidate.json

The label never changes production behavior. Reports carry counters, durations
and digests only; payloads, prompts, embeddings and DSNs are rejected by the
encoder.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import platform
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import sqlalchemy
from sqlalchemy import event, func, select

from agents.models import AgentId
from analysis.models import RelationshipEdgeRow
from analysis.network_metrics import build_signed_trust_digraph
from api.observer_service import ObserverReadService
from experiments.matrix_factors import matrix_reference_fixture_base
from experiments.matrix_manifest import FilesystemMatrixManifestStore
from experiments.matrix_models import (
    EXPERIMENT_MATRIX_SCHEMA_VERSION,
    ExperimentMatrixSpec,
    MatrixEmbeddedBase,
    MatrixExecutionPolicy,
    MatrixFactor,
    MatrixFactorId,
    MatrixFactorLevel,
)
from experiments.matrix_runner import MatrixBatchDependencies, MatrixBatchRunner
from experiments.models import ExperimentSeedMatrix
from experiments.organization_lineage_capture import OrganizationLineageCaptureResult
from experiments.organization_lineage_publication import publish_organization_lineage
from infrastructure.database import DatabaseResources, session_scope
from memory.models import (
    ConceptMention,
    MemoryEmbedding,
    MemoryId,
    MemoryMutationBatch,
    MemoryProvenance,
    MemoryQueryContext,
    MemoryQueryFilters,
    MemoryRetrieveRequest,
    MemoryRunId,
    MemoryScope,
    MemoryScoreWeights,
    MemoryScoringPolicy,
    MemorySituationContext,
    MemorySourceKind,
    MemoryTrace,
    MentionId,
)
from observer.version import DEFAULT_LAYOUT_ID
from persistence import (
    create_memory_service,
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from persistence.history_archive_filesystem import (
    FilesystemHistoryArchiveReader,
)
from persistence.organization_lineage_filesystem import (
    create_organization_lineage_publisher,
    create_organization_lineage_reader,
)
from persistence.orm import (
    SnapshotBodyOrm,
    SnapshotInventoryOrm,
    SnapshotItemOrm,
    SnapshotLocationOrm,
    SnapshotRegistrationOrm,
    SnapshotResourceOrm,
    SnapshotWeatherOrm,
)
from persistence.readers import event_details_payload
from research_runner.history_archive_composition import export_history_archive
from simulation.bootstrap import AgentRegistration
from simulation.clock import Tick
from simulation.models import (
    DERIVATION_VERSION,
    RunId,
    SimulationRunConfig,
)
from simulation.organization_lineage_codec import (
    encode_organization_lineage_snapshot,
    organization_lineage_snapshot_digest,
)
from simulation.organization_lineage_models import OrganizationLineageSnapshot
from simulation.persistence import (
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    PayloadHash,
    RunCreateRequest,
    SnapshotId,
    WorldSnapshot,
)
from simulation.replay import ReplayService
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RunnerCheckpointPolicy,
    RunnerPersistenceSpec,
    RunnerStopReasonCode,
    SimulationRunnerResult,
)
from simulation.runner_serialization import (
    objective_projection_hash,
)
from social.fork_state import RelationshipForkState
from social.relationships import (
    RelationshipFormationPolicy,
    RelationshipInteractionSignal,
    RelationshipSignalKind,
    merge_relationship_revision,
)
from tests.benchmarks.harness import (
    build_scale_config,
    durable_factories,
    peak_rss_kb,
)
from tests.benchmarks.v4_large_scale_persistence import (
    ARM_BASELINE,
    ARM_CANDIDATE,
    LANES,
    MIN_REPETITIONS,
    MIN_WARM_SAMPLES,
    LaneSample,
    Report,
    SampleStatus,
    digest_bytes,
    digest_text,
    encode_report,
    nearest_rank,
    resolve_output_dir,
    resolve_variant,
    stable_digest,
)
from tests.benchmarks.v4_population_workloads import (
    PopulationCell,
    PopulationLane,
    build_population_config,
)
from tests.simulation_helpers import make_location, make_weather
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import AgentBody, LifeStatus
from world.values import (
    CarryCapacity,
    Fatigue,
    Health,
    Hunger,
    TemperatureCelsius,
    Thirst,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.scale,
    # The opt-in probe deliberately lets the disposable arm database be forced
    # down after the pooled engine is disposed; CPython may then finalize an
    # already-closed asyncpg socket during GC. That is benchmark-only noise and
    # never hides a candidate regression (parity/gates still fail normally).
    pytest.mark.filterwarnings(
        "ignore::pytest.PytestUnraisableExceptionWarning"
    ),
]

BENCH_ENV = "PALIMPSEST_V4_PERSISTENCE_BENCH"
SEEDS_ENV = "PALIMPSEST_V4_PERSISTENCE_SEEDS"
REPETITIONS_ENV = "PALIMPSEST_V4_PERSISTENCE_REPETITIONS"
REPETITION_INDEX_ENV = "PALIMPSEST_V4_PERSISTENCE_REPETITION_INDEX"
HARNESS_FILE = Path(__file__).resolve()
_SOURCE_ROOT = Path(__file__).resolve().parents[2] / "src"


def _enabled() -> bool:
    return os.environ.get(BENCH_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _seeds() -> tuple[int, ...]:
    raw = os.environ.get(SEEDS_ENV, "23,47,89").strip()
    try:
        values = tuple(int(item) for item in raw.split(",") if item.strip())
    except ValueError as exc:
        raise ValueError(f"{SEEDS_ENV} must be comma-separated ints") from exc
    if not values or any(value not in (23, 47, 89) for value in values):
        raise ValueError(f"{SEEDS_ENV} must be a subset of 23,47,89")
    return values


def _repetitions() -> int:
    raw = os.environ.get(REPETITIONS_ENV, str(MIN_REPETITIONS)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{REPETITIONS_ENV} must be an int") from exc
    if value < 1:
        raise ValueError(f"{REPETITIONS_ENV} must be >= 1")
    return value


def _repetition_index(total: int) -> int | None:
    raw = os.environ.get(REPETITION_INDEX_ENV, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{REPETITION_INDEX_ENV} must be an int") from exc
    if value < 0 or value >= total:
        raise ValueError(f"{REPETITION_INDEX_ENV} must be in [0, {total})")
    return value


def _source_digest() -> str:
    """Digest first-party production sources, excluding caches."""
    digest = hashlib.sha256()
    for path in sorted(_SOURCE_ROOT.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(_SOURCE_ROOT).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _harness_digest() -> str:
    return digest_bytes(HARNESS_FILE.read_bytes())


@contextmanager
def _sql_counter(resources: DatabaseResources) -> Iterator[list[float]]:
    """Count statements issued through one engine during a measured block."""
    sync_engine = resources.engine.sync_engine
    statements: list[float] = []

    def _before(
        conn: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        del conn, cursor, statement, parameters, context, executemany
        statements.append(time.perf_counter())

    event.listen(sync_engine, "before_cursor_execute", _before)
    try:
        yield statements
    finally:
        event.remove(sync_engine, "before_cursor_execute", _before)


@contextmanager
def _gather_counter() -> Iterator[list[int]]:
    """Track the largest awaitable fan-out handed to one ``asyncio.gather``.

    The matrix runner currently builds one coroutine per pending cell; the
    bounded-worker candidate only builds one per worker. Recording the gather
    fan-out measures scheduled work without reading private runner state.
    """
    original = asyncio.gather
    peak = [0]

    def _wrapped(*awaitables: Any, **kwargs: Any) -> Any:
        peak[0] = max(peak[0], len(awaitables))
        return original(*awaitables, **kwargs)

    asyncio.gather = _wrapped
    try:
        yield peak
    finally:
        asyncio.gather = original


@contextmanager
def _hash_instrumentation() -> Iterator[list[float]]:
    """Time every tick-event hashing entrypoint without changing results."""
    import persistence.sqlalchemy as adapter_module
    import simulation.journal as journal_module

    timings: list[float] = []
    journal_target = cast(Any, journal_module)
    adapter_target = cast(Any, adapter_module)
    service_module = cast(
        Any, __import__("simulation.service", fromlist=["hash_tick_events"])
    )
    journal_original = journal_target.hash_tick_events
    adapter_original = adapter_target.hash_tick_events
    service_original = service_module.hash_tick_events

    def _timed(original: Any) -> Any:
        def _wrapper(events: Any) -> Any:
            started = time.perf_counter()
            try:
                return original(events)
            finally:
                timings.append((time.perf_counter() - started) * 1000.0)

        return _wrapper

    journal_target.hash_tick_events = _timed(journal_original)
    adapter_target.hash_tick_events = _timed(adapter_original)
    service_module.hash_tick_events = _timed(service_original)
    try:
        yield timings
    finally:
        journal_target.hash_tick_events = journal_original
        adapter_target.hash_tick_events = adapter_original
        service_module.hash_tick_events = service_original


class _CountingJournal:
    """Delegate journal wrapper that times appends without changing behavior."""

    __slots__ = ("_inner", "appends_ms", "snapshot_appends_ms", "statements")

    def __init__(self, inner: Any, statements: list[float]) -> None:
        self._inner = inner
        self.appends_ms: list[float] = []
        self.snapshot_appends_ms: list[float] = []
        self.statements = statements

    async def append_tick(self, request: Any) -> Any:
        started = time.perf_counter()
        try:
            return await self._inner.append_tick(request)
        finally:
            elapsed = (time.perf_counter() - started) * 1000.0
            self.appends_ms.append(elapsed)
            if getattr(request, "snapshot", None) is not None:
                self.snapshot_appends_ms.append(elapsed)

    async def get_tick_commit(self, run_id: RunId, tick: Tick) -> Any:
        return await self._inner.get_tick_commit(run_id, tick)

    async def list_events(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None,
        limit: int,
        offset: int,
    ) -> Any:
        return await self._inner.list_events(
            run_id,
            from_tick=from_tick,
            to_tick=to_tick,
            limit=limit,
            offset=offset,
        )

    async def list_tick_commits(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None,
    ) -> Any:
        return await self._inner.list_tick_commits(
            run_id, from_tick=from_tick, to_tick=to_tick
        )


def _tree_bytes(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def _sequence_digest(events: Sequence[Any]) -> str:
    rows = [
        [
            int(event.tick),
            int(event.sequence),
            event.details.kind,
            None if event.actor_id is None else event.actor_id.value,
            None if event.target_id is None else event.target_id.value,
            stable_digest(event_details_payload(event)),
        ]
        for event in events
    ]
    return stable_digest(rows)


def _result_digest(result: SimulationRunnerResult) -> str:
    return stable_digest(
        {
            "ticks": result.ticks_committed,
            "stop": result.stop_reason.value,
            "objective_state": result.objective_state_hash,
        }
    )


def _population_factories(
    resources: DatabaseResources, journal: _CountingJournal
) -> RunnerDependencyFactories:
    base = durable_factories(resources.session_factory)
    return RunnerDependencyFactories(
        run_repository=create_run_repository(resources.session_factory),
        journal=cast(Any, journal),
        retention_policy=base.retention_policy,
    )


async def _population_events_lane(
    resources: DatabaseResources,
    *,
    variant: str,
    seed: int,
    repetition: int,
) -> LaneSample:
    cell = PopulationCell(PopulationLane.DURABLE, 32, seed, 64)
    config = replace(
        build_population_config(cell),
        persistence=RunnerPersistenceSpec(
            durable=True, checkpoint=RunnerCheckpointPolicy(False)
        ),
    )
    run_id = RunId(f"v454-ev-{seed}-{repetition}")
    with _sql_counter(resources) as counted, _hash_instrumentation() as hashes:
        journal = _CountingJournal(
            create_tick_journal_repository(resources.session_factory), counted
        )
        async with await SimulationRunner.from_config(
            config,
            run_id=run_id,
            factories=_population_factories(resources, journal),
        ) as runner:
            result = await runner.run()
            projection = objective_projection_hash(
                runner.final_objective_projection()
            )
    events = await journal.list_events(
        run_id, from_tick=Tick(0), to_tick=None, limit=10_000_000, offset=0
    )
    commits = await journal.list_tick_commits(
        run_id, from_tick=Tick(0), to_tick=None
    )
    hash_ms = sum(hashes) / max(1, len(commits))
    append_values = [value for value in journal.appends_ms if value > 0]
    return LaneSample(
        lane="events",
        fixture="population-32x64",
        seed=seed,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "journal_hash_ms": hash_ms,
            "journal_append_ms": nearest_rank(append_values, 0.95),
            "sql_statements": float(len(counted)),
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": digest_text(projection),
            "sequence": _sequence_digest(events),
            "result": digest_text(_result_digest(result)),
        },
        sample_count=len(events),
    )


async def _population_snapshots_lane(
    resources: DatabaseResources,
    *,
    variant: str,
    seed: int,
    repetition: int,
) -> LaneSample:
    cell = PopulationCell(PopulationLane.DURABLE, 32, seed, 64)
    config = replace(
        build_population_config(cell),
        persistence=RunnerPersistenceSpec(
            durable=True, checkpoint=RunnerCheckpointPolicy(True, 32)
        ),
    )
    run_id = RunId(f"v454-snap-{seed}-{repetition}")
    with _sql_counter(resources) as counted:
        journal = _CountingJournal(
            create_tick_journal_repository(resources.session_factory), counted
        )
        async with await SimulationRunner.from_config(
            config,
            run_id=run_id,
            factories=_population_factories(resources, journal),
        ) as runner:
            result = await runner.run()
            projection = objective_projection_hash(
                runner.final_objective_projection()
            )
    snapshots = create_snapshot_repository(resources.session_factory)
    loads: list[float] = []
    for target in (0, 32, 64):
        started = time.perf_counter()
        loaded = await snapshots.get_latest_at_or_before(run_id, Tick(target))
        loads.append((time.perf_counter() - started) * 1000.0)
        assert loaded is not None
    projection_rows = await _count_snapshot_rows(resources, run_id)
    events = await journal.list_events(
        run_id, from_tick=Tick(0), to_tick=None, limit=10_000_000, offset=0
    )
    snapshot_appends = journal.snapshot_appends_ms or journal.appends_ms
    return LaneSample(
        lane="snapshots",
        fixture="population-32x64-ckpt32",
        seed=seed,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "snapshot_write_ms": nearest_rank(snapshot_appends, 0.95),
            "snapshot_read_ms": nearest_rank(loads, 0.95),
            "snapshot_projection_rows": float(projection_rows),
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": digest_text(projection),
            "sequence": _sequence_digest(events),
            "result": digest_text(_result_digest(result)),
        },
        sample_count=len(snapshot_appends),
    )


async def _count_snapshot_rows(
    resources: DatabaseResources, run_id: RunId
) -> int:
    total = 0
    async with session_scope(resources.session_factory) as session:
        for model in (
            SnapshotBodyOrm,
            SnapshotInventoryOrm,
            SnapshotItemOrm,
            SnapshotLocationOrm,
            SnapshotRegistrationOrm,
            SnapshotResourceOrm,
            SnapshotWeatherOrm,
        ):
            total += int(
                (
                    await session.execute(
                        select(func.count())
                        .select_from(model)
                        .where(model.run_id == run_id.value)
                    )
                ).scalar_one()
            )
    return total


def _alive_body() -> AgentBody:
    return AgentBody(
        entity_id=EntityId("body-1"),
        location_id=EntityId("loc-1"),
        health=Health(100),
        hunger=Hunger(0),
        thirst=Thirst(0),
        fatigue=Fatigue(0),
        temperature=TemperatureCelsius(36.5),
        inventory=(),
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(10),
    )


def _memory_bootstrap(*, run_id: str, seed: int) -> WorldSnapshot:
    draft = WorldSnapshot(
        snapshot_id=SnapshotId(f"snap-{run_id}"),
        run_id=RunId(run_id),
        world_id=WorldId("world-1"),
        seed=seed,
        config=SimulationRunConfig(seed=seed),
        registrations=(AgentRegistration(AgentId("agent-1"), EntityId("body-1")),),
        locations=(make_location("loc-1", name="Camp"),),
        bodies=(_alive_body(),),
        items=(),
        resources=(),
        weather=(make_weather(),),
        next_tick=Tick(0),
        revision=WorldRevision(0),
        event_schema_version=EVENT_SCHEMA_VERSION,
        projector_version=PROJECTOR_VERSION,
        persistence_codec_version=PERSISTENCE_CODEC_VERSION,
        derivation_version=DERIVATION_VERSION,
        integrity_hash=PayloadHash("a" * 64),
        predecessor_commit_hash=None,
    )
    from simulation.journal import hash_snapshot

    return replace(draft, integrity_hash=hash_snapshot(draft))


def _memory_policy() -> MemoryScoringPolicy:
    return MemoryScoringPolicy(
        policy_id="semantic",
        version="1",
        weights=MemoryScoreWeights(semantic_relevance=1.0, recency=0.0),
        embedding_dimension=2,
    )


def _memory_trace(
    *, memory_id: str, tick: int, salience: float, embedding: MemoryEmbedding
) -> MemoryTrace:
    return MemoryTrace(
        memory_id=MemoryId(memory_id),
        owner_id=AgentId("agent-1"),
        world_revision=WorldRevision(0),
        concepts=(
            ConceptMention(
                mention_id=MentionId(f"c-{memory_id}"), concept="campfire"
            ),
        ),
        entities=(),
        relations=(),
        context=MemorySituationContext(
            location_id=EntityId("loc-1"), tags=("night",)
        ),
        emotional_salience=salience,
        confidence=0.9,
        provenance=MemoryProvenance(
            kind=MemorySourceKind.DIRECT_OBSERVATION, source_tick=tick
        ),
        created_tick=tick,
        source_tick=tick,
        last_access_tick=tick,
        access_count=0,
        embedding=embedding,
    )


async def _memories_lane(
    resources: DatabaseResources,
    *,
    variant: str,
    seed: int,
    repetition: int,
) -> LaneSample:
    run_id = RunId(f"v454-mem-{seed}-{repetition}")
    bootstrap = _memory_bootstrap(
        run_id=run_id.value, seed=2**40 + len(variant)
    )
    runs = create_run_repository(resources.session_factory)
    await runs.create_run(
        RunCreateRequest(
            run_id=run_id,
            world_id=WorldId("world-1"),
            seed=bootstrap.seed,
            config=bootstrap.config,
            bootstrap=bootstrap,
        )
    )
    policy = _memory_policy()
    service = create_memory_service(
        scope=MemoryScope(
            run_id=MemoryRunId(run_id.value), owner_id=AgentId("agent-1")
        ),
        session_factory=resources.session_factory,
        scoring_policy=policy,
    )
    embedding = MemoryEmbedding(vector=(1.0, 0.0), model="fake", version="1")
    writes = tuple(
        _memory_trace(
            memory_id=f"m-{index:03d}",
            tick=index,
            salience=(index % 10) / 10.0,
            embedding=embedding,
        )
        for index in range(400)
    )
    for offset in range(0, len(writes), 200):
        await service.apply(
            MemoryMutationBatch(writes=writes[offset : offset + 200])
        )
    request = MemoryRetrieveRequest(
        current_tick=100,
        scoring_policy=policy,
        filters=MemoryQueryFilters(),
        context=MemoryQueryContext(),
        query_embedding=embedding,
        limit=32,
    )
    timings: list[float] = []
    hits: Any = None
    with _sql_counter(resources) as counted:
        for _ in range(MIN_WARM_SAMPLES):
            started = time.perf_counter()
            hits = await service.retrieve(request)
            timings.append((time.perf_counter() - started) * 1000.0)
    statements = len(counted)
    assert hits is not None
    return LaneSample(
        lane="memories",
        fixture="owner-400-embedded",
        seed=23,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "memory_hydration_ms": nearest_rank(timings, 0.95),
            "memory_sql_statements": float(
                math.ceil(statements / MIN_WARM_SAMPLES)
            ),
            "memory_rows": float(len(hits.hits)),
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": stable_digest(
                [[hit.trace.memory_id.value, hit.score] for hit in hits.hits]
            ),
        },
        sample_count=len(timings),
    )


class _CountingArchiveReader(FilesystemHistoryArchiveReader):
    """Archive reader that counts validated descriptor bytes."""

    __slots__ = ("bytes_read",)

    def __init__(self, root: Path | str) -> None:
        super().__init__(root)
        self.bytes_read = 0

    def _count(self, payload: bytes) -> bytes:
        self.bytes_read += len(payload)
        return payload

    def _descriptor_path(self, path: str, digest: str) -> bytes:
        return self._count(super()._descriptor_path(path, digest))

    def _read_object(
        self, digest: str, *, expected_bytes: int | None = None
    ) -> bytes:
        return self._count(
            super()._read_object(digest, expected_bytes=expected_bytes)
        )


async def _cold_history_lane(
    resources: DatabaseResources,
    *,
    variant: str,
    seed: int,
    repetition: int,
    root: Path,
) -> LaneSample:
    run_id = RunId(f"v454-cold-{seed}-{repetition}")
    config = build_scale_config(max_ticks=240, checkpoint_cadence=32)
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(resources.session_factory),
    ) as runner:
        result = await runner.run()
        projection = objective_projection_hash(
            runner.final_objective_projection()
        )
    runs = create_run_repository(resources.session_factory)
    journal = create_tick_journal_repository(resources.session_factory)
    snapshots = create_snapshot_repository(resources.session_factory)
    archive = await export_history_archive(
        runs=runs,
        journal=journal,
        snapshots=snapshots,
        root=root,
        run_id=run_id,
    )
    reader = _CountingArchiveReader(root)
    timings: list[float] = []
    peak_bytes = 0
    after_tick = max(0, (archive.coverage.last_tick or 0) - 20)
    for _ in range(MIN_WARM_SAMPLES):
        before = reader.bytes_read
        started = time.perf_counter()
        page = await reader.list_events_keyset(
            run_id,
            after_tick=after_tick,
            after_sequence=-1,
            to_tick=None,
            limit=50,
        )
        timings.append((time.perf_counter() - started) * 1000.0)
        peak_bytes = max(peak_bytes, reader.bytes_read - before)
        assert page
    events = await journal.list_events(
        run_id, from_tick=Tick(0), to_tick=None, limit=10_000_000, offset=0
    )
    archive_bytes = _tree_bytes(root)
    return LaneSample(
        lane="cold_history",
        fixture="archive-240x50",
        seed=23,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "cold_lookup_ms": nearest_rank(timings, 0.95),
            "cold_bytes_read": float(archive_bytes),
            "archive_peak_bytes": float(peak_bytes),
        },
        parity={
            "objective": digest_text(projection),
            "sequence": _sequence_digest(events),
            "result": digest_text(_result_digest(result)),
        },
        sample_count=len(timings),
    )


def _social_fixture(
    *,
    owners: int = 1,
    targets: int = 800,
    revisions: int = 4,
) -> tuple[RelationshipForkState, tuple[RelationshipEdgeRow, ...]]:
    policy = RelationshipFormationPolicy(policy_id="v454", version="1")
    histories: list[tuple[Any, tuple[Any, ...]]] = []
    profiles: list[Any] = []
    rows: list[RelationshipEdgeRow] = []
    for owner_index in range(owners):
        owner = AgentId(f"agent-{owner_index:03d}")
        for target_index in range(targets):
            target = AgentId(f"agent-{1000 + target_index:03d}")
            history: Any = None
            revisions_out: tuple[Any, ...] = ()
            for ordinal in range(revisions):
                history, _, _, _ = merge_relationship_revision(
                    source_id=owner,
                    target_id=target,
                    signals=(
                        RelationshipInteractionSignal(
                            counterpart_id=target,
                            kind=RelationshipSignalKind.HELP_RECEIVED,
                            strength=0.4 + 0.1 * ordinal,
                            memory_ref=f"m-{owner_index}-{target_index}-{ordinal}",
                            lineage_root_ref=f"r-{owner_index}-{target_index}",
                            source_tick=ordinal,
                        ),
                    ),
                    prior=history,
                    logical_tick=ordinal,
                    operation_id=f"op-{owner_index}-{target_index}-{ordinal}",
                    policy=policy,
                )
                revisions_out = (*revisions_out, history.revisions[-1])
                rows.append(
                    RelationshipEdgeRow(
                        source_id=owner.value,
                        target_id=target.value,
                        logical_tick=ordinal,
                        activation_state="active",
                        trust=0.1 + 0.1 * ordinal,
                        trust_confidence=0.9,
                        ordinal=ordinal,
                    )
                )
            profiles.append(history.profile)
            histories.append((history.profile.relationship_id, revisions_out))
    state = RelationshipForkState(
        owner_id=AgentId("agent-000"),
        policy=policy,
        profiles=tuple(profiles),
        histories=tuple(histories),
        operations=(),
    )
    return state, tuple(rows)


def _social_graphs_lane(
    *,
    variant: str,
    seed: int,
    repetition: int,
) -> LaneSample:
    del variant, seed
    state, rows = _social_fixture()
    validation_timings: list[float] = []
    build_timings: list[float] = []
    graph = build_signed_trust_digraph(rows)
    nodes = stable_digest(sorted(graph.nodes))
    edges = stable_digest(
        [[u, v, graph[u][v]["weight"]] for u, v in sorted(graph.edges())]
    )
    for _ in range(MIN_WARM_SAMPLES):
        started = time.perf_counter()
        RelationshipForkState(
            owner_id=state.owner_id,
            policy=state.policy,
            profiles=state.profiles,
            histories=state.histories,
            operations=(),
        )
        validation_timings.append((time.perf_counter() - started) * 1000.0)
        started = time.perf_counter()
        built = build_signed_trust_digraph(rows)
        build_timings.append((time.perf_counter() - started) * 1000.0)
        assert stable_digest(sorted(built.nodes)) == nodes
    return LaneSample(
        lane="social_graphs",
        fixture="relationships-1x800x4",
        seed=23,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "graph_build_ms": nearest_rank(build_timings, 0.95),
            "graph_validation_ms": nearest_rank(validation_timings, 0.95),
            "revision_rows": float(len(rows)),
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={"objective": nodes, "sequence": edges},
        sample_count=len(build_timings),
    )


def _organization_snapshot(*, run_id: str) -> OrganizationLineageSnapshot:
    return OrganizationLineageSnapshot(
        schema_version="organization-lineage-snapshot-v1",
        policy_version="organization-lineage.v1",
        run_id=run_id,
        config_fingerprint="v454-config",
        ticks_committed=240,
        last_covered_boundary=240,
        coverage_reason="complete",
        coverage_deltas=(),
        nodes=(),
        transitions=(),
        evidence_changes=(),
        objective_facts=(),
    )


def _institutional_history_lane(
    *,
    variant: str,
    seed: int,
    repetition: int,
    root: Path,
) -> LaneSample:
    del variant, seed
    run_id = "run-v454-org-lineage"
    publisher = create_organization_lineage_publisher(root)
    assert publisher is not None
    snapshot = _organization_snapshot(run_id=run_id)
    result = SimulationRunnerResult(
        run_id=RunId(run_id),
        ticks_committed=240,
        stop_reason=RunnerStopReasonCode.MAX_TICKS,
        attempt_receipts=(),
    )
    publish_organization_lineage(
        OrganizationLineageCaptureResult(
            result=result, status="complete", snapshot=snapshot
        ),
        publisher,
    )
    reader = create_organization_lineage_reader(root)
    assert reader is not None
    timings: list[float] = []
    decoded_bytes = 0
    for _ in range(MIN_WARM_SAMPLES):
        started = time.perf_counter()
        loaded = reader.load(run_id)
        timings.append((time.perf_counter() - started) * 1000.0)
        assert loaded is not None
        decoded_bytes = len(encode_organization_lineage_snapshot(loaded.snapshot))
    return LaneSample(
        lane="institutional_history",
        fixture="organization-lineage-240",
        seed=23,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "institution_read_ms": nearest_rank(timings, 0.95),
            "decoded_bytes": float(decoded_bytes),
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": organization_lineage_snapshot_digest(snapshot),
        },
        sample_count=len(timings),
    )


def _matrix_spec() -> ExperimentMatrixSpec:
    base = MatrixEmbeddedBase(
        runner_config=matrix_reference_fixture_base(max_ticks=1)
    )
    return ExperimentMatrixSpec(
        matrix_id="v454-matrix-bench",
        schema_version=EXPERIMENT_MATRIX_SCHEMA_VERSION,
        base=base,
        factors=(
            MatrixFactor(
                factor_id=MatrixFactorId.MEMORY_TYPE,
                levels=(
                    MatrixFactorLevel(level_id="reference", label_code="ref"),
                    MatrixFactorLevel(level_id="reconstructive", label_code="recon"),
                ),
            ),
            MatrixFactor(
                factor_id=MatrixFactorId.TOM,
                levels=(
                    MatrixFactorLevel(level_id="off", label_code="tom_off"),
                    MatrixFactorLevel(level_id="on", label_code="tom_on"),
                ),
            ),
        ),
        seed_matrix=ExperimentSeedMatrix(seeds=(11, 13, 17, 19)),
        execution=MatrixExecutionPolicy(max_concurrency=4),
    )


async def _matrix_lane(
    *,
    variant: str,
    seed: int,
    repetition: int,
    root: Path,
) -> LaneSample:
    spec = _matrix_spec()
    store = FilesystemMatrixManifestStore(
        root / f"matrix-{variant}-{seed}-{repetition}"
    )
    runner = MatrixBatchRunner(
        MatrixBatchDependencies(package_version="0.0.0-v454", code_revision="")
    )
    with _gather_counter() as peak:
        started = time.perf_counter()
        result = await runner.run(spec, store)
        wall_ms = (time.perf_counter() - started) * 1000.0
    return LaneSample(
        lane="matrix",
        fixture="matrix-4x4",
        seed=seed,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "matrix_task_peak": float(peak[0]),
            "matrix_wall_ms": wall_ms,
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": stable_digest(
                [[row.cell_id, row.state.value] for row in store.list_cells()]
            ),
            "result": stable_digest(
                [result.completed, result.failed, result.skipped_valid]
            ),
        },
        sample_count=result.completed + result.failed,
    )


async def _observer_lane(
    resources: DatabaseResources,
    *,
    variant: str,
    seed: int,
    repetition: int,
) -> LaneSample:
    run_id = RunId(f"v454-obs-{seed}-{repetition}")
    config = build_scale_config(max_ticks=120, checkpoint_cadence=32)
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(resources.session_factory),
    ) as runner:
        result = await runner.run()
        projection = objective_projection_hash(
            runner.final_objective_projection()
        )
    replay = ReplayService(
        create_run_repository(resources.session_factory),
        create_tick_journal_repository(resources.session_factory),
        create_snapshot_repository(resources.session_factory),
    )
    service = ObserverReadService(replay)
    timings: list[float] = []
    delivered = 0
    with _sql_counter(resources) as counted:
        for _ in range(MIN_WARM_SAMPLES):
            started = time.perf_counter()
            page = await service.events(
                run_id.value,
                after_tick=0,
                after_sequence=-1,
                limit=64,
                layout_id=DEFAULT_LAYOUT_ID,
            )
            timings.append((time.perf_counter() - started) * 1000.0)
            delivered += len(page.events)
    statements = len(counted)
    catchup_started = time.perf_counter()
    cursor_tick = 0
    cursor_sequence = -1
    event_digests: list[str] = []
    while True:
        page = await service.events(
            run_id.value,
            after_tick=cursor_tick,
            after_sequence=cursor_sequence,
            limit=64,
            layout_id=DEFAULT_LAYOUT_ID,
        )
        if not page.events:
            break
        last = page.events[-1]
        for item in page.events:
            event_digests.append(
                stable_digest([item.tick, item.sequence, item.type, item.actor_id])
            )
        cursor_tick = last.tick
        cursor_sequence = last.sequence
        if len(page.events) < 64:
            break
    catchup_ms = (time.perf_counter() - catchup_started) * 1000.0
    return LaneSample(
        lane="observer",
        fixture="observer-120x64",
        seed=23,
        repetition=repetition,
        status=SampleStatus.MEASURED,
        metrics={
            "observer_db_reads_per_block": statements / max(1, delivered),
            "observer_catchup_ms": catchup_ms,
            "peak_rss_kb": float(peak_rss_kb() or 0),
        },
        parity={
            "objective": digest_text(projection),
            "sequence": stable_digest(event_digests),
            "result": digest_text(_result_digest(result)),
        },
        sample_count=len(timings),
    )


async def _run_all_lanes(
    resources: DatabaseResources,
    *,
    variant: str,
    root: Path,
) -> Report:
    seeds = _seeds()
    repetitions = _repetitions()
    selected = _repetition_index(repetitions)
    rep_indices = [selected] if selected is not None else list(range(repetitions))
    samples: list[LaneSample] = []
    workloads: dict[str, Mapping[str, object]] = {
        "events": {"fixture": "population-32x64", "seeds": list(seeds)},
        "snapshots": {
            "fixture": "population-32x64-ckpt32",
            "seeds": list(seeds),
        },
        "memories": {"fixture": "owner-400-embedded"},
        "cold_history": {"fixture": "archive-240x50"},
        "social_graphs": {"fixture": "relationships-1x800x4"},
        "institutional_history": {"fixture": "organization-lineage-240"},
        "matrix": {"fixture": "matrix-4x4", "seeds": list(seeds)},
        "observer": {"fixture": "observer-120x64"},
    }
    assert set(workloads) == set(LANES)
    for seed in seeds:
        for repetition in rep_indices:
            samples.append(
                await _population_events_lane(
                    resources,
                    variant=variant,
                    seed=seed,
                    repetition=repetition,
                )
            )
            samples.append(
                await _population_snapshots_lane(
                    resources,
                    variant=variant,
                    seed=seed,
                    repetition=repetition,
                )
            )
            samples.append(
                await _matrix_lane(
                    variant=variant,
                    seed=seed,
                    repetition=repetition,
                    root=root / "matrices",
                )
            )
    # Seed-independent lanes are measured once per repetition, not once per
    # population seed. Single-seed runs for other seeds omit them.
    singleton_indices = rep_indices if 23 in seeds else []
    for repetition in singleton_indices:
        samples.append(
            await _memories_lane(
                resources, variant=variant, seed=23, repetition=repetition
            )
        )
        samples.append(
            await _cold_history_lane(
                resources,
                variant=variant,
                seed=23,
                repetition=repetition,
                root=root / f"archive-{repetition}",
            )
        )
        samples.append(
            await _observer_lane(
                resources, variant=variant, seed=23, repetition=repetition
            )
        )
        samples.append(
            _social_graphs_lane(
                variant=variant, seed=23, repetition=repetition
            )
        )
        samples.append(
            _institutional_history_lane(
                variant=variant,
                seed=23,
                repetition=repetition,
                root=root / f"lineage-{repetition}",
            )
        )
    return Report(
        variant=variant,
        source_digest=_source_digest(),
        harness_digest=_harness_digest(),
        runtime={
            "python": platform.python_version(),
            "sqlalchemy": sqlalchemy.__version__,
            "platform": platform.system().lower(),
        },
        workloads=workloads,
        settings={
            "seeds": ",".join(str(seed) for seed in seeds),
            "repetitions": repetitions,
            "warm_samples": MIN_WARM_SAMPLES,
            "population_fixture": "32 founders / 64 ticks",
        },
        samples=tuple(samples),
    )


async def _create_database(url: object, name: str) -> None:
    import asyncpg

    admin = await asyncpg.connect(
        user=url.username,  # type: ignore[attr-defined]
        password=url.password,  # type: ignore[attr-defined]
        host=url.host,  # type: ignore[attr-defined]
        port=url.port or 5432,  # type: ignore[attr-defined]
        database="postgres",
    )
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()


async def _drop_database(url: object, name: str) -> None:
    import asyncpg

    admin = await asyncpg.connect(
        user=url.username,  # type: ignore[attr-defined]
        password=url.password,  # type: ignore[attr-defined]
        host=url.host,  # type: ignore[attr-defined]
        port=url.port or 5432,  # type: ignore[attr-defined]
        database="postgres",
    )
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
    finally:
        await admin.close()


@pytest.fixture(scope="module")
def arm_database() -> Iterator[tuple[Any, str, str]]:
    """Create and migrate one fresh disposable database per benchmark arm."""
    if not _enabled():
        pytest.skip(f"set {BENCH_ENV}=1 for the opt-in persistence benchmark")
    from alembic import command
    from sqlalchemy.engine import make_url

    from infrastructure.settings import load_runtime_settings
    from tests.integration.conftest import alembic_config

    base = os.environ.get("PALIMPSEST_TEST_DATABASE_URL", "").strip()
    if not base:
        pytest.fail("PALIMPSEST_TEST_DATABASE_URL is required")
    url = make_url(base)
    variant = resolve_variant()
    name = f"palimpsest_test_v454_{variant}_{os.getpid()}"
    asyncio.run(_create_database(url, name))
    dsn = url.set(database=name).render_as_string(hide_password=False)
    settings = load_runtime_settings(
        env_file=False, database_url=dsn, test_database_url=dsn
    )
    config = alembic_config()
    config.set_main_option("sqlalchemy.url", dsn)
    command.upgrade(config, "head")
    try:
        yield settings, name, dsn
    finally:
        asyncio.run(_drop_database(url, name))


@pytest.mark.skipif(
    not _enabled(),
    reason=f"set {BENCH_ENV}=1 for the opt-in persistence benchmark",
)
@pytest.mark.asyncio
async def test_v4_large_scale_persistence_arm(
    arm_database: tuple[Any, str, str],
    tmp_path: Path,
) -> None:
    from infrastructure.database import (
        create_database_resources,
        dispose_engine,
    )

    settings, _name, _dsn = arm_database
    variant = resolve_variant()
    resources = create_database_resources(settings)
    try:
        report = await _run_all_lanes(
            resources, variant=variant, root=tmp_path / "artifacts"
        )
    finally:
        await dispose_engine(resources.engine)
    output = resolve_output_dir(tmp_path) / f"{variant}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encode_report(report))
    assert report.variant in (ARM_BASELINE, ARM_CANDIDATE)
    expected_lanes = (
        set(LANES)
        if 23 in _seeds()
        else {"events", "snapshots", "matrix"}
    )
    assert {sample.lane for sample in report.samples} == expected_lanes
    assert output.is_file()
