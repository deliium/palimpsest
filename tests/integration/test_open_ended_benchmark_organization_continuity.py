"""End-to-end controlled evidence for the V4-67 organization-continuity case."""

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
    OrganizationContinuityDriver,
)
from experiments.open_ended_benchmark_suite import registry
from research_runner.open_ended_benchmark_composition import (
    extractors_for,
    resolve_fixture_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.scale]


def test_continuity_fixture_uses_owner_aligned_bodies() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-continuity",)
    )[0]
    config = resolve_fixture_config(assignment)
    assert config.schema_version == "runner-config-v56"
    assert config.scenario.bodies[0].entity_id.value == "body-agent-org-000"


@pytest.mark.asyncio
async def test_continuity_controlled_case_produces_complete_evidence() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-continuity",)
    )[0]
    assignment = replace(assignment, horizon_ticks=24)
    config = resolve_fixture_config(assignment)
    observation = await execute_open_ended_assignment(
        assignment, config, case_driver=OrganizationContinuityDriver()
    )
    cell = build_cell_from_observation(
        observation, extractors=extractors_for(assignment.case_id)
    )
    assert cell["evidence"] == "complete"
    raw_checks = cell["checks"]
    assert isinstance(raw_checks, list)
    checks = {row["check_id"]: row for row in cast(list[dict[str, object]], raw_checks)}
    assert set(checks) == {
        "organization-continuity-succession",
        "organization-continuity-split-merge",
        "organization-continuity-no-legacy-transfer",
    }
    assert all(row["status"] == "pass" for row in checks.values())
    facts = observation.case_facts
    split_events = facts["organization.split_events"]
    merge_events = facts["organization.merge_events"]
    succession = facts["organization.succession_lifecycle_refs"]
    assert isinstance(split_events, tuple) and split_events
    assert isinstance(merge_events, tuple) and merge_events
    assert isinstance(succession, tuple) and succession
