"""Window evaluation and lineage tests for religion-like analysis."""

from __future__ import annotations

import pytest

from analysis.religion_like_lineage import (
    build_religion_like_lineage,
)
from analysis.religion_like_systems import (
    PatternVariant,
    ProfileWindow,
    ReligionLikeReportError,
    build_religion_like_systems_report,
)
from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    NativeSourceRef,
    OwnerLaneCoverage,
    ReligionLikeBoundary,
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeSeries,
    ReligionLikeStudy,
)

pytestmark = pytest.mark.unit

RUN = "run-1"
FINGERPRINT = "a" * 64
SECOND_FINGERPRINT = "b" * 64
ANCHOR = "c" * 16
OFFICE_CONTEXT = "d" * 16

LANE_SOURCE = {
    "myths": "narrative",
    "historical_narratives": "narrative",
    "rituals": "convention",
    "symbols": "symbolic_composition",
    "norms": "norm",
    "institutions": "institution_concept",
    "identity": "group_membership",
    "authority_roles": "office",
}


def _selector_set() -> tuple[ReligionLikeSelector, ...]:
    return (
        ReligionLikeSelector("myth", "myths", (FINGERPRINT,)),
        ReligionLikeSelector(
            "history", "historical_narratives", (SECOND_FINGERPRINT,)
        ),
        ReligionLikeSelector(
            "rite",
            "rituals",
            ("timed_gathering", "wait", None, "day", "none", None),
        ),
        ReligionLikeSelector(
            "symbol", "symbols", ("attributive", "red", "stone", "location")
        ),
        ReligionLikeSelector(
            "norm", "norms", ("return_transfer", "give_back", None, None)
        ),
        ReligionLikeSelector("inst", "institutions", (ANCHOR,)),
        ReligionLikeSelector("group", "identity", ("we", "alice", "bob")),
        ReligionLikeSelector(
            "office",
            "authority_roles",
            ("teaching", OFFICE_CONTEXT, "deference"),
        ),
    )


def _study(*, anchors: tuple[str, ...] = ("myths",)) -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=_selector_set(),
        profiles=(
            ReligionLikeProfile(
                "p",
                tuple(selector.selector_id for selector in _selector_set()),
                (
                    "myths",
                    "rituals",
                    "symbols",
                    "norms",
                    "institutions",
                    "identity",
                    "authority_roles",
                ),
                7,
                1,
                2,
                anchors,
            ),
        ),
    )


def _row(
    owner: str,
    lane: str,
    selector: str,
    native_id: str,
    *,
    witnesses: tuple[tuple[int, str], ...] = (),
    parents: tuple[NativeSourceRef, ...] = (),
    sense: int | None = None,
    first: int | None = None,
) -> CodedEvidenceRow:
    return CodedEvidenceRow(
        owner_id=owner,
        lane=lane,
        selector_id=selector,
        source_ref=NativeSourceRef(
            run_id=RUN,
            owner_id=owner,
            source_kind=LANE_SOURCE[lane],
            native_id=native_id,
        ),
        observation_witnesses=witnesses,
        narrative_parents=parents,
        sense_revision=sense,
        first_tick=first,
    )


def _coverage(
    owners: tuple[str, ...], lanes: tuple[str, ...], status: str = "observed_retained"
) -> tuple[OwnerLaneCoverage, ...]:
    return tuple(
        OwnerLaneCoverage(owner_id=owner, lane=lane, status=status)
        for owner in owners
        for lane in lanes
    )


def _boundary(
    tick: int,
    *,
    owners: tuple[str, ...],
    rows: tuple[CodedEvidenceRow, ...],
    lanes: tuple[str, ...],
    status_by_lane: dict[str, str] | None = None,
    study: ReligionLikeStudy | None = None,
) -> ReligionLikeBoundary:
    study_digest = (study or _study()).digest
    coverage = []
    for owner in owners:
        for lane in lanes:
            status = (status_by_lane or {}).get(lane, "observed_retained")
            reason = None
            if status == "unavailable":
                reason = "ledger_unavailable"
            elif status == "partial_retained":
                reason = "native_pruned"
            coverage.append(
                OwnerLaneCoverage(
                    owner_id=owner,
                    lane=lane,
                    status=status,
                    reason_code=reason,
                )
            )
    return ReligionLikeBoundary(
        run_id=RUN,
        boundary_tick=tick,
        revision=tick,
        study_digest=study_digest,
        living_owners=owners,
        rows=rows,
        coverage=tuple(coverage),
    )


