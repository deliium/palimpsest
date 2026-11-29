"""Focused tests for cognitive-task model routing (V4-53 Task 1)."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast

import pytest

from api.durable_runner import make_durable_runner_factory
from api.errors import ApiError
from api.simulation_manager import _validate_event_driven_wire
from experiments.matrix_factors import (
    apply_factor_level,
    matrix_reference_fixture_base,
)
from llm.factory import ProviderAdapterKind
from llm.routing import (
    MODEL_ROUTING_POLICY_VERSION,
    CognitiveModelTask,
    ModelRouter,
    ModelRoutingSpec,
    component_task,
)
from simulation.models import RunId
from simulation.run_control import (
    ConfigAvailability,
    RunControlRecord,
    RunLifecycleState,
)
from simulation.runner import RunnerConstructionError, RunnerConstructionErrorCode
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V67,
    RUNNER_SCHEMA_VERSION_V68,
    ExactReproducibilityMode,
    RecordingPolicy,
    ReflectionMode,
    SimulationRunnerConfig,
)
from simulation.runner_serialization import (
    RunnerSerializationError,
    decode_runner_config,
    encode_runner_config,
    provider_fingerprint,
    runner_config_fingerprint,
)
from tests.unit.test_hierarchical_scheduler_runner import v67_config
from tests.unit.test_simulation_runner_e2e import _config


def _routed_config(
    *, reflection_mode: ReflectionMode | None = None, **overrides: Any
) -> SimulationRunnerConfig:
    base = v67_config(owners=1, ticks=4, reflection_mode=reflection_mode)
    config = replace(base, provider=replace(base.provider, model="base-model-v1"))
    spec = ModelRoutingSpec(
        models=(
            (CognitiveModelTask.ROUTINE_SOCIAL, "social-model-v1"),
            (CognitiveModelTask.PLANNING, "plan-model-v1"),
            (CognitiveModelTask.REFLECTION, "reflect-model-v1"),
            (CognitiveModelTask.INSTITUTIONAL_REASONING, "inst-model-v1"),
            (CognitiveModelTask.CRITICAL_DECISION, "critical-model-v1"),
        )
    )
    routing = cast(
        ModelRoutingSpec | None, overrides.pop("model_routing", spec)
    )
    return replace(config, model_routing=routing, **overrides)


def test_spec_requires_closed_canonical_entries() -> None:
    with pytest.raises(ValueError, match="model_routing_entry_count"):
        ModelRoutingSpec(models=())
    with pytest.raises(TypeError):
        ModelRoutingSpec(models=(("planning", "model-1"),))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="model_routing_duplicate_task"):
        ModelRoutingSpec(
            models=(
                (CognitiveModelTask.PLANNING, "model-1"),
                (CognitiveModelTask.PLANNING, "model-2"),
            )
        )
    with pytest.raises(ValueError, match="unsupported characters"):
        ModelRoutingSpec(models=((CognitiveModelTask.PLANNING, "bad model"),))
    with pytest.raises(ValueError, match="exceeds maximum length"):
        ModelRoutingSpec(models=((CognitiveModelTask.PLANNING, "m" * 129),))
    with pytest.raises(ValueError, match="model_routing_policy_unsupported"):
        ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "model-1"),),
            policy_version="model-routing.v2",
        )

    first = ModelRoutingSpec(
        models=(
            (CognitiveModelTask.PLANNING, "plan-1"),
            (CognitiveModelTask.ROUTINE_SOCIAL, "social-1"),
        )
    )
    second = ModelRoutingSpec(
        models=(
            (CognitiveModelTask.ROUTINE_SOCIAL, "social-1"),
            (CognitiveModelTask.PLANNING, "plan-1"),
        )
    )
    assert first == second
    assert first.tasks() == (
        CognitiveModelTask.ROUTINE_SOCIAL,
        CognitiveModelTask.PLANNING,
    )
    assert first.policy_version == MODEL_ROUTING_POLICY_VERSION


def test_resolver_classifies_tasks_and_falls_back_to_base() -> None:
    spec = ModelRoutingSpec(
        models=(
            (CognitiveModelTask.ROUTINE_SOCIAL, "social-1"),
            (CognitiveModelTask.CRITICAL_DECISION, "critical-1"),
        )
    )
    router = ModelRouter(base_model="base-1", spec=spec)
    assert router.resolve("theory_of_mind").model_name == "social-1"
    assert router.resolve("teaching").model_name == "social-1"
    planning = router.resolve("prospective")
    assert planning.task is CognitiveModelTask.PLANNING
    assert planning.model_name == "base-1"
    assert planning.explicit_override is False
    critical = router.resolve("critical_prospective")
    assert critical.task is CognitiveModelTask.CRITICAL_DECISION
    assert critical.model_name == "critical-1"
    assert critical.explicit_override is True
    assert router.resolve(None).task is None
    assert router.resolve("unmapped").model_name == "base-1"
    assert component_task("institutional_memory_selection") is (
        CognitiveModelTask.INSTITUTIONAL_REASONING
    )
    legacy = ModelRouter(base_model="base-1")
    assert legacy.resolve("prospective").model_name == "base-1"


def test_v68_round_trips_with_scheduler_siblings_and_non_default_base() -> None:
    config = _routed_config(
        reflection_mode=ReflectionMode.DETERMINISTIC,
    )
    assert config.schema_version == "runner-config-v6"
    payload = encode_runner_config(config)
    decoded = decode_runner_config(payload)
    assert decoded.model_routing == config.model_routing
    assert decoded.wire_schema_version == RUNNER_SCHEMA_VERSION_V68
    assert decoded.schema_version == "runner-config-v6"
    assert decoded.hierarchical_scheduler == config.hierarchical_scheduler
    assert decoded.event_driven_cognition == config.event_driven_cognition
    assert decoded.routine_policy == config.routine_policy
    assert encode_runner_config(decoded) == payload

    partial = replace(
        config,
        model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-only-v1"),)
        ),
    )
    assert decode_runner_config(encode_runner_config(partial)).model_routing == (
        partial.model_routing
    )


def test_v68_rejects_invalid_documents() -> None:
    config = _routed_config()
    payload = encode_runner_config(config)

    def _mutate(mutator) -> bytes:  # type: ignore[no-untyped-def]
        copy = json.loads(payload)
        mutator(copy)
        return json.dumps(copy, sort_keys=True, separators=(",", ":")).encode()

    with pytest.raises(RunnerSerializationError):
        decode_runner_config(
            _mutate(lambda doc: doc["model_routing"].__setitem__("models", {}))
        )
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(
            _mutate(
                lambda doc: doc["model_routing"]["models"].__setitem__(
                    "unknown_task", "model-1"
                )
            )
        )
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(
            _mutate(
                lambda doc: doc["model_routing"].__setitem__(
                    "policy_version", "model-routing.v9"
                )
            )
        )
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(
            _mutate(
                lambda doc: doc["model_routing"]["models"].__setitem__(
                    "planning", "bad model"
                )
            )
        )
    with pytest.raises(RunnerSerializationError):
        decode_runner_config(
            _mutate(
                lambda doc: doc.__setitem__(
                    "base_config", {"schema_version": RUNNER_SCHEMA_VERSION_V68}
                )
            )
        )


def test_routing_requires_base_model_and_compatible_adapter() -> None:
    with pytest.raises(ValueError, match="model_routing_requires_base_model"):
        _routed_config(provider=replace(_config().provider, model=None))

    fake_external = replace(
        _config().provider,
        model="base-1",
        adapter_kind=ProviderAdapterKind.OPENAI_COMPATIBLE,
        recording_policy=RecordingPolicy.DETERMINISTIC_FAKE,
        exact_reproducibility=ExactReproducibilityMode.NOT_REQUIRED,
    )
    with pytest.raises(ValueError, match="fake_adapter_unsupported"):
        replace(_config(), provider=fake_external, model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-1"),)
        ))

    disabled = replace(
        _config().provider,
        model="base-1",
        adapter_kind=ProviderAdapterKind.DISABLED,
        recording_policy=RecordingPolicy.REPLAY,
    )
    with pytest.raises(ValueError, match="model_routing_adapter_disabled"):
        replace(_config(), provider=disabled, model_routing=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-1"),)
        ))


def test_routing_changes_both_fingerprints_but_not_insertion_order() -> None:
    base = _routed_config(model_routing=None)
    routed = _routed_config()
    assert runner_config_fingerprint(base) != runner_config_fingerprint(routed)
    assert provider_fingerprint(base) != provider_fingerprint(routed)

    reversed_spec = ModelRoutingSpec(
        models=tuple(reversed(routed.model_routing.models))  # type: ignore[union-attr]
    )
    assert encode_runner_config(replace(routed, model_routing=reversed_spec)) == (
        encode_runner_config(routed)
    )
    assert runner_config_fingerprint(
        replace(routed, model_routing=reversed_spec)
    ) == runner_config_fingerprint(routed)


def test_matrix_factor_clone_preserves_routing_identity() -> None:
    spec = ModelRoutingSpec(
        models=((CognitiveModelTask.PLANNING, "plan-model-v1"),)
    )
    base = replace(
        matrix_reference_fixture_base(),
        provider=replace(
            matrix_reference_fixture_base().provider, model="base-model-v1"
        ),
        model_routing=spec,
    )
    applied = apply_factor_level(base, "mortality", "enabled")
    assert applied.model_routing == spec
    assert applied.wire_schema_version == RUNNER_SCHEMA_VERSION_V68
    round_trip = decode_runner_config(encode_runner_config(applied))
    assert round_trip.model_routing == spec
    assert runner_config_fingerprint(round_trip) == runner_config_fingerprint(
        applied
    )


def test_api_wire_guard_accepts_only_matching_v68_payload() -> None:
    config = _routed_config()
    payload = encode_runner_config(config)
    _validate_event_driven_wire(payload, RUNNER_SCHEMA_VERSION_V68, "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, RUNNER_SCHEMA_VERSION_V67, "run-1")
    with pytest.raises(ApiError):
        _validate_event_driven_wire(payload, "runner-config-v4", "run-1")

    prior = replace(config, model_routing=None)
    prior_payload = encode_runner_config(prior)
    with pytest.raises(ApiError):
        _validate_event_driven_wire(
            prior_payload, RUNNER_SCHEMA_VERSION_V68, "run-1"
        )
    _validate_event_driven_wire(prior_payload, prior.wire_schema_version, "run-1")

    duplicate = payload.replace(
        b'"schema_version":"runner-config-v68"',
        b'"schema_version":"runner-config-v68",'
        b'"schema_version":"runner-config-v68"',
        1,
    )
    with pytest.raises(ApiError):
        _validate_event_driven_wire(duplicate, RUNNER_SCHEMA_VERSION_V68, "run-1")

    _validate_event_driven_wire(b"\xffnot-json", "runner-config-v4", "run-1")


def _record(config: SimulationRunnerConfig) -> RunControlRecord:
    payload = encode_runner_config(config)
    return RunControlRecord(
        run_id=RunId("routed-durable"),
        lifecycle_state=RunLifecycleState.CONFIGURED,
        lifecycle_version=0,
        config_availability=ConfigAvailability.AVAILABLE,
        ticks_committed=0,
        progress_cursor=0,
        config_schema_version=config.wire_schema_version,
        config_fingerprint="0" * 64,
        config_payload=payload,
    )


@pytest.mark.asyncio
async def test_default_durable_factory_allows_routed_fake_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api import durable_runner

    async def _from_config(config, *, run_id=None, factories=None):  # type: ignore[no-untyped-def]
        return SimpleNamespace(config=config, run_id=run_id)

    monkeypatch.setattr(
        cast(Any, durable_runner).SimulationRunner, "from_config", _from_config
    )
    monkeypatch.setattr(
        durable_runner, "wrap_cognition_trace_soft_caps", lambda inner, **_: inner
    )
    for name in (
        "create_cognition_trace_repository",
        "create_pending_finalization_repository",
        "create_run_repository",
        "create_scientific_evidence_repository",
        "create_tick_journal_repository",
    ):
        monkeypatch.setattr(durable_runner, name, lambda *_, **__: object())
    settings = SimpleNamespace(
        cognition_trace_soft_cap_invocations=10,
        cognition_trace_soft_cap_bytes=1000,
        llm_max_concurrency=1,
    )
    build = make_durable_runner_factory(object(), settings)  # type: ignore[arg-type]

    fake = await build(_record(_routed_config()))
    assert fake.run_id == RunId("routed-durable")

    external = replace(
        _config().provider,
        model="base-1",
        adapter_kind=ProviderAdapterKind.OPENAI_COMPATIBLE,
        recording_policy=RecordingPolicy.RECORD,
        exact_reproducibility=ExactReproducibilityMode.NOT_REQUIRED,
    )
    routed_external = _routed_config(provider=external)
    with pytest.raises(RunnerConstructionError) as excinfo:
        await build(_record(routed_external))
    assert excinfo.value.code is RunnerConstructionErrorCode.PROVIDER_FAILED
    assert excinfo.value.stage == "model_routing_provider_unsupported"
