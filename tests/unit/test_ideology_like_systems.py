# mypy: ignore-errors
"""Detached ideology-like systems report: uptake, lineage, persistence."""

from __future__ import annotations

import pytest

from analysis.ideology_like_systems import (
    IdeologyLikeSystemsReport,
    build_ideology_like_systems_report,
)
from memory.beliefs import (
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    SemanticClaim,
)
from simulation.ideology_belief_evidence import (
    ActivationSupport,
    ActivationWitness,
    BeliefAtom,
    BeliefThemeCodebook,
    BeliefThemeSelector,
    CodedBeliefRow,
    DeliveryRow,
    IdeologyBeliefBoundary,
    IdeologyBeliefCoverage,
    IdeologyBeliefSeries,
    OwnerBeliefPortfolio,
    PortfolioCounts,
)

pytestmark = pytest.mark.unit

A = BeliefAtom(theme="legitimate_authority", issue_id="authority", value_id="a")
B = BeliefAtom(
    theme="resource_distribution", issue_id="resources", value_id="communal"
)
C = BeliefAtom(theme="group_identity", issue_id="identity", value_id="insider")
D = BeliefAtom(
    theme="acceptable_behavior", issue_id="behavior", value_id="sharing"
)


def _codebook() -> BeliefThemeCodebook:
    items = (A, B, C, D)
    return BeliefThemeCodebook(
        entries=tuple(
            BeliefThemeSelector(
                theme=item.theme,
                issue_id=item.issue_id,
                value_id=item.value_id,
                semantic_claim=SemanticClaim(
                    subject=ClaimSubject(
                        kind=ClaimSubjectKind.CONCEPT, concept=item.issue_id
                    ),
                    predicate="value",
                    value=ClaimValue(
                        kind=BeliefValueKind.TEXT, text_value=item.value_id
                    ),
                ),
            )
            for item in items
        )
    )


def _row(owner: str, item: BeliefAtom, *, source: str = "semantic") -> CodedBeliefRow:
    return CodedBeliefRow(
        owner_id=owner,
        atom=item,
        source_kind=source,
        belief_id=f"b-{owner}-{item.issue_id}-{item.value_id}-{source}",
        revision_id=(
            f"r-{owner}-{item.issue_id}-{item.value_id}"
            if source == "semantic"
            else None
        ),
    )


def _portfolio(owner: str, atoms: list[BeliefAtom]) -> OwnerBeliefPortfolio:
    rows = [_row(owner, item) for item in atoms]
    return OwnerBeliefPortfolio(
        owner_id=owner,
        observed=True,
        rows=tuple(rows),
        counts=PortfolioCounts(
            native_heads=len(rows),
            coded_rows=len(rows),
            inactive_heads=0,
            opaque_rows=0,
            unmatched_rows=0,
            duplicate_projections=0,
            below_threshold=0,
        ),
    )


def _delivery(
    *,
    event: str,
    tick: int,
    sender: str,
    recipient: str,
    atom: BeliefAtom,
    root: str = "root-1",
    hop: int = 0,
) -> DeliveryRow:
    return DeliveryRow(
        event_id=event,
        tick=tick,
        sequence=0,
        sender_id=sender,
        recipient_id=recipient,
        communication_id=root,
        declared_root=root,
        hop_count=hop,
        atoms=(atom,),
    )


def _support(
    *,
    event: str,
    speaker: str,
    root: str,
    source_tick: int,
) -> ActivationSupport:
    return ActivationSupport(
        event_id=event,
        speaker_id=speaker,
        communication_id=root,
        transmission_root_id=f"tr-{event}",
        declared_root=root,
        source_tick=source_tick,
        memory_id=f"m-{event}",
    )


def _witness(
    *,
    owner: str,
    atom: BeliefAtom,
    boundary_tick: int,
    support: ActivationSupport | None,
    unresolved: int = 0,
) -> ActivationWitness:
    return ActivationWitness(
        owner_id=owner,
        belief_id=f"b-{owner}-{atom.issue_id}-{atom.value_id}",
        revision_id=f"r-{owner}-{atom.issue_id}-{atom.value_id}",
        atom=atom,
        logical_tick=boundary_tick - 1,
        supports=() if support is None else (support,),
        unresolved_support_count=unresolved,
    )