def _series(
    *,
    owners: tuple[str, ...],
    rows_by_tick: dict[int, tuple[CodedEvidenceRow, ...]],
    lanes: tuple[str, ...],
    final_tick: int = 64,
    status_by_lane: dict[str, str] | None = None,
    study: ReligionLikeStudy | None = None,
) -> ReligionLikeSeries:
    resolved = study or _study()
    boundaries = tuple(
        _boundary(
            tick,
            owners=owners,
            rows=rows_by_tick.get(tick, ()),
            lanes=lanes,
            status_by_lane=status_by_lane,
            study=resolved,
        )
        for tick in range(final_tick + 1)
    )
    return ReligionLikeSeries(
        run_id=RUN,
        study_digest=resolved.digest,
        boundaries=boundaries,
        final_committed_tick=final_tick,
    )


def _atom_rows(
    owner: str, atoms: tuple[tuple[str, str], ...]
) -> tuple[CodedEvidenceRow, ...]:
    rows = []
    for index, (lane, selector) in enumerate(atoms):
        rows.append(
            _row(owner, lane, selector, f"{owner}-{lane}-{index:02d}")
        )
    return tuple(rows)


PROFILE_A = ReligionLikeProfile(
    "p",
    ("myth", "rite", "norm"),
    ("myths", "rituals", "norms"),
    3,
    2,
    2,
    ("myths",),
)


def _study_with(profile: ReligionLikeProfile) -> ReligionLikeStudy:
    return ReligionLikeStudy(selectors=_selector_set(), profiles=(profile,))


def test_two_profiles_reach_different_outcomes_on_one_series() -> None:
    lanes = ("myths", "rituals", "norms", "symbols", "identity", "institutions")
    study = ReligionLikeStudy(
        selectors=_selector_set(),
        profiles=(
            PROFILE_A,
            ReligionLikeProfile(
                "civic_symbols",
                ("symbol", "group", "inst"),
                ("symbols", "identity", "institutions"),
                3,
                2,
                None,
                ("symbols", "identity"),
            ),
        ),
    )
    rows = {}
    for tick in (32, 64):
        rows[tick] = tuple(
            row
            for owner in ("alice", "bob")
            for row in (
                _row(owner, "myths", "myth", f"{owner}-myth"),
                _row(
                    owner,
                    "rituals",
                    "rite",
                    f"{owner}-rite",
                    witnesses=((1, "obs-1"), (2, "obs-2")),
                ),
                _row(owner, "norms", "norm", f"{owner}-norm"),
            )
        )
    series = ReligionLikeSeries(
        run_id=RUN,
        study_digest=study.digest,
        boundaries=tuple(
            _boundary(
                tick,
                owners=("alice", "bob"),
                rows=rows.get(tick, ()),
                lanes=lanes,
                study=study,
            )
            for tick in range(65)
        ),
        final_committed_tick=64,
    )
    report = build_religion_like_systems_report(series, study=study)
    assert report.window("p", 0).outcome == "matched"  # type: ignore[union-attr]
    assert (
        report.window("civic_symbols", 32).outcome  # type: ignore[union-attr]
        == "not_matched_in_retained_evidence"
    )


def test_ritual_and_story_alone_do_not_match() -> None:
    study = _study_with(
        ReligionLikeProfile(
            "p",
            ("myth", "rite", "norm"),
            ("myths", "rituals", "norms"),
            3,
            1,
            2,
            ("myths",),
        )
    )
    rows = {
        32: tuple(
            row
            for owner in ("alice", "bob")
            for row in (
                _row(owner, "myths", "myth", f"{owner}-myth"),
                _row(
                    owner,
                    "rituals",
                    "rite",
                    f"{owner}-rite",
                    witnesses=((1, "a"), (2, "b")),
                ),
            )
        )
    }
    series = ReligionLikeSeries(
        run_id=RUN,
        study_digest=study.digest,
        boundaries=tuple(
            _boundary(
                tick,
                owners=("alice", "bob"),
                rows=rows.get(tick, ()),
                lanes=("myths", "rituals", "norms"),
                study=study,
            )
            for tick in range(33)
        ),
        final_committed_tick=32,
    )
    report = build_religion_like_systems_report(series, study=study)
    assert report.profile_windows[0].outcome == (
        "not_matched_in_retained_evidence"
    )


