"""Unit tests for the closed V4-67 legacy regression receipt evaluator."""

from __future__ import annotations

from tests.benchmarks.v4_open_ended_regression import (
    LANE_IDS,
    RUFF_LANE,
    V1_LANE,
    V2_MATRIX_LANE,
    RegressionReceipt,
    build_receipt,
    evaluate_receipt,
)

_SOURCE = {"code_revision": "deadbeef", "source_clean": True}
_DIGEST = "a" * 64


def _receipt(**overrides: object) -> RegressionReceipt:
    values = {
        "lane": V1_LANE,
        "source_identity": _SOURCE,
        "exit_code": 0,
        "collected": 4,
        "selected": 4,
        "passed": 4,
        "failed": 0,
        "skipped": 0,
        "xfailed": 0,
        "node_ids": (
            "tests/unit/test_v1_regression_gate.py::test_one",
            "tests/unit/test_v1_regression_gate.py::test_two",
        ),
        "junit_digest": _DIGEST,
        "duration_seconds": 1.0,
    }
    values.update(overrides)
    return build_receipt(**values)  # type: ignore[arg-type]


def test_exact_source_and_passing_lane() -> None:
    assert evaluate_receipt(_receipt(), V1_LANE, expected_source=_SOURCE) == "passed"


def test_failed_partial_and_missing_suite_are_not_success() -> None:
    assert (
        evaluate_receipt(_receipt(exit_code=1), V1_LANE, expected_source=_SOURCE)
        == "failed"
    )
    assert (
        evaluate_receipt(
            _receipt(selected=3, passed=3), V1_LANE, expected_source=_SOURCE
        )
        == "failed"
    )
    assert (
        evaluate_receipt(
            _receipt(node_ids=("tests/unit/other.py::test",)),
            V1_LANE,
            expected_source=_SOURCE,
        )
        == "failed"
    )


def test_unexpected_skip_is_failure_but_declared_diagnostic_is_visible() -> None:
    skipped = _receipt(skipped=1, passed=3, allowed_diagnostics=())
    assert evaluate_receipt(skipped, V1_LANE, expected_source=_SOURCE) == "failed"
    diagnostic = _receipt(
        skipped=1,
        passed=3,
        skipped_nodes=(
            "tests/unit/test_v1_regression_gate.py::test_diagnostic",
        ),
        allowed_diagnostics=(
            "tests/unit/test_v1_regression_gate.py::test_diagnostic",
        ),
    )
    assert (
        evaluate_receipt(
            diagnostic,
            type(V1_LANE)(
                lane_id=V1_LANE.lane_id,
                version=V1_LANE.version,
                command=V1_LANE.command,
                required_node_prefixes=V1_LANE.required_node_prefixes,
                allowed_diagnostics=(
                    "tests/unit/test_v1_regression_gate.py::test_diagnostic",
                ),
            ),
            expected_source=_SOURCE,
        )
        == "diagnostic"
    )


def test_source_drift_and_invalid_digest_are_failures() -> None:
    assert (
        evaluate_receipt(
            _receipt(source_identity={"code_revision": "other"}),
            V1_LANE,
            expected_source=_SOURCE,
        )
        == "failed"
    )
    assert (
        evaluate_receipt(
            _receipt(junit_digest="not-a-digest"),
            V1_LANE,
            expected_source=_SOURCE,
        )
        == "failed"
    )


def test_inventory_covers_required_legacy_lanes() -> None:
    assert {
        "full-default",
        "v1",
        "v2",
        "v2-matrix",
        "v3",
        "v3-benchmark",
        "v3-scale",
        "integration",
        "compose",
        "godot",
        "research-ui",
        "ruff",
        "mypy",
        "import-linter",
        "diff-check",
    } <= set(LANE_IDS)


def test_zero_test_receipt_is_not_success() -> None:
    assert (
        evaluate_receipt(
            _receipt(collected=0, selected=0, passed=0),
            V1_LANE,
            expected_source=_SOURCE,
        )
        == "failed"
    )


def test_disguised_skip_is_not_success() -> None:
    disguised = _receipt(
        skipped=1,
        passed=3,
        skipped_nodes=("tests/unit/test_v1_regression_gate.py::test_skip",),
        allowed_diagnostics=("tests/unit/test_v1_regression_gate.py::test_skip",),
    )
    assert evaluate_receipt(disguised, V1_LANE, expected_source=_SOURCE) == "failed"


def test_command_lane_requires_artifact_digest() -> None:
    passed = _receipt(
        lane=V2_MATRIX_LANE,
        collected=0,
        selected=0,
        passed=0,
        failed=0,
        node_ids=(),
        artifact_digests={"manifest.json": "b" * 64},
    )
    assert (
        evaluate_receipt(passed, V2_MATRIX_LANE, expected_source=_SOURCE)
        == "passed"
    )
    missing = _receipt(
        lane=V2_MATRIX_LANE,
        collected=0,
        selected=0,
        passed=0,
        failed=0,
        node_ids=(),
        artifact_digests={},
    )
    assert (
        evaluate_receipt(missing, V2_MATRIX_LANE, expected_source=_SOURCE)
        == "failed"
    )
    plain = _receipt(
        lane=RUFF_LANE,
        collected=0,
        selected=0,
        passed=0,
        failed=0,
        node_ids=(),
    )
    assert evaluate_receipt(plain, RUFF_LANE, expected_source=_SOURCE) == "passed"
