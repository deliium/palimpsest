"""Architecture isolation for V4-65 researcher interventions."""

from __future__ import annotations

import ast
from pathlib import Path

_ALLOWED_SIMULATION_INTERVENTION_IMPORTS = {
    "world",
    "simulation.clock",
    "simulation.models",
    "simulation.runner_models",
    "simulation.runner_serialization",
}
_FORBIDDEN_AGENT_FACING = (
    "destroy_archive",
    "remove_mediator",
    "replace_record_marks",
    "alter_institution_membership",
    "technology_source",
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names.add(node.module)
    return names


def test_intervention_contract_has_no_agent_or_outer_imports() -> None:
    imports = _imports(Path("src/simulation/causal_interventions.py"))
    for name in imports:
        assert not name.startswith(("agents", "memory", "social", "observer", "api"))
        assert not name.startswith("experiments")
        if name.startswith("simulation.") and name != "simulation.causal_interventions":
            assert name in _ALLOWED_SIMULATION_INTERVENTION_IMPORTS


def test_world_boundary_does_not_import_simulation() -> None:
    imports = _imports(Path("src/world/_causal_boundary.py"))
    assert not any(name.startswith("simulation") for name in imports)


def test_no_cognition_memory_observer_or_api_imports_research_orchestration() -> None:
    forbidden = {
        "experiments.causal_intervention_runner",
        "experiments.causal_intervention_report",
        "research_runner.causal_intervention_composition",
        "research_runner.causal_intervention_store",
    }
    for root in ("src/agents", "src/memory", "src/social", "src/observer", "src/api"):
        for path in Path(root).rglob("*.py"):
            imports = _imports(path)
            assert not (imports & forbidden), path


def test_closed_intervention_kinds_never_appear_in_command_union() -> None:
    source = Path("src/world/actions.py").read_text()
    for name in _FORBIDDEN_AGENT_FACING:
        assert name not in source
