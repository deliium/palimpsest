"""End-to-end controlled evidence for the wired V4-67 reference case."""

from __future__ import annotations

from typing import cast

import pytest

from experiments.open_ended_benchmark_execution import (
    build_cell_from_observation,
    execute_open_ended_assignment,
)
from experiments.open_ended_benchmark_models import OpenEndedProfile
from experiments.open_ended_benchmark_organizations import (
    OrganizationGrowthDriver,
    build_organization_growth_config,
)
from experiments.open_ended_benchmark_suite import registry
from research_runner.open_ended_benchmark_composition import (
    extractors_for,
    resolve_fixture_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.scale]


def test_growth_fixture_is_native_and_resolved() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-growth",)
    )[0]
    config = resolve_fixture_config(assignment)
    assert config is not None
    assert config.schema_version == "runner-config-v56"
    assert len(config.agents) == 32
    assert len(config.scenario.locations) == 2
    assert config.collective_projects is not None
    assert config.v4_capability_flags.organizations
    assert config.v4_capability_flags.infrastructure_networks


@pytest.mark.asyncio
async def test_growth_controlled_case_produces_complete_evidence() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-growth",)
    )[0]
    config = build_organization_growth_config(
        seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
    )
    observation = await execute_open_ended_assignment(
        assignment, config, case_driver=OrganizationGrowthDriver()
    )
    cell = build_cell_from_observation(
        observation, extractors=extractors_for(assignment.case_id)
    )
    assert cell["execution_status"] == "completed"
    assert cell["evidence"] == "complete"
    raw_checks = cell["checks"]
    assert isinstance(raw_checks, list)
    checks_list = cast(list[dict[str, object]], raw_checks)
    checks = {row["check_id"]: row for row in checks_list}
    assert set(checks) == {
        "organization-growth-qualifies",
        "organization-growth-contributors",
        "organization-growth-no-global-roster",
    }
    assert all(row["status"] == "pass" for row in checks.values())
    contributor_count = checks["organization-growth-contributors"]["count"]
    assert isinstance(contributor_count, int) and contributor_count >= 8
    assert len(checks_list) == 3
