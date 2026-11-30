"""Verified retained projections for the V4 observer representations.

Each family reads one already-published immutable artifact through its native
verified store and projects an explicit allowlist. No source document is
serialized wholesale, no analysis is recomputed, and no owner state is joined
across channels.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from api.observer_v4_schemas import (
    AgreementInstrumentRowOut,
    AgreementRowOut,
    AgreementTreatyRowOut,
    AnalyticalMacroSocietyResponseOut,
    AnalyticalOrganizationsResponseOut,
    AnalyticalSupplyNetworksResponseOut,
    AnalyticalTradeResponseOut,
    DisputeRowOut,
    MacroSocietyRowOut,
    OrganizationRowOut,
    RepresentativeRowOut,
    ScientificModelRowOut,
    SubjectiveAgreementsResponseOut,
    SubjectiveDisputesResponseOut,
    SubjectiveRepresentativesResponseOut,
    SubjectiveScientificModelsResponseOut,
    SupplyNetworkRowOut,
    TradeRowOut,
)
from observer.v4_representations import ObserverV4Family
from simulation.observer_evidence_anchor import ObserverEvidenceAnchor

__all__ = [
    "RetainedProjection",
    "RetainedSnapshotReader",
    "project_retained",
]

RetainedRow = (
    AgreementRowOut
    | DisputeRowOut
    | MacroSocietyRowOut
    | OrganizationRowOut
    | RepresentativeRowOut
    | ScientificModelRowOut
    | SupplyNetworkRowOut
    | TradeRowOut
)


class RetainedSnapshotReader(Protocol):
    """Verified one-read surface implemented by each retained store."""

    def read_snapshot(
        self, run_id: str, publication_id: str | None = None
    ) -> object: ...


@dataclass(frozen=True, slots=True)
class RetainedProjection:
    boundary_tick: int
    rows: tuple[RetainedRow, ...]
    completeness: Literal["complete", "partial"]
    publication_id: str | None
    source_digest: str | None
    partial_reason: str | None = None

    def __post_init__(self) -> None:
        if type(self.boundary_tick) is not int or self.boundary_tick < 0:
            raise ValueError("retained_boundary_invalid")
        if self.completeness not in {"complete", "partial"}:
            raise ValueError("retained_completeness_invalid")
        if self.completeness == "partial" and self.partial_reason is None:
            raise ValueError("retained_partial_reason_missing")


def _coverage_complete(observed: int, expected: int) -> bool:
    return expected > 0 and observed == expected


def _token_key(*parts: str) -> str:
    key = ":".join(parts)
    if len(key) <= 256 and key.isascii() and key.isprintable():
        return key
    material = "|".join(parts).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _anchor_digest(snapshot: Any) -> str | None:
    for name in ("digest", "snapshot_digest"):
        value = getattr(snapshot, name, None)
        if isinstance(value, str) and len(value) == 64:
            return value
    return None


def project_retained(
    family: ObserverV4Family,
    snapshot: Any,
    *,
    anchor: ObserverEvidenceAnchor | None = None,
    expected_anchor_boundary: int | None = None,
) -> RetainedProjection:
    """Project one family at the snapshot's own proved boundary."""

    if family is ObserverV4Family.ORGANIZATIONS:
        return _organizations(snapshot)
    if family is ObserverV4Family.REPRESENTATIVES:
        return _representatives(snapshot)
    if family is ObserverV4Family.AGREEMENTS:
        return _agreements(snapshot)
    if family is ObserverV4Family.DISPUTES:
        return _disputes(snapshot)
    if family is ObserverV4Family.TRADE:
        return _trade(snapshot, anchor, expected_anchor_boundary)
    if family is ObserverV4Family.SUPPLY_NETWORKS:
        return _supply(snapshot, anchor, expected_anchor_boundary)
    if family is ObserverV4Family.SCIENTIFIC_MODELS:
        return _science(snapshot, anchor, expected_anchor_boundary)
    if family is ObserverV4Family.MACRO_SOCIETY_ANALYTICS:
        return _macro(snapshot)
    raise ValueError("observer_v4_representation_unknown")


def _organizations(snapshot: Any) -> RetainedProjection:
    candidates = tuple(snapshot.candidates)
    rows = tuple(
        OrganizationRowOut(
            key=row.organization_id,
            organization_id=row.organization_id,
            status=row.status,
            first_tick=row.first_tick,
            last_tick=row.last_tick,
        )
        for row in sorted(candidates, key=lambda item: item.organization_id)
    )
    coverage = snapshot.coverage
    complete = _coverage_complete(coverage.observed, coverage.expected)
    return RetainedProjection(
        boundary_tick=int(snapshot.generated_tick),
        rows=rows,
        completeness="complete" if complete else "partial",
        publication_id=None,
        source_digest=_anchor_digest(snapshot)
        or str(getattr(snapshot, "input_revision", "")),
        partial_reason=None if complete else "partial_owner_coverage",
    )


