"""Unit tests for the V4-67 qualification matrix evaluator."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.open_ended_benchmark_models import OpenEndedQualificationStatus
from experiments.open_ended_benchmark_qualification import (
    QualificationError,
    QualificationRow,
    evaluate_qualification,
)

_SOURCE = {"code_revision": "deadbeef", "source_clean": True}
_CATEGORIES = (
    "case",
    "invariant",
    "fidelity",
    "capacity",
    "browser",
    "regression",
    "static",
)


def _rows(
    status: OpenEndedQualificationStatus = OpenEndedQualificationStatus.PASSED,
) -> tuple[QualificationRow, ...]:
    return tuple(
        QualificationRow(
            requirement_id=f"req-{category}",
            category=category,
            status=status
            if category != "case"
            else OpenEndedQualificationStatus.PASSED,
            evidence_ref=f"evidence-{category}",
        )
        for category in _CATEGORIES
    )


def test_complete_passing_matrix_is_passed() -> None:
    matrix = evaluate_qualification(
        source_identity=_SOURCE,
        rows=_rows(),
        required_ids=tuple(row.requirement_id for row in _rows()),
    )
    assert matrix.status is OpenEndedQualificationStatus.PASSED
    assert matrix.document()["status"] == "passed"


def test_missing_required_row_blocks_release() -> None:
    matrix = evaluate_qualification(
        source_identity=_SOURCE,
        rows=_rows(),
        required_ids=("req-case", "req-missing"),
    )
    assert matrix.status is OpenEndedQualificationStatus.BLOCKED
    assert any(row.requirement_id == "req-missing" for row in matrix.rows)


def test_failed_or_unexecuted_required_row_blocks_release() -> None:
    rows = list(_rows())
    rows[0] = QualificationRow(
        requirement_id="req-case",
        category="case",
        status=OpenEndedQualificationStatus.UNEXECUTED,
        evidence_ref=None,
        reason_code="not_run",
    )
    matrix = evaluate_qualification(
        source_identity=_SOURCE,
        rows=tuple(rows),
        required_ids=("req-case",),
    )
    assert matrix.status is OpenEndedQualificationStatus.BLOCKED


def test_diagnostic_row_keeps_release_conditional() -> None:
    rows = list(_rows())
    rows[-1] = QualificationRow(
        requirement_id="req-static",
        category="static",
        status=OpenEndedQualificationStatus.DIAGNOSTIC,
        evidence_ref="diagnostic-1",
        reason_code="software_renderer",
    )
    matrix = evaluate_qualification(
        source_identity=_SOURCE,
        rows=tuple(rows),
        required_ids=tuple(row.requirement_id for row in rows),
    )
    assert matrix.status is OpenEndedQualificationStatus.DIAGNOSTIC


def test_duplicate_requirement_and_incomplete_categories_fail_closed() -> None:
    rows = (
        *_rows(),
        QualificationRow(
            requirement_id="req-case",
            category="case",
            status=OpenEndedQualificationStatus.PASSED,
            evidence_ref="duplicate",
        ),
    )
    with pytest.raises(QualificationError, match="duplicate_requirement"):
        evaluate_qualification(
            source_identity=_SOURCE,
            rows=rows,
            required_ids=("req-case",),
        )
    with pytest.raises(QualificationError, match="incomplete_category_coverage"):
        evaluate_qualification(
            source_identity=_SOURCE,
            rows=(
                QualificationRow(
                    requirement_id="only",
                    category="case",
                    status=OpenEndedQualificationStatus.PASSED,
                    evidence_ref="one",
                ),
            ),
            required_ids=("only",),
        )


def test_receipt_roster_round_trip_and_no_clobber(tmp_path: Path) -> None:
    from experiments.open_ended_benchmark_qualification import (
        evaluate_qualification,
        load_receipt_roster,
        read_qualification,
        write_qualification,
    )

    roster = {
        "source_identity": _SOURCE,
        "rows": [
            {
                "requirement_id": f"req-{category}",
                "category": category,
                "status": "passed",
                "evidence_ref": f"evidence-{category}",
                "reason_code": None,
            }
            for category in _CATEGORIES
        ],
        "required_ids": [f"req-{category}" for category in _CATEGORIES],
    }
    source, rows, required = load_receipt_roster(roster)
    matrix = evaluate_qualification(
        source_identity=source, rows=rows, required_ids=required
    )
    path = write_qualification(tmp_path, matrix)
    assert path.exists()
    decoded = read_qualification(tmp_path)
    assert decoded["status"] == "passed"
    blocked_rows = list(rows)
    first = blocked_rows[0]
    blocked_rows[0] = QualificationRow(
        requirement_id=first.requirement_id,
        category=first.category,
        status=OpenEndedQualificationStatus.UNEXECUTED,
        evidence_ref=None,
        reason_code="not_run",
    )
    with pytest.raises(QualificationError, match="qualification_overwrite"):
        write_qualification(
            tmp_path,
            evaluate_qualification(
                source_identity=source,
                rows=tuple(blocked_rows),
                required_ids=required,
            ),
        )


def test_duplicate_required_ids_fail_closed() -> None:
    from experiments.open_ended_benchmark_qualification import load_receipt_roster

    with pytest.raises(QualificationError, match="duplicate_required_id"):
        load_receipt_roster(
            {
                "source_identity": _SOURCE,
                "rows": [],
                "required_ids": ["x", "x"],
            }
        )
