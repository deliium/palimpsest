"""V4-58 family, evidence and projection contract."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.observer_diplomacy_conflict_service import (
    ObserverDiplomacyConflictQuery,
    ObserverDiplomacyConflictReadService,
)
from observer.diplomacy_conflict import (
    OBSERVER_DIPLOMACY_CONFLICT_FAMILIES,
    ObserverDiplomacyConflictAuthority,
    ObserverDiplomacyConflictFamily,
    ObserverDiplomacyConflictGate,
    observer_diplomacy_conflict_family,
)
from simulation.observer_diplomacy_conflict_evidence import (
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictLink,
    ObserverDiplomacyConflictOccurrence,
    ObserverDiplomacyConflictSourceAnchor,
)
from simulation.observer_v4_facts import (
    ObserverV4FactAvailability,
    ObserverV4FactFamily,
    ObserverV4Facts,
    ObserverV4RouteRow,
)

pytestmark = pytest.mark.unit

RUN = "run-v458"
BOUNDARY = 5
PREDECESSOR = "a" * 64
DIGEST = "b" * 64


class _Proof:
    resolved_tick = BOUNDARY
    resolved_through_sequence = None
    predecessor_commit_hash = PREDECESSOR


class _History:
    def __init__(self, facts: ObserverV4Facts | None = None) -> None:
        self.v4_facts = facts
        self.v4_proof = _Proof()
        self.events = ()


class _Observer:
    def __init__(self, facts: ObserverV4Facts | None = None) -> None:
        self.facts = facts
        self.calls = 0

    async def resolve_v4_history(self, run_id: str, **_: object) -> _History:
        self.calls += 1
        return _History(self.facts)


class _Reader:
    def __init__(self, snapshot: object) -> None:
        self.snapshot = snapshot
        self.calls = 0

    def read_snapshot(self, run_id: str) -> object:
        self.calls += 1
        return self.snapshot


class _Evidence:
    def __init__(self, evidence: ObserverDiplomacyConflictEvidence) -> None:
        self.evidence = evidence

    def read(
        self, run_id: str, boundary_tick: int
    ) -> ObserverDiplomacyConflictEvidence | None:
        if run_id == RUN and boundary_tick == BOUNDARY:
            return self.evidence
        return None


def _borders() -> SimpleNamespace:
    claims = (
        SimpleNamespace(
            claim_token="claim-1",
            owner_token="owner-1",
            domain_token="domain-1",
            location_tokens=("bloc-1",),
            boundary_edge_tokens=(),
            status="asserted",
            strength=0.5,
        ),
        SimpleNamespace(
            claim_token="claim-2",
            owner_token="owner-2",
            domain_token="domain-2",
            location_tokens=("bloc-1",),
            boundary_edge_tokens=(),
            status="asserted",
            strength=0.5,
        ),
    )
    disputes = (
        SimpleNamespace(
            dispute_token="dispute-1",
            domain_token="domain-1",
            counterparty_token="owner-2",
            contested_location_tokens=("bloc-1",),
            status="disputed",
        ),
    )
    agreements = (
        SimpleNamespace(
            agreement_token="agreement-1",
            domain_token="domain-1",
            counterparty_token="owner-2",
            provision_tokens=("access",),
            status="agreed",
            recognition="mutual",
            effective_tick=1,
            expiry_tick=None,
        ),
    )
    patterns = (
        SimpleNamespace(
            pattern_token="pattern-1",
            domain_token="domain-1",
            location_tokens=("bloc-1",),
            pattern="claim_dominant",
            physical_actions=1,
            claim_count=2,
            agreement_count=1,
            dispute_count=1,
        ),
    )
    return SimpleNamespace(
        run_id=RUN,
        publication_id="borders-pub-1",
        digest=DIGEST,
        summary=SimpleNamespace(coverage="complete"),
        claims=claims,
        disputes=disputes,
        agreements=agreements,
        physical=(),
        patterns=patterns,
    )


def _evidence(snapshot: object) -> ObserverDiplomacyConflictEvidence:
    return ObserverDiplomacyConflictEvidence(
        run_id=RUN,
        boundary_tick=BOUNDARY,
        predecessor_commit_hash=PREDECESSOR,
        sources=(
            ObserverDiplomacyConflictSourceAnchor(
                source_family="borders",
                publication_id="borders-pub-1",
                digest=DIGEST,
            ),
        ),
        links=(
            ObserverDiplomacyConflictLink(
                row_id="agreement-1",
                link_kind="declared",
                occurrence=ObserverDiplomacyConflictOccurrence(
                    event_id="event-1", tick=2, sequence=3
                ),
            ),
        ),
        deliveries=(),
    )


def _service(
    *,
    facts: ObserverV4Facts | None = None,
    borders: object | None = None,
    evidence: ObserverDiplomacyConflictEvidence | None = None,
) -> tuple[ObserverDiplomacyConflictReadService, _Observer, _Reader | None]:
    observer = _Observer(facts)
    reader = _Reader(borders) if borders is not None else None
    service = ObserverDiplomacyConflictReadService(
        observer,  # type: ignore[arg-type]
        borders_reader=reader,
        diplomacy_reader=None,
        organized_conflict_reader=None,
        migration_reader=None,
        representation_reader=None,
        evidence_reader=None if evidence is None else _Evidence(evidence),
        cursor_codec=None,
        max_page_size=50,
    )
    return service, observer, reader


def test_family_table_is_closed_and_gate_split() -> None:
    assert len(OBSERVER_DIPLOMACY_CONFLICT_FAMILIES) == 13
    assert {
        spec.family for spec in OBSERVER_DIPLOMACY_CONFLICT_FAMILIES
    } == set(ObserverDiplomacyConflictFamily)
    inspection = {
        spec.family
        for spec in OBSERVER_DIPLOMACY_CONFLICT_FAMILIES
        if spec.gate is ObserverDiplomacyConflictGate.OBJECTIVE_INSPECTION
    }
    assert inspection == {ObserverDiplomacyConflictFamily.ROUTE_BLOCKAGES}
    assert (
        observer_diplomacy_conflict_family("physical_control").authority
        is ObserverDiplomacyConflictAuthority.OBJECTIVE
    )
    assert (
        observer_diplomacy_conflict_family(
            "physical_control"
        ).gate
        is ObserverDiplomacyConflictGate.SUBJECTIVE_DEBUG
    )
    assert observer_diplomacy_conflict_family(
        "analytical_society_boundary"
    ).authority is ObserverDiplomacyConflictAuthority.ANALYTICAL


@pytest.mark.asyncio
async def test_border_families_keep_distinct_claims_and_coincident_anchors() -> None:
    snapshot = _borders()
    service, _, reader = _service(
        borders=snapshot, evidence=_evidence(snapshot)
    )
    spec = observer_diplomacy_conflict_family("territorial_claims")
    page = await service.read(RUN, spec, ObserverDiplomacyConflictQuery(tick=BOUNDARY))
    assert reader is not None and reader.calls == 1
    assert page.coverage.status == "available"
    assert [item.row_id for item in page.items] == ["claim-1", "claim-2"]
    assert page.items[0].anchors[0].token == "bloc-1"
    assert page.items[1].anchors[0].token == "bloc-1"
    assert page.authority == "SUBJECTIVE"

    disputed = await service.read(
        RUN,
        observer_diplomacy_conflict_family("disputed_claims"),
        ObserverDiplomacyConflictQuery(tick=BOUNDARY),
    )
    assert [item.row_id for item in disputed.items] == ["dispute-1"]
    assert disputed.items[0].status == "disputed"


@pytest.mark.asyncio
async def test_evidence_digest_mismatch_is_outside_coverage() -> None:
    snapshot = _borders()
    evidence = _evidence(snapshot)
    evidence = ObserverDiplomacyConflictEvidence(
        run_id=evidence.run_id,
        boundary_tick=evidence.boundary_tick,
        predecessor_commit_hash=evidence.predecessor_commit_hash,
        sources=(
            ObserverDiplomacyConflictSourceAnchor(
                source_family="borders",
                publication_id="borders-pub-1",
                digest="c" * 64,
            ),
        ),
    )
    service, _, _ = _service(borders=snapshot, evidence=evidence)
    page = await service.read(
        RUN,
        observer_diplomacy_conflict_family("territorial_claims"),
        ObserverDiplomacyConflictQuery(tick=BOUNDARY),
    )
    assert page.coverage.status == "outside_coverage"
    assert page.items == ()


@pytest.mark.asyncio
async def test_route_blockages_include_only_closed_routes() -> None:
    facts = ObserverV4Facts(
        family=ObserverV4FactFamily.ROUTES,
        availability=ObserverV4FactAvailability.AVAILABLE,
        rows=(
            ObserverV4RouteRow(
                key="route-a",
                origin_id="loc-1",
                destination_id="loc-2",
                status="closed",
                seasonal_availability="open",
                blockage_cause="weather",
                duration_ticks=1,
                capacity=1,
                risk=0.0,
                infrastructure_quality=1.0,
            ),
            ObserverV4RouteRow(
                key="route-b",
                origin_id="loc-2",
                destination_id="loc-3",
                status="restricted",
                seasonal_availability="open",
                blockage_cause="none",
                duration_ticks=1,
                capacity=1,
                risk=0.0,
                infrastructure_quality=1.0,
            ),
        ),
    )
    service, _, _ = _service(facts=facts)
    page = await service.read(
        RUN,
        observer_diplomacy_conflict_family("route_blockages"),
        ObserverDiplomacyConflictQuery(tick=BOUNDARY),
    )
    assert [item.row_id for item in page.items] == ["route-a"]
    assert page.items[0].anchors[0].anchor_type == "route_edge"
    assert page.authority == "OBJECTIVE"
