"""Authority and dependency guards for statistical experiment modules."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _assert_forbidden(path: Path, forbidden: set[str]) -> None:
    imports = _imports(path)
    for name in imports:
        top = name.split(".", 1)[0]
        assert top not in forbidden, f"{path.name} imports forbidden {name}"


def test_analysis_statistics_is_pure_and_detached() -> None:
    _assert_forbidden(
        SRC / "analysis" / "statistical_experiments.py",
        {
            "simulation",
            "experiments",
            "research_runner",
            "api",
            "persistence",
            "observer",
            "infrastructure",
        },
    )


def test_experiments_statistics_do_not_import_outer_adapters() -> None:
    for name in (
        "statistical_design.py",
        "statistical_execution.py",
        "statistical_ledger.py",
        "statistical_presets.py",
        "statistical_report.py",
    ):
        _assert_forbidden(
            SRC / "experiments" / name,
            {"api", "persistence", "infrastructure", "observer", "research_runner"},
        )


def test_research_runner_statistics_do_not_import_api() -> None:
    for name in (
        "statistical_experiment_cli.py",
        "statistical_experiment_composition.py",
        "statistical_experiment_store.py",
    ):
        _assert_forbidden(
            SRC / "research_runner" / name,
            {"api"},
        )


def test_inner_packages_do_not_import_statistical_modules() -> None:
    for package in ("simulation", "agents", "api", "observer", "persistence"):
        for path in (SRC / package).rglob("*.py"):
            for name in _imports(path):
                assert not name.startswith("experiments.statistical"), (
                    f"{path} imports {name}"
                )
                assert not name.startswith("analysis.statistical"), (
                    f"{path} imports {name}"
                )
                assert not name.startswith("research_runner.statistical"), (
                    f"{path} imports {name}"
                )


def test_statistical_modules_do_not_import_private_world_authority() -> None:
    for path in list((SRC / "experiments").glob("statistical_*.py")) + list(
        (SRC / "research_runner").glob("statistical_experiment_*.py")
    ):
        for name in _imports(path):
            assert not name.startswith("world._"), f"{path} imports {name}"
            assert "WorldState" not in name
