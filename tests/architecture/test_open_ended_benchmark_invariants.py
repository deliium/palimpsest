"""Traceable scientific-invariant gates for the V4-67 benchmark.

Each test is a separately selectable row.  Structural assertions are backed by
the native focused suites named in the plan; this module does not replace those
suites and never treats catalog presence as evidence.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedExecutionStatus,
    OpenEndedProfile,
    OpenEndedSourceKind,
    OpenEndedSourceReference,
    build_cell,
    build_manifest,
)
from experiments.open_ended_benchmark_suite import registry
from research_runner.open_ended_benchmark_store import (
    OpenEndedBenchmarkStore,
    OpenEndedStoreIntegrity,
)
from tests.benchmarks.v4_open_ended_fidelity import build_fidelity_arms

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_GODOT = _ROOT / "clients" / "godot-observer"


def _source(*parts: str) -> str:
    return (_SRC.joinpath(*parts)).read_text(encoding="utf-8")


def _benchmark_sources() -> tuple[str, ...]:
    return tuple(
        path.read_text(encoding="utf-8")
        for path in sorted((_SRC / "experiments").glob("open_ended_benchmark_*.py"))
    )


def test_engine_authority() -> None:
    for source in _benchmark_sources():
        assert "from world._state" not in source
        assert "WorldState" not in source
    engine = _source("simulation", "engine.py")
    assert "class WorldEngine" in engine


def test_analytical_id_isolation() -> None:
    for path in _SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert 'AgentId("org-' not in text
        assert 'AgentId("msoc-' not in text
        assert 'AgentId("civ-' not in text


def test_agent_mediated_organizations() -> None:
    for name in (
        "organization_concepts.py",
        "organization_operations.py",
        "organization_agency.py",
    ):
        text = _source("agents", "cognition", name)
        assert "WorldEngine(" not in text
        assert "from world._" not in text


def test_social_not_physics() -> None:
    text = _source("agents", "cognition", "formal_rules.py")
    assert "WorldEngine(" not in text
    assert "ActionSubmission(" not in text


def test_false_testimony() -> None:
    text = _source("agents", "cognition", "evidence_testimony.py")
    assert "DIRECT_OBSERVATION" in text
    assert "COMMUNICATED" in text
    assert "class EvidenceTruth" not in text


def test_false_records() -> None:
    text = _source("world", "artifacts.py")
    assert "default_fidelity" in text
    assert "class RecordTruth" not in text
    assert "DurableRecordGenre" in text


def test_fallible_representation() -> None:
    text = _source("agents", "cognition", "delegation_representation.py")
    assert "claimed" in text
    assert "contested" in text


def test_nonmagical_treaty() -> None:
    text = _source("agents", "cognition", "diplomacy.py")
    assert "WorldEngine" not in text
    assert "ActionSubmission" not in text


def test_action_backed_conflict() -> None:
    text = _source("analysis", "organized_conflict_detection.py")
    assert "WorldEngine" not in text
    assert "event" in text.lower()


def test_no_economic_necessity() -> None:
    for path in _SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "class Money" not in text
        assert "class Currency" not in text
    text = _source("agents", "cognition", "market_institutions.py")
    assert "WorldEngine(" not in text


def test_wrong_science() -> None:
    text = _source("agents", "cognition", "scientific_models.py")
    assert "WorldEngine" not in text
    scoring = _source("agents", "cognition", "scientific_model_scoring.py")
    assert "miss" in scoring.lower()


def test_hidden_infection() -> None:
    observations = _source("world", "observations.py")
    assert 'symptom_cue: Literal["unwell"] | None' in observations
    assert "infected" not in observations
    assert (_SRC / "world" / "_disease.py").is_file()


def test_explicit_ecology() -> None:
    ecology = _source("world", "_ecological_resources.py")
    assert "stock" in ecology.lower()
    for source in _benchmark_sources():
        assert "stock.quantity =" not in source


def test_analytical_collapse() -> None:
    text = _source("analysis", "collapse_recovery_report.py")
    assert "composite_score" not in text
    assert "CivilizationCollapsed" not in text
    view = _source("experiments", "open_ended_benchmark_collapse_view.py")
    assert "ANALYTICAL" in view
    assert "composite_score" not in view


def test_owner_identity() -> None:
    arms = build_fidelity_arms(founders=8, ticks=8)
    expected = tuple(agent.agent_id for agent in arms[0].config.agents)
    for arm in arms[1:]:
        assert tuple(agent.agent_id for agent in arm.config.agents) == expected
        assert arm.config.scenario.bodies == arms[0].config.scenario.bodies


def test_readonly_godot() -> None:
    for path in _GODOT.rglob("*.gd"):
        text = path.read_text(encoding="utf-8")
        for token in ("METHOD_POST", "METHOD_PUT", "METHOD_DELETE", "METHOD_PATCH"):
            assert token not in text, f"{path} contains mutating {token}"


def test_overlay_isolation() -> None:
    for path in tuple((_SRC / "observer").rglob("*.py")) + tuple(_GODOT.rglob("*.gd")):
        text = path.read_text(encoding="utf-8")
        assert "from world._" not in text
        assert "WorldEngine(" not in text


def test_audit_replay(tmp_path: Path) -> None:
    assignments = registry().assignments(
        OpenEndedProfile.MECHANISM, case_ids=("organization-growth",)
    )
    manifest = build_manifest(
        registry(),
        profile=OpenEndedProfile.MECHANISM,
        source_identity={"code_revision": "deadbeef", "source_clean": True},
        assignments=assignments,
        selective=True,
        diagnostic=True,
    )
    assignment = assignments[0]
    check_id = registry().checks_for(assignment.case_id)[0].check_id
    receipt = OpenEndedCheckReceipt(
        check_id=check_id,
        status=OpenEndedCheckStatus.PASS,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        reason_code="native_witness",
        source_references=(
            OpenEndedSourceReference(
                source_kind=OpenEndedSourceKind.OBJECTIVE_EVENT,
                reference_id="event-1",
                tick=1,
            ),
        ),
        count=1,
        denominator=1,
    )
    cell = build_cell(
        assignment=assignment,
        run_id=assignment.native_run_id,
        audit_id="audit-1",
        execution_status=OpenEndedExecutionStatus.COMPLETED,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        terminal_digest="a" * 64,
        replay_status="verified",
        finalized_boundary=assignment.horizon_ticks,
        checks=(receipt,),
    )
    store = OpenEndedBenchmarkStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize(manifest)
        store.publish_cell(cell)
        verified = store.verify(require_complete=True)
        assert verified["complete"] is True
        path = next((tmp_path / "cells").glob("*.json"))
        payload = path.read_text(encoding="utf-8")
        path.write_text(
            payload.replace(
                '"terminal_digest":"' + "a" * 64 + '"',
                '"terminal_digest":"' + "b" * 64 + '"',
            )
        )
    with pytest.raises((OpenEndedStoreIntegrity, ValueError)):
        with store.locked():
            store.verify(require_complete=True)