def test_recurrence_requires_two_distinct_observation_ticks() -> None:
    study = _study_with(
        ReligionLikeProfile(
            "p",
            ("myth", "rite", "norm"),
            ("myths", "rituals", "norms"),
            3,
            1,
            2,
            ("myths",),
        )
    )
    rows = {
        32: (
            _row("alice", "myths", "myth", "alice-myth"),
            _row(
                "alice",
                "rituals",
                "rite",
                "alice-rite",
                witnesses=((4, "one"),),
            ),
            _row("alice", "norms", "norm", "alice-norm"),
        )
    }
    series = ReligionLikeSeries(
        run_id=RUN,
        study_digest=study.digest,
        boundaries=tuple(
            _boundary(
                tick,
                owners=("alice",),
                rows=rows.get(tick, ()),
                lanes=("myths", "rituals", "norms"),
                study=study,
            )
            for tick in range(33)
        ),
        final_committed_tick=32,
    )
    report = build_religion_like_systems_report(series, study=study)
    assert report.profile_windows[0].outcome == (
        "not_matched_in_retained_evidence"
    )


def test_receipt_observed_at_32_belongs_to_second_window() -> None:
    study = _study_with(
        ReligionLikeProfile(
            "p",
            ("myth", "rite", "norm"),
            ("myths", "rituals", "norms"),
            3,
            1,
            2,
            ("myths",),
        )
    )
    rows = {
        33: (
            _row("alice", "myths", "myth", "alice-myth"),
            _row(
                "alice",
                "rituals",
                "rite",
                "alice-rite",
                witnesses=((32, "straddle"),),
            ),
            _row("alice", "norms", "norm", "alice-norm"),
        ),
        64: (
            _row("alice", "myths", "myth", "alice-myth"),
            _row(
                "alice",
                "rituals",
                "rite",
                "alice-rite",
                witnesses=((32, "straddle"), (40, "later")),
            ),
            _row("alice", "norms", "norm", "alice-norm"),
        ),
    }
    series = ReligionLikeSeries(
        run_id=RUN,
        study_digest=study.digest,
        boundaries=tuple(
            _boundary(
                tick,
                owners=("alice",),
                rows=rows.get(tick, ()),
                lanes=("myths", "rituals", "norms"),
                study=study,
            )
            for tick in range(65)
        ),
        final_committed_tick=64,
    )
    report = build_religion_like_systems_report(series, study=study)
    assert report.window("p", 0).outcome != "matched"  # type: ignore[union-attr]
    assert report.window("p", 32).outcome == "matched"  # type: ignore[union-attr]


def test_disjoint_owner_bundles_do_not_pool() -> None:
    study = _study_with(
        ReligionLikeProfile(
            "p",
            ("myth", "rite", "norm", "symbol", "group", "inst"),
            ("myths", "rituals", "norms", "symbols", "identity", "institutions"),
            6,
            2,
            2,
            ("myths", "symbols", "institutions"),
        )
    )
    rows = {
        32: _atom_rows(
            "alice",
            (("myths", "myth"), ("rituals", "rite"), ("norms", "norm")),
        )
        + _atom_rows(
            "bob",
            (("symbols", "symbol"), ("identity", "group"), ("institutions", "inst")),
        )
    }
    series = ReligionLikeSeries(
        run_id=RUN,
        study_digest=study.digest,
        boundaries=tuple(
            _boundary(
                tick,
                owners=("alice", "bob"),
                rows=rows.get(tick, ()),
                lanes=(
                    "myths",
                    "rituals",
                    "norms",
                    "symbols",
                    "identity",
                    "institutions",
                ),
                study=study,
            )
            for tick in range(33)
        ),
        final_committed_tick=32,
    )
    report = build_religion_like_systems_report(series, study=study)
    window = report.profile_windows[0]
    assert window.variants == ()
    assert window.outcome == "not_matched_in_retained_evidence"


def test_partial_coverage_is_insufficient_not_negative() -> None:
    study = _study_with(PROFILE_A)
    series = _series(
        owners=("alice",),
        rows_by_tick={32: _atom_rows("alice", (("myths", "myth"), ("norms", "norm")))},
        lanes=("myths", "rituals", "norms"),
        final_tick=32,
        status_by_lane={"rituals": "unavailable"},
        study=study,
    )
    report = build_religion_like_systems_report(series, study=study)
    window = report.profile_windows[0]
    assert window.outcome == "insufficient_coverage"
    assert window.coverage_complete is False
    assert "unavailable_ledger_unavailable" in window.coverage_reason_codes


def test_zero_endpoint_owners_is_insufficient() -> None:
    study = _study_with(PROFILE_A)
    series = _series(
        owners=(),
        rows_by_tick={},
        lanes=("myths", "rituals", "norms"),
        final_tick=32,
        study=study,
    )
    report = build_religion_like_systems_report(series, study=study)
    window = report.profile_windows[0]
    assert window.outcome == "insufficient_coverage"
    assert "no_endpoint_owners" in window.coverage_reason_codes


