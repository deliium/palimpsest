"""Architecture guards for the V4-67 benchmark adapters."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2] / "src" / "experiments"
_BENCHMARK_MODULES = tuple(sorted(_ROOT.glob("open_ended_benchmark_*.py")))
_FORBIDDEN_PREFIXES = (
    "api",
    "infrastructure",
    "observer",
    "persistence",
    "world._",
    "simulation._",
)
_FORBIDDEN_EXACT = {"analysis"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


@pytest.mark.parametrize("path", _BENCHMARK_MODULES, ids=lambda p: p.name)
def test_benchmark_module_imports_are_authority_safe(path: Path) -> None:
    imported = _imports(path)
    forbidden = [
        name
        for name in imported
        if name in _FORBIDDEN_EXACT
        or any(
            name == prefix or name.startswith(prefix + ".")
            for prefix in _FORBIDDEN_PREFIXES
        )
    ]
    assert forbidden == [], f"{path.name} imports forbidden modules: {forbidden}"


def test_benchmark_modules_do_not_read_private_world_state() -> None:
    for path in _BENCHMARK_MODULES:
        source = path.read_text(encoding="utf-8")
        assert "WorldState" not in source
        assert "from world._state" not in source
        assert "PerceptionService" not in source


def test_execution_adapter_does_not_install_reports_into_cognition() -> None:
    path = _ROOT / "open_ended_benchmark_execution.py"
    source = path.read_text(encoding="utf-8")
    for token in (
        "analysis.",
        "observer.",
        "persistence.",
        "api.",
        "set_observation_sink",
    ):
        assert token not in source
