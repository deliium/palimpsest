"""V4 extension keeps evidence channels and import boundaries separate."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from simulation.engine import WorldEngine
from simulation.observer_v4_facts import ObserverV4FactFamily

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module)
        elif isinstance(node, ast.Import):
            roots.update(alias.name for alias in node.names)
    return roots


def test_contract_module_has_no_runtime_imports() -> None:
    imports = _imports(SRC / "observer" / "v4_representations.py")
    assert {item.split(".", 1)[0] for item in imports} <= {
        "__future__",
        "dataclasses",
        "enum",
        "typing",
    }


def test_objective_facts_do_not_import_outer_packages() -> None:
    imports = _imports(SRC / "simulation" / "observer_v4_facts.py")
    assert {item.split(".", 1)[0] for item in imports} <= {
        "__future__",
        "dataclasses",
        "enum",
    }


def test_retained_adapter_has_no_analysis_or_private_world_imports() -> None:
    imports = _imports(SRC / "api" / "observer_v4_retained.py")
    roots = {item.split(".", 1)[0] for item in imports}
    assert "analysis" not in roots
    assert "world" not in roots
    assert not any(item.startswith("world._") for item in imports)
    assert not any(item.startswith("simulation.replay") for item in imports)


def test_simulation_engine_does_not_import_observer() -> None:
    imports = _imports(SRC / "simulation" / "engine.py")
    assert not any(
        item == "observer" or item.startswith("observer.") for item in imports
    )


def test_v4_route_is_get_only() -> None:
    from fastapi.routing import APIRoute

    from api.routes.observer_v4 import router

    methods = {
        method
        for route in router.routes
        if isinstance(route, APIRoute) and route.methods is not None
        for method in route.methods
    }
    assert methods == {"GET"}
    source = (SRC / "api" / "routes" / "observer_v4.py").read_text(encoding="utf-8")
    assert "WorldEngine" not in source
    assert "open_durable" not in source


def test_private_disease_rows_do_not_change_ordinary_objective_projection() -> None:
    from tests.unit.test_observer_v4_replay import _asset, _ProxyEngine
    from world._disease import DiseaseConditionRow, DiseasePhase
    from world.identifiers import EntityId

    plain = WorldEngine.detached_observer_v4_facts(
        _ProxyEngine(
            infrastructure={EntityId("asset-1"): _asset()},
            disease={
                EntityId("body-1"): DiseaseConditionRow(
                    phase=DiseasePhase.LATENT, due_tick=2
                )
            },
        ),  # type: ignore[arg-type]
        ObserverV4FactFamily.INFRASTRUCTURE,
    )
    other = WorldEngine.detached_observer_v4_facts(
        _ProxyEngine(
            infrastructure={EntityId("asset-1"): _asset()},
            disease={
                EntityId("body-1"): DiseaseConditionRow(phase=DiseasePhase.IMMUNE)
            },
        ),  # type: ignore[arg-type]
        ObserverV4FactFamily.INFRASTRUCTURE,
    )
    assert plain.rows == other.rows