def _series(
    *,
    end_tick: int,
    owners_at,
    living_at=None,
    deliveries: dict[int, tuple[DeliveryRow, ...]] | None = None,
    witnesses: dict[int, tuple[ActivationWitness, ...]] | None = None,
    observed_at=None,
    extra_atoms: dict[str, tuple[BeliefAtom, ...]] | None = None,
) -> IdeologyBeliefSeries:
    boundaries: list[IdeologyBeliefBoundary] = []
    for tick in range(end_tick + 1):
        owners = owners_at(tick)
        living = (
            tuple(sorted(owners))
            if living_at is None
            else tuple(sorted(living_at(tick)))
        )
        observed = owners if observed_at is None else observed_at(tick)
        portfolios = [
            _portfolio(
                owner,
                [*atoms, *(extra_atoms or {}).get(owner, ())],
            )
            for owner, atoms in sorted(owners.items())
            if owner in observed
        ]
        boundaries.append(
            IdeologyBeliefBoundary(
                run_id="run-1",
                boundary_tick=tick,
                revision=tick,
                codebook_digest=_codebook().digest,
                living_owners=living,
                portfolios=tuple(portfolios),
                activation_witnesses=(witnesses or {}).get(tick, ()),
                deliveries=(deliveries or {}).get(tick, ()),
                coverage=IdeologyBeliefCoverage(
                    living_owners=len(living),
                    observed_owners=len(portfolios),
                    native_heads=sum(
                        item.counts.native_heads for item in portfolios
                    ),
                    coded_rows=sum(item.counts.coded_rows for item in portfolios),
                ),
            )
        )
    return IdeologyBeliefSeries(
        run_id="run-1",
        codebook_digest=_codebook().digest,
        boundaries=tuple(boundaries),
    )


def _window(report: IdeologyLikeSystemsReport, start: int):
    return next(item for item in report.windows if item.window_start == start)


def _cluster(report: IdeologyLikeSystemsReport, start: int, core):
    window = _window(report, start)
    target = frozenset(core)
    return next(
        item for item in window.clusters if frozenset(item.cluster.core) == target
    )


def test_exact_uptake_is_distinguished_from_delivery_only() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {
            "o1": [A, B],
            "o2": [A, B] if tick >= 2 else [B],
        }

    support = _support(event="e1", speaker="o1", root="root-1", source_tick=0)
    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
            witnesses={
                2: (
                    _witness(owner="o2", atom=A, boundary_tick=2, support=support),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 1
    assert cluster.transmission.delivery_only == 0
    assert cluster.transmission.uptake_rate_milli == 1000
    assert cluster.transmission_status == "transmission_observed"


def test_delivery_without_activation_support_is_delivery_only() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 4 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 0
    assert cluster.transmission.delivery_only == 1
    assert cluster.transmission.uptake_rate_milli == 0
    assert cluster.transmission_status == "not_observed"


def test_recipient_already_holding_is_not_in_uptake_denominator() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.already_held == 1
    assert cluster.transmission.uptake_rate_milli is None


def test_competing_roots_downgrade_to_unknown() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 2 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A,
                        root="root-1",
                    ),
                    _delivery(
                        event="e2", tick=0, sender="o1", recipient="o2", atom=A,
                        root="root-2",
                    ),
                )
            },
            witnesses={
                2: (
                    ActivationWitness(
                        owner_id="o2",
                        belief_id="b-o2-authority-a",
                        revision_id="r-o2-authority-a",
                        atom=A,
                        logical_tick=1,
                        supports=(
                            _support(
                                event="e1", speaker="o1", root="root-1",
                                source_tick=0,
                            ),
                            _support(
                                event="e2", speaker="o1", root="root-2",
                                source_tick=0,
                            ),
                        ),
                        unresolved_support_count=0,
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 0
    assert cluster.transmission.unknown == 2


def test_later_supported_relay_replaces_representative_without_extra_root() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 3 else [B]}

    support = _support(event="e2", speaker="o1", root="root-1", source_tick=1)
    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A,
                        root="root-1",
                    ),
                ),
                2: (
                    _delivery(
                        event="e2", tick=1, sender="o1", recipient="o2", atom=A,
                        root="root-1", hop=1,
                    ),
                ),
            },
            witnesses={
                3: (
                    _witness(owner="o2", atom=A, boundary_tick=3, support=support),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 1
    assert cluster.transmission.repeats == 1
    assert cluster.transmission.relay_count == 1
    assert report.windows[0].totals.supported == 1


def test_run_wide_uptake_outside_extent_does_not_mask_cluster() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        if tick < 2:
            return {"o1": [A, B], "o2": [A, B], "o3": [C]}
        return {"o1": [A, B], "o2": [A, B], "o3": [A, C]}

    support = _support(event="e1", speaker="o1", root="root-1", source_tick=0)
    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o3", atom=A
                    ),
                )
            },
            witnesses={
                2: (
                    _witness(owner="o3", atom=A, boundary_tick=2, support=support),
                )
            },
        )
    )
    assert report.windows[0].totals.supported == 1
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 0
    assert cluster.transmission_status != "transmission_observed"


