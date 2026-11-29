# mypy: ignore-errors
"""Import, pin, and authority gates for V4-47 civilization analytics."""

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
)
from simulation.v4_architecture import V4_CAPABILITY_FLAGS
from world._rules import COMMAND_RULE_MATRIX

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"

_ANALYSIS = (
    "civilization_history_evidence",
    "civilization_candidates",
    "civilization_transitions",
)
_SIMULATION = (
    "civilization_analytics_models",
    "civilization_analytics_codec",
    "civilization_analytics_ports",
)
_CAPTURE = "experiments.civilization_analytics_capture"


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


def test_neutral_simulation_dto_imports_no_analysis_or_producer() -> None:
    for name in _SIMULATION:
        path = SRC / "simulation" / f"{name}.py"
        assert path.is_file(), path
        for module in _imports(path):
            assert not module.startswith("analysis."), (path, module)
            assert not module.startswith("experiments."), (path, module)
            assert not module.startswith("persistence."), (path, module)
            assert not module.startswith("api."), (path, module)
            assert not module.startswith("observer."), (path, module)


def test_api_reads_never_import_analysis_or_persistence() -> None:
    for name in (
        "api/routes/civilization_analytics.py",
        "api/civilization_analytics_cursor.py",
        "api/civilization_analytics_schemas.py",
    ):
        path = SRC / name
        assert path.is_file(), path
        for module in _imports(path):
            assert not module.startswith("analysis."), (path, module)
            assert not module.startswith("persistence."), (path, module)
            assert not module.startswith("experiments."), (path, module)


def test_persistence_store_never_imports_analysis_or_api() -> None:
    path = SRC / "persistence" / "civilization_analytics_filesystem.py"
    assert path.is_file(), path
    for module in _imports(path):
        assert not module.startswith("analysis."), (path, module)
        assert not module.startswith("api."), (path, module)
        assert not module.startswith("experiments."), (path, module)


def test_router_is_get_only() -> None:
    from api.routes.civilization_analytics import router

    for route in router.routes:
        methods = getattr(route, "methods", set())
        assert methods == {"GET"}, (route.path, methods)


def test_no_civilization_identity_in_authoritative_or_cognitive_paths() -> None:
    forbidden = (
        SRC / "world",
        SRC / "agents",
        SRC / "memory",
        SRC / "observer",
        SRC / "llm",
    )
    for root in forbidden:
        for path in root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "civ-" not in text, path
    for name in (
        "engine.py",
        "runner.py",
        "agent_runtime.py",
        "runner_models.py",
    ):
        path = SRC / "simulation" / name
        text = path.read_text(encoding="utf-8")
        assert "civ-" not in text, path
        assert "civilization_analytics" not in text, path


def test_capture_never_imports_engine_or_world_private() -> None:
    path = SRC / "experiments" / "civilization_analytics_capture.py"
    for module in _imports(path):
        assert module not in {
            "simulation.engine",
            "simulation.agent_runtime",
        }, (path, module)
        assert not module.startswith("world._"), (path, module)
        assert not module.startswith("api."), (path, module)
        assert not module.startswith("persistence."), (path, module)


def test_baseline_pins_unchanged_for_civilization_analytics() -> None:
    assert len(COMMAND_RULE_MATRIX) == 45
    assert len(SEMANTIC_EVENT_TYPES) == 73
    assert METRIC_FAMILY_COUNT == 275
    assert len(V4_CAPABILITY_FLAGS) == 12
    assert RUNNER_SCHEMA_VERSION == "runner-config-v4"
    assert RUNNER_SCHEMA_VERSION_V63 in SUPPORTED_RUNNER_SCHEMA_VERSIONS
    assert max(ACCEPTED_EVENT_SCHEMA_VERSIONS) == 29
    assert "v24" in ACCEPTED_PERSISTENCE_CODEC_VERSIONS
    assert BENCHMARK_SCENARIO_COUNT == 16
    assert sorted((ROOT / "alembic" / "versions").glob("0019_*.py")) == []
    assert (SRC / "api" / "routes" / "civilization.py").is_file()
