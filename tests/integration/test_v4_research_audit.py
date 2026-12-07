# mypy: ignore-errors
"""Integration: real statistical study through the V4 research audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from persistence.research_audit_filesystem import FilesystemResearchAuditStore
from research_runner.cli import main
from research_runner.research_audit_cli import verify_summary
from simulation.research_audit import ResearchAuditUnitState
from world.artifacts import marks_sha256

pytestmark = pytest.mark.integration

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _run(capsys, args: list[str]) -> tuple[int, dict[str, object] | None]:
    code = main(args)
    output = capsys.readouterr().out.strip()
    document = json.loads(output) if output else None
    return code, document


def test_statistical_study_produces_verifiable_audit(capsys, tmp_path: Path) -> None:
    spec = tmp_path / "study.json"
    spec.write_text(
        json.dumps(
            {
                "schema": "statistical-study-spec-v1",
                "preset_id": "ecology-withdrawal-allowance@1",
                "seeds": [23, 47],
                "levels": ["10"],
                "confidence": 0.95,
                "exclusions": [],
            }
        ),
        encoding="utf-8",
    )
    root = tmp_path / "study"
    code, run_document = _run(
        capsys,
        [
            "statistical",
            "run",
            "--spec",
            str(spec),
            "--root",
            str(root),
            "--code-revision",
            "abcdef0",
        ],
    )
    assert code == 0
    assert run_document is not None
    assert run_document["status"] == "ok"

    code, report_document = _run(
        capsys,
        [
            "statistical",
            "report",
            "--root",
            str(root),
            "--code-revision",
            "abcdef0",
        ],
    )
    assert code == 0
    assert report_document is not None

    store = FilesystemResearchAuditStore(root / "audit")
    experiments = store.list_experiments()
    assert "ecology-withdrawal-allowance@1" in experiments
    assert "statistical_experiments@1" in experiments
    report_rows = store.read_experiment("statistical_experiments@1")
    assert any(row.latest_report_digest is not None for row in report_rows)

    completed = None
    for row in store.read_experiment("ecology-withdrawal-allowance@1"):
        if row.unit_state is ResearchAuditUnitState.COMPLETED:
            completed = row
            break
    assert completed is not None
    verification = verify_summary(store, completed)
    assert verification["integrity"] == "verified"

    code, verify_document = _run(
        capsys,
        [
            "research-audit",
            "verify",
            str(root / "audit"),
            "--workflow-kind",
            "experiment",
            "--experiment-id",
            "ecology-withdrawal-allowance@1",
            "--execution-id",
            completed.native_execution_id,
        ],
    )
    assert code == 0
    assert verify_document is not None
    assert verify_document["status"] == "ok"
    assert verify_document["results"][0]["integrity"] == "verified"

    report_row = next(
        row for row in report_rows if row.latest_report_digest is not None
    )
    report_verification = verify_summary(store, report_row)
    assert report_verification["integrity"] == "verified"
    assert report_verification["exact_reproduction"] == "unproven"


def test_causal_ensemble_report_produces_verifiable_audit(
    capsys, tmp_path: Path
) -> None:
    spec = tmp_path / "causal.json"
    spec.write_text(
        json.dumps(
            {
                "schema": "causal-intervention-spec-v1",
                "preset_id": "record-change@1",
                "seeds": [23],
                "arms": [
                    {"arm_id": "control", "label_code": "CONTROL", "payload": None},
                    {
                        "arm_id": "change",
                        "label_code": "CHANGE",
                        "payload": {
                            "kind": "replace_record_marks",
                            "artifact_id": "record-source",
                            "expected_marks_sha256": marks_sha256(_MARKS),
                            "replacement_marks": ["causal_alt_one"],
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    root = tmp_path / "causal"
    code, run_document = _run(
        capsys,
        [
            "causal-interventions",
            "run",
            "--spec",
            str(spec),
            "--artifact-root",
            str(root),
            "--code-revision",
            "abcdef0",
        ],
    )
    assert code == 0
    assert run_document is not None
    ensemble_id = str(run_document["ensemble_digest"])
    code, compare_document = _run(
        capsys,
        [
            "causal-interventions",
            "compare",
            "--artifact-root",
            str(root),
            "--ensemble-id",
            ensemble_id,
        ],
    )
    assert code == 0
    assert compare_document is not None
    store = FilesystemResearchAuditStore(root / "audit")
    assert "causal_interventions@1" in store.list_experiments()
    report_row = next(
        row
        for row in store.read_experiment("causal_interventions@1")
        if row.latest_report_digest is not None
    )
    verification = verify_summary(store, report_row)
    assert verification["integrity"] == "verified"
    assert verification["endpoint_verification"] == "verified"
