"""V4 research-audit launch coverage and unchanged-pin checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.research_audit_registry import (
    V4_EXPERIMENT_IDS,
    V4ResearchAuditRegistry,
)
from simulation.runner_models import (
    RESULT_SCHEMA_VERSION,
    RUNNER_SCHEMA_VERSION,
    SUPPORTED_RESULT_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_SCHEMA_VERSIONS,
)

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


def test_every_declared_v4_catalog_workflow_has_an_adapter() -> None:
    registry = V4ResearchAuditRegistry()
    assert "infrastructure_networks@1" in V4_EXPERIMENT_IDS
    assert "model_routing@1" in V4_EXPERIMENT_IDS
    assert registry.unsupported_experiment_ids() == frozenset()


def test_catalog_and_matrix_import_the_audit_registry_boundary() -> None:
    for relative in (
        "experiments/coordinator.py",
        "experiments/matrix_runner.py",
        "research_runner/cli.py",
    ):
        text = (SRC / relative).read_text(encoding="utf-8")
        assert "audit" in text.lower()


def test_default_writers_and_versions_are_unchanged() -> None:
    assert RUNNER_SCHEMA_VERSION == "runner-config-v4"
    assert RESULT_SCHEMA_VERSION == "runner-result-v2"
    assert "runner-config-v63" in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert "runner-result-v3" in SUPPORTED_RESULT_SCHEMA_VERSIONS
