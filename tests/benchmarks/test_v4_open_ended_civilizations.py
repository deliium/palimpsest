"""V4-67 release qualification over caller-owned evidence receipts.

The evaluator itself is unit-tested.  This module binds a caller-owned roster
to one attested source and reopens the written qualification document.  The
environment-gated case is the release gate; the synthetic cases prove the
closed statuses without inventing evidence.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, cast

import pytest

from experiments.open_ended_benchmark_models import OpenEndedQualificationStatus
from experiments.open_ended_benchmark_qualification import (
    QualificationError,
    QualificationRow,
    evaluate_qualification,
    load_receipt_roster,
    read_qualification,
    write_qualification,
)

pytestmark = [pytest.mark.integration, pytest.mark.scale]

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
) -> list[dict[str, Any]]:
    return [
        {
            "requirement_id": f"{category}:primary",
            "category": category,
            "status": status.value,
            "evidence_ref": f"/evidence/{category}.json",
            "reason_code": None,
        }
        for category in _CATEGORIES
    ]


def _roster(
    *,
    rows: list[dict[str, Any]] | None = None,
    required: list[str] | None = None,
) -> dict[str, Any]:
    selected = rows if rows is not None else _rows()
    return {
        "source_identity": {
            "code_revision": "deadbeef" * 8,
            "source_clean": True,
            "source_digest": "0" * 64,
        },
        "required_ids": required
        if required is not None
        else [str(row["requirement_id"]) for row in selected],
        "rows": selected,
    }


def _document_rows(document: dict[str, object]) -> list[dict[str, object]]:
    rows = document.get("rows")
    assert isinstance(rows, list)
    assert all(isinstance(row, dict) for row in rows)
    return cast(list[dict[str, object]], rows)


def test_complete_roster_round_trips_as_passed(tmp_path: Path) -> None:
    source, rows, required = load_receipt_roster(_roster())
    matrix = evaluate_qualification(
        source_identity=source, rows=rows, required_ids=required
    )
    assert matrix.status is OpenEndedQualificationStatus.PASSED
    path = write_qualification(tmp_path, matrix)
    document = read_qualification(tmp_path)
    assert document["status"] == "passed"
    assert document["source_identity"] == source
    assert len(_document_rows(document)) == len(_CATEGORIES)
    assert path.read_bytes() == path.read_bytes()


def test_missing_required_row_blocks_and_is_retained(tmp_path: Path) -> None:
    source, rows, required = load_receipt_roster(
        _roster(
            required=[
                *(f"{category}:primary" for category in _CATEGORIES),
                "case:missing",
            ]
        )
    )
    matrix = evaluate_qualification(
        source_identity=source, rows=rows, required_ids=required
    )
    assert matrix.status is OpenEndedQualificationStatus.BLOCKED
    write_qualification(tmp_path, matrix)
    document = read_qualification(tmp_path)
    missing = [
        row
        for row in _document_rows(document)
        if row["reason_code"] == "required_row_missing"
    ]
    assert missing and missing[0]["status"] == "unexecuted"


def test_unexecuted_required_row_blocks(tmp_path: Path) -> None:
    rows = _rows()
    rows[0] = {
        "requirement_id": "case:primary",
        "category": "case",
        "status": "unexecuted",
        "evidence_ref": None,
        "reason_code": "not_run",
    }
    source, parsed, required = load_receipt_roster(_roster(rows=rows))
    matrix = evaluate_qualification(
        source_identity=source, rows=parsed, required_ids=required
    )
    assert matrix.status is OpenEndedQualificationStatus.BLOCKED
    write_qualification(tmp_path, matrix)
    assert read_qualification(tmp_path)["status"] == "blocked"


def test_diagnostic_row_keeps_matrix_diagnostic(tmp_path: Path) -> None:
    rows = _rows()
    rows[0]["status"] = "diagnostic"
    source, parsed, required = load_receipt_roster(
        _roster(rows=rows, required=[f"{category}:primary" for category in _CATEGORIES])
    )
    matrix = evaluate_qualification(
        source_identity=source, rows=parsed, required_ids=required
    )
    assert matrix.status is OpenEndedQualificationStatus.DIAGNOSTIC
    write_qualification(tmp_path, matrix)
    assert read_qualification(tmp_path)["status"] == "diagnostic"


def test_no_clobber_rejects_mutated_category(tmp_path: Path) -> None:
    source, parsed, required = load_receipt_roster(_roster())
    matrix = evaluate_qualification(
        source_identity=source, rows=parsed, required_ids=required
    )
    write_qualification(tmp_path, matrix)
    path = tmp_path / "qualification.json"
    document = json.loads(path.read_text())
    document["status"] = "passed-with-edit"
    path.write_text(json.dumps(document, sort_keys=True) + "\n")
    with pytest.raises(QualificationError, match="qualification_overwrite"):
        write_qualification(tmp_path, matrix)


def test_receipt_roster_rejects_category_outside_the_closed_set() -> None:
    roster = _roster()
    roster["rows"][0]["category"] = "invented"
    with pytest.raises(QualificationError, match="invalid_category"):
        load_receipt_roster(roster)


def test_release_roster_is_read_from_the_caller_root() -> None:
    root = os.environ.get("PALIMPSEST_V4_BENCHMARK_ROOT")
    receipts = os.environ.get("PALIMPSEST_V4_BENCHMARK_RECEIPTS")
    if not root or not receipts:
        pytest.skip("set PALIMPSEST_V4_BENCHMARK_ROOT and RECEIPTS for release")
    payload = json.loads(Path(receipts).read_text(encoding="utf-8"))
    source, rows, required = load_receipt_roster(payload)
    for row in rows:
        if row.evidence_ref is None:
            continue
        evidence = Path(row.evidence_ref)
        assert evidence.is_file(), row.evidence_ref
        if evidence.name == "receipt.json":
            identity = json.loads(evidence.read_text(encoding="utf-8")).get(
                "source_identity", {}
            )
            assert identity.get("code_revision") == source.get("code_revision")
            assert identity.get("source_digest") == source.get("source_digest")
    matrix = evaluate_qualification(
        source_identity=source, rows=rows, required_ids=required
    )
    target = Path(root) / "qualification"
    write_qualification(target, matrix)
    document = read_qualification(target)
    assert document["status"] == matrix.status.value
    if document["status"] != "passed":
        pytest.fail(
            "qualification_blocked:"
            + ",".join(
                sorted(
                    str(row["requirement_id"])
                    for row in _document_rows(document)
                    if row["status"] in {"failed", "blocked", "unexecuted"}
                )
            )[:400]
        )


def test_row_categories_are_closed() -> None:
    with pytest.raises(QualificationError, match="invalid_category"):
        QualificationRow(
            requirement_id="case:primary",
            category="invented",
            status=OpenEndedQualificationStatus.PASSED,
            evidence_ref=None,
        )
