"""Assert every production LLMRequestContext site supplies a closed component."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COGNITION = ROOT / "src" / "agents" / "cognition"

EXPECTED: dict[str, frozenset[str]] = {
    "reconstruction.py": frozenset({"reconstructive_memory"}),
    "reflection.py": frozenset({"reflection"}),
    "consolidation.py": frozenset({"offline_consolidation"}),
    "world_model_selection.py": frozenset({"world_model"}),
    "prospective_selection.py": frozenset({"prospective", "critical_prospective"}),
    "counterfactual_selection.py": frozenset({"counterfactual"}),
    "theory_of_mind_selection.py": frozenset({"theory_of_mind"}),
    "competence_selection.py": frozenset({"competence"}),
    "teaching_selection.py": frozenset({"teaching"}),
    "production_selection.py": frozenset({"production"}),
    "institutional_selection.py": frozenset({"institutional_memory_selection"}),
}


def _component_literals(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    assigned: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            if any(
                isinstance(target, ast.Name) and target.id == "component"
                for target in targets
            ):
                assigned.extend(
                    child.value
                    for child in ast.walk(node.value)
                    if isinstance(child, ast.Constant)
                    and isinstance(child.value, str)
                )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = None
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        if name != "LLMRequestContext":
            continue
        for keyword in node.keywords:
            if keyword.arg != "component":
                continue
            if isinstance(keyword.value, ast.Constant) and isinstance(
                keyword.value.value, str
            ):
                found.append(keyword.value.value)
            elif (
                isinstance(keyword.value, ast.Name)
                and keyword.value.id == "component"
            ):
                found.extend(assigned)
    return found


@pytest.mark.parametrize("filename,expected", sorted(EXPECTED.items()))
def test_production_llm_request_context_has_closed_component(
    filename: str, expected: frozenset[str]
) -> None:
    path = COGNITION / filename
    assert path.is_file()
    components = _component_literals(path)
    assert components, f"{filename} must construct LLMRequestContext with component"
    assert all(item in expected for item in components)
    assert all(item.strip() for item in components)
    assert set(components) == expected
