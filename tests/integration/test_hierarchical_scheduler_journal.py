"""PostgreSQL durability proofs for scheduler decisions (V4-52)."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import select
from tests.unit.test_hierarchical_scheduler_runner import v67_config

from agents.cognition.deliberation import CommandPlanner
from agents.cognition.models import ActionPlan, CognitiveLoopInput
from infrastructure.database import DatabaseResources
from persistence import create_run_repository, create_tick_journal_repository
from persistence.orm import TickCommitOrm
from simulation.clock import Tick
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import RunnerPersistenceSpec
from world.actions import Wait

pytestmark = pytest.mark.integration


@pytest.fixture
def waiter(monkeypatch: pytest.MonkeyPatch) -> None:
    async def wait(
        _self: CommandPlanner,
        data: CognitiveLoopInput,
        *args: object,
        **kwargs: object,
    ) -> ActionPlan:
        return ActionPlan(data.agent_id, Wait(), 1.0)

    monkeypatch.setattr(CommandPlanner, "plan", wait)


@pytest.mark.asyncio
async def test_v67_decisions_persist_for_ordinary_and_empty_ticks(
    database_resources: DatabaseResources,
    waiter: None,
) -> None:
    session_factory = database_resources.session_factory
    runs = create_run_repository(session_factory)
    journal = create_tick_journal_repository(session_factory)
    config = replace(
        v67_config(owners=1, ticks=4, idle=64),
        persistence=RunnerPersistenceSpec(durable=True),
    )
    run_id = RunId(f"run-v67-journal-{uuid4().hex[:12]}")
    async with await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=RunnerDependencyFactories(
            run_repository=runs,
            journal=journal,
        ),
    ) as runner:
        receipts = [await runner.run_tick() for _ in range(4)]

    for tick, receipt in enumerate(receipts):
        assert receipt.scheduler_decision is not None
        stored = await journal.get_tick_commit(run_id, Tick(tick))
        assert stored is not None
        assert stored.scheduler_decision == receipt.scheduler_decision
        assert stored.commit_hash is not None
    assert receipts[1].submission_count == 0
    assert receipts[1].scheduler_decision is not None
    assert receipts[3].scheduler_decision is not None
    assert receipts[3].scheduler_decision.analytics_due is False

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(TickCommitOrm)
                .where(TickCommitOrm.run_id == run_id.value)
                .order_by(TickCommitOrm.tick)
            )
        ).scalars().all()
    assert len(rows) == 4
    assert all(row.scheduler_decision for row in rows)
