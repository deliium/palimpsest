"""V4-51 routine policy stays owner-local and framework-free."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.architecture.boundary_checker import (
    PRIVATE_WORLD_MODULES,
    check_tree,
    format_violations,
)

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = ROOT / "src"
MODULE = SRC_ROOT / "agents" / "cognition" / "routine_policies.py"

FORBIDDEN_ROOTS = frozenset(
    {
        "simulation",
        "analysis",
        "experiments",
        "api",
        "persistence",
        "infrastructure",
        "observer",
        "research_runner",
        "fastapi",
        "sqlalchemy",
        "pydantic",
        "random",
        "uuid",
    }
)
ALLOWED_ROOTS = frozenset({"agents", "world", "memory", "social", "llm"})
STDLIB_ROOTS = frozenset({"__future__", "dataclasses", "enum", "typing"})


def _imports(tree: ast.Module) -> set[str]:
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


def test_policy_imports_stay_owner_local() -> None:
    tree = ast.parse(MODULE.read_text(encoding="utf-8"), filename=str(MODULE))
    imported = _imports(tree)
    for module in imported:
        root = module.split(".", 1)[0]
        assert root not in FORBIDDEN_ROOTS, module
        assert root in ALLOWED_ROOTS or root in STDLIB_ROOTS, module
        assert module not in PRIVATE_WORLD_MODULES, module
        if module == "__future__":
            continue
        assert not any(
            part.startswith("_") and part != "__init__" for part in module.split(".")
        ), module


def test_policy_does_not_log_or_call_authority() -> None:
    source = MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(MODULE))
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    attributes = {
        node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
    }
    assert "getLogger" not in attributes
    assert "WorldState" not in names
    assert "WorldEngine" not in names
    assert "WorldEvent" not in names


def test_repository_architecture_contracts_still_pass() -> None:
    violations = check_tree(SRC_ROOT)
    assert not violations, format_violations(violations)