def _representatives(snapshot: Any) -> RetainedProjection:
    mandates = tuple(snapshot.mandates)
    rows = tuple(
        RepresentativeRowOut(
            key=row.mandate_id,
            mandate_id=row.mandate_id,
            owner_token=row.owner_token,
            principal_kind=row.principal_kind,
            principal_token=row.principal_token,
            representative_token=row.representative_token,
            scope_kind=row.scope_kind,
            status=row.status,
            recognition_basis=row.recognition_basis,
        )
        for row in sorted(mandates, key=lambda item: item.mandate_id)
    )
    coverage = str(snapshot.coverage)
    return RetainedProjection(
        boundary_tick=int(snapshot.generated_tick),
        rows=rows,
        completeness="complete" if coverage == "complete" else "partial",
        publication_id=None,
        source_digest=_anchor_digest(snapshot),
        partial_reason=None if coverage == "complete" else "partial_owner_coverage",
    )


def _agreements(snapshot: Any) -> RetainedProjection:
    rows: list[AgreementRowOut] = []
    for instrument in sorted(
        (
            item
            for item in snapshot.instruments
            if item.instrument_kind == "agreement"
        ),
        key=lambda item: item.instrument_id,
    ):
        rows.append(
            AgreementInstrumentRowOut(
                key=f"instrument:{instrument.instrument_id}",
                record_kind="instrument",
                record_id=instrument.instrument_id,
                owner_token=instrument.owner_token,
                party_tokens=instrument.party_tokens,
                instrument_kind=instrument.instrument_kind,
                term_kind=instrument.term_kind,
            )
        )
    for treaty in sorted(
        snapshot.treaties, key=lambda item: item.treaty_id
    ):
        rows.append(
            AgreementTreatyRowOut(
                key=f"treaty:{treaty.treaty_id}",
                record_kind="treaty",
                record_id=treaty.treaty_id,
                owner_token=treaty.owner_token,
                party_tokens=treaty.party_tokens,
                subject_kind=treaty.subject_kind,
                status=treaty.status,
                current_version_id=treaty.current_version_id,
            )
        )
    rows.sort(key=lambda item: item.key)
    coverage = str(snapshot.coverage)
    return RetainedProjection(
        boundary_tick=int(snapshot.window_end),
        rows=tuple(rows),
        completeness="complete" if coverage == "complete" else "partial",
        publication_id=None,
        source_digest=_anchor_digest(snapshot),
        partial_reason=None if coverage == "complete" else "partial_owner_coverage",
    )


def _disputes(snapshot: Any) -> RetainedProjection:
    claims = tuple(snapshot.claims)
    rows = tuple(
        DisputeRowOut(
            key=row.claim_id,
            claim_id=row.claim_id,
            case_ref=row.case_ref,
            claimant_id=row.claimant_id,
            respondent_id=row.respondent_id,
            role=row.role,
            claim_kind=row.claim_kind,
            polarity=row.polarity,
            evidence_count=row.evidence_count,
        )
        for row in sorted(claims, key=lambda item: item.claim_id)
    )
    coverage = snapshot.coverage
    complete = _coverage_complete(coverage.observed, coverage.expected)
    ref = snapshot.ref
    return RetainedProjection(
        boundary_tick=int(ref.generated_tick),
        rows=rows,
        completeness="complete" if complete else "partial",
        publication_id=None,
        source_digest=str(ref.snapshot_digest),
        partial_reason=None if complete else "partial_owner_coverage",
    )


def _anchor_boundary(
    snapshot: Any,
    anchor: ObserverEvidenceAnchor | None,
    expected: int | None,
) -> tuple[int, str, bool]:
    digest = _anchor_digest(snapshot)
    if anchor is None or digest is None:
        raise ValueError("observer_v4_source_unprovable")
    if (
        anchor.run_id != str(snapshot.run_id)
        or anchor.publication_digest != digest
    ):
        raise ValueError("observer_v4_source_invalid")
    if expected is not None and anchor.boundary_tick != expected:
        raise ValueError("observer_v4_boundary_not_retained")
    return anchor.boundary_tick, anchor.publication_id, True


def _trade(
    snapshot: Any,
    anchor: ObserverEvidenceAnchor | None,
    expected: int | None,
) -> RetainedProjection:
    boundary, publication_id, _ = _anchor_boundary(snapshot, anchor, expected)
    corridors = tuple(snapshot.corridors)
    rows = tuple(
        TradeRowOut(
            key=_token_key(row.corridor_id, f"{row.window_index:010d}"),
            corridor_id=row.corridor_id,
            window_index=row.window_index,
            origin_id=row.from_location_id,
            destination_id=row.to_location_id,
            transfer_count=row.transfer_count,
        )
        for row in sorted(
            corridors, key=lambda item: (item.corridor_id, item.window_index)
        )
    )
    coverage = str(snapshot.summary.coverage)
    return RetainedProjection(
        boundary_tick=boundary,
        rows=rows,
        completeness="complete" if coverage == "complete" else "partial",
        publication_id=publication_id,
        source_digest=_anchor_digest(snapshot),
        partial_reason=None if coverage == "complete" else "thinned_evidence",
    )


