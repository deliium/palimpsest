"""Focused adjacent-window lineage checks for religion-like analysis."""

from __future__ import annotations

import pytest

from analysis.religion_like_lineage import build_religion_like_lineage
from analysis.religion_like_systems import PatternVariant, ProfileWindow
from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    NativeSourceRef,
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)

pytestmark = pytest.mark.unit

RUN = "run-1"


def _study() -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("myth", "myths", ("a" * 64,)),
            ReligionLikeSelector(
                "norm", "norms", ("return_transfer", "give_back", None, None)
            ),
            ReligionLikeSelector(
                "symbol", "symbols", ("attributive", "red", "stone", "location")
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "p",
                ("myth", "norm", "symbol"),
                ("myths", "norms", "symbols"),
                3,
                1,
                None,
                ("myths", "symbols"),
            ),
        ),
    )


def _row(owner: str, lane: str, selector: str, native_id: str) -> CodedEvidenceRow:
    source = {
        "myths": "narrative",
        "norms": "norm",
        "symbols": "symbolic_composition",
    }[lane]
    return CodedEvidenceRow(
        owner_id=owner,
        lane=lane,
        selector_id=selector,
        source_ref=NativeSourceRef(
            run_id=RUN,
            owner_id=owner,
            source_kind=source,
            native_id=native_id,
        ),
    )


def _variant(
    start: int,
    signature: tuple[tuple[str, str], ...],
    evidence: tuple[CodedEvidenceRow, ...],
    node_id: str,
) -> PatternVariant:
    return PatternVariant(
        node_id=node_id,
        profile_id="p",
        start_tick=start,
        end_tick=start + 32,
        signature=signature,
        owner_ids=("alice",),
        evidence=evidence,
        status="qualified",
    )


def _window(
    start: int, variants: tuple[PatternVariant, ...], *, coverage: bool = True
) -> ProfileWindow:
    return ProfileWindow(
        profile_id="p",
        start_tick=start,
        end_tick=start + 32,
        endpoint_owner_ids=("alice",),
        excluded_earlier_owners=0,
        outcome="matched",
        coverage_complete=coverage,
        coverage_reason_codes=(),
        lane_status_counts=(),
        ritual_owner_status=(),
        atom_support=(),
        variants=variants,
    )


def test_same_anchor_row_links_continuation() -> None:
    shared = _row("alice", "myths", "myth", "myth-1")
    prior = _variant(0, (("myths", "myth"),), (shared,), "rls-prior")
    current = _variant(32, (("myths", "myth"),), (shared,), "rls-current")
    panels = build_religion_like_lineage(
        (_window(0, (prior,)), _window(32, (current,))), study=_study()
    )
    edge = panels[0].comparisons[0].edges[0]
    assert edge.change_kind == "continued"
    assert edge.witnesses[0].kind == "same_native_row"


def test_shared_norm_cannot_bridge() -> None:
    prior = _variant(
        0,
        (("norms", "norm"),),
        (_row("alice", "norms", "norm", "norm-1"),),
        "rls-prior",
    )
    current = _variant(
        32,
        (("norms", "norm"),),
        (_row("alice", "norms", "norm", "norm-1"),),
        "rls-current",
    )
    panels = build_religion_like_lineage(
        (_window(0, (prior,)), _window(32, (current,))), study=_study()
    )
    assert panels[0].comparisons[0].edges == ()


def test_partial_pair_keeps_edge_without_branching() -> None:
    shared = _row("alice", "myths", "myth", "myth-1")
    prior = _variant(0, (("myths", "myth"),), (shared,), "rls-prior")
    current = _variant(32, (("myths", "myth"),), (shared,), "rls-current")
    panels = build_religion_like_lineage(
        (
            _window(0, (prior,), coverage=False),
            _window(32, (current,), coverage=False),
        ),
        study=_study(),
    )
    comparison = panels[0].comparisons[0]
    assert comparison.edges
    assert comparison.edges[0].split_like is None
    assert comparison.edges[0].merge_like is None
