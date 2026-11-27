# mypy: ignore-errors
"""Detached ideology-like cluster detection and social clustering."""

from __future__ import annotations

import pytest

from analysis.ideology_like_clusters import (
    BeliefCluster,
    detect_window_clusters,
)
from memory.beliefs import (
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    SemanticClaim,
)
from simulation.ideology_belief_evidence import (
    BeliefAtom,
    BeliefThemeCodebook,
    BeliefThemeSelector,
    CodedBeliefRow,
    CompleteBeliefWindow,
    DeliveryRow,
    IdeologyBeliefBoundary,
    IdeologyBeliefCoverage,
    OwnerBeliefPortfolio,
    PortfolioCounts,
)

pytestmark = pytest.mark.unit


def atom(theme: str, index: int, value: str = "a") -> BeliefAtom:
    return BeliefAtom(theme=theme, issue_id=f"i{index}", value_id=value)


A = atom("legitimate_authority", 0)
B = atom("resource_distribution", 1)
C = atom("group_identity", 2)
D = atom("acceptable_behavior", 3)


def codebook() -> BeliefThemeCodebook:
    atoms = (A, B, C, D)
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
            for item in atoms
        )
    )


def row(
    owner: str, item: BeliefAtom, *, source: str = "semantic", suffix: str = ""
) -> CodedBeliefRow:
    return CodedBeliefRow(
        owner_id=owner,
        atom=item,
        source_kind=source,
        belief_id=f"b-{owner}-{item.issue_id}-{item.value_id}-{source}{suffix}",
        revision_id=(
            f"r-{owner}-{item.issue_id}-{item.value_id}{suffix}"
            if source == "semantic"
            else None
        ),
    )


def portfolio(owner: str, rows: list[CodedBeliefRow]) -> OwnerBeliefPortfolio:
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


def boundary(
    tick: int,
    owners: dict[str, list[BeliefAtom]],
    *,
    living: tuple[str, ...] | None = None,
    deliveries: tuple[DeliveryRow, ...] = (),
    contested: dict[str, list[tuple[BeliefAtom, BeliefAtom]]] | None = None,
) -> IdeologyBeliefBoundary:
    portfolios: list[OwnerBeliefPortfolio] = []
    for owner, atoms in owners.items():
        rows = [row(owner, item) for item in atoms]
        for first, second in (contested or {}).get(owner, []):
            rows.append(row(owner, first, suffix="x"))
            rows.append(row(owner, second, suffix="y"))
        portfolios.append(portfolio(owner, rows))
    living_owners = tuple(sorted(living if living is not None else owners))
    coverage = IdeologyBeliefCoverage(
        living_owners=len(living_owners),
        observed_owners=len(portfolios),
        native_heads=sum(item.counts.native_heads for item in portfolios),
        coded_rows=sum(item.counts.coded_rows for item in portfolios),
    )
    return IdeologyBeliefBoundary(
        run_id="run-1",
        boundary_tick=tick,
        revision=tick,
        codebook_digest=codebook().digest,
        living_owners=living_owners,
        portfolios=tuple(portfolios),
        activation_witnesses=(),
        deliveries=deliveries,
        coverage=coverage,
    )


def window(
    owners: dict[str, list[BeliefAtom]],
    *,
    deliveries_by_tick: dict[int, tuple[DeliveryRow, ...]] | None = None,
    living: tuple[str, ...] | None = None,
    contested: dict[str, list[tuple[BeliefAtom, BeliefAtom]]] | None = None,
    start: int = 0,
) -> CompleteBeliefWindow:
    boundaries = []
    for tick in range(start, start + 33):
        boundaries.append(
            boundary(
                tick,
                owners,
                living=living,
                deliveries=(deliveries_by_tick or {}).get(tick, ()),
                contested=contested,
            )
        )
    return CompleteBeliefWindow(boundaries=tuple(boundaries))


def delivery(
    *,
    sender: str,
    recipient: str,
    atoms: tuple[BeliefAtom, ...] = (),
    tick: int = 1,
    event: str = "evt-1",
    root: str = "comm-root",
    hop: int = 0,
) -> DeliveryRow:
    return DeliveryRow(
        event_id=event,
        tick=tick - 1,
        sequence=0,
        sender_id=sender,
        recipient_id=recipient,
        communication_id=root,
        declared_root=root,
        hop_count=hop,
        atoms=atoms,
    )


def _clusters(
    result: object,
) -> dict[frozenset[BeliefAtom], BeliefCluster]:
    return {
        frozenset(cluster.core): cluster
        for cluster in result.clusters  # type: ignore[attr-defined]
    }


