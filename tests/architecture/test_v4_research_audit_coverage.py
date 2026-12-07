"""V4 research-audit launch coverage and unchanged-pin checks."""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
from typing import Any, cast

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


@pytest.mark.parametrize(
    ("module_name", "function_name"),
    (
        (
            "research_runner.observer_culture_knowledge_composition",
            "run_and_publish_observer_culture_knowledge",
        ),
        (
            "research_runner.observer_comparison_composition",
            "run_and_publish_observer_comparison",
        ),
        (
            "research_runner.observer_institutions_composition",
            "publish_observer_institutions",
        ),
        (
            "research_runner.civilization_composition",
            "finalize_civilization_capture",
        ),
        (
            "experiments.path_dependence_runner",
            "PathDependenceBatchRunner",
        ),
        (
            "research_runner.civilization_benchmark_composition",
            "execute_selection",
        ),
    ),
)
def test_public_producer_paths_expose_optional_audit_writer(
    module_name: str, function_name: str
) -> None:
    module = importlib.import_module(module_name)
    target = getattr(module, function_name)
    if inspect.isclass(target):
        target = cast(Any, target).run
    parameter = inspect.signature(target).parameters["audit_writer"]
    assert parameter.default is None
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY


def test_fixed_v3_benchmark_fixtures_remain_out_of_v4_scope() -> None:
    from experiments.civilization_benchmark_visual import build_v3_visual_benchmark

    config = build_v3_visual_benchmark(seed=23).config
    registry = V4ResearchAuditRegistry()
    assert not registry.requires_audit(
        "v3-generational-civilization-benchmark", config
    )
