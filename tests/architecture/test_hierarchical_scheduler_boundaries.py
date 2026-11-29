"""V4-52 scheduler analytics stays detached and authority-free."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.architecture.boundary_checker import check_tree, format_violations

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
ANALYSIS = SRC / "analysis" / "hierarchical_scheduler.py"
CAPTURE = SRC / "experiments" / "hierarchical_scheduler_capture.py"

_FORBIDDEN_IN_ANALYSIS = frozenset(
    {
        "agents",
        "api",
        "experiments",
        "infrastructure",
        "observer",
        "persistence",
        "research_runner",
        "world",
        "sqlalchemy",
        "alembic",
        "fastapi",
        "pydantic",
    }
)
_FORBIDDEN_IN_CAPTURE = frozenset(
    {
        "api",
        "infrastructure",
        "persistence",
        "observer",
        "research_runner",
        "world",
        "sqlalchemy",
        "alembic",
        "fastapi",
        "pydantic",
    }
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


def test_analysis_rollup_has_no_live_authority_imports() -> None:
    for module in _imports(ANALYSIS):
        root = module.split(".", 1)[0]
        assert root not in _FORBIDDEN_IN_ANALYSIS, module
    source = ANALYSIS.read_text(encoding="utf-8")
    assert "WorldEngine" not in source
    assert "WorldState" not in source


def test_capture_composition_has_no_framework_or_world_imports() -> None:
    for module in _imports(CAPTURE):
        root = module.split(".", 1)[0]
        assert root not in _FORBIDDEN_IN_CAPTURE, module


def test_live_packages_never_import_scheduler_analytics() -> None:
    forbidden = {
        "analysis.hierarchical_scheduler",
        "experiments.hierarchical_scheduler_capture",
    }
    for package in ("world", "agents", "observer", "api"):
        for path in (SRC / package).rglob("*.py"):
            assert not (_imports(path) & forbidden), path


def test_repository_architecture_contracts_still_pass() -> None:
    violations = check_tree(SRC)
    assert not violations, format_violations(violations)