def test_nested_portfolios_share_core_and_compute_coherence() -> None:
    result = detect_window_clusters(
        window({"o1": [A, B], "o2": [A, B, C]})
    )
    clusters = _clusters(result)
    assert set(clusters) == {frozenset((A, B))}
    cluster = clusters[frozenset((A, B))]
    assert cluster.coherence_numerator == 4
    assert cluster.coherence_denominator == 5
    assert cluster.coherence_milli == 800
    assert cluster.owner_ids == ("o1", "o2")
    assert cluster.theme_count == 2


def test_overlapping_cores_are_not_union_bridged() -> None:
    result = detect_window_clusters(
        window(
            {
                "o1": [A, B, C],
                "o2": [A, B, D],
                "o3": [A, C, D],
            }
        )
    )
    cores = set(_clusters(result))
    assert frozenset((A, B)) in cores
    assert frozenset((A, C)) in cores
    assert frozenset((A, D)) in cores
    assert frozenset((A, B, C, D)) not in cores


def test_same_theme_pairs_and_single_owner_do_not_form_clusters() -> None:
    same_theme = atom("legitimate_authority", 4, "b")
    result = detect_window_clusters(
        window({"o1": [A, same_theme, B], "o2": [A, same_theme]})
    )
    assert frozenset((A, same_theme)) not in _clusters(result)
    single = detect_window_clusters(window({"o1": [A, B, C]}))
    assert single.clusters == ()


def test_contested_issue_contributes_neither_value() -> None:
    other = atom("legitimate_authority", 0, "b")
    result = detect_window_clusters(
        window(
            {"o1": [B, C], "o2": [B, C]},
            contested={"o1": [(A, other)]},
        )
    )
    clusters = _clusters(result)
    assert set(clusters) == {frozenset((B, C))}
    # Contested owners cannot contribute the contested issue, but the core is
    # still held by both owners through their unambiguous atoms.
    assert clusters[frozenset((B, C))].owner_ids == ("o1", "o2")


def test_known_empty_complete_window_is_zero_clusters() -> None:
    result = detect_window_clusters(window({}))
    assert result.structure_coverage == "complete"
    assert result.living_count == 0
    assert result.clusters == ()


def test_all_living_owners_unobserved_is_unavailable() -> None:
    result = detect_window_clusters(
        window({}, living=("o1", "o2"))
    )
    assert result.structure_coverage == "unavailable"
    assert result.observed_count == 0


def test_cluster_ids_are_input_order_independent() -> None:
    first = detect_window_clusters(window({"o2": [B, A], "o1": [B, A]}))
    second = detect_window_clusters(window({"o1": [A, B], "o2": [A, B]}))
    assert [c.cluster_id for c in first.clusters] == [
        c.cluster_id for c in second.clusters
    ]


def test_social_clustering_deduplicates_contacts_and_contrasts() -> None:
    deliveries = {
        1: (
            delivery(sender="o1", recipient="o2", event="e1"),
            delivery(sender="o2", recipient="o1", event="e2"),
            delivery(sender="o1", recipient="o3", event="e3"),
        )
    }
    result = detect_window_clusters(
        window(
            {"o1": [A, B], "o2": [A, B], "o3": [C, D]},
            deliveries_by_tick=deliveries,
        )
    )
    cluster = _clusters(result)[frozenset((A, B))]
    social = cluster.social
    assert social.member_count == 2
    assert social.nonmember_count == 1
    assert social.within_observed == 1
    assert social.cross_observed == 1
    assert social.within_denominator == 1
    assert social.cross_denominator == 2
    assert social.contrast_milli == 500


def test_social_clustering_negative_and_zero_cross_cases() -> None:
    negative = detect_window_clusters(
        window(
            {"o1": [A, B], "o2": [A, B], "o3": [C, D]},
            deliveries_by_tick={
                1: (
                    delivery(sender="o1", recipient="o3", event="e1"),
                    delivery(sender="o2", recipient="o3", event="e2"),
                )
            },
        )
    )
    assert _clusters(negative)[frozenset((A, B))].social.contrast_milli == -1000

    no_cross = detect_window_clusters(
        window({"o1": [A, B], "o2": [A, B]})
    )
    social = _clusters(no_cross)[frozenset((A, B))].social
    assert social.cross_denominator == 0
    assert social.contrast_milli is None

    no_contacts = detect_window_clusters(
        window({"o1": [A, B], "o2": [A, B], "o3": [C, D]})
    )
    social = _clusters(no_contacts)[frozenset((A, B))].social
    assert social.within_observed == 0
    assert social.cross_observed == 0
    assert social.contrast_milli == 0


def test_mid_window_membership_uses_complete_case_cohort() -> None:
    deliveries = {1: (delivery(sender="o1", recipient="o2", event="e1"),)}
    result = detect_window_clusters(
        window({"o1": [A, B], "o2": [A, B]}, deliveries_by_tick=deliveries)
    )
    social = _clusters(result)[frozenset((A, B))].social
    assert social.cohort_size == 2
    assert social.member_count == 2
    assert social.within_observed == 1
