"""Shared verified prefix and isolated no-op child lane for V4-65."""

from __future__ import annotations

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
from experiments.causal_intervention_runner import (
    CausalExecutionContext,
    CausalInterventionBatchRunner,
)
from experiments.statistical_design import ExecutionProvenance
from simulation.causal_interventions import InterventionKind, InterventionPayload
from simulation.runner import RunnerDependencyFactories
from world.artifacts import marks_sha256

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _manifest() -> CausalInterventionManifest:
    preset = get_causal_preset("record-change@1")
    spec = CausalStudySpec(
        schema="causal-intervention-spec-v1",
        preset_id=preset.preset_id,
        seeds=(23,),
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


async def test_control_and_treatment_share_verified_prefix_and_child_lineage() -> None:
    manifest = _manifest()
    summary = await CausalInterventionBatchRunner().run(
        manifest,
        CausalExecutionContext(factories=RunnerDependencyFactories()),
    )
    assert len(summary.prefixes) == 1
    prefix = summary.prefixes[0]
    assert prefix.parent_unchanged is True
    assert prefix.fork_tick == 4
    assert "record-source" in prefix.targets
    assert len(prefix.branches) == 2
    by_arm = {branch.row.arm_id: branch for branch in prefix.branches}
    assert by_arm["control"].status == "completed"
    assert by_arm["change"].status == "completed"
    assert by_arm["control"].row.child_run_id != by_arm["change"].row.child_run_id
    assert by_arm["control"].row.parent_run_id == by_arm["change"].row.parent_run_id
    assert by_arm["control"].boundary is not None
    assert by_arm["change"].boundary is not None
    assert by_arm["control"].boundary.status.value == "applied"
    assert by_arm["change"].boundary.status.value == "applied"
    assert by_arm["control"].boundary.parent_run_id == prefix.parent_run_id
    assert by_arm["change"].boundary.fork_tick == prefix.fork_tick
    assert by_arm["control"].endpoint is not None
    assert by_arm["change"].endpoint is not None
    assert by_arm["control"].endpoint.value == 1.0
    assert by_arm["change"].endpoint.value == 0.0


async def test_reversed_parent_and_sibling_order_is_isolated() -> None:
    manifest = _manifest()
    reversed_manifest = type(manifest)(
        schema=manifest.schema,
        ensemble_digest=manifest.ensemble_digest,
        spec=manifest.spec,
        descriptor=manifest.descriptor,
        provenance=manifest.provenance,
        fixture_fingerprint=manifest.fixture_fingerprint,
        scenario_fingerprint=manifest.scenario_fingerprint,
        endpoint_method=manifest.endpoint_method,
        arm_templates=tuple(reversed(manifest.arm_templates)),
        roster=tuple(reversed(manifest.roster)),
    )
    summary = await CausalInterventionBatchRunner().run(
        reversed_manifest,
        CausalExecutionContext(factories=RunnerDependencyFactories()),
    )
    assert summary.prefixes[0].parent_unchanged is True
    values = {
        branch.row.arm_id: branch.endpoint.value
        for branch in summary.prefixes[0].branches
        if branch.endpoint is not None
    }
    assert values == {"control": 1.0, "change": 0.0}