def test_stable_core_with_holder_turnover_links_and_persists() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        if tick <= 32:
            return {"o1": [A, B], "o2": [A, B]}
        return {"o2": [A, B], "o3": [A, B]}

    def living(tick: int) -> tuple[str, ...]:
        return ("o1", "o2") if tick <= 32 else ("o2", "o3")

    report = build_ideology_like_systems_report(
        _series(end_tick=64, owners_at=owners, living_at=living)
    )
    transition = next(
        row for row in report.transitions if row.kind == "linked"
    )
    assert transition.member_jaccard_numerator == 1
    assert transition.member_jaccard_denominator == 3
    assert transition.member_jaccard_milli == 333
    assert transition.joined_holders == ("o3",)
    assert transition.left_holders == ("o1",)
    assert transition.left_observed_population == ("o1",)
    episode = report.persistence_episodes[0]
    assert episode.count == 2
    assert episode.span_ticks == 64
    assert episode.start_censored is True
    assert episode.end_censored is True


def test_issue_value_replacement_at_threshold_is_linked() -> None:
    replacement = BeliefAtom(
        theme="legitimate_authority", issue_id="authority", value_id="b"
    )

    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        if tick <= 32:
            return {"o1": [A, B, C], "o2": [A, B, C]}
        return {"o1": [replacement, B, C], "o2": [replacement, B, C]}

    report = build_ideology_like_systems_report(
        _series(end_tick=64, owners_at=owners)
    )
    linked = [row for row in report.transitions if row.kind == "linked"]
    assert len(linked) == 1
    row = linked[0]
    assert row.jaccard_milli == 500
    assert row.issue_replacements[0].issue_id == "authority"
    assert row.issue_replacements[0].from_value_id == "a"
    assert row.issue_replacements[0].to_value_id == "b"


def test_non_reciprocal_tie_is_ambiguous() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        if tick <= 32:
            return {
                "o1": [A, B],
                "o2": [A, B],
                "o3": [A, C],
                "o4": [A, C],
            }
        return {
            "o1": [A, B, C],
            "o2": [A, B, C],
            "o3": [A, B, C],
            "o4": [A, B, C],
        }

    report = build_ideology_like_systems_report(
        _series(end_tick=64, owners_at=owners)
    )
    kinds = {row.kind for row in report.transitions}
    assert "ambiguous" in kinds


def test_no_matching_core_and_newly_observed_are_explicit() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        if tick <= 32:
            return {"o1": [A, B], "o2": [A, B]}
        return {"o1": [C, D], "o2": [C, D]}

    report = build_ideology_like_systems_report(
        _series(end_tick=64, owners_at=owners)
    )
    kinds = {row.kind for row in report.transitions}
    assert "no_matching_core" in kinds
    assert "newly_observed" in kinds


