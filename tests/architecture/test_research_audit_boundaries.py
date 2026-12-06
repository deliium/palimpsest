"""Research-audit package-boundary checks."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                roots.add(node.module.split(".", 1)[0])
    return roots


def test_simulation_contracts_stay_inner() -> None:
    roots = _imports(SRC / "simulation" / "research_audit.py")
    assert roots <= {
        "__future__",
        "hashlib",
        "json",
        "logging",
        "math",
        "unicodedata",
        "collections",
        "dataclasses",
        "enum",
        "typing",
        "world",
    }
    assert {
        "api",
        "analysis",
        "experiments",
        "infrastructure",
        "persistence",
        "research_runner",
    }.isdisjoint(roots)


def test_persistence_store_does_not_import_outer_or_analysis_layers() -> None:
    roots = _imports(SRC / "persistence" / "research_audit_filesystem.py")
    assert {"api", "analysis", "llm", "observer"}.isdisjoint(roots)
    assert "simulation" in roots


def test_experiments_and_research_runner_do_not_reach_concrete_storage() -> None:
    experiments = _imports(SRC / "experiments" / "research_audit.py")
    runner = _imports(SRC / "research_runner" / "research_audit_build.py")
    assert "persistence" not in experiments
    assert "persistence" not in runner
    assert "api" not in experiments | runner


def test_api_does_not_import_the_concrete_audit_store() -> None:
    hits: list[str] = []
    for path in (SRC / "api").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "persistence.research_audit_filesystem":
                    hits.append(f"{path}:{node.lineno}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "persistence.research_audit_filesystem":
                        hits.append(f"{path}:{node.lineno}")
    assert hits == []
