"""Per-overlay coverage IDs required by V4-67 Task 16.

This is the deterministic, individually reported coverage registry.  It binds
every required overlay/linked-view row to the real Godot control, client source
and API endpoint that must be exercised.  The real-canvas Compose lane
(``tests/compose/test_open_ended_benchmark_browser.py``) remains the
environment-gated execution of these rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_GODOT = _ROOT / "clients" / "godot-observer" / "scripts"


@dataclass(frozen=True)
class OverlayRow:
    """One Task 16 acceptance row."""

    coverage_id: str
    key: str | None
    playwright_key: str | None
    path_markers: tuple[str, ...]
    godot_sources: tuple[str, ...]
    godot_panel: str | None
    godot_markers: tuple[str, ...]
    server_markers: tuple[str, ...]


_ROWS: tuple[OverlayRow, ...] = (
    OverlayRow(
        coverage_id="organization-institution-lineage",
        key="KEY_I",
        playwright_key="i",
        path_markers=("/observer/institutions",),
        godot_sources=("net/institutions_source.gd",),
        godot_panel="ui/institutions_panel.gd",
        godot_markers=("/observer/institutions",),
        server_markers=("institutions",),
    ),
    OverlayRow(
        coverage_id="diplomacy-border-conflict-migration",
        key="KEY_D",
        playwright_key="Alt+D",
        path_markers=("/observer/diplomacy-conflict",),
        godot_sources=(
            "net/diplomacy_conflict_source.gd",
            "net/session.gd",
            "net/multiscale_source.gd",
        ),
        godot_panel="ui/diplomacy_conflict_panel.gd",
        godot_markers=("/observer/diplomacy-conflict", "/borders", "/migration"),
        server_markers=("diplomacy", "borders", "migration"),
    ),
    OverlayRow(
        coverage_id="infrastructure-trade-supply",
        key="KEY_E",
        playwright_key="e",
        path_markers=("/observer/economy/",),
        godot_sources=("net/economy_source.gd", "net/session.gd"),
        godot_panel="ui/economy_panel.gd",
        godot_markers=(
            "/observer/economy/",
            "/trade-networks",
            "/infrastructure-networks",
        ),
        server_markers=("economy", "trade_networks", "infrastructure_networks"),
    ),
    OverlayRow(
        coverage_id="science-epidemic-ecology",
        key="KEY_R",
        playwright_key="r",
        path_markers=("/observer/research-modes",),
        godot_sources=("net/research_modes_source.gd",),
        godot_panel="ui/research_modes_panel.gd",
        godot_markers=("/observer/research-modes",),
        server_markers=("research_modes",),
    ),
    OverlayRow(
        coverage_id="technology-culture-ideology",
        key="KEY_K",
        playwright_key="k",
        path_markers=("/observer/culture-knowledge",),
        godot_sources=("net/culture_knowledge_source.gd",),
        godot_panel="ui/culture_knowledge_panel.gd",
        godot_markers=("/observer/culture-knowledge",),
        server_markers=("culture_knowledge",),
    ),
    OverlayRow(
        coverage_id="collapse-recovery-history",
        key="KEY_Y",
        playwright_key="y",
        path_markers=("/research/reports/collapse-recovery",),
        godot_sources=("net/collapse_history_source.gd",),
        godot_panel="ui/collapse_history_panel.gd",
        godot_markers=("/research/reports/",),
        server_markers=("research/reports",),
    ),
    OverlayRow(
        coverage_id="selected-agent-symptom-cue",
        key="KEY_U",
        playwright_key="u",
        path_markers=("/observation/symptom-cue",),
        godot_sources=("net/agent_symptom_source.gd",),
        godot_panel=None,
        godot_markers=("/observation/symptom-cue",),
        server_markers=("symptom_cue",),
    ),
    OverlayRow(
        coverage_id="forked-run-navigation",
        key=None,
        playwright_key=None,
        path_markers=("/branches", "/branch/fork-point"),
        godot_sources=("net/session.gd", "ui/branch_panel.gd"),
        godot_panel="ui/branch_panel.gd",
        godot_markers=("/branches", "/branch/fork-point"),
        server_markers=("branches", "fork_point"),
    ),
    OverlayRow(
        coverage_id="research-ui-deep-link",
        key=None,
        playwright_key=None,
        path_markers=(),
        godot_sources=("../../research-ui/src/deeplink.ts",),
        godot_panel=None,
        godot_markers=("run_id", "tick"),
        server_markers=(),
    ),
)

_KEY_ROWS: tuple[OverlayRow, ...] = tuple(
    row for row in _ROWS if row.playwright_key is not None
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("row", _ROWS, ids=[row.coverage_id for row in _ROWS])
def test_overlay_row_is_backed_by_a_real_control_and_source(row: OverlayRow) -> None:
    sources = "\n".join(_read(_GODOT / path) for path in row.godot_sources)
    assert sources.strip(), row.coverage_id
    if row.godot_panel is not None:
        assert _read(_GODOT / row.godot_panel).strip(), row.coverage_id
    if row.key is not None:
        assert row.key in _read(_GODOT / "main.gd"), (
            f"{row.coverage_id} control {row.key} is no longer bound in main.gd"
        )
    for marker in row.godot_markers:
        assert marker in sources, (
            f"{row.coverage_id} marker {marker} missing from {row.godot_sources}"
        )


@pytest.mark.parametrize("row", _ROWS, ids=[row.coverage_id for row in _ROWS])
def test_overlay_row_endpoints_exist_on_the_server(row: OverlayRow) -> None:
    if not row.server_markers:
        pytest.skip("linked client view has no server endpoint of its own")
    api_text = "\n".join(
        _read(path) for path in sorted((_ROOT / "src" / "api").rglob("*.py"))
    )
    for marker in row.server_markers:
        assert marker in api_text, (
            f"{row.coverage_id} server marker {marker} is not served by src/api"
        )
