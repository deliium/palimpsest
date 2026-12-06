# mypy: ignore-errors
"""Offline research-audit verification tests."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from persistence.research_audit_filesystem import FilesystemResearchAuditStore
from research_runner.research_audit_cli import _cmd_inspect, _cmd_verify, verify_summary
from research_runner.research_audit_composition import create_research_audit_writer
from simulation.research_audit import ResearchAuditFinality, ResearchAuditOutcome
from tests.unit.test_research_audit_launch import _assignment, _result

pytestmark = pytest.mark.unit


def _sealed(tmp_path: Path) -> tuple[FilesystemResearchAuditStore, object]:
    from research_runner.research_audit_build import resolve_research_build_identity

    build = resolve_research_build_identity(
        environment={
            "PALIMPSEST_RESEARCH_BUILD_DIGEST": "f" * 64,
            "PALIMPSEST_RESEARCH_SOURCE_STATE": "clean",
        }
    )
    writer = create_research_audit_writer(tmp_path / "audit", build=build)
    assignment = _assignment()
    start = writer.begin(assignment)
    writer.finish(
        start,
        outcome=ResearchAuditOutcome.COMPLETED,
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=_result(),
    )
    store = FilesystemResearchAuditStore(tmp_path / "audit")
    return store, start


def _args(root: Path, run_id: str) -> argparse.Namespace:
    return argparse.Namespace(
        root=str(root),
        run_id=run_id,
        workflow_kind=None,
        experiment_id=None,
        execution_id=None,
        report_digest=None,
    )


def test_verified_audit_is_eligible_for_exact_reproduction(tmp_path: Path) -> None:
    store, start = _sealed(tmp_path)
    row = store.read_for_run(start.run_id, start.unit_key)
    assert row is not None
    result = verify_summary(store, row)
    assert result["integrity"] == "verified"
    assert result["exact_reproduction"] == "eligible"
    assert result["objective_replay"] == "unavailable"


def test_cli_verify_and_inspect_return_success(tmp_path: Path) -> None:
    _store, start = _sealed(tmp_path)
    assert _cmd_verify(_args(tmp_path / "audit", start.run_id)) == 0
    assert _cmd_inspect(_args(tmp_path / "audit", start.run_id)) == 0


def test_missing_identity_returns_error(tmp_path: Path) -> None:
    assert _cmd_verify(_args(tmp_path / "missing", "run-missing")) == 2


def test_tampered_record_is_invalid(tmp_path: Path) -> None:
    store, start = _sealed(tmp_path)
    row = store.read_for_run(start.run_id, start.unit_key)
    assert row is not None
    path = store._record_path(row.start_digest)
    payload = path.read_bytes()
    path.write_bytes(
        payload.replace(b"infrastructure_networks@1", b"infrastructure_networks@9")
    )
    result = verify_summary(store, row)
    assert result["integrity"] == "invalid"


def test_incomplete_attempts_are_unproven(tmp_path: Path) -> None:
    writer = create_research_audit_writer(tmp_path / "audit")
    assignment = _assignment()
    start = writer.begin(assignment)
    store = FilesystemResearchAuditStore(tmp_path / "audit")
    row = store.read_for_run(start.run_id, start.unit_key)
    assert row is not None
    result = verify_summary(store, row)
    assert result["integrity"] == "verified"
    assert result["exact_reproduction"] == "unproven"


def test_workflow_selection_by_execution(tmp_path: Path) -> None:
    _store, _start = _sealed(tmp_path)
    args = argparse.Namespace(
        root=str(tmp_path / "audit"),
        run_id=None,
        workflow_kind="experiment",
        experiment_id="infrastructure_networks@1",
        execution_id="infrastructure_networks@1/treatment/s0/r0",
        report_digest=None,
    )
    assert _cmd_verify(args) == 0
