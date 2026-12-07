"""Qualification matrix for the V4-67 open-ended civilizations benchmark."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_QUALIFICATION_SCHEMA_ID,
    OpenEndedQualificationStatus,
    build_qualification,
    decode_document,
    encode_document,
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


def load_receipt_roster(
    payload: Mapping[str, object],
) -> tuple[dict[str, object], tuple[QualificationRow, ...], tuple[str, ...]]:
    """Load one caller-owned receipt roster with closed statuses."""
    source = payload.get("source_identity")
    if not isinstance(source, Mapping):
        raise QualificationError("invalid_receipt_source")
    raw_rows = payload.get("rows")
    raw_required = payload.get("required_ids")
    if not isinstance(raw_rows, Sequence) or isinstance(raw_rows, (str, bytes)):
        raise QualificationError("invalid_receipt_rows")
    if not isinstance(raw_required, Sequence) or isinstance(raw_required, (str, bytes)):
        raise QualificationError("invalid_required_ids")
    rows: list[QualificationRow] = []
    for raw in raw_rows:
        if not isinstance(raw, Mapping):
            raise QualificationError("invalid_receipt_row")
        requirement_id = raw.get("requirement_id")
        category = raw.get("category")
        status = raw.get("status")
        evidence_ref = raw.get("evidence_ref")
        reason_code = raw.get("reason_code")
        if not isinstance(requirement_id, str) or not isinstance(category, str):
            raise QualificationError("invalid_receipt_row")
        try:
            parsed_status = OpenEndedQualificationStatus(str(status))
        except ValueError as exc:
            raise QualificationError("invalid_receipt_status") from exc
        if evidence_ref is not None and not isinstance(evidence_ref, str):
            raise QualificationError("invalid_receipt_evidence")
        if reason_code is not None and not isinstance(reason_code, str):
            raise QualificationError("invalid_receipt_reason")
        rows.append(
            QualificationRow(
                requirement_id=requirement_id,
                category=category,
                status=parsed_status,
                evidence_ref=evidence_ref,
                reason_code=reason_code,
            )
        )
    required = tuple(str(item) for item in raw_required)
    if len(set(required)) != len(required):
        raise QualificationError("duplicate_required_id")
    return dict(source), tuple(rows), required


def write_qualification(root: Path | str, matrix: QualificationMatrix) -> Path:
    """Write one canonical no-clobber qualification document."""
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    path = base / "qualification.json"
    document = matrix.document()
    payload = encode_document(document, schema_id=OPEN_ENDED_QUALIFICATION_SCHEMA_ID)
    if path.exists():
        if path.read_bytes() != payload:
            raise QualificationError("qualification_overwrite")
        return path
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    return path


def read_qualification(root: Path | str) -> dict[str, object]:
    path = Path(root) / "qualification.json"
    if not path.is_file() or path.is_symlink():
        raise QualificationError("qualification_missing")
    return decode_document(
        path.read_bytes(), schema_id=OPEN_ENDED_QUALIFICATION_SCHEMA_ID
    )


__all__ = [
    "QualificationError",
    "QualificationMatrix",
    "QualificationRow",
    "evaluate_qualification",
    "load_receipt_roster",
    "read_qualification",
    "write_qualification",
]
