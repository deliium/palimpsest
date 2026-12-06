"""Per-treatment physical meaning on registered fixtures."""

from __future__ import annotations

import pytest

from experiments.causal_intervention_design import (
    CausalInterventionArm,
    CausalStudySpec,
    freeze_causal_study,
)
from experiments.causal_intervention_presets import (
    get_causal_preset,
    prepare_causal_design,
)
from experiments.causal_intervention_runner import (
    CausalExecutionContext,
    CausalExecutionSummary,
    CausalInterventionBatchRunner,
)
from experiments.statistical_design import ExecutionProvenance
from simulation.causal_interventions import InterventionKind, InterventionPayload
from simulation.runner import RunnerDependencyFactories
from world.artifacts import marks_sha256

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _provenance() -> ExecutionProvenance:
    return ExecutionProvenance(
        package_version="0.1.0",
        code_revision="abcdef0",
        python_version="3.12.14",
        numpy_version="2.0.0",
        scipy_version="1.11.0",
    )


async def _run(
    preset_id: str, payload: InterventionPayload | None
) -> CausalExecutionSummary:
    preset = get_causal_preset(preset_id)
    arms: tuple[CausalInterventionArm, ...] = (
        CausalInterventionArm("control", "CONTROL", None),
    )
    if payload is not None:
        arms = (
            *arms,
            CausalInterventionArm("treatment", "TREAT", payload),
        )
    spec = CausalStudySpec(
        schema="causal-intervention-spec-v1",
        preset_id=preset_id,
        seeds=(23,),
        arms=arms,
    )
    manifest = freeze_causal_study(
        spec, _provenance(), prepare_causal_design(preset, 0)
    ).manifest
    return await CausalInterventionBatchRunner().run(
        manifest,
        CausalExecutionContext(factories=RunnerDependencyFactories()),
    )


@pytest.mark.parametrize(
    ("preset_id", "payload"),
    [
        (
            "archive-loss@1",
            InterventionPayload(
                kind=InterventionKind.DESTROY_ARCHIVE,
                repository_id="archive-main",
            ),
        ),
        (
            "technology-source@1",
            InterventionPayload(
                kind=InterventionKind.TECHNOLOGY_SOURCE,
                artifact_id="technology-source",
                mode="destroy",
            ),
        ),
        (
            "institution-membership@1",
            InterventionPayload(
                kind=InterventionKind.ALTER_INSTITUTION_MEMBERSHIP,
                repository_id="archive-main",
                agent_id="outsider",
                operation="add",
            ),
        ),
        (
            "mediator-removal@1",
            InterventionPayload(
                kind=InterventionKind.REMOVE_MEDIATOR, agent_id="mediator"
            ),
        ),
        (
            "route-closure@1",
            InterventionPayload(
                kind=InterventionKind.CLOSE_ROUTE,
                origin_id="route-west",
                destination_id="route-east",
            ),
        ),
        (
            "disease-introduction@1",
            InterventionPayload(
                kind=InterventionKind.INTRODUCE_DISEASE, agent_id="patient"
            ),
        ),
        (
            "infrastructure-removal@1",
            InterventionPayload(
                kind=InterventionKind.REMOVE_INFRASTRUCTURE,
                asset_id="road-asset",
            ),
        ),
    ],
)
async def test_each_treatment_completes_on_its_native_fixture(
    preset_id: str, payload: InterventionPayload
) -> None:
    summary = await _run(preset_id, payload)
    prefix = summary.prefixes[0]
    assert prefix.parent_unchanged is True
    by_arm = {branch.row.arm_id: branch for branch in prefix.branches}
    assert by_arm["control"].status == "completed"
    assert by_arm["treatment"].status == "completed"
    assert by_arm["treatment"].boundary is not None
    assert by_arm["treatment"].boundary.status.value == "applied"
    assert by_arm["control"].row.child_run_id != by_arm["treatment"].row.child_run_id


async def test_archive_loss_releases_records_without_touching_control() -> None:
    summary = await _run(
        "archive-loss@1",
        InterventionPayload(
            kind=InterventionKind.DESTROY_ARCHIVE, repository_id="archive-main"
        ),
    )
    prefix = summary.prefixes[0]
    by_arm = {branch.row.arm_id: branch for branch in prefix.branches}
    repository_id = prefix.targets["archive-main"]
    control = by_arm["control"].terminal
    treatment = by_arm["treatment"].terminal
    assert control is not None and treatment is not None
    assert control.repositories[repository_id] == 1
    assert treatment.repositories[repository_id] == 0


async def test_record_replacement_is_digest_gated_and_visible() -> None:
    payload = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_MARKS),
        replacement_marks=("causal_alt_one",),
    )
    summary = await _run("record-change@1", payload)
    prefix = summary.prefixes[0]
    by_arm = {branch.row.arm_id: branch for branch in prefix.branches}
    assert by_arm["control"].endpoint is not None
    assert by_arm["treatment"].endpoint is not None
    assert by_arm["control"].endpoint.value == 1.0
    assert by_arm["treatment"].endpoint.value == 0.0


async def test_disease_treatment_enters_active_phase_and_control_does_not() -> None:
    summary = await _run(
        "disease-introduction@1",
        InterventionPayload(
            kind=InterventionKind.INTRODUCE_DISEASE, agent_id="patient"
        ),
    )
    by_arm = {branch.row.arm_id: branch for branch in summary.prefixes[0].branches}
    assert by_arm["control"].endpoint is not None
    assert by_arm["treatment"].endpoint is not None
    assert by_arm["control"].endpoint.value == 0.0
    assert by_arm["treatment"].endpoint.value == 1.0
