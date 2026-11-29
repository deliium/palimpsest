"""Contract tests for the opt-in hierarchical scheduler (V4-52)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, cast

import pytest

from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.routine_policies import RoutineWakeCue
from agents.models import AgentId
from experiments import experiment_g_reflection
from experiments.reference_scenario import build_reference_scenario
from simulation.cognitive_lod import (
    CognitiveLodResolver,
    CognitiveLodSpec,
    CognitiveLodTransition,
)
from simulation.compatibility import compatibility_entry
from simulation.event_driven_cognition import EventDrivenCognitionSpec, WakeReason
from simulation.hierarchical_scheduler import (
    HIERARCHICAL_SCHEDULER_SCHEMA_VERSION,
    MAX_SCHEDULER_DECISION_BYTES,
    MAX_SCHEDULER_DECISION_ROWS,
    SCHEDULER_TICK_DECISION_SCHEMA_VERSION,
    HierarchicalSchedulerSpec,
    SchedulerDispatchClass,
    SchedulerOwnerDecision,
    SchedulerReason,
    SchedulerSerializationError,
    SchedulerTickDecision,
    analytics_boundary_due,
    decode_scheduler_tick_decision,
    encode_scheduler_tick_decision,
    observation_slot_due,
    validate_scheduler_tick_decision,
    validate_scheduler_tick_decision_for_config,
)
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V4,
    RUNNER_SCHEMA_VERSION_V64,
    RUNNER_SCHEMA_VERSION_V65,
    RUNNER_SCHEMA_VERSION_V66,
    RUNNER_SCHEMA_VERSION_V67,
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
    scheduler_schedule_fingerprint,
)
from tests.unit.test_cognitive_lod_config import _spec, _v55_config
from tests.unit.test_experiment_definitions import _base
from tests.unit.test_simulation_runner_e2e import _config


def _wake() -> EventDrivenCognitionSpec:
    return EventDrivenCognitionSpec()


def _scheduler(
    routine: int = 4, reflection: int = 16, analytics: int = 64
) -> HierarchicalSchedulerSpec:
    return HierarchicalSchedulerSpec(routine, reflection, analytics)


def _wrapped(
    base: SimulationRunnerConfig,
    *,
    spec: HierarchicalSchedulerSpec | None = None,
    lod: CognitiveLodSpec | None = None,
    routine: RoutinePolicySpec | None = None,
) -> SimulationRunnerConfig:
    return replace(
        base,
        event_driven_cognition=_wake(),
        hierarchical_scheduler=spec or _scheduler(),
        cognitive_lod=lod,
        routine_policy=routine,
    )


def _row(
    owner: str,
    reasons: Sequence[SchedulerReason] = (),
    *,
    dispatch: SchedulerDispatchClass = SchedulerDispatchClass.ORDINARY,
    reflection_allowed: bool = False,
) -> SchedulerOwnerDecision:
    return SchedulerOwnerDecision(
        owner_id=AgentId(owner),
        reasons=tuple(reasons),
        dispatch=dispatch,
        reflection_allowed=reflection_allowed,
    )


def _decision(
    config: SimulationRunnerConfig,
    tick: int,
    owners: Sequence[SchedulerOwnerDecision],
) -> SchedulerTickDecision:
    spec = config.hierarchical_scheduler
    assert spec is not None
    return SchedulerTickDecision(
        tick=tick,
        schedule_sha256=scheduler_schedule_fingerprint(config),
        analytics_due=spec.analytics_due(tick),
        owners=tuple(owners),
    )


def _runner_document(
    config: SimulationRunnerConfig,
) -> dict[str, Any]:
    return cast(
        "dict[str, Any]",
        json.loads(encode_runner_config(config).decode("utf-8")),
    )


def _decision_document(
    decision: SchedulerTickDecision,
) -> dict[str, Any]:
    return cast(
        "dict[str, Any]",
        json.loads(encode_scheduler_tick_decision(decision).decode("utf-8")),
    )


def _medium_resolver() -> CognitiveLodResolver:
    return CognitiveLodResolver(
        CognitiveLodSpec(
            default_schedule=(CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM),)
        )
    )


# ---------------------------------------------------------------------------
# Spec, calendars, and LOD intersection
# ---------------------------------------------------------------------------


def test_spec_requires_exact_increasing_ranges() -> None:
    spec = _scheduler()
    assert spec.schema_version == HIERARCHICAL_SCHEDULER_SCHEMA_VERSION
    assert spec.routine_interval_ticks == 4
    assert spec.reflection_interval_ticks == 16
    assert spec.analytics_interval_ticks == 64
    assert _scheduler(routine=1).routine_interval_ticks == 1

    for values in (
        (True, 16, 64),
        (4.0, 16, 64),
        ("4", 16, 64),
        (0, 16, 64),
        (4, 16, 65537),
        (16, 16, 64),
        (4, 4, 64),
        (4, 64, 64),
    ):
        with pytest.raises((TypeError, ValueError)):
            HierarchicalSchedulerSpec(*values)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="hierarchical_scheduler_schema_unsupported"):
        HierarchicalSchedulerSpec(4, 16, 64, schema_version="hierarchical-scheduler.v2")


def test_calendar_helpers_use_absolute_positive_boundaries() -> None:
    assert [tick for tick in range(16) if observation_slot_due(tick, 4)] == [
        3,
        7,
        11,
        15,
    ]
    assert [tick for tick in range(4) if observation_slot_due(tick, 1)] == [
        0,
        1,
        2,
        3,
    ]
    assert analytics_boundary_due(64, 64)
    assert not analytics_boundary_due(16, 64)
    assert not analytics_boundary_due(0, 64)
    assert not analytics_boundary_due(-64, 64)

    spec = _scheduler()
    assert [spec.routine_slot_due(tick) for tick in (0, 3, 15, 63)] == [
        False,
        True,
        True,
        True,
    ]
    assert [spec.reflection_slot_due(tick) for tick in (0, 3, 15, 63)] == [
        False,
        False,
        True,
        True,
    ]
    assert [spec.analytics_due(tick) for tick in (0, 3, 15, 63)] == [
        False,
        False,
        False,
        True,
    ]
    with pytest.raises(ValueError, match="invalid_tick"):
        observation_slot_due(-1, 4)


def test_slots_continue_after_a_fork_tick() -> None:
    spec = _scheduler()
    assert [tick for tick in range(8, 20) if spec.routine_slot_due(tick)] == [
        11,
        15,
        19,
    ]
    assert [tick for tick in range(8, 20) if spec.reflection_slot_due(tick)] == [15]
    # A fork at tick 8 cannot reset the absolute cadence to a local origin.
    assert not spec.routine_slot_due(8)
    assert spec.routine_slot_due(11)


def test_medium_lod_alignment_at_reflection_slots() -> None:
    resolver = _medium_resolver()
    owner = AgentId("agent-1")

    misaligned = _scheduler(reflection=16)
    assert all(misaligned.reflection_slot_due(tick) for tick in (15, 31, 47, 63))
    assert not any(
        misaligned.reflection_lod_eligible(tick, resolver.directive_for(owner, tick))
        for tick in (15, 31, 47, 63)
    )

    aligned = _scheduler(reflection=15)
    first = next(
        tick
        for tick in range(64)
        if aligned.reflection_lod_eligible(tick, resolver.directive_for(owner, tick))
    )
    assert first == 14
    assert [
        tick
        for tick in range(64)
        if aligned.reflection_lod_eligible(tick, resolver.directive_for(owner, tick))
    ] == [14, 44]

    # A later transition changes the intersection without queuing a slot.
    transitioned = CognitiveLodResolver(
        CognitiveLodSpec(
            default_schedule=(
                CognitiveLodTransition(0, CognitiveFidelityLevel.MEDIUM),
                CognitiveLodTransition(15, CognitiveFidelityLevel.HIGH),
            )
        )
    )
    assert misaligned.reflection_lod_eligible(15, transitioned.directive_for(owner, 15))
    assert misaligned.reflection_lod_eligible(31, transitioned.directive_for(owner, 31))
    with pytest.raises(TypeError):
        misaligned.reflection_lod_eligible(
            15, cast("CognitiveFidelityDirective", object())
        )


# ---------------------------------------------------------------------------
# Runner-config-v67 envelope
# ---------------------------------------------------------------------------


def test_v67_is_wire_only_and_requires_the_wake_policy() -> None:
    assert RUNNER_SCHEMA_VERSION_V67 == "runner-config-v67"
    assert RUNNER_SCHEMA_VERSION_V67 not in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert RUNNER_SCHEMA_VERSION_V67 in SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS
    with pytest.raises(ValueError, match="wire_schema_version_requires_envelope"):
        replace(_v55_config(), schema_version=RUNNER_SCHEMA_VERSION_V67)
    base = _v55_config()
    with pytest.raises(ValueError, match="hierarchical_scheduler_requires_wake_policy"):
        replace(base, hierarchical_scheduler=_scheduler())
    entry = compatibility_entry("runner_config")
    assert RUNNER_SCHEMA_VERSION_V67 in entry.accepted_restore
    assert RUNNER_SCHEMA_VERSION_V67 in entry.bump_trigger


@pytest.mark.parametrize("lod", [None, _spec()])
@pytest.mark.parametrize("routine", [None, RoutinePolicySpec()])
def test_v67_round_trips_every_supported_treatment_combination(
    lod: CognitiveLodSpec | None,
    routine: RoutinePolicySpec | None,
) -> None:
    base = _v55_config()
    spec = _scheduler()
    config = _wrapped(base, spec=spec, lod=lod, routine=routine)
    assert config.schema_version == base.schema_version
    assert config.wire_schema_version == RUNNER_SCHEMA_VERSION_V67
    document = _runner_document(config)
    expected = {
        "schema_version",
        "base_config",
        "event_driven_cognition",
        "hierarchical_scheduler",
    }
    if lod is not None:
        expected.add("cognitive_lod")
    if routine is not None:
        expected.add("routine_policy")
    assert set(document) == expected
    assert document["schema_version"] == RUNNER_SCHEMA_VERSION_V67
    assert document["hierarchical_scheduler"] == {
        "schema_version": HIERARCHICAL_SCHEDULER_SCHEMA_VERSION,
        "routine_interval_ticks": 4,
        "reflection_interval_ticks": 16,
        "analytics_interval_ticks": 64,
    }
    payload = encode_runner_config(config)
    decoded = decode_runner_config(payload)
    assert decoded.hierarchical_scheduler == spec
    assert decoded.cognitive_lod == lod
    assert decoded.routine_policy == routine
    assert encode_runner_config(decoded) == payload

    # Removing the scheduler restores the prior envelope selection verbatim.
    prior = replace(config, hierarchical_scheduler=None)
    assert encode_runner_config(replace(decoded, hierarchical_scheduler=None)) == (
        encode_runner_config(prior)
    )
    assert prior.wire_schema_version in {
        RUNNER_SCHEMA_VERSION_V66,
        RUNNER_SCHEMA_VERSION_V65,
        base.schema_version,
    }


def test_v67_wraps_reference_scenario_and_reflection_experiment() -> None:
    bundle = build_reference_scenario(
        seed=13,
        stochastic_identity="cmp-v4-52-ref",
        max_ticks=8,
        death_tick=1,
    )
    reference = _wrapped(bundle.config)
    reference_payload = encode_runner_config(reference)
    decoded = decode_runner_config(reference_payload)
    assert decoded.schema_version == RUNNER_SCHEMA_VERSION_V4
    assert decoded.hierarchical_scheduler == _scheduler()
    assert encode_runner_config(decoded) == reference_payload

    definition = experiment_g_reflection(_base())
    deterministic = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "g-deterministic"
    )
    g_config = _wrapped(deterministic)
    g_payload = encode_runner_config(g_config)
    g_decoded = decode_runner_config(g_payload)
    assert g_decoded.schema_version == deterministic.schema_version
    assert g_decoded.agents[0].cognition.reflection_mode == (
        deterministic.agents[0].cognition.reflection_mode
    )
    assert g_decoded.hierarchical_scheduler == _scheduler()
    assert encode_runner_config(g_decoded) == g_payload


def test_decode_rejects_malformed_v67_documents() -> None:
    base = _v55_config()
    config = _wrapped(base, lod=_spec(), routine=RoutinePolicySpec())
    document = _runner_document(config)
    cases: list[dict[str, Any]] = []

    missing_wake = json.loads(json.dumps(document))
    del missing_wake["event_driven_cognition"]
    cases.append(missing_wake)
    missing_scheduler = json.loads(json.dumps(document))
    del missing_scheduler["hierarchical_scheduler"]
    cases.append(missing_scheduler)
    extra_root = json.loads(json.dumps(document))
    extra_root["extra"] = True
    cases.append(extra_root)

    for nested_version in (
        RUNNER_SCHEMA_VERSION_V64,
        RUNNER_SCHEMA_VERSION_V65,
        RUNNER_SCHEMA_VERSION_V66,
        RUNNER_SCHEMA_VERSION_V67,
    ):
        nested = json.loads(json.dumps(document))
        nested["base_config"] = dict(document)
        nested["base_config"]["schema_version"] = nested_version
        cases.append(nested)

    for label, value in (
        ("bool", True),
        ("float", 4.0),
        ("string", "4"),
        ("zero", 0),
        ("too_large", 65537),
    ):
        mutated = json.loads(json.dumps(document))
        mutated["hierarchical_scheduler"]["routine_interval_ticks"] = value
        cases.append(mutated)
        assert label

    out_of_order = json.loads(json.dumps(document))
    out_of_order["hierarchical_scheduler"] = {
        "schema_version": HIERARCHICAL_SCHEDULER_SCHEMA_VERSION,
        "routine_interval_ticks": 16,
        "reflection_interval_ticks": 8,
        "analytics_interval_ticks": 64,
    }
    cases.append(out_of_order)

    for payload in cases:
        with pytest.raises(RunnerSerializationError):
            decode_runner_config(json.dumps(payload).encode("utf-8"))


def test_scheduler_is_only_accepted_on_v67() -> None:
    document = _runner_document(_wrapped(_v55_config()))
    for version in (
        RUNNER_SCHEMA_VERSION_V64,
        RUNNER_SCHEMA_VERSION_V65,
        RUNNER_SCHEMA_VERSION_V66,
    ):
        mutated = json.loads(json.dumps(document))
        mutated["schema_version"] = version
        with pytest.raises(RunnerSerializationError):
            decode_runner_config(json.dumps(mutated).encode("utf-8"))


def test_legacy_runner_bytes_remain_pinned() -> None:
    fixtures: tuple[tuple[str, SimulationRunnerConfig, str, int], ...] = (
        (
            "v4",
            _config(),
            "06e7f205ddaa53e91210c06eaa6c35394cb30a726557ad0b85be4f92f14af8b4",
            3405,
        ),
        (
            "v66_full",
            replace(
                _v55_config(),
                cognitive_lod=_spec(),
                event_driven_cognition=_wake(),
                routine_policy=RoutinePolicySpec(),
            ),
            "01fed5e85e54f3b1ffa68f47743ee247992f49ba224a07d8df5ad8726ff66efd",
            14178,
        ),
        (
            "v66_min",
            replace(_v55_config(), routine_policy=RoutinePolicySpec()),
            "be32cc6be11c864e78927e6941b248d18e90eaf8be70d22fed17162a713505d8",
            13979,
        ),
    )
    for name, config, fingerprint, byte_length in fixtures:
        payload = encode_runner_config(config)
        assert len(payload) == byte_length, name
        assert runner_config_fingerprint(config) == fingerprint, name
        assert config.hierarchical_scheduler is None
        assert encode_runner_config(decode_runner_config(payload)) == payload


def test_one_cadence_changes_only_config_and_cognition_fingerprints() -> None:
    base = _v55_config()
    first = _wrapped(base, spec=_scheduler(routine=4))
    second = _wrapped(base, spec=_scheduler(routine=8))
    assert runner_config_fingerprint(first) != runner_config_fingerprint(second)
    assert cognition_fingerprint(first) != cognition_fingerprint(second)
    assert scheduler_schedule_fingerprint(first) != scheduler_schedule_fingerprint(
        second
    )
    assert scenario_fingerprint(first) == scenario_fingerprint(second)
    assert provider_fingerprint(first) == provider_fingerprint(second)
    # Base-selected replay and finalization facts are untouched.
    assert first.schema_version == second.schema_version == base.schema_version
    assert first.persistence == second.persistence == base.persistence
    assert first.v4_capability_flags == second.v4_capability_flags
    assert first.event_driven_cognition == second.event_driven_cognition


def test_schedule_digest_ignores_run_identity_and_objective_facts() -> None:
    base = _v55_config()
    first = _wrapped(base)
    second = _wrapped(replace(base, seed=base.seed + 1))
    assert first.seed != second.seed
    assert scheduler_schedule_fingerprint(first) == scheduler_schedule_fingerprint(
        second
    )
    assert runner_config_fingerprint(first) != runner_config_fingerprint(second)


# ---------------------------------------------------------------------------
# Scheduler tick decisions
# ---------------------------------------------------------------------------


def test_reason_vocabulary_matches_native_wake_and_routine_cues() -> None:
    reasons = list(SchedulerReason)
    assert tuple(reason.value for reason in reasons[: len(WakeReason)]) == tuple(
        reason.value for reason in WakeReason
    )
    assert reasons[len(WakeReason)] is SchedulerReason.ROUTINE_DUE
    prefixed = reasons[len(WakeReason) + 1 :]
    assert [reason.value for reason in prefixed] == [
        f"routine:{cue.value}" for cue in RoutineWakeCue
    ]


def test_decision_codec_orders_rows_and_reasons_canonically() -> None:
    config = _wrapped(_v55_config())
    decision = SchedulerTickDecision(
        tick=3,
        schedule_sha256=scheduler_schedule_fingerprint(config),
        analytics_due=False,
        owners=(
            _row(
                "agent-2",
                (SchedulerReason.ROUTINE_DUE, SchedulerReason.THREAT),
            ),
            _row("agent-1", (), dispatch=SchedulerDispatchClass.IDLE),
        ),
    )
    assert [row.owner_id.value for row in decision.owners] == [
        "agent-1",
        "agent-2",
    ]
    assert [reason.value for reason in decision.owners[1].reasons] == [
        "threat",
        "routine_due",
    ]
    payload = encode_scheduler_tick_decision(decision)
    document = json.loads(payload.decode("utf-8"))
    assert set(document) == {
        "schema_version",
        "tick",
        "schedule_sha256",
        "analytics_due",
        "owners",
    }
    assert document["schema_version"] == SCHEDULER_TICK_DECISION_SCHEMA_VERSION
    assert [row["owner_id"] for row in document["owners"]] == [
        "agent-1",
        "agent-2",
    ]
    assert decode_scheduler_tick_decision(payload) == decision
    assert (
        encode_scheduler_tick_decision(decode_scheduler_tick_decision(payload))
        == payload
    )


def test_decision_rejects_inconsistent_rows() -> None:
    digest = "a" * 64
    with pytest.raises(ValueError, match="scheduler_idle_reason"):
        _row("agent-1", (SchedulerReason.THREAT,), dispatch=SchedulerDispatchClass.IDLE)
    with pytest.raises(ValueError, match="scheduler_idle_reflection"):
        _row(
            "agent-1",
            (),
            dispatch=SchedulerDispatchClass.IDLE,
            reflection_allowed=True,
        )
    with pytest.raises(ValueError, match="scheduler_shortcut_reason"):
        _row(
            "agent-1",
            (SchedulerReason.ROUTINE_DUE, SchedulerReason.THREAT),
            dispatch=SchedulerDispatchClass.ROUTINE_SHORTCUT,
        )
    with pytest.raises(ValueError, match="scheduler_shortcut_reflection"):
        _row(
            "agent-1",
            (SchedulerReason.ROUTINE_DUE,),
            dispatch=SchedulerDispatchClass.ROUTINE_SHORTCUT,
            reflection_allowed=True,
        )
    with pytest.raises(ValueError, match="scheduler_ordinary_reason_missing"):
        _row("agent-1", ())
    with pytest.raises(ValueError, match="scheduler_reflection_reason_not_allowed"):
        _row("agent-1", (SchedulerReason.SCHEDULED_REFLECTION,))
    with pytest.raises(ValueError, match="scheduler_owner_duplicate"):
        SchedulerTickDecision(
            tick=0,
            schedule_sha256=digest,
            analytics_due=False,
            owners=(
                _row("agent-1", (), dispatch=SchedulerDispatchClass.IDLE),
                _row("agent-1", (), dispatch=SchedulerDispatchClass.IDLE),
            ),
        )
    with pytest.raises(ValueError, match="scheduler_digest_invalid"):
        SchedulerTickDecision(
            tick=0, schedule_sha256="A" * 64, analytics_due=False, owners=()
        )


def test_decision_semantic_validation_uses_recorded_calendar_facts() -> None:
    config = _wrapped(_v55_config())
    digest = scheduler_schedule_fingerprint(config)
    periodic = _row("agent-1", (SchedulerReason.ROUTINE_DUE,))
    valid = _decision(config, 3, (periodic,))
    validate_scheduler_tick_decision(
        valid, config.hierarchical_scheduler, expected_schedule_sha256=digest
    )  # type: ignore[arg-type]
    validate_scheduler_tick_decision_for_config(valid, config)

    with pytest.raises(SchedulerSerializationError, match="scheduler_digest_mismatch"):
        validate_scheduler_tick_decision(
            replace(valid, schedule_sha256="b" * 64),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_analytics_flag_mismatch"
    ):
        validate_scheduler_tick_decision(
            replace(valid, analytics_due=True),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_routine_slot_mismatch"
    ):
        validate_scheduler_tick_decision(
            _decision(config, 4, (periodic,)),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_routine_slot_mismatch"
    ):
        validate_scheduler_tick_decision(
            _decision(
                config,
                3,
                (_row("agent-1", (), dispatch=SchedulerDispatchClass.IDLE),),
            ),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_reflection_off_slot"
    ):
        validate_scheduler_tick_decision(
            _decision(
                config,
                3,
                (
                    _row(
                        "agent-1",
                        (SchedulerReason.ROUTINE_DUE,),
                        reflection_allowed=True,
                    ),
                ),
            ),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_reflection_off_slot"
    ):
        validate_scheduler_tick_decision(
            _decision(
                config,
                3,
                (
                    _row(
                        "agent-1",
                        (
                            SchedulerReason.ROUTINE_DUE,
                            SchedulerReason.SCHEDULED_REFLECTION,
                        ),
                        reflection_allowed=True,
                    ),
                ),
            ),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )

    reflected = _row(
        "agent-1",
        (SchedulerReason.ROUTINE_DUE, SchedulerReason.SCHEDULED_REFLECTION),
        reflection_allowed=True,
    )
    for tick in (15, 63):
        decision = _decision(config, tick, (reflected,))
        validate_scheduler_tick_decision(
            decision,
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )
    assert _decision(config, 63, (reflected,)).analytics_due
    with pytest.raises(
        SchedulerSerializationError, match="scheduler_analytics_flag_mismatch"
    ):
        validate_scheduler_tick_decision(
            replace(_decision(config, 63, (reflected,)), analytics_due=False),
            config.hierarchical_scheduler,  # type: ignore[arg-type]
            expected_schedule_sha256=digest,
        )

    # A misaligned interval can admit reflection off the routine slot.
    misaligned = _wrapped(_v55_config(), spec=_scheduler(reflection=15))
    reflection_only = _row(
        "agent-1",
        (SchedulerReason.SCHEDULED_REFLECTION,),
        reflection_allowed=True,
    )
    validate_scheduler_tick_decision_for_config(
        _decision(misaligned, 14, (reflection_only,)), misaligned
    )


def test_decision_missing_config_or_schedule_is_explicit() -> None:
    config = _wrapped(_v55_config())
    decision = _decision(config, 3, (_row("agent-1", (SchedulerReason.ROUTINE_DUE,)),))
    legacy = _v55_config()
    with pytest.raises(
        SchedulerSerializationError, match="hierarchical_scheduler_missing"
    ):
        validate_scheduler_tick_decision_for_config(decision, legacy)
    with pytest.raises(ValueError, match="hierarchical_scheduler_missing"):
        scheduler_schedule_fingerprint(legacy)


def test_decode_rejects_malformed_receipts_and_bounds() -> None:
    config = _wrapped(_v55_config())
    decision = _decision(config, 3, (_row("agent-1", (SchedulerReason.ROUTINE_DUE,)),))
    payload = encode_scheduler_tick_decision(decision)
    document = _decision_document(decision)

    mutations: list[dict[str, Any]] = []
    missing = json.loads(json.dumps(document))
    del missing["owners"]
    mutations.append(missing)
    extra = json.loads(json.dumps(document))
    extra["extra"] = True
    mutations.append(extra)
    unknown_reason = json.loads(json.dumps(document))
    unknown_reason["owners"][0]["reasons"] = ["not_a_reason"]
    mutations.append(unknown_reason)
    unknown_dispatch = json.loads(json.dumps(document))
    unknown_dispatch["owners"][0]["dispatch"] = "skip"
    mutations.append(unknown_dispatch)
    wrong_analytics = json.loads(json.dumps(document))
    wrong_analytics["analytics_due"] = 1
    mutations.append(wrong_analytics)
    wrong_tick = json.loads(json.dumps(document))
    wrong_tick["tick"] = True
    mutations.append(wrong_tick)
    duplicate_owner = json.loads(json.dumps(document))
    duplicate_owner["owners"].append(dict(duplicate_owner["owners"][0]))
    mutations.append(duplicate_owner)

    for mutated in mutations:
        with pytest.raises(SchedulerSerializationError):
            decode_scheduler_tick_decision(json.dumps(mutated).encode("utf-8"))

    with pytest.raises(SchedulerSerializationError, match="noncanonical_encoding"):
        decode_scheduler_tick_decision(payload + b" ")
    duplicate_key = payload.replace(b'"tick":3', b'"tick":3,"tick":3', 1)
    assert duplicate_key != payload
    with pytest.raises(SchedulerSerializationError, match="duplicate_key"):
        decode_scheduler_tick_decision(duplicate_key)
    with pytest.raises(SchedulerSerializationError, match="decision_too_large"):
        decode_scheduler_tick_decision(b" " * (MAX_SCHEDULER_DECISION_BYTES + 1))

    too_many = dict(document)
    too_many["owners"] = [
        {
            "owner_id": f"agent-{index}",
            "reasons": [],
            "dispatch": "idle",
            "reflection_allowed": False,
        }
        for index in range(MAX_SCHEDULER_DECISION_ROWS + 1)
    ]
    with pytest.raises(SchedulerSerializationError, match="decision_too_many_rows"):
        decode_scheduler_tick_decision(json.dumps(too_many).encode("utf-8"))


def test_receipt_accepts_the_row_limit() -> None:
    owners = tuple(
        _row(f"agent-{index:04d}", (), dispatch=SchedulerDispatchClass.IDLE)
        for index in range(MAX_SCHEDULER_DECISION_ROWS)
    )
    decision = SchedulerTickDecision(
        tick=0,
        schedule_sha256="0" * 64,
        analytics_due=False,
        owners=owners,
    )
    assert len(decision.owners) == MAX_SCHEDULER_DECISION_ROWS
    payload = encode_scheduler_tick_decision(decision)
    assert decode_scheduler_tick_decision(payload) == decision
