"""Contract tests for the V4-67 open-ended benchmark registry and documents."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_CELL_SCHEMA_ID,
    OPEN_ENDED_CONTROLLED_CASE_COUNT,
    OPEN_ENDED_HISTORY_CASE_ID,
    OPEN_ENDED_MANIFEST_SCHEMA_ID,
    OPEN_ENDED_MECHANISM_SEED,
    OPEN_ENDED_RESEARCH_SEEDS,
    OPEN_ENDED_SUITE_ID,
    OPEN_ENDED_SUITE_VERSION,
    OpenEndedBenchmarkError,
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedExecutionStatus,
    OpenEndedLane,
    OpenEndedProfile,
    OpenEndedQualificationStatus,
    OpenEndedRegistry,
    OpenEndedSourceKind,
    OpenEndedSourceReference,
    build_cell,
    build_manifest,
    build_qualification,
    build_report,
    decode_document,
    encode_document,
)
from experiments.open_ended_benchmark_suite import (
    controlled_case_ids,
    get_case,
    registered_case_ids,
    registry,
)


def _passing_check(check_id: str) -> OpenEndedCheckReceipt:
    return OpenEndedCheckReceipt(
        check_id=check_id,
        status=OpenEndedCheckStatus.PASS,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        reason_code="observed",
        source_references=(
            OpenEndedSourceReference(
                source_kind=OpenEndedSourceKind.OBJECTIVE_EVENT,
                reference_id="event-1",
                tick=1,
            ),
        ),
        count=1,
        denominator=1,
        boundary_start_tick=0,
        boundary_end_tick=1,
    )


def test_registry_covers_every_requested_domain_and_case() -> None:
    items = registry()
    assert items.suite_id == OPEN_ENDED_SUITE_ID
    assert items.suite_version == OPEN_ENDED_SUITE_VERSION
    assert len(controlled_case_ids()) == OPEN_ENDED_CONTROLLED_CASE_COUNT
    assert OPEN_ENDED_HISTORY_CASE_ID in registered_case_ids()
    assert len(items.checks) == len({check.check_id for check in items.checks})
    assert {case.domain.value for case in items.cases if not case.integration_case} == {
        "organizations",
        "rules",
        "inter_society",
        "economy",
        "science",
        "disease",
        "ecology",
        "shocks",
    }
    for case in items.cases:
        assert case.off_v1_gate is True
        assert case.variants
        for variant in case.variants:
            assert variant.required_checks
            assert set(variant.required_checks) <= {
                check.check_id for check in items.checks_for(case.case_id)
            }


def test_assignment_identity_is_stable_and_seed_sensitive() -> None:
    first = registry().assignments(OpenEndedProfile.MECHANISM)
    second = registry().assignments(OpenEndedProfile.MECHANISM)
    assert [item.assignment_id for item in first] == [
        item.assignment_id for item in second
    ]
    assert all(item.seed == OPEN_ENDED_MECHANISM_SEED for item in first)
    assert all(item.lane is OpenEndedLane.MECHANISM for item in first)
    keys = [
        (item.case_id, item.variant_id, item.lane.value, item.seed) for item in first
    ]
    assert keys == sorted(keys)
    one = first[0]
    changed = registry().assignments(
        OpenEndedProfile.RESEARCH, case_ids=(one.case_id,), seeds=(11,)
    )
    assert changed[0].assignment_id != one.assignment_id


def test_research_roster_uses_predeclared_seeds_and_declared_treatments() -> None:
    items = registry().assignments(OpenEndedProfile.RESEARCH)
    assert {item.seed for item in items} == set(OPEN_ENDED_RESEARCH_SEEDS)
    assert any(item.execution_policy.value == "declared_treatment" for item in items)
    assert all(item.lane is OpenEndedLane.RESEARCH for item in items)
    with pytest.raises(OpenEndedBenchmarkError, match="research seeds"):
        registry().assignments(OpenEndedProfile.RESEARCH, seeds=(999,))


def _error_code(callable_: Callable[[], object]) -> str:
    with pytest.raises(OpenEndedBenchmarkError) as caught:
        callable_()
    return caught.value.code


def test_unknown_case_and_duplicate_selection_are_rejected() -> None:
    assert (
        _error_code(
            lambda: registry().assignments(
                OpenEndedProfile.RESEARCH, case_ids=("not-a-case",)
            )
        )
        == "unknown_case"
    )
    assert (
        _error_code(
            lambda: registry().assignments(
                OpenEndedProfile.RESEARCH,
                case_ids=("organization-growth",),
                seeds=(11, 11),
            )
        )
        == "invalid_seed_selection"
    )


def test_erased_checks_are_rejected() -> None:
    original = registry()
    case = get_case("organization-growth")
    broken_case = replace(
        case,
        variants=tuple(
            replace(variant, required_checks=variant.required_checks[:-1])
            for variant in case.variants
        ),
    )

    def _build() -> OpenEndedRegistry:
        return OpenEndedRegistry(
            suite_id=OPEN_ENDED_SUITE_ID,
            suite_version=OPEN_ENDED_SUITE_VERSION,
            cases=tuple(
                broken_case if item.case_id == case.case_id else item
                for item in original.cases
            ),
            checks=original.checks,
        )

    assert _error_code(_build) == "erased_check"


def test_unknown_or_unsupported_registry_version_is_rejected() -> None:
    original = registry()
    assert (
        _error_code(lambda: replace(original, suite_id="other-suite"))
        == "invalid_suite_id"
    )
    assert (
        _error_code(lambda: replace(original, suite_version=2))
        == "unsupported_suite_version"
    )


def test_manifest_round_trip_and_source_identity() -> None:
    items = registry().assignments(OpenEndedProfile.MECHANISM)
    manifest = build_manifest(
        registry(),
        profile=OpenEndedProfile.MECHANISM,
        source_identity={"revision": "deadbeef", "clean": True},
        assignments=items,
        selective=False,
        diagnostic=False,
    )
    payload = encode_document(manifest, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID)
    decoded = decode_document(payload, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID)
    assert decoded == manifest
    assert decoded["suite_id"] == OPEN_ENDED_SUITE_ID
    assert decoded["selective"] is False
    assert decoded["diagnostic"] is False
    tampered = dict(manifest)
    tampered["source_identity"] = {"revision": "other"}
    assert (
        _error_code(
            lambda: encode_document(tampered, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID)
        )
        == "artifact_hash_mismatch"
    )
    assert (
        _error_code(
            lambda: decode_document(
                payload.replace(b'"suite_id"', b'"extra":"x","suite_id"', 1),
                schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID,
            )
        )
        == "unknown_fields"
    )


def test_false_zero_is_rejected_but_qualified_zero_is_allowed() -> None:
    def _bad_zero() -> OpenEndedCheckReceipt:
        return OpenEndedCheckReceipt(
            check_id="organization-growth-contributors",
            status=OpenEndedCheckStatus.NOT_OBSERVED,
            evidence=OpenEndedEvidence.PARTIAL,
            coverage=OpenEndedCoverage.EXERCISED,
            reason_code="partial_capture",
            source_references=(),
            count=0,
            denominator=8,
        )

    assert _error_code(_bad_zero) == "false_zero"
    qualified = OpenEndedCheckReceipt(
        check_id="organization-growth-contributors",
        status=OpenEndedCheckStatus.NOT_OBSERVED,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        reason_code="no_contributors",
        source_references=(
            OpenEndedSourceReference(
                source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
                reference_id="report-1",
                tick=1,
            ),
        ),
        count=0,
        denominator=8,
    )
    assert qualified.count == 0


def test_cell_round_trip_and_incomplete_completion_guard() -> None:
    assignment = registry().assignments(
        OpenEndedProfile.MECHANISM,
        case_ids=("organization-growth",),
    )[0]
    case = get_case(assignment.case_id)
    receipt = _passing_check(case.variants[0].required_checks[0])
    cell = build_cell(
        assignment=assignment,
        run_id=assignment.native_run_id,
        audit_id=None,
        execution_status=OpenEndedExecutionStatus.COMPLETED,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        terminal_digest="a" * 64,
        replay_status="verified",
        finalized_boundary=assignment.horizon_ticks,
        checks=(receipt,),
    )
    decoded = decode_document(
        encode_document(cell, schema_id=OPEN_ENDED_CELL_SCHEMA_ID),
        schema_id=OPEN_ENDED_CELL_SCHEMA_ID,
    )
    nested = decoded["assignment"]
    assert isinstance(nested, dict)
    assert nested["assignment_id"] == assignment.assignment_id

    def _incomplete_complete() -> dict[str, object]:
        return build_cell(
            assignment=assignment,
            run_id=assignment.native_run_id,
            audit_id=None,
            execution_status=OpenEndedExecutionStatus.INTERRUPTED,
            evidence=OpenEndedEvidence.COMPLETE,
            coverage=OpenEndedCoverage.EXERCISED,
            terminal_digest=None,
            replay_status="not_verified",
            finalized_boundary=None,
            checks=(receipt,),
        )

    assert _error_code(_incomplete_complete) == "complete_evidence_requires_completion"


def test_reports_require_two_independent_seeds_and_qualification_statuses() -> None:
    def _one_seed() -> dict[str, object]:
        return build_report(
            profile=OpenEndedProfile.RESEARCH,
            contrast_id="contrast-1",
            seeds=(23,),
            values=(),
            coverage={},
            exclusions=(),
        )

    assert _error_code(_one_seed) == "insufficient_independent_seeds"
    report = build_report(
        profile=OpenEndedProfile.RESEARCH,
        contrast_id="contrast-1",
        seeds=(11, 23),
        values=({"seed": 11, "value": 1}, {"seed": 23, "value": 2}),
        coverage={"complete": True},
        exclusions=(),
    )
    assert report["seeds"] == [11, 23]
    qualification = build_qualification(
        source_identity={"revision": "deadbeef"},
        rows=(
            {
                "requirement_id": "case-organization-growth",
                "status": OpenEndedQualificationStatus.PASSED.value,
                "evidence": "manifest-1",
            },
        ),
        status=OpenEndedQualificationStatus.PASSED.value,
    )
    assert qualification["status"] == "passed"

    def _bad_status() -> dict[str, object]:
        return build_qualification(
            source_identity={"revision": "deadbeef"},
            rows=({"requirement_id": "x", "status": "maybe"},),
            status="passed",
        )

    assert _error_code(_bad_status) == "invalid_qualification_status"