def test_below_owner_threshold_groups_are_retained() -> None:
    study = _study_with(
        ReligionLikeProfile(
            "p",
            ("myth", "norm", "symbol"),
            ("myths", "norms", "symbols"),
            3,
            3,
            None,
            ("myths", "symbols"),
        )
    )
    rows = {
        32: _atom_rows(
            "alice",
            (("myths", "myth"), ("norms", "norm"), ("symbols", "symbol")),
        )
    }
    series = _series(
        owners=("alice",),
        rows_by_tick=rows,
        lanes=("myths", "norms", "symbols"),
        final_tick=32,
        study=study,
    )
    report = build_religion_like_systems_report(series, study=study)
    variants = report.profile_windows[0].variants
    assert len(variants) == 1
    assert variants[0].status == "below_owner_threshold"
    assert report.profile_windows[0].outcome != "matched"


def _variant(
    profile: str,
    start: int,
    signature: tuple[tuple[str, str], ...],
    owners: tuple[str, ...],
    evidence: tuple[CodedEvidenceRow, ...],
    *,
    node_id: str,
    status: str = "qualified",
) -> PatternVariant:
    return PatternVariant(
        node_id=node_id,
        profile_id=profile,
        start_tick=start,
        end_tick=start + 32,
        signature=signature,
        owner_ids=owners,
        evidence=evidence,
        status=status,
    )


def _window(
    profile: str,
    start: int,
    variants: tuple[PatternVariant, ...],
    *,
    coverage: bool = True,
) -> ProfileWindow:
    return ProfileWindow(
        profile_id=profile,
        start_tick=start,
        end_tick=start + 32,
        endpoint_owner_ids=tuple(
            sorted({owner for variant in variants for owner in variant.owner_ids})
        ),
        excluded_earlier_owners=0,
        outcome="matched" if variants else "not_matched_in_retained_evidence",
        coverage_complete=coverage,
        coverage_reason_codes=(),
        lane_status_counts=(),
        ritual_owner_status=(),
        atom_support=(),
        variants=variants,
    )


def test_lineage_links_only_exact_anchor_rows() -> None:
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    prior = _variant(
        "p",
        0,
        (("myths", "myth"),),
        ("alice",),
        (shared,),
        node_id="rls-prior",
    )
    current = _variant(
        "p",
        32,
        (("myths", "myth"),),
        ("alice",),
        (shared,),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (prior,)), _window("p", 32, (current,))),
        study=study,
    )
    comparison = panels[0].comparisons[0]
    assert comparison.pair_status == "comparable"
    assert len(comparison.edges) == 1
    edge = comparison.edges[0]
    assert edge.change_kind == "continued"
    assert edge.witnesses[0].kind == "same_native_row"
    assert edge.split_like is False
    assert edge.merge_like is False


def test_shared_ritual_or_norm_cannot_bridge_anchor_lanes() -> None:
    study = _study(anchors=("myths",))
    prior = _variant(
        "p",
        0,
        (("rituals", "rite"), ("norms", "norm")),
        ("alice",),
        (
            _row("alice", "rituals", "rite", "rite-1"),
            _row("alice", "norms", "norm", "norm-1"),
        ),
        node_id="rls-prior",
    )
    current = _variant(
        "p",
        32,
        (("rituals", "rite"), ("norms", "norm")),
        ("alice",),
        (
            _row("alice", "rituals", "rite", "rite-1"),
            _row("alice", "norms", "norm", "norm-1"),
        ),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (prior,)), _window("p", 32, (current,))),
        study=study,
    )
    assert panels[0].comparisons[0].edges == ()


def test_symbol_revision_change_without_signature_change() -> None:
    study = _study(anchors=("symbols",))
    prior_row = _row("alice", "symbols", "symbol", "symbol-1", sense=1)
    current_row = _row("alice", "symbols", "symbol", "symbol-1", sense=2)
    prior = _variant(
        "p", 0, (("symbols", "symbol"),), ("alice",), (prior_row,),
        node_id="rls-prior",
    )
    current = _variant(
        "p", 32, (("symbols", "symbol"),), ("alice",), (current_row,),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (prior,)), _window("p", 32, (current,))),
        study=study,
    )
    edge = panels[0].comparisons[0].edges[0]
    assert edge.change_kind == "continued"
    assert edge.symbol_revision_changes[0].previous_revision == 1
    assert edge.symbol_revision_changes[0].current_revision == 2


