"""Scaled physical world persistence against disposable PostgreSQL."""

from __future__ import annotations

import uuid

import pytest
from tests.physical_helpers import (
    objective_fingerprint,
    physical_config,
    scaled_fixture,
)

from agents.models import AgentId
from infrastructure.database import DatabaseResources
from persistence import (
    create_run_repository,
    create_snapshot_repository,
    create_tick_journal_repository,
)
from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.journal import hash_snapshot
from simulation.lifecycle import ActionSubmission
from simulation.models import RunId
from simulation.persistence import (
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    PayloadHash,
    ReplayRequest,
    ReplayStatus,
    RunCreateRequest,
    SnapshotId,
    TickAppendRequest,
    WorldSnapshot,
)
from simulation.replay import ReplayService
from simulation.service import PersistentSimulationService
from world.actions import Take, Wait
from world.identifiers import EntityId

pytestmark = pytest.mark.integration


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _snapshot(engine: WorldEngine, *, snapshot_id: str) -> WorldSnapshot:
    draft = WorldSnapshot(
        snapshot_id=SnapshotId(snapshot_id),
        run_id=engine.run_id,
        world_id=engine.world_id,
        seed=engine._config.seed,
        config=engine._config,
        registrations=engine._registrations,
        locations=tuple(engine._snapshot.world.state.locations.values()),
        bodies=tuple(engine._snapshot.world.state.bodies.values()),
        items=tuple(engine._snapshot.world.state.items.values()),
        resources=tuple(engine._snapshot.world.state.resources.values()),
        weather=tuple(engine._snapshot.world.state.weather.values()),
        next_tick=Tick(0),
        revision=engine.revision,
        event_schema_version=EVENT_SCHEMA_VERSION,
        projector_version=PROJECTOR_VERSION,
        persistence_codec_version=PERSISTENCE_CODEC_VERSION,
        derivation_version=engine._config.derivation_version or "v2",
        integrity_hash=PayloadHash("a" * 64),
        predecessor_commit_hash=None,
    )
    return WorldSnapshot(
        snapshot_id=draft.snapshot_id,
        run_id=draft.run_id,
        world_id=draft.world_id,
        seed=draft.seed,
        config=draft.config,
        registrations=draft.registrations,
        locations=draft.locations,
        bodies=draft.bodies,
        items=draft.items,
        resources=draft.resources,
        weather=draft.weather,
        next_tick=draft.next_tick,
        revision=draft.revision,
        event_schema_version=draft.event_schema_version,
        projector_version=draft.projector_version,
        persistence_codec_version=draft.persistence_codec_version,
        derivation_version=draft.derivation_version,
        integrity_hash=hash_snapshot(draft),
        predecessor_commit_hash=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("agents", "locations"), [(5, 10), (10, 20)])
async def test_scaled_world_postgres_round_trip(
    database_resources: DatabaseResources,
    agents: int,
    locations: int,
) -> None:
    factory = database_resources.session_factory
    runs = create_run_repository(factory)
    journal = create_tick_journal_repository(factory)
    snapshots = create_snapshot_repository(factory)
    run_id = _unique(f"scale-{agents}x{locations}")
    fixture = scaled_fixture(agents=agents, locations=locations, seed_tag=run_id)
    config = physical_config(2026)
    engine = WorldEngine(
        config=config,
        bootstrap=fixture.as_bootstrap(),
        run_id=RunId(run_id),
    )
    bootstrap = _snapshot(engine, snapshot_id=_unique("snap"))
    await runs.create_run(
        RunCreateRequest(
            run_id=RunId(run_id),
            world_id=fixture.world_id,
            seed=2026,
            config=config,
            bootstrap=bootstrap,
            derivation_version=config.derivation_version or "v2",
        )
    )
    service = PersistentSimulationService(engine, journal)
    batch = engine.observe()
    await service.resolve_tick(
        (
            ActionSubmission(
                batch.token, AgentId("agent-00"), Take(EntityId("item-00"))
            ),
            ActionSubmission(batch.token, AgentId("agent-01"), Wait()),
        )
    )
    batch2 = engine.observe()
    await service.resolve_tick(
        (ActionSubmission(batch2.token, AgentId("agent-00"), Wait()),)
    )
    live_fp = objective_fingerprint(engine)

    replay = ReplayService(runs, journal, snapshots)
    outcome = await replay.replay(ReplayRequest(run_id=RunId(run_id), target_tick=None))
    assert outcome.result.status is ReplayStatus.OK
    assert outcome.engine is not None
    assert objective_fingerprint(outcome.engine) == live_fp


