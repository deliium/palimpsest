"""Pin Alembic head at 0018 for the scheduler decision receipt."""

from __future__ import annotations

from pathlib import Path

from persistence.orm import (
    AUTHORITATIVE_TABLES,
    BRANCH_LINEAGE_TABLES,
    COGNITION_TRACE_TABLES,
)
from simulation.compatibility import ALEMBIC_HEAD_REVISION, compatibility_entry

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = ROOT / "alembic" / "versions"


def test_alembic_head_is_0018_with_scheduler_decision() -> None:
    assert ALEMBIC_HEAD_REVISION == "0018"
    entry = compatibility_entry("alembic_head")
    assert entry.write_version == "0018"
    assert (VERSIONS / "0016_long_run_event_indexes.py").is_file()
    assert (VERSIONS / "0017_memory_embedding_hnsw.py").is_file()
    assert (VERSIONS / "0018_scheduler_tick_decision.py").is_file()
    assert sorted(VERSIONS.glob("0019_*.py")) == []


def test_cognition_trace_tables_outside_authoritative() -> None:
    names = set(AUTHORITATIVE_TABLES)
    for table in COGNITION_TRACE_TABLES:
        assert table not in names
    assert "cognition_trace_invocations" in COGNITION_TRACE_TABLES


def test_branch_lineage_tables_outside_authoritative() -> None:
    names = set(AUTHORITATIVE_TABLES)
    for table in BRANCH_LINEAGE_TABLES:
        assert table not in names
    assert "simulation_branches" in BRANCH_LINEAGE_TABLES


def test_authoritative_tables_unchanged_by_capability_flags() -> None:
    """Flags must not invent new authoritative tables or SQL columns."""
    names = set(AUTHORITATIVE_TABLES)
    assert "world_events" in names
    assert "tick_commits" in names
    for forbidden in (
        "v2_capability_flags",
        "v3_capability_flags",
        "capability_flags",
        "runner_capability_flags",
        "simulation_branches",
        "generational_population",
        "kinship_inheritance",
    ):
        assert forbidden not in names


def test_v3_scaffolding_forbids_alembic_0019_and_flag_columns() -> None:
    """V3 capability flags live only in runner JSON; no 0019 is planned."""
    assert sorted(VERSIONS.glob("0019_*.py")) == []
    entry = compatibility_entry("alembic_head")
    assert "scheduler decision receipt" in entry.bump_trigger
    assert "runner JSON" in entry.bump_trigger or "config_payload" in entry.bump_trigger
    for path in VERSIONS.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "v3_capability_flags" not in text
        assert "generational_population" not in text
