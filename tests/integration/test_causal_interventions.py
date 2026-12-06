"""Production CLI qualification for V4-65 causal interventions."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest

from world.artifacts import marks_sha256

pytestmark = pytest.mark.integration

_MARKS = ("causal_record_alpha", "causal_record_beta", "causal_record_gamma")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["uv", "run", "palimpsest-matrix", "causal-interventions", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=900,
    )


def _payload() -> dict[str, object]:
    return {
        "schema": "causal-intervention-spec-v1",
        "preset_id": "record-change@1",
        "seeds": [23, 47],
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


def _stdout_json(completed: subprocess.CompletedProcess[str]) -> dict[str, object]:
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    assert lines, completed.stderr
    return cast(dict[str, object], json.loads(lines[-1]))


def test_cli_run_inspect_verify_compare_and_deterministic_twin(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(_payload()))
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    run = _run(
        "run",
        "--spec",
        str(spec),
        "--artifact-root",
        str(first_root),
        "--code-revision",
        "abcdef0",
    )
    assert run.returncode == 0, run.stderr
    summary = _stdout_json(run)
    ensemble_id = str(summary["ensemble_digest"])
    assert summary["status_counts"] == {"completed": 4}

    inspect = _run(
        "inspect",
        "--artifact-root",
        str(first_root),
        "--ensemble-id",
        ensemble_id,
    )
    assert inspect.returncode == 0, inspect.stderr
    inspected = _stdout_json(inspect)
    assert inspected["missing_assignment_ids"] == []
    assert len(cast(list[Any], inspected["terminal_assignments"])) == 4

    verify = _run(
        "verify",
        "--artifact-root",
        str(first_root),
        "--ensemble-id",
        ensemble_id,
    )
    assert verify.returncode == 0, verify.stderr
    assert _stdout_json(verify)["status"] == "verified"

    compare = _run(
        "compare",
        "--artifact-root",
        str(first_root),
        "--ensemble-id",
        ensemble_id,
    )
    assert compare.returncode == 0, compare.stderr
    compared = _stdout_json(compare)
    contrast = cast(list[dict[str, Any]], compared["contrasts"])[0]
    assert contrast["retained_seeds"] == 2

    twin = _run(
        "run",
        "--spec",
        str(spec),
        "--artifact-root",
        str(second_root),
        "--code-revision",
        "abcdef0",
    )
    assert twin.returncode == 0, twin.stderr
    assert _stdout_json(twin)["report_digest"] == summary["report_digest"]


def test_cli_verify_rejects_rehashed_scalar_tamper(tmp_path: Path) -> None:
    spec = tmp_path / "spec.json"
    payload = _payload()
    payload["seeds"] = [23]
    spec.write_text(json.dumps(payload))
    root = tmp_path / "artifacts"
    run = _run(
        "run",
        "--spec",
        str(spec),
        "--artifact-root",
        str(root),
        "--code-revision",
        "abcdef0",
    )
    assert run.returncode == 0, run.stderr
    ensemble_id = str(_stdout_json(run)["ensemble_digest"])
    completion = next(
        (root / ensemble_id / "branches").glob("*/completion.json")
    )
    document = json.loads(completion.read_text())
    document["endpoint"]["value"] = 42.0
    completion.write_text(json.dumps(document))
    verify = _run(
        "verify",
        "--artifact-root",
        str(root),
        "--ensemble-id",
        ensemble_id,
    )
    assert verify.returncode == 1
