# mypy: ignore-errors
"""Detached grouped-report audit binding tests."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from experiments.research_audit_registry import (
    V4ResearchAuditRegistry,
    build_detached_research_audit_start,
)
from persistence.research_audit_filesystem import FilesystemResearchAuditStore
from research_runner.research_audit_build import resolve_research_build_identity
from research_runner.research_audit_composition import create_research_audit_writer
from simulation.research_audit import (
    ResearchAuditUnitState,
    ResearchAuditWorkflowKind,
    decode_research_audit_report,
)

pytestmark = pytest.mark.unit


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def test_registry_keeps_grouped_experiment_ids_explicit() -> None:
    registry = V4ResearchAuditRegistry()
    assert registry.unsupported_experiment_ids() == frozenset()
    assert "model_routing@1" in registry._adapters[0].experiment_ids


def test_detached_start_declares_unknown_provenance() -> None:
    build = resolve_research_build_identity(environment={})
    start = build_detached_research_audit_start(
        run_id="study:" + "a" * 48,
        experiment_id="statistical_experiments@1",
        native_execution_id="b" * 64,
        unit_id="report",
        workflow_kind=ResearchAuditWorkflowKind.STATISTICAL,
        build=build,
    )
    assert start.world.runner_config_digest.value is None
    assert start.model_prompt.provider.value is None
    assert start.science_input_digest.value is None
    assert start.unit_key == (
        "statistical",
        "statistical_experiments@1",
        "b" * 64,
        "report",
    )


def test_report_binds_native_dataset_and_report_bytes(tmp_path: Path) -> None:
    writer = create_research_audit_writer(tmp_path / "audit")
    start = writer.begin_detached(
        run_id="causal:" + "c" * 48,
        experiment_id="causal_interventions@1",
        native_execution_id="d" * 64,
        unit_id="report",
        workflow_kind=ResearchAuditWorkflowKind.CAUSAL_INTERVENTION,
        fixture_id="causal-study",
    )
    dataset = b'{"ledger":"frozen"}'
    report_bytes = b'{"report":"verified"}'
    dataset_digest = _sha(dataset)
    report_digest = _sha(report_bytes)
    writer.publish_report(
        start,
        native_input_digest="d" * 64,
        native_terminal_digest=report_digest,
        dataset_schema="causal-report-v1",
        dataset_digest=dataset_digest,
        dataset_payload=dataset,
        report_digest=report_digest,
        report_payload=report_bytes,
        method_id="causal-interventions",
        method_version="1",
        coverage="complete",
    )
    store = FilesystemResearchAuditStore(tmp_path / "audit")
    summary = store.read_for_run(start.run_id, start.unit_key)
    assert summary is not None
    assert summary.unit_state is ResearchAuditUnitState.PLANNED
    assert summary.latest_report_digest is not None
    report = decode_research_audit_report(
        store._read_record(summary.latest_report_digest)
    )
    assert report.native_input_digest == "d" * 64
    assert report.native_terminal_digest == report_digest
    assert report.analysis.method_id.value == "causal-interventions"
    assert report.analysis.coverage.value == "complete"
    assert report.analysis.report_digest.value == report_digest
    assert store.read_native_artifact(dataset_digest) == dataset
    assert store.read_native_artifact(report_digest) == report_bytes


def test_report_rejects_wrong_native_digest_shape(tmp_path: Path) -> None:
    build = resolve_research_build_identity(environment={})
    start = build_detached_research_audit_start(
        run_id="study:" + "a" * 48,
        experiment_id="statistical_experiments@1",
        native_execution_id="b" * 64,
        unit_id="report",
        workflow_kind=ResearchAuditWorkflowKind.STATISTICAL,
        build=build,
    )
    writer = create_research_audit_writer(tmp_path / "audit")
    with pytest.raises(ValueError):
        writer.publish_report(
            start,
            native_input_digest="not-a-digest",
            native_terminal_digest="also-not",
            dataset_schema="x",
            dataset_digest="0" * 64,
            dataset_payload=b"x",
            report_digest="0" * 64,
            report_payload=b"x",
            method_id="m",
            method_version="1",
            coverage="complete",
        )
