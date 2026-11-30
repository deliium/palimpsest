"""V4 cursor proof parity across head, full seek and event aliases."""

from __future__ import annotations

import pytest

from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_v4_facts import ObserverV4ReplaySelection
from simulation.replay import scene_at_tick, scene_through_event
from tests.unit.test_observer_replay import (
    RUN_ID,
    observer_replay_service,
)

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_v4_head_seek_and_last_event_share_the_same_boundary(
    database_resources: object,
) -> None:
    """Disposable-DB gate; the synthetic journal stays independent of commit timing."""

    del database_resources
    service, events = observer_replay_service()
    head = await scene_at_tick(
        service,
        RunId(RUN_ID),
        target_tick=None,
        v4=ObserverV4ReplaySelection(),
    )
    seek = await scene_at_tick(
        service,
        RunId(RUN_ID),
        target_tick=Tick(1),
        v4=ObserverV4ReplaySelection(),
    )
    alias = await scene_through_event(
        service,
        RunId(RUN_ID),
        tick=Tick(0),
        through_sequence=len(events) - 1,
        v4=ObserverV4ReplaySelection(),
    )
    assert head.v4_proof is not None
    assert seek.v4_proof is not None
    assert alias.v4_proof is not None
    assert head.v4_proof.resolved_tick == seek.v4_proof.resolved_tick == 1
    assert alias.v4_proof.resolved_tick == 1
    assert alias.v4_proof.resolved_through_sequence is None
    assert seek.scene == alias.scene
    assert not hasattr(head, "engine")
    assert not hasattr(seek, "engine")
    assert not hasattr(alias, "engine")
