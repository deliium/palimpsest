# mypy: ignore-errors
"""Import, pin, and no-feedback gates for V4-46 religion-like systems."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from analysis.specifications import METRIC_FAMILY_COUNT
from experiments import BENCHMARK_SCENARIO_COUNT
from observer.version import SEMANTIC_EVENT_TYPES
from simulation.persistence import (
    ACCEPTED_EVENT_SCHEMA_VERSIONS,
    ACCEPTED_PERSISTENCE_CODEC_VERSIONS,
)
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION,
    RUNNER_SCHEMA_VERSION_V63,
    SUPPORTED_RUNNER_SCHEMA_VERSIONS,
)
from simulation.v4_architecture import V4_CAPABILITY_FLAGS
from world._rules import COMMAND_RULE_MATRIX

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"

_ANALYSIS = ("religion_like_systems", "religion_like_lineage")
_EVIDENCE = "religion_like_evidence"
_CAPTURE = "experiments.religion_like_systems_capture"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
    return modules


def test_analysis_modules_are_detached_from_live_paths() -> None:
    for name in _ANALYSIS:
        path = SRC / "analysis" / f"{name}.py"
        assert path.is_file(), path
        for module in _imports(path):
            root = module.split(".", 1)[0]
            assert root not in {
                "agents",
                "api",
                "experiments",
                "observer",
                "persistence",
                "infrastructure",
                "llm",
            }, (path, module)
            assert not module.startswith("world._"), (path, module)
            assert module not in {
                "simulation.runner",
                "simulation.engine",
                "simulation.agent_runtime",
            }, (path, module)


def test_simulation_evidence_imports_no_analysis_or_experiments() -> None:
    path = SRC / "simulation" / f"{_EVIDENCE}.py"
    assert path.is_file()
    for module in _imports(path):
        root = module.split(".", 1)[0]
        assert root not in {"analysis", "experiments", "api", "observer", "llm"}, (
            path,
            module,
        )


def test_simulation_runner_does_not_import_report_or_capture() -> None:
    path = SRC / "simulation" / "runner.py"
    text = path.read_text(encoding="utf-8")
    for token in (
        "build_religion_like_systems_report",
        "analysis.religion_like_systems",
        _CAPTURE,
        "run_with_religion_like_systems_capture",
    ):
        assert token not in text, (path, token)
    assert "export_religion_like_boundary" in text


def test_only_trusted_experiments_import_capture() -> None:
    allowed = {
        SRC / "experiments" / "religion_like_systems_capture.py",
        SRC / "experiments" / "__init__.py",
        SRC / "experiments" / "observer_culture_knowledge_capture.py",
        SRC / "experiments" / "research_report_publication.py",
    }
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if (
            _CAPTURE not in text
            and "religion_like_systems_capture" not in text
            and "run_with_religion_like_systems_capture" not in text
        ):
            continue
        if path in allowed:
            continue
        if path.is_relative_to(SRC / "experiments"):
            assert path in allowed, path
            continue
        raise AssertionError(f"unexpected religion-like capture import in {path}")


def test_no_live_package_imports_report_or_capture() -> None:
    for package in (
        "world",
        "agents",
        "observer",
        "api",
        "simulation",
        "persistence",
        "llm",
        "infrastructure",
        "research_runner",
    ):
        package_root = SRC / package
        if not package_root.exists():
            continue
        for path in package_root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for suffix in _ANALYSIS:
                assert f"analysis.{suffix}" not in text, (path, suffix)
            assert _CAPTURE not in text, path
            assert "run_with_religion_like_systems_capture" not in text, path


def test_no_religion_domain_type_or_behavior_controller() -> None:
    pattern = re.compile(r"^class Religion\b\s*[(:]", re.MULTILINE)
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert pattern.search(text) is None, path
        assert "ReligionController" not in text, path


def test_baseline_pins_unchanged_for_religion_like_systems() -> None:
    assert len(COMMAND_RULE_MATRIX) == 45
    assert len(SEMANTIC_EVENT_TYPES) == 73
    assert METRIC_FAMILY_COUNT == 275
    assert len(V4_CAPABILITY_FLAGS) == 12
    assert RUNNER_SCHEMA_VERSION == "runner-config-v4"
    assert RUNNER_SCHEMA_VERSION_V63 in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert max(ACCEPTED_EVENT_SCHEMA_VERSIONS) == 29
    assert 26 in ACCEPTED_EVENT_SCHEMA_VERSIONS
    assert "v24" in ACCEPTED_PERSISTENCE_CODEC_VERSIONS
    assert BENCHMARK_SCENARIO_COUNT == 16
    assert sorted((ROOT / "alembic" / "versions").glob("0019_*.py")) == []
