"""Import and pin gates for detached organization lineage (V4-44)."""

from __future__ import annotations

import ast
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
    V4CapabilityFlags,
)
from simulation.v4_architecture import (
    V4_CAPABILITY_FLAGS,
    validate_v4_contexts,
)
from world._rules import COMMAND_RULE_MATRIX

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"

_HISTORY = "organization_history"
_CAPTURE = "experiments.organization_lineage_capture"
_PUBLICATION = "experiments.organization_lineage_publication"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
    return modules


def test_organization_lineage_remains_detached_and_flagless() -> None:
    validate_v4_contexts()
    flags = V4CapabilityFlags(organizations=True)
    assert "organization_lineage" not in flags.owned_enabled_names()
    assert "civilization_collapsed" not in flags.owned_enabled_names()


def test_history_builder_has_no_live_path_imports() -> None:
    path = SRC / "analysis" / f"{_HISTORY}.py"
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


def test_simulation_lineage_dto_imports_no_analysis() -> None:
    for name in (
        "organization_lineage_evidence",
        "organization_lineage_models",
        "organization_lineage_codec",
        "organization_lineage_query",
        "organization_lineage_ports",
    ):
        path = SRC / "simulation" / f"{name}.py"
        assert path.is_file(), path
        for module in _imports(path):
            root = module.split(".", 1)[0]
            assert root not in {
                "analysis",
                "experiments",
                "api",
                "observer",
                "llm",
            }, (path, module)


def test_api_never_imports_lineage_analysis() -> None:
    for path in (SRC / "api").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "analysis.organization_history" not in text, path
        assert _CAPTURE not in text, path
        assert "run_with_organization_lineage_capture" not in text, path


def test_only_trusted_experiments_import_lineage_capture() -> None:
    allowed = {
        SRC / "experiments" / "organization_lineage_capture.py",
        SRC / "experiments" / "organization_lineage_publication.py",
        SRC / "experiments" / "open_ended_benchmark_execution.py",
        SRC / "experiments" / "__init__.py",
    }
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if (
            _CAPTURE not in text
            and "organization_lineage_capture" not in text
            and "run_with_organization_lineage_capture" not in text
        ):
            continue
        if path in allowed:
            continue
        if "tests" in path.parts:
            continue
        if path.is_relative_to(SRC / "experiments"):
            assert path in allowed, path
            continue
        raise AssertionError(
            f"unexpected organization-lineage capture import in {path}"
        )


def test_no_live_path_imports_lineage_history_or_capture() -> None:
    for package in ("world", "agents", "observer", "api", "simulation"):
        package_root = SRC / package
        if not package_root.exists():
            continue
        for path in package_root.rglob("*.py"):
            if package == "agents" and path.name == (
                "organization_lineage_communication.py"
            ):
                continue
            if package == "simulation" and path.name in {
                "organization_lineage_evidence.py",
                "runner.py",
            }:
                continue
            text = path.read_text(encoding="utf-8")
            assert f"analysis.{_HISTORY}" not in text, path
            assert _CAPTURE not in text, path
            assert "run_with_organization_lineage_capture" not in text, path
            assert _PUBLICATION not in text, path


def test_simulation_exposes_only_inspect_export_for_lineage() -> None:
    runner_path = SRC / "simulation" / "runner.py"
    text = runner_path.read_text(encoding="utf-8")
    assert "export_organization_lineage_boundary" in text
    assert "build_organization_lineage_snapshot" not in text
    assert "run_with_organization_lineage_capture" not in text


def test_speech_codec_may_use_ordinary_cognition_imports() -> None:
    path = SRC / "agents" / "cognition" / "organization_lineage_communication.py"
    modules = _imports(path)
    assert "agents.cognition.organization_concepts" in modules
    assert "world.communications" in modules
    for module in modules:
        assert not module.startswith("analysis."), module
        assert not module.startswith("experiments."), module


def test_baseline_pins_unchanged_for_organization_lineage() -> None:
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