def _supply(
    snapshot: Any,
    anchor: ObserverEvidenceAnchor | None,
    expected: int | None,
) -> RetainedProjection:
    boundary, publication_id, _ = _anchor_boundary(snapshot, anchor, expected)
    edges = tuple(snapshot.edges)
    rows = tuple(
        SupplyNetworkRowOut(
            key=_token_key(row.edge_token, f"{row.window_index:010d}"),
            edge_token=row.edge_token,
            window_index=row.window_index,
            from_kind=row.from_kind,
            from_token=row.from_token,
            to_kind=row.to_kind,
            to_token=row.to_token,
            edge_kind=row.edge_kind,
            observed_count=row.observed_count,
            completed_count=row.completed_count,
        )
        for row in sorted(edges, key=lambda item: (item.edge_token, item.window_index))
    )
    coverage = str(snapshot.summary.coverage)
    return RetainedProjection(
        boundary_tick=boundary,
        rows=rows,
        completeness="complete" if coverage == "complete" else "partial",
        publication_id=publication_id,
        source_digest=_anchor_digest(snapshot),
        partial_reason=None if coverage == "complete" else "thinned_evidence",
    )


def _science(
    snapshot: Any,
    anchor: ObserverEvidenceAnchor | None,
    expected: int | None,
) -> RetainedProjection:
    if anchor is None:
        raise ValueError("observer_v4_source_unprovable")
    if (
        anchor.run_id != str(snapshot.run_token)
        or anchor.publication_id != str(snapshot.publication_id)
    ):
        raise ValueError("observer_v4_source_invalid")
    if expected is not None and anchor.boundary_tick != expected:
        raise ValueError("observer_v4_boundary_not_retained")
    models = tuple(snapshot.models)
    rows = tuple(
        ScientificModelRowOut(
            key=_token_key(row.owner_token, row.model_token),
            owner_token=row.owner_token,
            model_token=row.model_token,
            hypothesis_token=row.hypothesis_token,
            target_kind=row.target_kind,
            horizon_ticks=row.horizon_ticks,
            predictor_variant=row.predictor_variant,
            lifecycle=row.lifecycle,
        )
        for row in sorted(models, key=lambda item: (item.owner_token, item.model_token))
    )
    status = str(snapshot.coverage_status)
    return RetainedProjection(
        boundary_tick=anchor.boundary_tick,
        rows=rows,
        completeness="complete" if status == "complete" else "partial",
        publication_id=anchor.publication_id,
        source_digest=anchor.publication_digest,
        partial_reason=None if status == "complete" else "partial_owner_coverage",
    )


def _macro(snapshot: Any) -> RetainedProjection:
    boundary = int(snapshot.generated_tick)
    rows: list[MacroSocietyRowOut] = []
    partial = False
    for window in sorted(
        snapshot.windows, key=lambda item: item.window_index
    ):
        if window.tick_end >= boundary:
            partial = True
            continue
        rows.append(
            MacroSocietyRowOut(
                key=f"{window.window_index:010d}",
                window_index=window.window_index,
                tick_start=window.tick_start,
                tick_end=window.tick_end,
                candidate_count=len(window.candidate_ids),
                overlap_person_count=window.overlap_person_count,
                known_person_count=window.known_person_count,
            )
        )
    coverage = snapshot.coverage
    complete = _coverage_complete(coverage.observed, coverage.expected) and not partial
    return RetainedProjection(
        boundary_tick=boundary,
        rows=tuple(rows),
        completeness="complete" if complete else "partial",
        publication_id=str(snapshot.publication_id),
        source_digest=str(getattr(snapshot, "input_revision", "")) or None,
        partial_reason=None if complete else "open_window",
    )


# Response models are imported here so a wrong producer/row pairing fails at
# construction time in the service tests rather than at the route boundary.
_RESPONSE_BY_FAMILY = {
    ObserverV4Family.ORGANIZATIONS: AnalyticalOrganizationsResponseOut,
    ObserverV4Family.REPRESENTATIVES: SubjectiveRepresentativesResponseOut,
    ObserverV4Family.AGREEMENTS: SubjectiveAgreementsResponseOut,
    ObserverV4Family.DISPUTES: SubjectiveDisputesResponseOut,
    ObserverV4Family.TRADE: AnalyticalTradeResponseOut,
    ObserverV4Family.SUPPLY_NETWORKS: AnalyticalSupplyNetworksResponseOut,
    ObserverV4Family.SCIENTIFIC_MODELS: SubjectiveScientificModelsResponseOut,
    ObserverV4Family.MACRO_SOCIETY_ANALYTICS: AnalyticalMacroSocietyResponseOut,
}
