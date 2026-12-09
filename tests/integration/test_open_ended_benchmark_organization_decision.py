"""End-to-end controlled evidence for the V4-67 organization-decision case."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest

from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
)
from experiments.open_ended_benchmark_models import OpenEndedProfile
from experiments.open_ended_benchmark_organizations import (
    OrganizationDecisionDriver,
)
from experiments.open_ended_benchmark_suite import registry
from research_runner.open_ended_benchmark_composition import (
    extractors_for,
    resolve_fixture_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.scale]


def test_decision_fixture_uses_owner_aligned_bodies() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-decision",)
    )[0]
    config = resolve_fixture_config(assignment)
    assert config.schema_version == "runner-config-v56"
    assert len(config.agents) == 32
    body_ids = sorted(body.entity_id.value for body in config.scenario.bodies)
    assert body_ids[0] == "body-agent-org-000"
    assert body_ids[-1] == "body-agent-org-031"


@pytest.mark.asyncio
async def test_decision_controlled_case_produces_complete_evidence() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-decision",)
    )[0]
    assignment = replace(assignment, horizon_ticks=24)
    config = resolve_fixture_config(assignment)
    observation = await execute_open_ended_assignment(
        assignment, config, case_driver=OrganizationDecisionDriver()
    )
    cell = build_cell_from_observation(
        observation, extractors=extractors_for(assignment.case_id)
    )
    assert cell["evidence"] == "complete"
    raw_checks = cell["checks"]
    assert isinstance(raw_checks, list)
    checks = {row["check_id"]: row for row in cast(list[dict[str, object]], raw_checks)}
    assert set(checks) == {
        "organization-decision-proposal",
        "organization-decision-implementation",
        "organization-decision-no-admission-grant",
    }
    assert all(row["status"] == "pass" for row in checks.values())
    facts = observation.case_facts
    positions = facts["organization.positions"]
    implementations = facts["organization.implementations"]
    assert isinstance(positions, tuple)
    assert isinstance(implementations, tuple)
    assert "support" in positions
    assert "oppose" in positions
    assert implementations
