"""Integration: owner-scoped memory inspection pagination contract."""

from __future__ import annotations

import uuid

import pytest
from tests.simulation_helpers import make_location, make_weather

from agents.models import AgentId
from infrastructure.database import DatabaseResources
from memory.models import (
    ConceptMention,
    MemoryId,
    MemoryMutationBatch,
    MemoryProvenance,
    MemoryRunId,
    MemoryScope,
    MemoryScoreWeights,
    MemoryScoringPolicy,
    MemorySituationContext,
    MemorySourceKind,
    MemoryTrace,
    MentionId,
)
from persistence import (
    create_memory_service,
    create_run_repository,
    create_subjective_evidence_loader,
)
from simulation.bootstrap import AgentRegistration
from simulation.clock import Tick
from simulation.journal import hash_snapshot
from simulation.models import DERIVATION_VERSION, RunId, SimulationRunConfig
from simulation.persistence import (
    EVENT_SCHEMA_VERSION,
    PERSISTENCE_CODEC_VERSION,
    PROJECTOR_VERSION,
    PayloadHash,
    RunCreateRequest,
    SnapshotId,
    WorldSnapshot,
)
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

pytestmark = pytest.mark.integration


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _bootstrap(*, run_id: str) -> WorldSnapshot:
    body = AgentBody(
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
    draft = WorldSnapshot(
        snapshot_id=SnapshotId(f"snap-{run_id}"),
        run_id=RunId(run_id),
        world_id=WorldId("world-1"),
        seed=41,
        config=SimulationRunConfig(seed=41),
        registrations=(
            AgentRegistration(AgentId("agent-1"), EntityId("body-1")),
        ),
        locations=(make_location("loc-1", name="Camp"),),
        bodies=(body,),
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


def _trace(*, memory_id: str, owner: str, tick: int) -> MemoryTrace:
    return MemoryTrace(
        memory_id=MemoryId(memory_id),
        owner_id=AgentId(owner),
        world_revision=WorldRevision(0),
        concepts=(
            ConceptMention(
                mention_id=MentionId(f"c-{memory_id}"), concept="camp"
            ),
        ),
        entities=(),
        relations=(),
        context=MemorySituationContext(
            location_id=EntityId("loc-1"), tags=("day",)
        ),
        emotional_salience=0.5,
        confidence=0.9,
        provenance=MemoryProvenance(
            kind=MemorySourceKind.DIRECT_OBSERVATION, source_tick=tick
        ),
        created_tick=tick,
        source_tick=tick,
        last_access_tick=tick,
        access_count=0,
    )


async def _prepare(resources: DatabaseResources) -> str:
    run_id = _unique("v454-inspect")
    bootstrap = _bootstrap(run_id=run_id)
    runs = create_run_repository(resources.session_factory)
    await runs.create_run(
        RunCreateRequest(
            run_id=RunId(run_id),
            world_id=WorldId("world-1"),
            seed=bootstrap.seed,
            config=bootstrap.config,
            bootstrap=bootstrap,
            derivation_version=bootstrap.derivation_version,
        )
    )
    policy = MemoryScoringPolicy(
        policy_id="structured",
        version="1",
        weights=MemoryScoreWeights(recency=1.0),
    )
    service = create_memory_service(
        scope=MemoryScope(
            run_id=MemoryRunId(run_id), owner_id=AgentId("agent-1")
        ),
        session_factory=resources.session_factory,
        scoring_policy=policy,
    )
    # Equal ticks exercise the ID tie-break; a second owner proves isolation.
    ids = [f"m-{suffix}" for suffix in ("a", "b", "c", "d", "e", "f")]
    await service.apply(
        MemoryMutationBatch(
            writes=tuple(
                _trace(memory_id=memory_id, owner="agent-1", tick=index // 2)
                for index, memory_id in enumerate(ids)
            )
        )
    )
    other = create_memory_service(
        scope=MemoryScope(
            run_id=MemoryRunId(run_id), owner_id=AgentId("agent-2")
        ),
        session_factory=resources.session_factory,
        scoring_policy=policy,
    )
    await other.apply(
        MemoryMutationBatch(
            writes=(_trace(memory_id="m-other", owner="agent-2", tick=0),)
        )
    )
    return run_id


@pytest.mark.asyncio
async def test_memory_inspection_pages_cover_owner_rows_once(
    database_resources: DatabaseResources,
) -> None:
    run_id = await _prepare(database_resources)
    loader = create_subjective_evidence_loader(database_resources.session_factory)
    cursor = None
    total = 0
    pages = 0
    while True:
        page = await loader.load_traces_page(
            run_id=run_id, owner_id="agent-1", after=cursor, limit=2
        )
        total += page.item_count
        assert page.availability.value == "available"
        assert page.content_available is True
        cursor = page.next_cursor
        pages += 1
        assert pages < 20
        if cursor is None:
            break
    assert total == 6
    assert pages == 3


@pytest.mark.asyncio
async def test_memory_inspection_keeps_owner_scope(
    database_resources: DatabaseResources,
) -> None:
    run_id = await _prepare(database_resources)
    loader = create_subjective_evidence_loader(database_resources.session_factory)
    page = await loader.load_traces_page(
        run_id=run_id, owner_id="agent-1", limit=50
    )
    assert page.item_count == 6
    assert page.next_cursor is None
    other = await loader.load_traces_page(
        run_id=run_id, owner_id="agent-2", limit=50
    )
    assert other.item_count == 1
