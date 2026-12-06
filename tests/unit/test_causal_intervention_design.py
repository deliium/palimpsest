"""V4-65 study identity, strict decoding, and manifest immutability."""

from __future__ import annotations

import json

import pytest

from experiments.causal_intervention_design import (
    CausalInterventionArm,
    CausalStudySpec,
    PreparedCausalStudy,
    decode_causal_manifest,
    decode_causal_spec,
    freeze_causal_study,
    manifest_to_document,
    spec_to_document,
)
from experiments.causal_intervention_design_helpers import CausalDesignError
from experiments.causal_intervention_presets import (
    get_causal_preset,
    prepare_causal_design,
)
from experiments.statistical_design import ExecutionProvenance
from simulation.causal_interventions import (
    InterventionKind,
    InterventionPayload,
    canonical_payload_document,
    payload_fingerprint,
)
from world.artifacts import marks_sha256

pytestmark = pytest.mark.unit

_REFERENCE_MARKS = (
    "causal_record_alpha",
    "causal_record_beta",
    "causal_record_gamma",
)


def _provenance() -> ExecutionProvenance:
    return ExecutionProvenance(
        package_version="0.1.0",
        code_revision="abcdef0",
        python_version="3.12.14",
        numpy_version="2.0.0",
        scipy_version="1.11.0",
    )


def _spec(
    *,
    seeds: tuple[int, ...] = (23,),
    arms: tuple[CausalInterventionArm, ...] | None = None,
) -> CausalStudySpec:
    payload = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_REFERENCE_MARKS),
        replacement_marks=("causal_alt_one",),
    )
    return CausalStudySpec(
        schema="causal-intervention-spec-v1",
        preset_id="record-change@1",
        seeds=seeds,
        arms=arms
        or (
            CausalInterventionArm("control", "CONTROL", None),
            CausalInterventionArm("change", "CHANGE", payload),
        ),
    )


def _freeze(spec: CausalStudySpec) -> PreparedCausalStudy:
    preset = get_causal_preset(spec.preset_id)
    return freeze_causal_study(
        spec, _provenance(), prepare_causal_design(preset, 0)
    )


def test_canonical_payload_round_trip_and_changed_payload_changes_digest() -> None:
    payload = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_REFERENCE_MARKS),
        replacement_marks=("causal_alt_one",),
    )
    assert canonical_payload_document(payload) == {
        "kind": "replace_record_marks",
        "artifact_id": "record-source",
        "expected_marks_sha256": marks_sha256(_REFERENCE_MARKS),
        "replacement_marks": ["causal_alt_one"],
    }
    changed = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_REFERENCE_MARKS),
        replacement_marks=("causal_alt_two",),
    )
    assert payload_fingerprint(payload) != payload_fingerprint(changed)


def test_spec_round_trip_and_manifest_round_trip() -> None:
    spec = _spec()
    assert decode_causal_spec(spec_to_document(spec)) == spec
    prepared = _freeze(spec)
    assert decode_causal_manifest(manifest_to_document(prepared.manifest)) == (
        prepared.manifest
    )


def test_arm_order_and_seed_order_have_stable_distinct_identities() -> None:
    first = _freeze(_spec(seeds=(23, 47)))
    second = _freeze(_spec(seeds=(47, 23)))
    assert first.manifest.ensemble_digest == second.manifest.ensemble_digest
    reversed_arms = tuple(reversed(_spec().arms))
    third = _freeze(_spec(arms=reversed_arms))
    assert third.manifest.ensemble_digest != first.manifest.ensemble_digest
    assert len(
        {row.parent_run_id for row in first.manifest.roster}
    ) == len(first.manifest.spec.seeds)


def test_duplicate_payload_and_control_as_treatment_are_rejected() -> None:
    payload = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_REFERENCE_MARKS),
        replacement_marks=("causal_alt_one",),
    )
    with pytest.raises(ValueError):
        CausalStudySpec(
            schema="causal-intervention-spec-v1",
            preset_id="record-change@1",
            seeds=(23,),
            arms=(
                CausalInterventionArm("control", "CONTROL", None),
                CausalInterventionArm("first", "FIRST", payload),
                CausalInterventionArm("second", "SECOND", payload),
            ),
        )
    with pytest.raises(ValueError):
        CausalStudySpec(
            schema="causal-intervention-spec-v1",
            preset_id="record-change@1",
            seeds=(23,),
            arms=(
                CausalInterventionArm(
                    "control", "CONTROL", InterventionPayload(
                        kind=InterventionKind.CONTROL
                    )
                ),
                CausalInterventionArm("control2", "CONTROL2", None),
            ),
        )


def test_strict_json_rejects_duplicate_keys_and_boolean_seeds() -> None:
    document = spec_to_document(_spec())
    duplicate = json.dumps(document)[:-1] + ',"schema":"causal-intervention-spec-v1"}'
    with pytest.raises(CausalDesignError) as duplicate_error:
        decode_causal_spec(duplicate)
    assert duplicate_error.value.code == "duplicate_key"
    document["seeds"] = [True]
    with pytest.raises(CausalDesignError) as seed_error:
        decode_causal_spec(json.dumps(document))
    assert seed_error.value.code in {"invalid_seed", "invalid_spec"}


def test_design_rejects_unregistered_alias_and_preset_mismatch() -> None:
    payload = InterventionPayload(
        kind=InterventionKind.REPLACE_RECORD_MARKS,
        artifact_id="record-source",
        expected_marks_sha256=marks_sha256(_REFERENCE_MARKS),
        replacement_marks=("causal_alt_one",),
    )
    payload = InterventionPayload(
        kind=payload.kind,
        artifact_id="unknown-alias",
        expected_marks_sha256=payload.expected_marks_sha256,
        replacement_marks=payload.replacement_marks,
    )
    spec = _spec(
        arms=(
            CausalInterventionArm("control", "CONTROL", None),
            CausalInterventionArm("change", "CHANGE", payload),
        )
    )
    with pytest.raises(CausalDesignError) as error:
        _freeze(spec)
    assert error.value.code == "unregistered_alias"
