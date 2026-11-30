"""Integration: pushed relationship inspection matches the reference adapter."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import insert
from tests.simulation_helpers import make_location, make_weather

from agents.models import AgentId
from infrastructure.database import DatabaseResources, session_scope
from persistence import create_run_repository, create_subjective_evidence_loader
from persistence.subjective_orm import DirectedRelationshipOrm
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


async def _prepare(
    resources: DatabaseResources, *, ids: tuple[str, ...]
) -> str:
    run_id = _unique("v454-rel-inspect")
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
    rows = []
    for index, relationship_id in enumerate(ids):
        target = f"agent-t{index:02d}"
        rows.append(
            {
                "run_id": run_id,
                "source_id": "agent-1",
                "relationship_id": relationship_id,
                "target_id": target,
                "activation_state": "active",
                "current_revision_id": f"rev-{relationship_id}",
                "revision_ordinal": 0,
                "created_tick": index // 2,
                "updated_tick": index // 2,
                "policy_id": "v454",
                "policy_version": "1",
            }
        )
    rows.append(
        {
            "run_id": run_id,
            "source_id": "agent-2",
            "relationship_id": "rel-other",
            "target_id": "agent-x",
            "activation_state": "active",
            "current_revision_id": "rev-rel-other",
            "revision_ordinal": 0,
            "created_tick": 0,
            "updated_tick": 0,
            "policy_id": "v454",
            "policy_version": "1",
        }
    )
    async with session_scope(resources.session_factory) as session:
        await session.execute(insert(DirectedRelationshipOrm), rows)
        await session.commit()
    return run_id


async def test_pushed_relationship_inspection_matches_reference(
    database_resources: DatabaseResources,
) -> None:
    ids = tuple(f"rel-{suffix}" for suffix in ("Z", "a", "B", "c"))
    run_id = await _prepare(database_resources, ids=ids)
    pushed = create_subjective_evidence_loader(database_resources.session_factory)
    reference = create_subjective_evidence_loader(
        database_resources.session_factory
    )
    reference._code_point_order = False

    cursor = None
    pages = 0
    while True:
        new_page = await pushed.load_relationships_page(
            run_id=run_id, owner_id="agent-1", after=cursor, limit=1
        )
        old_page = await reference.load_relationships_page(
            run_id=run_id, owner_id="agent-1", after=cursor, limit=1
        )
        assert new_page == old_page
        cursor = new_page.next_cursor
        pages += 1
        assert pages < 20
        if cursor is None:
            break


async def test_pushed_relationship_keyset_is_exact_on_code_point_order(
    database_resources: DatabaseResources,
) -> None:
    ids = ("rel-a", "rel-b", "rel-c", "rel-d")
    run_id = await _prepare(database_resources, ids=ids)
    pushed = create_subjective_evidence_loader(database_resources.session_factory)
    pushed._code_point_order = True
    reference = create_subjective_evidence_loader(
        database_resources.session_factory
    )
    reference._code_point_order = False
    for owner in ("agent-1", "agent-2"):
        cursor = None
        count = 0
        while True:
            new_page = await pushed.load_relationships_page(
                run_id=run_id, owner_id=owner, after=cursor, limit=2
            )
            old_page = await reference.load_relationships_page(
                run_id=run_id, owner_id=owner, after=cursor, limit=2
            )
            assert new_page == old_page
            count += new_page.item_count
            cursor = new_page.next_cursor
            if cursor is None:
                break
        assert count == (4 if owner == "agent-1" else 1)


async def test_semantic_belief_pages_stay_on_the_existing_path(
    database_resources: DatabaseResources,
) -> None:
    ids = ("rel-a", "rel-b")
    run_id = await _prepare(database_resources, ids=ids)
    loader = create_subjective_evidence_loader(database_resources.session_factory)
    page = await loader.load_beliefs_page(
        run_id=run_id, owner_id="agent-1", limit=10
    )
    assert page.item_count == 0
    assert page.next_cursor is None
