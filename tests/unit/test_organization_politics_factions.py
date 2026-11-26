"""Faction-like pattern derivation from alliance and alignment lanes."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from analysis.organization_politics_factions import (
    PoliticsAttributedHelp,
    derive_organization_politics_patterns,
    derive_politics_pattern_id,
    proposition_key_for_position,
)
from analysis.organization_politics_issues import (
    OrganizationPoliticsClassification,
    PoliticsCoverageRow,
    PoliticsPositionRow,
)

pytestmark = pytest.mark.unit

_RUN = "run-politics-factions"
_ORG = "org-alpha"
_WINDOW = 0


def _help(
    *,
    giver: str,
    recipient: str,
    event_id: str,
    tick: int,
    organization_id: str = _ORG,
    window_start: int = _WINDOW,
) -> PoliticsAttributedHelp:
    return PoliticsAttributedHelp(
        organization_id=organization_id,
        window_start=window_start,
        giver_id=giver,
        recipient_id=recipient,
        event_id=event_id,
        tick=tick,
    )


def _position(
    *,
    actor: str,
    proposal_ref: str,
    revision: int,
    stance: str,
    event_id: str,
    tick: int,
    organization_id: str = _ORG,
    window_start: int = _WINDOW,
) -> PoliticsPositionRow:
    return PoliticsPositionRow(
        organization_id=organization_id,
        window_start=window_start,
        actor_id=actor,
        proposal_ref=proposal_ref,
        proposal_revision=revision,
        stance=stance,
        event_id=event_id,
        tick=tick,
    )


def _reciprocal_ab(
    *,
    prefix: str = "ab",
    a: str = "agent-a",
    b: str = "agent-b",
    tick_ab: int = 1,
    tick_ba: int = 2,
) -> tuple[PoliticsAttributedHelp, PoliticsAttributedHelp]:
    return (
        _help(
            giver=a,
            recipient=b,
            event_id=f"help-{prefix}-ab",
            tick=tick_ab,
        ),
        _help(
            giver=b,
            recipient=a,
            event_id=f"help-{prefix}-ba",
            tick=tick_ba,
        ),
    )


def _aligned_support(
    *,
    actors: tuple[str, ...],
    proposal_ref: str = "proposal-1",
    revision: int = 1,
    prefix: str = "p1",
) -> tuple[PoliticsPositionRow, ...]:
    return tuple(
        _position(
            actor=actor,
            proposal_ref=proposal_ref,
            revision=revision,
            stance="support",
            event_id=f"pos-{prefix}-{actor}",
            tick=3,
        )
        for actor in actors
    )


def test_two_lanes_required_positive_pair() -> None:
    help_rows = _reciprocal_ab()
    positions = _aligned_support(actors=("agent-a", "agent-b"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert len(result.patterns) == 1
    pattern = result.patterns[0]
    assert pattern.actor_ids == ("agent-a", "agent-b")
    assert pattern.proposition_keys == ("proposal-1:1",)
    assert pattern.pattern_id == derive_politics_pattern_id(
        run_id=_RUN,
        organization_id=_ORG,
        window_start=_WINDOW,
        actor_ids=pattern.actor_ids,
        proposition_keys=pattern.proposition_keys,
    )
    assert result.alliance_only_excluded == 0
    assert result.alignment_only_excluded == 0
    pair = pattern.pair_witnesses[0]
    assert pair.help_refs == ("help-ab-ab", "help-ab-ba")
    assert set(pair.position_refs) == {"pos-p1-agent-a", "pos-p1-agent-b"}


def test_one_way_help_does_not_qualify() -> None:
    help_rows = (
        _help(
            giver="agent-a",
            recipient="agent-b",
            event_id="help-one-1",
            tick=1,
        ),
        _help(
            giver="agent-a",
            recipient="agent-b",
            event_id="help-one-2",
            tick=2,
        ),
    )
    positions = _aligned_support(actors=("agent-a", "agent-b"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alignment_only_excluded == 1
    assert result.alliance_only_excluded == 0


def test_zero_help_vote_only_does_not_qualify() -> None:
    positions = _aligned_support(actors=("agent-a", "agent-b"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=(),
    )
    assert result.patterns == ()
    assert result.alignment_only_excluded == 1


def test_alliance_only_excluded_without_alignment() -> None:
    help_rows = _reciprocal_ab()
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=(),
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alliance_only_excluded == 1
    assert result.alignment_only_excluded == 0


def test_same_tick_reciprocal_help_does_not_qualify() -> None:
    help_rows = (
        _help(
            giver="agent-a",
            recipient="agent-b",
            event_id="help-same-ab",
            tick=1,
        ),
        _help(
            giver="agent-b",
            recipient="agent-a",
            event_id="help-same-ba",
            tick=1,
        ),
    )
    positions = _aligned_support(actors=("agent-a", "agent-b"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alignment_only_excluded == 1


def test_opposite_positions_block_alignment() -> None:
    help_rows = _reciprocal_ab()
    positions = (
        _position(
            actor="agent-a",
            proposal_ref="proposal-1",
            revision=1,
            stance="support",
            event_id="pos-a",
            tick=3,
        ),
        _position(
            actor="agent-b",
            proposal_ref="proposal-1",
            revision=1,
            stance="oppose",
            event_id="pos-b",
            tick=3,
        ),
    )
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alliance_only_excluded == 1


def test_shared_issue_intersection_required_for_triangle() -> None:
    # A-B share only p1, B-C share only p2, A-C have reciprocal help but no
    # shared aligned proposition → no triangle; independent pairs remain.
    help_rows = (
        *_reciprocal_ab(prefix="ab"),
        *_reciprocal_ab(prefix="bc", a="agent-b", b="agent-c", tick_ab=3, tick_ba=4),
        *_reciprocal_ab(prefix="ac", a="agent-a", b="agent-c", tick_ab=5, tick_ba=6),
    )
    positions = (
        *_aligned_support(actors=("agent-a", "agent-b"), proposal_ref="proposal-1"),
        *_aligned_support(
            actors=("agent-b", "agent-c"),
            proposal_ref="proposal-2",
            prefix="p2",
        ),
    )
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    member_sets = {row.actor_ids for row in result.patterns}
    assert ("agent-a", "agent-b") in member_sets
    assert ("agent-b", "agent-c") in member_sets
    assert ("agent-a", "agent-b", "agent-c") not in member_sets
    # A-C has alliance but no aligned shared proposition.
    assert result.alliance_only_excluded == 1


def test_triangle_with_shared_intersection() -> None:
    help_rows = (
        *_reciprocal_ab(prefix="ab"),
        *_reciprocal_ab(prefix="bc", a="agent-b", b="agent-c", tick_ab=3, tick_ba=4),
        *_reciprocal_ab(prefix="ac", a="agent-a", b="agent-c", tick_ab=5, tick_ba=6),
    )
    positions = _aligned_support(actors=("agent-a", "agent-b", "agent-c"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert len(result.patterns) == 1
    assert result.patterns[0].actor_ids == ("agent-a", "agent-b", "agent-c")
    assert result.patterns[0].proposition_keys == ("proposal-1:1",)
    # Strict subset pairs are dropped.
    assert all(len(row.actor_ids) == 3 for row in result.patterns)


def test_transitive_chain_without_closing_edge() -> None:
    help_rows = (
        *_reciprocal_ab(prefix="ab"),
        *_reciprocal_ab(prefix="bc", a="agent-b", b="agent-c", tick_ab=3, tick_ba=4),
    )
    positions = _aligned_support(actors=("agent-a", "agent-b", "agent-c"))
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    member_sets = {row.actor_ids for row in result.patterns}
    assert ("agent-a", "agent-b") in member_sets
    assert ("agent-b", "agent-c") in member_sets
    assert ("agent-a", "agent-b", "agent-c") not in member_sets
    # A-C has alignment but no reciprocal help → alignment-only exclusion.
    assert result.alignment_only_excluded == 1


def test_overlapping_candidates_retained() -> None:
    help_rows = (
        *_reciprocal_ab(prefix="ab"),
        *_reciprocal_ab(prefix="bc", a="agent-b", b="agent-c", tick_ab=3, tick_ba=4),
        *_reciprocal_ab(prefix="ac", a="agent-a", b="agent-c", tick_ab=5, tick_ba=6),
        *_reciprocal_ab(prefix="bd", a="agent-b", b="agent-d", tick_ab=7, tick_ba=8),
        *_reciprocal_ab(prefix="cd", a="agent-c", b="agent-d", tick_ab=9, tick_ba=10),
    )
    # Triangle ABC aligns only on proposal-1; BCD aligns only on proposal-2.
    # A has no stance on proposal-2; D has no stance on proposal-1, so the
    # shared B-C edge carries both keys and each triangle keeps a nonempty
    # intersection. Overlap on {B,C} is retained across patterns.
    positions = (
        *_aligned_support(actors=("agent-a", "agent-b", "agent-c")),
        *_aligned_support(
            actors=("agent-b", "agent-c", "agent-d"),
            proposal_ref="proposal-2",
            prefix="p2",
        ),
    )
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    member_sets = {row.actor_ids for row in result.patterns}
    assert ("agent-a", "agent-b", "agent-c") in member_sets
    assert ("agent-b", "agent-c", "agent-d") in member_sets


def test_abstain_and_missing_contribute_neither_lane() -> None:
    help_rows = _reciprocal_ab()
    positions = (
        _position(
            actor="agent-a",
            proposal_ref="proposal-1",
            revision=1,
            stance="support",
            event_id="pos-a",
            tick=3,
        ),
        # B has no support/oppose on proposal-1 (abstain would be filtered by
        # Task 4; missing here means no shared proposition).
        _position(
            actor="agent-b",
            proposal_ref="proposal-2",
            revision=1,
            stance="support",
            event_id="pos-b",
            tick=3,
        ),
    )
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alliance_only_excluded == 1


def test_withdrawal_style_empty_positions_yield_alliance_only() -> None:
    # After withdrawal Task 4 omits positions; reciprocal help alone is excluded.
    help_rows = _reciprocal_ab()
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=(),
        help_rows=help_rows,
    )
    assert result.patterns == ()
    assert result.alliance_only_excluded == 1


def test_empty_capture() -> None:
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=(),
        help_rows=(),
    )
    assert result.patterns == ()
    assert result.alliance_only_excluded == 0
    assert result.alignment_only_excluded == 0
    assert result.input_status == "complete"
    assert result.report_error is None


def test_duplicates_and_order_invariance() -> None:
    help_rows = (
        *_reciprocal_ab(),
        # Duplicate reciprocal pair later; earliest canonical witnesses win.
        _help(
            giver="agent-a",
            recipient="agent-b",
            event_id="help-ab-ab-late",
            tick=10,
        ),
        _help(
            giver="agent-b",
            recipient="agent-a",
            event_id="help-ab-ba-late",
            tick=11,
        ),
    )
    positions = _aligned_support(actors=("agent-a", "agent-b"))
    forward = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=positions,
        help_rows=help_rows,
    )
    reverse = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=tuple(reversed(positions)),
        help_rows=tuple(reversed(help_rows)),
    )
    assert forward.patterns == reverse.patterns
    assert forward.patterns[0].pair_witnesses[0].help_refs == (
        "help-ab-ab",
        "help-ab-ba",
    )


def test_classification_report_error_short_circuits() -> None:
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=_aligned_support(actors=("agent-a", "agent-b")),
        help_rows=_reciprocal_ab(),
        classification=OrganizationPoliticsClassification(
            report_error="analysis_work_limit"
        ),
    )
    assert result.patterns == ()
    assert result.report_error == "analysis_work_limit"
    assert result.input_status == "partial"


def test_coverage_marks_partial_inputs() -> None:
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=_aligned_support(actors=("agent-a", "agent-b")),
        help_rows=_reciprocal_ab(),
        classification=OrganizationPoliticsClassification(
            positions=_aligned_support(actors=("agent-a", "agent-b")),
            coverage=(
                PoliticsCoverageRow(
                    window_start=0,
                    kind="competing_proposals",
                    reason="insufficient_evidence",
                    count=1,
                ),
            ),
        ),
    )
    assert result.input_status == "partial"
    assert len(result.patterns) == 1


def test_work_budget_exhaustion_returns_report_error() -> None:
    result = derive_organization_politics_patterns(
        run_id=_RUN,
        positions=_aligned_support(actors=("agent-a", "agent-b")),
        help_rows=_reciprocal_ab(),
        work_budget=0,
    )
    assert result.report_error == "analysis_work_limit"
    assert result.patterns == ()


def test_proposition_key_helper() -> None:
    row = _position(
        actor="agent-a",
        proposal_ref="proposal-9",
        revision=2,
        stance="oppose",
        event_id="e",
        tick=1,
    )
    assert proposition_key_for_position(row) == "proposal-9:2"


def test_analysis_does_not_import_experiments() -> None:
    import analysis.organization_politics_factions as mod

    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".", 1)[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (
            node.names
            if isinstance(node, ast.Import)
            else [ast.alias(name=node.module or "", asname=None)]
        )
    }
    text = Path(mod.__file__).read_text(encoding="utf-8")
    assert "experiments" not in imported
    assert "CivilizationCollapsed" not in text
    assert "faction_score" not in text
    assert "political_party" not in text