def test_incomplete_structure_censors_lineage() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B]}

    def observed(tick: int) -> tuple[str, ...]:
        return ("o1", "o2") if tick <= 32 else ("o2",)

    report = build_ideology_like_systems_report(
        _series(end_tick=64, owners_at=owners, observed_at=observed)
    )
    assert any(
        row.reason_code == "structure_incomplete"
        for row in report.censored_transitions
    )
    assert report.coverage_status == "partial"


def test_report_cap_omits_window_and_records_explicit_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import analysis.ideology_like_systems as systems

    monkeypatch.setattr(systems, "MAX_CLUSTER_OBSERVATIONS", 0)

    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B]}

    report = build_ideology_like_systems_report(
        _series(end_tick=32, owners_at=owners)
    )
    assert report.windows == ()
    assert report.coverage_status == "unavailable"
    assert "analysis_cap" in report.coverage_reason_codes


def test_known_empty_run_has_no_windows() -> None:
    report = build_ideology_like_systems_report(
        _series(end_tick=16, owners_at=lambda tick: {})
    )
    assert report.windows == ()
    assert report.coverage_status == "unavailable"
    assert "no_complete_window" in report.coverage_reason_codes


def test_contested_recipient_issue_is_unknown() -> None:
    other = BeliefAtom(
        theme="legitimate_authority", issue_id="authority", value_id="b"
    )

    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
            extra_atoms={"o2": (A, other)},
        )
    )
    assert _window(report, 0).totals.unknown == 1
    assert _window(report, 0).totals.supported == 0


def test_unresolved_support_link_is_unknown() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 2 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
            witnesses={
                2: (
                    _witness(
                        owner="o2",
                        atom=A,
                        boundary_tick=2,
                        support=_support(
                            event="e1", speaker="o1", root="root-1", source_tick=0
                        ),
                        unresolved=1,
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 0
    assert cluster.transmission.unknown == 1


def test_wrong_event_witness_is_delivery_only() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 2 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2",
                        atom=A, root="root-1",
                    ),
                    _delivery(
                        event="e2", tick=0, sender="o1", recipient="o2",
                        atom=A, root="root-2",
                    ),
                )
            },
            witnesses={
                2: (
                    _witness(
                        owner="o2",
                        atom=A,
                        boundary_tick=2,
                        support=_support(
                            event="e2",
                            speaker="o1",
                            root="root-2",
                            source_tick=0,
                        ),
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 1
    assert cluster.transmission.delivery_only == 1


def test_wrong_speaker_or_source_tick_is_unknown() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 2 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
            witnesses={
                2: (
                    _witness(
                        owner="o2",
                        atom=A,
                        boundary_tick=2,
                        support=_support(
                            event="e1",
                            speaker="not-the-sender",
                            root="root-1",
                            source_tick=9,
                        ),
                    ),
                )
            },
        )
    )
    cluster = _cluster(report, 0, (A, B))
    assert cluster.transmission.supported == 0
    assert cluster.transmission.unknown == 1


def test_missing_final_recipient_observation_is_unknown() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [A, B] if tick >= 2 else [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            observed_at=lambda tick: (
                {"o1", "o2"} if tick != 2 else {"o1"}
            ),
            deliveries={
                1: (
                    _delivery(
                        event="e1", tick=0, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
        )
    )
    assert _window(report, 0).totals.unknown == 1


def test_run_end_delivery_is_right_censored() -> None:
    def owners(tick: int) -> dict[str, list[BeliefAtom]]:
        return {"o1": [A, B], "o2": [B]}

    report = build_ideology_like_systems_report(
        _series(
            end_tick=32,
            owners_at=owners,
            deliveries={
                32: (
                    _delivery(
                        event="e1", tick=31, sender="o1", recipient="o2", atom=A
                    ),
                )
            },
        )
    )
    assert _window(report, 0).totals.right_censored == 1
    assert _window(report, 0).totals.supported == 0
