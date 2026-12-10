"""Production wiring and native case facts for formal rules, disputes, evidence."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from typing import cast

import pytest

import experiments.open_ended_benchmark_law as law
from experiments.open_ended_benchmark_execution import execute_open_ended_assignment
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_composition import (
    mechanism_driver_for,
    resolve_fixture_config,
)
from simulation.runner_models import SimulationRunnerConfig

_CASES = ("formalized-norm", "contract-dispute", "fallible-evidence")


def _fallback(seed: int, horizon: int) -> SimulationRunnerConfig:
    definition = regional_migration_scenario(seed=seed, max_ticks=horizon)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    return by_id["ay-accurate-evidence"]


def _mechanism_assignment(
    case_id: str, *, horizon: int | None = None
) -> OpenEndedAssignment:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=(case_id,)
    )[0]
    if horizon is not None:
        assignment = replace(assignment, horizon_ticks=horizon)
    return assignment


def _autonomous_assignment(case_id: str) -> OpenEndedAssignment:
    return registry().assignments(
        OpenEndedProfile.RESEARCH, case_ids=(case_id,)
    )[0]


@pytest.mark.parametrize("case_id", _CASES)
def test_law_cases_have_a_native_fixture_and_driver(case_id: str) -> None:
    assignment = _mechanism_assignment(case_id)
    resolved = resolve_fixture_config(assignment)
    assert resolved != _fallback(assignment.seed, assignment.horizon_ticks)
    assert law.resolve_case_fixture(assignment) is not None
    assert mechanism_driver_for(assignment) is not None
    assert law.case_driver(assignment) is not None


@pytest.mark.parametrize("case_id", _CASES)
def test_law_modules_disown_foreign_and_autonomous_assignments(case_id: str) -> None:
    autonomous = _autonomous_assignment(case_id)
    assert law.case_driver(autonomous) is None
    foreign = _mechanism_assignment("organization-growth")
    assert law.resolve_case_fixture(foreign) is None
    assert law.case_driver(foreign) is None


def _run(case_id: str, *, horizon: int) -> dict[str, object]:
    assignment = _mechanism_assignment(case_id, horizon=horizon)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.delenv(
            "PALIMPSEST_OPEN_ENDED_BENCHMARK_SMOKE", raising=False
        )
        config = resolve_fixture_config(assignment)
        driver = mechanism_driver_for(assignment)
        observation = asyncio.run(
            execute_open_ended_assignment(
                assignment, config, case_driver=driver
            )
        )
    return dict(observation.case_facts)


def test_formalized_norm_executes_native_rule_lineage_and_social_isolation() -> None:
    facts = _run("formalized-norm", horizon=16)
    stages = tuple(cast(Sequence[object], facts.get("law.rule_stages", ())))
    assert {"habit", "norm", "documented", "recognized_enforcement"} <= set(stages)
    assert facts["law.revision_parents"]
    assert facts["law.earlier_version_retained"] is True
    assert facts["law.prohibited_act_resolved"] is True
    assert facts["law.impossible_act_rejected"] is True
    assert facts["law.cohort_receipts"]


def test_contract_dispute_executes_claims_proposals_and_voluntary_follow_through() -> (
    None
):
    facts = _run("contract-dispute", horizon=8)
    assert facts["law.contract_claims"]
    assert facts["law.mediation_proposals"]
    assert facts["law.follow_through_receipts"]
    assert facts["law.one_sided_acceptance"] is False
    assert facts["law.binding_enforcement"] is False
    assert facts["law.forced_transfer"] is False


def test_fallible_evidence_executes_delivery_record_mismatch_and_shared_root() -> (
    None
):
    facts = _run("fallible-evidence", horizon=8)
    assert facts["law.deliveries"]
    assert facts["law.interpretations"]
    assert facts["law.record_fact_mismatch"] is True
    assert facts["law.record_rewrote_fact"] is False
    assert facts["law.shared_roots"]
    assert facts["law.independent_roots"] == ()