def test_narrative_parent_child_edge_and_prewindow_child_rejected() -> None:
    study = _study(anchors=("myths",))
    parent_ref = NativeSourceRef(
        run_id=RUN, owner_id="alice", source_kind="narrative", native_id="parent"
    )
    prior_row = _row("alice", "myths", "myth", "parent")
    child_row = _row(
        "alice",
        "myths",
        "myth",
        "child",
        parents=(parent_ref,),
        first=32,
    )
    prior = _variant(
        "p", 0, (("myths", "myth"),), ("alice",), (prior_row,),
        node_id="rls-prior",
    )
    current = _variant(
        "p", 32, (("myths", "myth"),), ("alice",), (child_row,),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (prior,)), _window("p", 32, (current,))),
        study=study,
    )
    edge = panels[0].comparisons[0].edges[0]
    assert edge.witnesses[0].kind == "narrative_parent_child"

    early_child = _row(
        "alice",
        "myths",
        "myth",
        "child",
        parents=(parent_ref,),
        first=10,
    )
    early = _variant(
        "p", 32, (("myths", "myth"),), ("alice",), (early_child,),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (prior,)), _window("p", 32, (early,))),
        study=study,
    )
    assert panels[0].comparisons[0].edges == ()


def test_partial_pair_keeps_edge_but_not_branching() -> None:
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    prior = _variant(
        "p", 0, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-prior",
    )
    current = _variant(
        "p", 32, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-current",
    )
    panels = build_religion_like_lineage(
        (
            _window("p", 0, (prior,), coverage=False),
            _window("p", 32, (current,), coverage=False),
        ),
        study=study,
    )
    comparison = panels[0].comparisons[0]
    assert comparison.pair_status == "partial_coverage"
    assert len(comparison.edges) == 1
    assert comparison.edges[0].split_like is None
    assert comparison.edges[0].merge_like is None
    assert comparison.no_observed_successor is None
    assert comparison.no_observed_predecessor is None


def test_split_and_merge_flags() -> None:
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    left = _variant(
        "p",
        0,
        (("myths", "myth"), ("norms", "norm")),
        ("alice",),
        (shared, _row("alice", "norms", "norm", "norm-1")),
        node_id="rls-left",
    )
    right = _variant(
        "p",
        0,
        (("myths", "myth"), ("symbols", "symbol")),
        ("alice",),
        (shared, _row("alice", "symbols", "symbol", "symbol-1")),
        node_id="rls-right",
    )
    target = _variant(
        "p",
        32,
        (("myths", "myth"),),
        ("alice",),
        (shared,),
        node_id="rls-target",
    )
    panels = build_religion_like_lineage(
        (
            _window("p", 0, (left, right)),
            _window("p", 32, (target,)),
        ),
        study=study,
    )
    comparison = panels[0].comparisons[0]
    assert all(edge.merge_like for edge in comparison.edges)
    assert len(comparison.no_observed_predecessor or ()) == 0


def test_missing_window_is_never_bridged() -> None:
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    first = _variant(
        "p", 0, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-a",
    )
    later = _variant(
        "p", 64, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-b",
    )
    panels = build_religion_like_lineage(
        (_window("p", 0, (first,)), _window("p", 64, (later,))),
        study=study,
    )
    assert panels[0].comparisons == ()


def test_appending_a_later_window_preserves_prefix() -> None:
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    nodes = tuple(
        _variant(
            "p",
            start,
            (("myths", "myth"),),
            ("alice",),
            (shared,),
            node_id=f"rls-{start}",
        )
        for start in (0, 32, 64)
    )
    prefix = build_religion_like_lineage(
        (_window("p", 0, (nodes[0],)), _window("p", 32, (nodes[1],))),
        study=study,
    )
    extended = build_religion_like_lineage(
        tuple(
            _window("p", start, (node,))
            for start, node in zip((0, 32, 64), nodes, strict=True)
        ),
        study=study,
    )
    assert prefix[0].comparisons[0] == extended[0].comparisons[0]
    assert extended[0].comparisons[0].edges[0].source_node_id == "rls-0"


def test_lineage_budget_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import analysis.religion_like_lineage as lineage

    monkeypatch.setattr(lineage, "MAX_LINEAGE_UNITS", 1)
    study = _study(anchors=("myths",))
    shared = _row("alice", "myths", "myth", "myth-1")
    prior = _variant(
        "p", 0, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-prior",
    )
    current = _variant(
        "p", 32, (("myths", "myth"),), ("alice",), (shared,),
        node_id="rls-current",
    )
    with pytest.raises(ReligionLikeReportError):
        build_religion_like_lineage(
            (_window("p", 0, (prior,)), _window("p", 32, (current,))),
            study=study,
        )
