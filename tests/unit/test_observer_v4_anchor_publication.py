"""Completed-run anchor verification rejects nonterminal and mismatched runs."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from experiments.observer_v4_anchor_publication import (
    CompletedRunAnchorError,
    verify_completed_run,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.persistence import TickCommit
from simulation.run_control import RunLifecycleState
from tests.unit.test_observer_replay import RUN_ID, _commit, _move_and_wait

pytestmark = pytest.mark.unit


def _result(boundary: int = 1) -> object:
    return SimpleNamespace(run_id=RunId(RUN_ID), ticks_committed=boundary)


def _record(**overrides: object) -> object:
    payload: dict[str, object] = {
        "lifecycle_state": RunLifecycleState.COMPLETED,
        "lease": None,
        "ticks_committed": 1,
    }
    payload.update(overrides)
    return SimpleNamespace(**payload)


class _RunControl:
    def __init__(self, record: object | None) -> None:
        self.record = record

    async def get(self, run_id: RunId) -> object | None:
        return self.record


class _Replay:
    def __init__(self, commits: tuple[TickCommit, ...], *, head_tick: int = 1) -> None:
        self.commits = commits
        self.head_tick = head_tick
        self.last_commit_hash = commits[-1].commit_hash if commits else None

    async def head(self, run_id: RunId) -> object:
        return SimpleNamespace(
            next_tick=Tick(self.head_tick),
            last_commit_hash=self.last_commit_hash,
        )

    async def read_commit_page(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None,
        limit: int,
    ) -> object:
        selected = tuple(
            commit
            for commit in self.commits
            if commit.tick.value >= from_tick.value
            and (to_tick is None or commit.tick.value <= to_tick.value)
        )
        return SimpleNamespace(commits=selected, next_from_tick=None)


@pytest.mark.asyncio
async def test_verified_terminal_run_yields_boundary_and_commit_hash() -> None:
    events = _move_and_wait()
    commit = _commit(events)
    proof = await verify_completed_run(
        _result(),
        run_control=_RunControl(_record()),  # type: ignore[arg-type]
        replay=_Replay((commit,)),  # type: ignore[arg-type]
    )
    assert proof.boundary_tick == 1
    assert proof.final_commit_hash == commit.commit_hash.value


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("record", "code"),
    [
        (None, "observer_anchor_run_missing"),
        (
            _record(lifecycle_state=RunLifecycleState.RUNNING),
            "observer_anchor_run_not_completed",
        ),
        (_record(lease=object()), "observer_anchor_run_leased"),
        (_record(ticks_committed=2), "observer_anchor_boundary_mismatch"),
    ],
)
async def test_nonterminal_or_mismatched_runs_fail_closed(
    record: object | None, code: str
) -> None:
    events = _move_and_wait()
    commit = _commit(events)
    with pytest.raises(CompletedRunAnchorError) as raised:
        await verify_completed_run(
            _result(),
            run_control=_RunControl(record),  # type: ignore[arg-type]
            replay=_Replay((commit,)),  # type: ignore[arg-type]
        )
    assert raised.value.code == code


@pytest.mark.asyncio
async def test_head_mismatch_is_rejected() -> None:
    events = _move_and_wait()
    commit = _commit(events)
    with pytest.raises(CompletedRunAnchorError) as raised:
        await verify_completed_run(
            _result(),
            run_control=_RunControl(_record()),  # type: ignore[arg-type]
            replay=_Replay((commit,), head_tick=2),  # type: ignore[arg-type]
        )
    assert raised.value.code == "observer_anchor_head_mismatch"