@pytest.mark.asyncio
async def test_eventless_history_replays_across_two_snapshot_boundaries(
    database_resources: DatabaseResources,
) -> None:
    """A real SQL history with an eventless commit and two checkpoints replays."""
    factory = database_resources.session_factory
    runs = create_run_repository(factory)
    journal = create_tick_journal_repository(factory)
    snapshots = create_snapshot_repository(factory)
    run_id = _unique("scale-eventless")
    fixture = scaled_fixture(agents=0, locations=2, seed_tag=run_id)
    config = physical_config(2026)
    engine = WorldEngine(
        config=config,
        bootstrap=fixture.as_bootstrap(),
        run_id=RunId(run_id),
    )
    bootstrap = _snapshot(engine, snapshot_id=_unique("snap"))
    await runs.create_run(
        RunCreateRequest(
            run_id=RunId(run_id),
            world_id=fixture.world_id,
            seed=2026,
            config=config,
            bootstrap=bootstrap,
            derivation_version=config.derivation_version or "v2",
        )
    )
    service = PersistentSimulationService(engine, journal)
    live_observation_ticks: dict[int, int] = {}
    live_commit_hashes: list[str] = []
    live_fingerprints: dict[int, object] = {0: objective_fingerprint(engine)}
    for tick in range(6):
        batch = engine.observe()
        live_observation_ticks[tick] = batch.tick.value
        checkpoint = SnapshotId(_unique("ckpt")) if tick in (2, 4) else None
        commit = await service.resolve_tick((), checkpoint_id=checkpoint)
        assert commit.tick == Tick(tick)
        live_commit_hashes.append(commit.commit_hash.value)
        live_fingerprints[tick + 1] = objective_fingerprint(engine)

    # A zero-event tick is a legal committed boundary; append one through the
    # real repository so the verifier must prove an empty range, not infer it.
    typed_run_id = RunId(run_id)
    last_commit = await journal.get_tick_commit(typed_run_id, Tick(5))
    assert last_commit is not None
    eventless = await journal.append_tick(
        TickAppendRequest(
            run_id=typed_run_id,
            tick=Tick(6),
            expected_base_revision=engine.revision,
            expected_predecessor_commit_hash=last_commit.commit_hash,
            idempotency_key="eventless-tick-6",
        )
    )
    assert eventless.event_count == 0
    live_commit_hashes.append(eventless.commit_hash.value)

    stored = await journal.list_tick_commits(
        typed_run_id, from_tick=Tick(0), to_tick=None
    )
    assert [commit.commit_hash.value for commit in stored] == live_commit_hashes
    events = await journal.list_events(
        typed_run_id, from_tick=Tick(0), to_tick=None, limit=1000, offset=0
    )
    assert events
    assert all(event.tick != 6 for event in events)

    replay = ReplayService(runs, journal, snapshots)
    snapshot_ticks: list[int] = []
    for target in (2, 3, 4, 5, 6, 7):
        outcome = await replay.replay(
            ReplayRequest(run_id=typed_run_id, target_tick=Tick(target))
        )
        assert outcome.result.status is ReplayStatus.OK
        assert outcome.engine is not None
        if target <= 6:
            assert (
                objective_fingerprint(outcome.engine)
                == live_fingerprints[target]
            )
        if outcome.result.snapshot_id is not None:
            assert outcome.result.snapshot_next_tick is not None
            snapshot_ticks.append(outcome.result.snapshot_next_tick.value)
        if target < 6:
            restored = outcome.engine.observe()
            assert restored.tick.value == live_observation_ticks[target]
    assert len(set(snapshot_ticks)) >= 2
