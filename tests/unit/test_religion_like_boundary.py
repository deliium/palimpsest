"""Guarded finalized-boundary export for religion-like analysis."""

from __future__ import annotations

import pytest

from experiments.reference_scenario import build_reference_scenario
from simulation.fork_checkpoint import ForkCheckpointError
from simulation.models import RunId
from simulation.religion_like_evidence import (
    ReligionLikeEvidenceError,
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerStopReasonCode

pytestmark = pytest.mark.unit

FINGERPRINT = "a" * 64


def _study() -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("myth", "myths", (FINGERPRINT,)),
            ReligionLikeSelector(
                "rite",
                "rituals",
                ("timed_gathering", "wait", None, "day", "none", None),
            ),
            ReligionLikeSelector(
                "norm", "norms", ("return_transfer", "give_back", None, None)
            ),
            ReligionLikeSelector(
                "symbol",
                "symbols",
                ("attributive", "red", "stone", "location"),
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "p",
                ("myth", "rite", "norm", "symbol"),
                ("myths", "rituals", "norms", "symbols"),
                4,
                1,
                2,
                ("myths", "symbols"),
            ),
        ),
    )


async def _runner(run_id: str) -> tuple[SimulationRunner, object]:
    bundle = build_reference_scenario()
    runner = await SimulationRunner.from_config(
        bundle.config, run_id=RunId(run_id)
    )
    runner.set_intervention_arbiter(bundle.arbiter)
    return runner, bundle


@pytest.mark.asyncio
async def test_initial_boundary_is_detached_and_idempotent() -> None:
    runner, _bundle = await _runner("run-religion-initial")
    async with runner:
        with pytest.raises(ForkCheckpointError):
            await runner.export_religion_like_boundary(study=_study())
        await runner.initialize_finalized_boundary()
        first = await runner.export_religion_like_boundary(study=_study())
        second = await runner.export_religion_like_boundary(study=_study())
        assert first.boundary_tick == 0
        assert first.rows == ()
        assert first.living_owners
        assert first == second
        assert runner.ticks_committed == 0
        for owner in first.living_owners:
            for lane in ("myths", "rituals", "norms", "symbols"):
                assert first.coverage_for(owner, lane) is not None


@pytest.mark.asyncio
async def test_ordinary_and_terminal_boundaries_match_cursors() -> None:
    runner, _bundle = await _runner("run-religion-boundaries")
    async with runner:
        await runner.initialize_finalized_boundary()
        await runner.run_tick()
        ordinary = await runner.export_religion_like_boundary(study=_study())
        assert ordinary.boundary_tick == runner.ticks_committed == 1
        assert ordinary.revision == runner.engine.revision.value
        assert ordinary.study_digest == _study().digest

        await runner.finish_run(RunnerStopReasonCode.MAX_TICKS)
        terminal = await runner.export_religion_like_boundary(study=_study())
        assert terminal.boundary_tick == runner.ticks_committed
        assert terminal.revision == runner.engine.revision.value
        assert terminal.run_id == runner.run_id.value
        # The terminal export is inspect-only and cannot advance the run.
        assert runner.ticks_committed == terminal.boundary_tick


@pytest.mark.asyncio
async def test_export_requires_exact_study_type() -> None:
    runner, _bundle = await _runner("run-religion-bad-study")
    async with runner:
        await runner.initialize_finalized_boundary()
        with pytest.raises(ReligionLikeEvidenceError):
            await runner.export_religion_like_boundary(study=object())  # type: ignore[arg-type]
