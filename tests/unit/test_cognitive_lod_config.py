"""Cognitive fidelity levels, schedules, resolver, and runner wire envelope."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import cast

import pytest

from agents.cognition.fidelity import (
    COGNITIVE_FIDELITY_LEVELS,
    CognitiveFidelityDirective,
    CognitiveFidelityLevel,
    fidelity_cadence,
)
from agents.models import AgentId
from api.observer_replay_context import (
    ObserverReplayContextError,
    PersistenceObserverReplayContextSource,
)
from experiments.matrix_factors import matrix_reference_fixture_base
from experiments.matrix_models import (
    EXPERIMENT_MATRIX_SCHEMA_VERSION,
    ExperimentMatrixSpec,
    GroupRole,
    MatrixEmbeddedBase,
    MatrixExecutionPolicy,
    MatrixFactor,
    MatrixFactorId,
    MatrixFactorLevel,
)
from experiments.matrix_serialization import (
    decode_matrix_spec,
    encode_matrix_spec,
)
from experiments.models import ExperimentSeedMatrix
from experiments.path_dependence_scenario import historical_contingency_scenario
from experiments.path_dependence_serialization import (
    decode_path_dependence_spec,
    encode_path_dependence_spec,
)
from simulation.branch_service import write_child_run_control_record
from simulation.cognitive_lod import (
    MAX_COGNITIVE_LOD_OVERRIDES,
    MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS,
    MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS,
    CognitiveLodOwnerSchedule,
    CognitiveLodSpec,
    CognitiveLodTransition,
)
from simulation.models import RunId
from simulation.persistence import RunControlRepository
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V64,
    SUPPORTED_RUNNER_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import (
    RunnerSerializationError,
    cognition_fingerprint,
    decode_runner_config,
    encode_runner_config,
    provider_fingerprint,
    runner_config_fingerprint,
    scenario_fingerprint,
)
from tests.unit.test_replication_real_runner import _science_config
from tests.unit.test_resilience_capture import _v63_config
from world.identifiers import AgentId as WorldAgentId


def _high() -> CognitiveLodTransition:
    return CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH)


def _spec(*transitions: CognitiveLodTransition) -> CognitiveLodSpec:
    return CognitiveLodSpec(default_schedule=transitions or (_high(),))


def test_fidelity_levels_are_closed_and_lowercase() -> None:
    assert COGNITIVE_FIDELITY_LEVELS == (
        CognitiveFidelityLevel.HIGH,
        CognitiveFidelityLevel.MEDIUM,
        CognitiveFidelityLevel.LOW,
    )
    assert [level.value for level in COGNITIVE_FIDELITY_LEVELS] == [
        "high",
        "medium",
        "low",
    ]
    assert [fidelity_cadence(level) for level in COGNITIVE_FIDELITY_LEVELS] == [1, 2, 4]
    with pytest.raises(TypeError):
        CognitiveFidelityDirective(level="high", expanded_pass_due=True)  # type: ignore[arg-type]


def test_directive_caps_follow_the_level_table() -> None:
    high = CognitiveFidelityDirective(CognitiveFidelityLevel.HIGH, True)
    assert high.recall_source_cap is None
    assert high.prospective_branch_cap is None
    assert high.prospective_depth_cap is None
    assert high.uses_provider
    assert high.refreshes_epistemic_attributions
    assert high.retrospective_counterfactuals_enabled

    medium_due = CognitiveFidelityDirective(CognitiveFidelityLevel.MEDIUM, True)
    assert medium_due.recall_source_cap == 4
    assert medium_due.prospective_branch_cap == 4
    assert medium_due.prospective_depth_cap == 2
    assert medium_due.max_new_tom_subjects == 2
    assert not medium_due.suppresses_theory_of_mind
    assert not medium_due.uses_provider
    assert not medium_due.reflection_allows_provider
    assert not medium_due.retrospective_counterfactuals_enabled

    medium_between = CognitiveFidelityDirective(CognitiveFidelityLevel.MEDIUM, False)
    assert medium_between.recall_source_cap == 2
    assert medium_between.max_new_tom_subjects is None
    assert medium_between.suppresses_theory_of_mind
    assert medium_between.reflection_suppressed

    low_due = CognitiveFidelityDirective(CognitiveFidelityLevel.LOW, True)
    assert low_due.recall_source_cap == 1
    assert low_due.prospective_branch_cap == 2
    assert low_due.prospective_depth_cap == 1
    assert low_due.suppresses_theory_of_mind
    assert low_due.reflection_suppressed


def test_schedule_validation_rejects_invalid_shapes() -> None:
    with pytest.raises(ValueError, match="schedule_must_start_at_zero"):
        _spec(CognitiveLodTransition(1, CognitiveFidelityLevel.LOW))
    with pytest.raises(ValueError, match="schedule_not_increasing"):
        _spec(
            _high(),
            CognitiveLodTransition(1, CognitiveFidelityLevel.LOW),
            CognitiveLodTransition(1, CognitiveFidelityLevel.MEDIUM),
        )
    with pytest.raises(ValueError, match="schedule_adjacent_duplicate"):
        _spec(
            _high(),
            CognitiveLodTransition(2, CognitiveFidelityLevel.HIGH),
        )
    with pytest.raises(TypeError):
        CognitiveLodTransition(True, CognitiveFidelityLevel.LOW)
    with pytest.raises(ValueError, match="invalid_tick"):
        CognitiveLodTransition(-1, CognitiveFidelityLevel.LOW)
    with pytest.raises(ValueError, match="empty_schedule"):
        CognitiveLodSpec(default_schedule=())
    with pytest.raises(ValueError, match="schedule_too_long"):
        CognitiveLodSpec(
            default_schedule=tuple(
                CognitiveLodTransition(
                    tick,
                    (
                        CognitiveFidelityLevel.HIGH
                        if index % 2 == 0
                        else CognitiveFidelityLevel.LOW
                    ),
                )
                for index, tick in enumerate(
                    range(MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS + 1)
                )
            )
        )


def test_overrides_must_be_unique_sorted_and_bounded() -> None:
    first = CognitiveLodOwnerSchedule(
        AgentId("alpha"), (_high(),)
    )
    second = CognitiveLodOwnerSchedule(AgentId("beta"), (_high(),))
    CognitiveLodSpec((_high(),), (first, second))
    with pytest.raises(ValueError, match="overrides_not_sorted"):
        CognitiveLodSpec((_high(),), (second, first))
    with pytest.raises(ValueError, match="duplicate_override_agent"):
        CognitiveLodSpec((_high(),), (first, first))
    too_many = tuple(
        CognitiveLodOwnerSchedule(
            AgentId(f"agent-{index:04d}"),
            (_high(),),
        )
        for index in range(MAX_COGNITIVE_LOD_OVERRIDES + 1)
    )
    with pytest.raises(ValueError, match="too_many_overrides"):
        CognitiveLodSpec((_high(),), too_many)


def test_aggregate_transition_cap() -> None:
    segments = 200
    transitions = tuple(
        CognitiveLodTransition(
            tick,
            (
                CognitiveFidelityLevel.HIGH
                if index % 2 == 0
                else CognitiveFidelityLevel.LOW
            ),
        )
        for index, tick in enumerate(range(segments))
    )
    per_owner = CognitiveLodOwnerSchedule(AgentId("alpha"), transitions)
    overrides = tuple(
        replace(per_owner, agent_id=AgentId(f"agent-{index:04d}"))
        for index in range(MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS // segments)
    )
    with pytest.raises(ValueError, match="too_many_transitions"):
        CognitiveLodSpec(transitions, overrides)


def test_resolver_uses_latest_transition_and_is_repeatable() -> None:
    default = (
        CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
        CognitiveLodTransition(3, CognitiveFidelityLevel.LOW),
        CognitiveLodTransition(9, CognitiveFidelityLevel.MEDIUM),
    )
    alpha = CognitiveLodOwnerSchedule(
        AgentId("alpha"),
        (
            CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM),
            CognitiveLodTransition(4, CognitiveFidelityLevel.HIGH),
        ),
    )
    resolver = CognitiveLodSpec(default, (alpha,)).resolver()

    assert resolver.directive_for(AgentId("alpha"), 0) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.MEDIUM, True
    )
    assert resolver.directive_for(AgentId("alpha"), 1) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.MEDIUM, False
    )
    assert resolver.directive_for(AgentId("alpha"), 4) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.HIGH, True
    )
    # An unlisted later admission follows the default schedule.
    assert resolver.directive_for(AgentId("newborn"), 3) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.LOW, True
    )
    assert resolver.directive_for(AgentId("newborn"), 6) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.LOW, False
    )
    assert resolver.directive_for(AgentId("newborn"), 9) == CognitiveFidelityDirective(
        CognitiveFidelityLevel.MEDIUM, True
    )
    # Repeated and out-of-order resolution is side-effect free.
    repeat = resolver.directive_for(AgentId("alpha"), 4)
    assert repeat == resolver.directive_for(AgentId("alpha"), 4)
    assert (
        resolver.directive_for(AgentId("newborn"), 3).level
        is CognitiveFidelityLevel.LOW
    )


def test_runner_facade_reexports_agent_ids() -> None:
    assert WorldAgentId is AgentId


def _v55_config() -> SimulationRunnerConfig:
    from experiments.institutionalization_scenario import institutionalization_scenario

    definition = institutionalization_scenario(seed=23, max_ticks=8)
    return next(
        condition.runner_config
        for condition in definition.conditions
        if condition.condition_id == "bf-institution-on"
    )


def _wrapped(base: SimulationRunnerConfig) -> SimulationRunnerConfig:
    founder = base.agents[0].agent_id
    spec = CognitiveLodSpec(
        default_schedule=(
            CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
            CognitiveLodTransition(2, CognitiveFidelityLevel.LOW),
        ),
        founder_overrides=(
            CognitiveLodOwnerSchedule(
                founder,
                (
                    CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM),
                    CognitiveLodTransition(1, CognitiveFidelityLevel.HIGH),
                ),
            ),
        ),
    )
    return replace(base, cognitive_lod=spec)


def test_wire_versions_are_separate_from_domain_bases() -> None:
    assert RUNNER_SCHEMA_VERSION_V64 == "runner-config-v64"
    assert RUNNER_SCHEMA_VERSION_V64 not in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert RUNNER_SCHEMA_VERSION_V64 in SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS
    with pytest.raises(ValueError, match="wire_schema_version_requires_envelope"):
        replace(_v55_config(), schema_version=RUNNER_SCHEMA_VERSION_V64)


@pytest.mark.parametrize("builder", (_v55_config, _science_config, _v63_config))
def test_v64_wraps_supported_base_without_changing_base_bytes(
    builder: Callable[[], SimulationRunnerConfig],
) -> None:
    base = builder()
    base_bytes = encode_runner_config(base)
    wrapped = _wrapped(base)
    assert wrapped.schema_version == base.schema_version
    assert wrapped.wire_schema_version == RUNNER_SCHEMA_VERSION_V64
    document = json.loads(encode_runner_config(wrapped).decode("utf-8"))
    assert set(document) == {"schema_version", "base_config", "cognitive_lod"}
    assert document["schema_version"] == RUNNER_SCHEMA_VERSION_V64
    assert document["base_config"] == json.loads(base_bytes.decode("utf-8"))
    spec_document = document["cognitive_lod"]
    assert set(spec_document) == {"default_schedule", "founder_overrides"}
    assert spec_document["default_schedule"][0] == {
        "start_tick": 0,
        "level": "high",
    }
    assert set(spec_document["default_schedule"][0]) == {"start_tick", "level"}
    assert set(spec_document["founder_overrides"][0]) == {
        "agent_id",
        "transitions",
    }
    decoded = decode_runner_config(encode_runner_config(wrapped))
    assert decoded.schema_version == base.schema_version
    assert decoded.wire_schema_version == RUNNER_SCHEMA_VERSION_V64
    assert decoded.cognitive_lod == wrapped.cognitive_lod
    assert decoded.agents == base.agents
    assert decoded.stop_policy == base.stop_policy


def test_legacy_bytes_and_legacy_fingerprints_stay_unchanged() -> None:
    base = _v55_config()
    payload = encode_runner_config(base)
    decoded = decode_runner_config(payload)
    assert decoded.cognitive_lod is None
    assert decoded.wire_schema_version == decoded.schema_version
    assert encode_runner_config(decoded) == payload
    assert runner_config_fingerprint(decoded) == runner_config_fingerprint(base)


def test_schedule_only_changes_config_and_cognition_fingerprints() -> None:
    base = _v55_config()
    wrapped = _wrapped(base)
    assert runner_config_fingerprint(wrapped) != runner_config_fingerprint(base)
    assert cognition_fingerprint(wrapped) != cognition_fingerprint(base)
    assert scenario_fingerprint(wrapped) == scenario_fingerprint(base)
    assert provider_fingerprint(wrapped) == provider_fingerprint(base)


def test_decode_rejects_malformed_v64_documents() -> None:
    wrapped = _wrapped(_v55_config())
    document = json.loads(encode_runner_config(wrapped).decode("utf-8"))

    missing = json.loads(json.dumps(document))
    del missing["cognitive_lod"]["founder_overrides"]
    with pytest.raises(RunnerSerializationError) as missing_exc:
        decode_runner_config(json.dumps(missing).encode("utf-8"))
    assert missing_exc.value.code == "missing_field"

    unknown = json.loads(json.dumps(document))
    unknown["extra"] = True
    with pytest.raises(RunnerSerializationError) as unknown_exc:
        decode_runner_config(json.dumps(unknown).encode("utf-8"))
    assert unknown_exc.value.code == "invalid_fields"

    nested = json.loads(json.dumps(document))
    nested["base_config"] = document
    with pytest.raises(RunnerSerializationError) as nested_exc:
        decode_runner_config(json.dumps(nested).encode("utf-8"))
    assert nested_exc.value.code == "nested_wire_envelope"

    bad_level = json.loads(json.dumps(document))
    bad_level["cognitive_lod"]["default_schedule"][0]["level"] = "ultra"
    with pytest.raises(RunnerSerializationError) as level_exc:
        decode_runner_config(json.dumps(bad_level).encode("utf-8"))
    assert level_exc.value.code == "invalid_model"

    bad_base = json.loads(json.dumps(document))
    del bad_base["base_config"]["seed"]
    with pytest.raises(RunnerSerializationError) as base_exc:
        decode_runner_config(json.dumps(bad_base).encode("utf-8"))
    assert base_exc.value.code == "missing_field"
    assert base_exc.value.path == "$.base_config"

    duplicate = encode_runner_config(wrapped).decode("utf-8").replace(
        '"schema_version":"runner-config-v64"',
        '"schema_version":"runner-config-v64","schema_version":"runner-config-v64"',
        1,
    )
    with pytest.raises(RunnerSerializationError) as duplicate_exc:
        decode_runner_config(duplicate.encode("utf-8"))
    assert duplicate_exc.value.code == "duplicate_key"


def test_decode_enforces_aggregate_transition_cap() -> None:
    wrapped = _wrapped(_v55_config())
    document = json.loads(encode_runner_config(wrapped).decode("utf-8"))
    transitions = [
        {
            "start_tick": tick,
            "level": "high" if tick % 2 == 0 else "low",
        }
        for tick in range(MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS)
    ]
    document["cognitive_lod"]["default_schedule"] = transitions
    overrides = []
    for index in range(64):
        overrides.append(
            {
                "agent_id": f"agent-{index:04d}",
                "transitions": [dict(item) for item in transitions],
            }
        )
    document["cognitive_lod"]["founder_overrides"] = overrides
    assert (
        len(transitions) + sum(len(item["transitions"]) for item in overrides)
        > MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS
    )
    with pytest.raises(RunnerSerializationError) as exc:
        decode_runner_config(json.dumps(document).encode("utf-8"))
    assert exc.value.code == "invalid_model"


def test_child_run_control_uses_wire_version_and_posted_bytes() -> None:
    base = _v55_config()
    wrapped = _wrapped(base)
    record = write_child_run_control_record(
        child_run_id=RunId("child-lod"),
        runner_config=wrapped,
        ticks_committed=2,
    )
    assert record.config_schema_version == RUNNER_SCHEMA_VERSION_V64
    assert record.config_payload == encode_runner_config(wrapped)
    assert record.config_fingerprint == runner_config_fingerprint(wrapped)
    assert decode_runner_config(record.config_payload).cognitive_lod == (
        wrapped.cognitive_lod
    )


def test_matrix_codec_preserves_lod_on_an_embedded_base() -> None:
    base = _wrapped(matrix_reference_fixture_base(max_ticks=4))
    spec = ExperimentMatrixSpec(
        matrix_id="matrix-lod",
        schema_version=EXPERIMENT_MATRIX_SCHEMA_VERSION,
        base=MatrixEmbeddedBase(runner_config=base),
        factors=(
            MatrixFactor(
                factor_id=MatrixFactorId.MEMORY_TYPE,
                levels=(
                    MatrixFactorLevel(
                        level_id="reference",
                        label_code="ref",
                        group_role=GroupRole.CONTROL,
                    ),
                ),
            ),
        ),
        seed_matrix=ExperimentSeedMatrix(seeds=(11,)),
        execution=MatrixExecutionPolicy(max_concurrency=1),
    )
    decoded = decode_matrix_spec(encode_matrix_spec(spec))
    assert type(decoded.base) is MatrixEmbeddedBase
    assert decoded.base.runner_config.cognitive_lod == base.cognitive_lod
    assert decoded.base.runner_config.wire_schema_version == RUNNER_SCHEMA_VERSION_V64


def test_path_dependence_codec_preserves_lod_on_its_base() -> None:
    spec = historical_contingency_scenario(profile="smoke")
    wrapped = replace(spec, base=_wrapped(spec.base))
    decoded = decode_path_dependence_spec(encode_path_dependence_spec(wrapped))
    assert decoded.base.cognitive_lod == wrapped.base.cognitive_lod
    assert decoded.base.wire_schema_version == RUNNER_SCHEMA_VERSION_V64


@pytest.mark.asyncio
async def test_observer_replay_context_matches_wire_schema_version() -> None:
    wrapped = _wrapped(_v55_config())
    payload = encode_runner_config(wrapped)
    fingerprint = runner_config_fingerprint(wrapped)

    class _RunControl:
        def __init__(self, schema_version: str) -> None:
            self._record = SimpleNamespace(
                config_payload=payload,
                config_fingerprint=fingerprint,
                config_schema_version=schema_version,
            )

        async def get(self, run_id: object) -> object:
            return self._record

    source = PersistenceObserverReplayContextSource(
        cast(RunControlRepository, _RunControl(RUNNER_SCHEMA_VERSION_V64))
    )
    context = await source.read_context("child-lod")
    assert context is not None

    mismatched = PersistenceObserverReplayContextSource(
        cast(RunControlRepository, _RunControl(wrapped.schema_version))
    )
    with pytest.raises(ObserverReplayContextError):
        await mismatched.read_context("child-lod")
