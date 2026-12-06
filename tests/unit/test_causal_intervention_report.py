"""Matched comparisons, denominators, and provisional suppression."""

from __future__ import annotations

from typing import cast

import pytest

from experiments.causal_intervention_design import (
    CausalInterventionArm,
    CausalInterventionManifest,
    CausalStudySpec,
    freeze_causal_study,
)
from experiments.causal_intervention_presets import (
    get_causal_preset,
    prepare_causal_design,
)
from experiments.causal_intervention_report import (
    CausalAssignmentOutcome,
    CausalEndpointValue,
    build_causal_report,
)
from experiments.statistical_design import ExecutionProvenance
from simulation.causal_interventions import InterventionKind, InterventionPayload
from world.artifacts import marks_sha256

pytestmark = pytest.mark.unit

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _manifest(seeds: tuple[int, ...] = (23, 47)) -> CausalInterventionManifest:
    preset = get_causal_preset("record-change@1")
    spec = CausalStudySpec(
        schema="causal-intervention-spec-v1",
        preset_id=preset.preset_id,
        seeds=seeds,
        arms=(
            CausalInterventionArm("control", "CONTROL", None),
            CausalInterventionArm(
                "change",
                "CHANGE",
                InterventionPayload(
                    kind=InterventionKind.REPLACE_RECORD_MARKS,
                    artifact_id="record-source",
                    expected_marks_sha256=marks_sha256(_MARKS),
                    replacement_marks=("causal_alt_one",),
                ),
            ),
        ),
    )
    return freeze_causal_study(
        spec,
        ExecutionProvenance(
            package_version="0.1.0",
            code_revision="abcdef0",
            python_version="3.12.14",
            numpy_version="2.0.0",
            scipy_version="1.11.0",
        ),
        prepare_causal_design(preset, 0),
    ).manifest


def _outcome(
    manifest: CausalInterventionManifest,
    arm_id: str,
    seed: int,
    value: float | None,
    status: str = "completed",
) -> CausalAssignmentOutcome:
    row = next(
        item
        for item in manifest.roster
        if item.arm_id == arm_id and item.seed == seed
    )
    return CausalAssignmentOutcome(
        assignment_id=row.assignment_id,
        arm_id=row.arm_id,
        role=row.role,
        seed=row.seed,
        status=status,
        reason_code=None,
        endpoint=CausalEndpointValue(
            "record_reference_mark_present", "causal-endpoint-v1", value, "complete"
        ),
    )


def test_known_sign_interval_and_zero_are_reported() -> None:
    manifest = _manifest()
    outcomes = [
        _outcome(manifest, "control", 23, 1.0),
        _outcome(manifest, "change", 23, 0.0),
        _outcome(manifest, "control", 47, 1.0),
        _outcome(manifest, "change", 47, 0.0),
    ]
    report = build_causal_report(manifest, outcomes)
    assert report["provisional"] is False
    contrast = cast(list[dict[str, object]], report["contrasts"])[0]
    assert contrast["retained_seeds"] == 2
    assert contrast["difference_mean"] == -1.0
    assert contrast["n"] == 2
    assert contrast["status"] == "final"


def test_exclusion_is_not_zero_and_one_seed_is_descriptive() -> None:
    manifest = _manifest()
    outcomes = [
        _outcome(manifest, "control", 23, 1.0),
        _outcome(manifest, "change", 23, 0.0),
        _outcome(manifest, "control", 47, 1.0),
        _outcome(manifest, "change", 47, None, status="ineligible"),
    ]
    report = build_causal_report(manifest, outcomes)
    contrast = cast(list[dict[str, object]], report["contrasts"])[0]
    assert contrast["retained_seeds"] == 1
    assert contrast["excluded_seeds"] == 1
    assert contrast["n"] == 1
    assert contrast["interval_status"] == "insufficient_independent_seeds"


def test_no_matched_seed_produces_no_estimate_and_pending_is_provisional() -> None:
    manifest = _manifest()
    outcomes = [
        _outcome(manifest, "control", 23, 1.0, status="ineligible"),
        _outcome(manifest, "change", 23, None, status="ineligible"),
        _outcome(manifest, "control", 47, 1.0),
        _outcome(manifest, "change", 47, 0.0, status="partial_pending"),
    ]
    report = build_causal_report(manifest, outcomes)
    contrast = cast(list[dict[str, object]], report["contrasts"])[0]
    assert contrast["retained_seeds"] == 0
    assert contrast["difference_mean"] is None
    assert report["provisional"] is True


def test_missing_roster_assignment_is_rejected() -> None:
    manifest = _manifest()
    with pytest.raises(ValueError):
        build_causal_report(
            manifest,
            [_outcome(manifest, "control", 23, 1.0)],
        )
