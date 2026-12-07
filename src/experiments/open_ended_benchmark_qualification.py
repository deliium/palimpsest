"""Qualification matrix for the V4-67 open-ended civilizations benchmark."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from experiments.open_ended_benchmark_models import (
    OpenEndedQualificationStatus,
    build_qualification,
)

_REQUIRED_CATEGORIES: Final[tuple[str, ...]] = (
    "case",
    "invariant",
    "fidelity",
    "capacity",
    "browser",
    "regression",
    "static",
)


class QualificationError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class QualificationRow:
    requirement_id: str
    category: str
    status: OpenEndedQualificationStatus
    evidence_ref: str | None
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if not self.requirement_id.strip():
            raise QualificationError("invalid_requirement_id")
        if self.category not in _REQUIRED_CATEGORIES:
            raise QualificationError("invalid_category")
        if type(self.status) is not OpenEndedQualificationStatus:
            raise QualificationError("invalid_status")
        if self.evidence_ref is not None and not self.evidence_ref.strip():
            raise QualificationError("invalid_evidence_ref")

    def canonical_payload(self) -> dict[str, object]:
        return {
            "requirement_id": self.requirement_id,
            "category": self.category,
            "status": self.status.value,
            "evidence_ref": self.evidence_ref,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True, slots=True)
class QualificationMatrix:
    source_identity: dict[str, object]
    rows: tuple[QualificationRow, ...]
    status: OpenEndedQualificationStatus

    def __post_init__(self) -> None:
        if not self.rows:
            raise QualificationError("empty_matrix")
        if len({row.requirement_id for row in self.rows}) != len(self.rows):
            raise QualificationError("duplicate_requirement")
        if {row.category for row in self.rows} != set(_REQUIRED_CATEGORIES):
            raise QualificationError("incomplete_category_coverage")
        if type(self.status) is not OpenEndedQualificationStatus:
            raise QualificationError("invalid_status")

    def document(self) -> dict[str, object]:
        return build_qualification(
            source_identity=self.source_identity,
            rows=tuple(row.canonical_payload() for row in self.rows),
            status=self.status.value,
        )


def evaluate_qualification(
    *,
    source_identity: dict[str, object],
    rows: tuple[QualificationRow, ...],
    required_ids: tuple[str, ...],
) -> QualificationMatrix:
    """Fold rows into one release status; any missing required row blocks."""
    present = {row.requirement_id for row in rows}
    missing = set(required_ids) - present
    if missing:
        rows = rows + tuple(
            QualificationRow(
                requirement_id=requirement_id,
                category="regression",
                status=OpenEndedQualificationStatus.UNEXECUTED,
                evidence_ref=None,
                reason_code="required_row_missing",
            )
            for requirement_id in sorted(missing)
        )
    failures = [
        row
        for row in rows
        if row.status
        in {
            OpenEndedQualificationStatus.FAILED,
            OpenEndedQualificationStatus.BLOCKED,
            OpenEndedQualificationStatus.UNEXECUTED,
        }
        and row.requirement_id in required_ids
    ]
    if failures:
        status = OpenEndedQualificationStatus.BLOCKED
    elif any(row.status is OpenEndedQualificationStatus.DIAGNOSTIC for row in rows):
        status = OpenEndedQualificationStatus.DIAGNOSTIC
    else:
        status = OpenEndedQualificationStatus.PASSED
    return QualificationMatrix(
        source_identity=dict(source_identity), rows=rows, status=status
    )


__all__ = [
    "QualificationError",
    "QualificationMatrix",
    "QualificationRow",
    "evaluate_qualification",
]
