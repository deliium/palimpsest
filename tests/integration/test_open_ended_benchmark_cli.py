"""Integration tests for the V4-67 open-ended benchmark CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_CASES = ("organization-growth", "organization-decision")


def _run_cli(
    root: Path, *args: str, smoke: bool = True
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if smoke:
        env["PALIMPSEST_OPEN_ENDED_BENCHMARK_SMOKE"] = "1"
    command = [
        sys.executable,
        "-m",
        "research_runner.cli",
        "open-ended-benchmark",
        *args,
    ]
    return subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[2],
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=180,
    )


def _run(
    root: Path, source_revision: str = "test-revision"
) -> subprocess.CompletedProcess[str]:
    args = [
        "run",
        "--root",
        str(root),
        "--profile",
        "mechanism",
        "--source-revision",
        source_revision,
        "--source-clean",
        "--seed",
        "23",
    ]
    for case_id in _CASES:
        args.extend(("--case", case_id))
    return _run_cli(root, *args)


def _cell_payloads(root: Path) -> dict[str, bytes]:
    cells = root / "cells"
    return {path.name: path.read_bytes() for path in sorted(cells.glob("*.json"))}


def test_run_resume_verify_compare_and_twin(tmp_path: Path) -> None:
    first = tmp_path / "first"
    run = _run(first)
    assert run.returncode == 0, run.stderr
    assert (first / "manifest.json").is_file()
    cells = _cell_payloads(first)
    assert len(cells) == 2
    manifest = json.loads((first / "manifest.json").read_text())
    assert manifest["diagnostic"] is True
    assert manifest["selective"] is True
    assert len(manifest["assignments"]) == 2

    inspect = _run_cli(first, "inspect", "--root", str(first))
    assert inspect.returncode == 0
    assert "cells=2" in inspect.stdout

    attempts_before = {
        path.parent.name: len(list(path.parent.glob("*.json")))
        for path in (first / "attempts").glob("*/")
    }
    resume = _run_cli(first, "resume", "--root", str(first))
    assert resume.returncode == 0
    attempts_after = {
        path.parent.name: len(list(path.parent.glob("*.json")))
        for path in (first / "attempts").glob("*/")
    }
    assert attempts_after == attempts_before

    verify = _run_cli(first, "verify", "--root", str(first))
    assert verify.returncode == 0
    # Completeness is relative to the frozen selective manifest, not the full
    # profile roster; a finished smoke selection with complete evidence passes.
    assert "complete=True" in verify.stdout
    strict = _run_cli(first, "verify", "--root", str(first), "--require-complete")
    assert strict.returncode == 0

    compare = _run_cli(first, "compare", "--root", str(first))
    assert compare.returncode == 0
    assert "contrast_id=" in compare.stdout

    second = tmp_path / "second"
    twin = _run(second)
    assert twin.returncode == 0, twin.stderr
    assert _cell_payloads(second) == cells


def test_source_attestation_and_tamper_rejection(tmp_path: Path) -> None:
    ambiguous = _run_cli(
        tmp_path / "ambiguous",
        "run",
        "--root",
        str(tmp_path / "ambiguous"),
        "--profile",
        "mechanism",
        "--source-revision",
        "test-revision",
        "--source-clean",
        "--source-artifact-digest",
        "a" * 64,
    )
    assert ambiguous.returncode == 2
    assert "source_assertion_ambiguous" in ambiguous.stderr

    missing = _run_cli(
        tmp_path / "missing",
        "run",
        "--root",
        str(tmp_path / "missing"),
        "--profile",
        "mechanism",
        "--source-revision",
        "test-revision",
    )
    assert missing.returncode == 2
    assert "clean_source_assertion_required" in missing.stderr

    root = tmp_path / "tampered"
    assert _run(root).returncode == 0
    cell = next((root / "cells").glob("*.json"))
    document = json.loads(cell.read_text())
    document["terminal_digest"] = "b" * 64
    cell.write_text(json.dumps(document))
    verify = _run_cli(root, "verify", "--root", str(root))
    assert verify.returncode == 1
    assert "artifact_hash_mismatch" in verify.stderr
