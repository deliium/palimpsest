"""Native-witness integration rows for the V4-67 invariant gate."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit.open_ended_helpers import assignment

from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
    verify_objective_twin,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedExecutionStatus,
    OpenEndedProfile,
    OpenEndedSourceKind,
    OpenEndedSourceReference,
    build_cell,
    build_manifest,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_store import OpenEndedBenchmarkStore

pytestmark = pytest.mark.integration


def test_native_objective_witness_and_audit_replay(tmp_path: Path) -> None:
    base = next(
        item.runner_config
        for item in regional_migration_scenario(seed=23, max_ticks=2).conditions
        if item.condition_id == "ay-accurate-evidence"
    )
    item = replace(assignment("organization-growth"), horizon_ticks=2)
    config = replace(base, stop_policy=replace(base.stop_policy, max_ticks=2))
    first = asyncio.run(execute_open_ended_assignment(item, config))
    second = asyncio.run(execute_open_ended_assignment(item, config))
    verify_objective_twin(first, second)
    assert first.terminal_objective_hash == second.terminal_objective_hash
    assert first.boundaries

    cell = build_cell_from_observation(first, replay_status="verified_twin")
    assert cell["execution_status"] == OpenEndedExecutionStatus.COMPLETED.value
    assert cell["evidence"] == OpenEndedEvidence.PARTIAL.value
    assert cell["terminal_digest"] == first.terminal_objective_hash


def test_store_round_trip_and_tamper_rejection(tmp_path: Path) -> None:
    items = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-growth",)
    )
    manifest = build_manifest(
        registry(),
        profile=OpenEndedProfile.MECHANISM,
        source_identity={"code_revision": "deadbeef", "source_clean": True},
        assignments=items,
        selective=True,
        diagnostic=True,
    )
    item = items[0]
    receipt = OpenEndedCheckReceipt(
        check_id=registry().checks_for(item.case_id)[0].check_id,
        status=OpenEndedCheckStatus.PASS,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        reason_code="native_witness",
        source_references=(
            OpenEndedSourceReference(
                source_kind=OpenEndedSourceKind.OBJECTIVE_EVENT,
                reference_id="event-1",
                tick=1,
            ),
        ),
        count=1,
        denominator=1,
    )
    cell = build_cell(
        assignment=item,
        run_id=item.native_run_id,
        audit_id="audit-1",
        execution_status=OpenEndedExecutionStatus.COMPLETED,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        terminal_digest="a" * 64,
        replay_status="verified",
        finalized_boundary=item.horizon_ticks,
        checks=(receipt,),
    )
    store = OpenEndedBenchmarkStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize(manifest)
        store.publish_cell(cell)
        assert store.verify(require_complete=True)["complete"] is True
    path = next((tmp_path / "cells").glob("*.json"))
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            '"terminal_digest":"' + "a" * 64 + '"',
            '"terminal_digest":"' + "b" * 64 + '"',
        )
    )
    with pytest.raises(ValueError):
        with store.locked():
            store.verify(require_complete=True)
