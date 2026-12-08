"""Unit tests for the frozen V4-67 fidelity-treatment matrix."""

from __future__ import annotations

from dataclasses import replace

import pytest

from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.hierarchical_scheduler import HierarchicalSchedulerSpec
from simulation.runner_models import V4CapabilityFlags
from tests.benchmarks.v4_open_ended_fidelity import (
    FIDELITY_FIXTURE_ID,
    TREATMENT_IDS,
    FidelityArm,
    build_fidelity_arms,
    validate_fidelity_arms,
)


def _arms() -> tuple[FidelityArm, ...]:
    return build_fidelity_arms(founders=8, ticks=8)


def test_fidelity_matrix_freezes_nine_exact_arms() -> None:
    arms = _arms()
    assert FIDELITY_FIXTURE_ID == "v4-open-ended-fidelity-v1"
    assert [arm.arm_id for arm in arms] == [
        "reviewed-high",
        "reviewed-lod",
        "reviewed-event",
        "reviewed-routine",
        "reviewed-scheduler",
        "reviewed-combined",
        "routing-single",
        "routing",
        "routing-scheduler",
    ]
    assert {arm.config.wire_schema_version for arm in arms} == {
        "runner-config-v4",
        "runner-config-v64",
        "runner-config-v65",
        "runner-config-v66",
        "runner-config-v67",
        "runner-config-v68",
    }
    assert {treatment for arm in arms for treatment in arm.treatment_ids} == set(
        TREATMENT_IDS
    )


def test_high_reference_has_no_treatment_and_all_flags_off() -> None:
    arms = {arm.arm_id: arm for arm in _arms()}
    high = arms["reviewed-high"]
    assert high.config.cognitive_lod is None
    assert high.config.event_driven_cognition is None
    assert high.config.routine_policy is None
    assert high.config.hierarchical_scheduler is None
    assert high.config.model_routing is None
    assert high.config.v4_capability_flags == V4CapabilityFlags()
    assert high.config.provider.model is None


def test_each_treatment_changes_only_its_declared_fields() -> None:
    arms = {arm.arm_id: arm for arm in _arms()}
    high = arms["reviewed-high"].config
    for arm_id, fields in {
        "reviewed-lod": ("cognitive_lod",),
        "reviewed-event": ("event_driven_cognition",),
        "reviewed-routine": ("routine_policy",),
        "reviewed-scheduler": (
            "event_driven_cognition",
            "hierarchical_scheduler",
        ),
        "reviewed-combined": (
            "cognitive_lod",
            "event_driven_cognition",
            "routine_policy",
            "hierarchical_scheduler",
        ),
    }.items():
        changed = arms[arm_id].config
        for name in (
            "cognitive_lod",
            "event_driven_cognition",
            "routine_policy",
            "hierarchical_scheduler",
        ):
            if name in fields:
                assert getattr(changed, name) is not None
            else:
                assert getattr(changed, name) is None
        assert changed.seed == high.seed
        assert changed.scenario.bodies == high.scenario.bodies
        assert changed.agents == high.agents


def test_scheduler_requires_event_driven_and_can_layer_lod_routine() -> None:
    arms = {arm.arm_id: arm for arm in _arms()}
    combined = arms["reviewed-combined"].config
    assert combined.event_driven_cognition is not None
    assert combined.hierarchical_scheduler is not None
    assert combined.cognitive_lod is not None
    assert combined.routine_policy is not None
    high = arms["reviewed-high"].config
    with pytest.raises(ValueError, match="event_driven_cognition"):
        replace(
            high,
            hierarchical_scheduler=HierarchicalSchedulerSpec(
                routine_interval_ticks=4,
                reflection_interval_ticks=8,
                analytics_interval_ticks=32,
            ),
        )


def test_routing_arms_require_provider_model_and_round_trip() -> None:
    arms = {arm.arm_id: arm for arm in _arms()}
    routing = arms["routing"].config
    assert routing.provider.model == "model-base"
    assert routing.model_routing is not None
    with pytest.raises(ValueError, match="base model"):
        replace(
            arms["reviewed-high"].config,
            model_routing=routing.model_routing,
        )


def test_invalid_or_no_effect_arms_cannot_pass_validation() -> None:
    arms = _arms()
    broken = replace(
        arms[0],
        config=replace(
            arms[0].config,
            event_driven_cognition=EventDrivenCognitionSpec(),
        ),
        manipulated_fields=(),
    )
    with pytest.raises(ValueError, match="unexpected_wire_schema"):
        validate_fidelity_arms((broken, *arms[1:]))
