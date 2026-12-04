"""Replay-v26 environment details decode with the disaster write pair.

Disaster-active runs write ``EVENT_SCHEMA_REPLAY_V26`` while the ecology
channel also emits production/environment details. The persistence decoder must
accept those details at the active disaster pair instead of stopping at the
pre-disaster window.
"""

from __future__ import annotations

from persistence.orm import WorldEventOrm
from persistence.readers import (
    event_cause_payload,
    event_details_payload,
    event_from_orm,
    event_occurrence_payload,
)
from simulation.journal import (
    decode_persistence,
    encode_persistence,
    hash_world_event,
)
from world.effects import SystemCause, SystemEffectFamily
from world.events import (
    EVENT_SCHEMA_REPLAY_V26,
    ResourceNodeDepleted,
    ResourceRegenerated,
    WorldEvent,
    build_occurrence_context,
    make_physical_replayable_event,
)
from world.identifiers import EntityId, EventId, RequestId, WorldId, WorldRevision


def _event(details: object, *, sequence: int) -> WorldEvent:
    return make_physical_replayable_event(
        event_id=EventId(f"event-v26-{sequence}"),
        run_id="run-v26",
        world_id=WorldId("world-v26"),
        tick=3,
        sequence=sequence,
        cause=SystemCause(
            RequestId(f"request-v26-{sequence}"),
            SystemEffectFamily.RESOURCE_NODE,
            EntityId("res-spring-water"),
            1,
        ),
        resulting_revision=WorldRevision(3),
        details=details,  # type: ignore[arg-type]
        occurrence=build_occurrence_context(
            details,  # type: ignore[arg-type]
            origin_location_id=EntityId("loc-spring"),
        ),
        schema_version=EVENT_SCHEMA_REPLAY_V26,
    )


def _orm_row(event: WorldEvent) -> WorldEventOrm:
    return WorldEventOrm(
        run_id=event.run_id,
        tick=event.tick,
        sequence=event.sequence,
        event_id=event.event_id.value,
        world_id=event.world_id.value,
        request_id=event.request_id.value,
        resulting_revision=event.resulting_revision.value,
        schema_version=event.schema_version,
        event_type=event.event_type,
        actor_id=None if event.actor_id is None else event.actor_id.value,
        target_id=None if event.target_id is None else event.target_id.value,
        details=event_details_payload(event),
        cause=event_cause_payload(event),
        occurrence=event_occurrence_payload(event),
        payload_hash=hash_world_event(event).value,
    )


def test_resource_regenerated_at_disaster_pair_round_trips() -> None:
    event = _event(
        ResourceRegenerated(EntityId("res-spring-water"), 0.5, 4.5),
        sequence=0,
    )
    assert decode_persistence(encode_persistence(event), WorldEvent) == event
    assert event_from_orm(_orm_row(event)) == event


def test_resource_node_depleted_at_disaster_pair_round_trips() -> None:
    event = _event(
        ResourceNodeDepleted(EntityId("res-spring-water"), 0.0),
        sequence=1,
    )
    assert decode_persistence(encode_persistence(event), WorldEvent) == event
    assert event_from_orm(_orm_row(event)) == event
