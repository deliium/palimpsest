# mypy: ignore-errors
"""Research-audit launch coverage for ordinary V4 assignments."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agents.models import AgentId
from experiments.catalog import (
    base_runner_config_from_scenario,
    experiment_a_memory,
    experiment_infrastructure_networks,
)
from experiments.coordinator import ExperimentAssignment, materialize_assignments
from experiments.research_audit_registry import (
    V4_EXPERIMENT_IDS,
    V4ResearchAuditRegistry,
    build_research_audit_disposition,
    build_research_audit_start,
)
from llm.routing import CognitiveModelTask, ModelRoutingSpec
from persistence.research_audit_filesystem import FilesystemResearchAuditStore
from research_runner.research_audit_build import resolve_research_build_identity
from research_runner.research_audit_composition import (
    ResearchAuditLauncherLock,
    create_research_audit_writer,
)
from simulation.models import RunId
from simulation.new_agent_initialization import default_new_agent_initialization_spec
from simulation.research_audit import (
    ResearchAuditFinality,
    ResearchAuditOutcome,
    ResearchAuditUnitState,
    decode_research_audit_disposition,
)
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V25,
    AgentCognitionSpec,
    AgentRunnerSpec,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    SimulationRunnerResult,
    V3CapabilityFlags,
    WorldScenarioSpec,
    example_population_lifecycle_spec,
)
from simulation.runner_serialization import encode_runner_config
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.identifiers import WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit


def _base(*, v4: bool = False) -> SimulationRunnerConfig:
    body = alive_body("body-1")
    agent_id = AgentId("agent-1")
    base = base_runner_config_from_scenario(
        seed=23,
        stochastic_identity="cmp-audit",
        scenario=WorldScenarioSpec(
            world_id=WorldId("world-1"),
            revision=WorldRevision(0),
            physical_rules=default_physical_rules(),
            locations=(make_location(),),
            bodies=(body,),
            weather=(make_weather(),),
        ),
        agents=(
            AgentRunnerSpec(
                agent_id=agent_id,
                entity_id=body.entity_id,
                cognition=AgentCognitionSpec(agent_id=agent_id),
            ),
        ),
        max_ticks=1,
    )
    if not v4:
        return base
    return replace(
        base,
        provider=replace(base.provider, model="base-model"),
        model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.ROUTINE_SOCIAL, "routed-model"),)
        ),
    )


def _assignment(
    config: SimulationRunnerConfig | None = None,
    *,
    experiment_id: str = "infrastructure_networks@1",
) -> ExperimentAssignment:
    config = config or _base(v4=True)
    return ExperimentAssignment(
        experiment_id=experiment_id,
        condition_id="treatment",
        condition_ordinal=0,
        seed=config.seed,
        seed_ordinal=0,
        replicate_index=0,
        run_id=RunId("run-audit-1"),
        runner_config=config,
    )


def _result() -> SimulationRunnerResult:
    return SimulationRunnerResult(
        run_id=RunId("run-audit-1"),
        ticks_committed=1,
        stop_reason=RunnerStopReasonCode.MAX_TICKS,
        attempt_receipts=(),
    )


def test_v4_generational_configuration_uses_species_defaults_identity() -> None:
    config = replace(
        _base(v4=True),
        schema_version=RUNNER_SCHEMA_VERSION_V25,
        population_lifecycle=example_population_lifecycle_spec(),
        new_agent_initialization=default_new_agent_initialization_spec(),
        v3_capability_flags=V3CapabilityFlags(),
    )
    assignment = _assignment(config)
    start = build_research_audit_start(
        assignment,
        build=resolve_research_build_identity(
            environment={"PALIMPSEST_RESEARCH_SOURCE_STATE": "clean"}
        ),
    )
    init = config.new_agent_initialization
    assert init is not None
    assert start.architecture.initialization_profile.value == init.species_defaults_id


def test_registry_covers_public_v4_catalog_and_controls() -> None:
    registry = V4ResearchAuditRegistry()
    assert registry.unsupported_experiment_ids() == frozenset()
    assert "infrastructure_networks@1" in V4_EXPERIMENT_IDS
    assert registry.requires_audit("infrastructure_networks@1", _base())
    assert registry.requires_audit("memory@1", _base(v4=True))
    assert not registry.requires_audit("memory@1", _base(v4=False))


def test_real_catalog_assignments_are_covered() -> None:
    definition = experiment_infrastructure_networks(_base())
    assignments = materialize_assignments(definition)
    assert assignments
    registry = V4ResearchAuditRegistry()
    assert all(
        registry.requires_audit(item.experiment_id, item.runner_config)
        for item in assignments
    )
    control = experiment_a_memory(_base())
    assert not registry.requires_audit(
        control.experiment_id, control.conditions[0].runner_config
    )


def test_start_and_disposition_bind_native_config_and_result(tmp_path: Path) -> None:
    build = resolve_research_build_identity(
        environment={"PALIMPSEST_RESEARCH_SOURCE_STATE": "clean"}
    )
    assignment = _assignment()
    start = build_research_audit_start(assignment, build=build)
    assert start.schemas.runner_schema.value == (
        assignment.runner_config.wire_schema_version
    )
    assert start.world.runner_config_digest.value is not None
    assert start.world.runner_config_reference is not None
    disposition = build_research_audit_disposition(
        start,
        config=assignment.runner_config,
        outcome=ResearchAuditOutcome.COMPLETED,
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=_result(),
    )
    assert disposition.outcome is ResearchAuditOutcome.COMPLETED
    assert disposition.result_reference is not None
    assert disposition.finalized_anchor.value == 1


def test_v68_wire_marker_is_recorded_separately(tmp_path: Path) -> None:
    config = replace(
        _base(v4=True),
        model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.ROUTINE_SOCIAL, "routed-model"),)
        ),
    )
    assignment = _assignment(config)
    build = resolve_research_build_identity(environment={})
    start = build_research_audit_start(assignment, build=build)
    assert assignment.runner_config.schema_version != "runner-config-v68"
    assert start.schemas.runner_schema.value == "runner-config-v68"
    assert start.world.runner_config_reference.schema_version == "runner-config-v68"
    assert "routine_social" in " ".join(start.model_prompt.task_routes.values)


def test_filesystem_writer_seals_start_and_disposition(tmp_path: Path) -> None:
    writer = create_research_audit_writer(tmp_path / "audit")
    assignment = _assignment()
    start = writer.begin(assignment)
    with pytest.raises(ValueError):
        writer.begin(assignment)
    writer.finish(
        start,
        outcome=ResearchAuditOutcome.COMPLETED,
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=_result(),
    )
    store = FilesystemResearchAuditStore(tmp_path / "audit")
    summary = store.read_for_run(assignment.run_id.value, start.unit_key)
    assert summary is not None
    assert summary.unit_state is ResearchAuditUnitState.COMPLETED
    assert summary.latest_report_digest is None
    assert store.read_start(assignment.run_id.value, start.unit_key) == start
    config_reference = start.world.runner_config_reference
    assert config_reference is not None
    assert store.read_native_artifact(config_reference.digest) == encode_runner_config(
        assignment.runner_config
    )
    disposition = decode_research_audit_disposition(
        store._read_record(summary.latest_disposition_digest)
    )
    assert disposition.result_reference is not None
    assert store.read_native_artifact(disposition.result_reference.digest)


def test_launcher_lock_is_exclusive(tmp_path: Path) -> None:
    with ResearchAuditLauncherLock(tmp_path):
        with pytest.raises(BlockingIOError):
            ResearchAuditLauncherLock(tmp_path)
    with ResearchAuditLauncherLock(tmp_path):
        pass
