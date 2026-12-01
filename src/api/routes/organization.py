"""Read-only organization HTTP routes."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dependencies import (
    get_organization_lineage_reader,
    get_organization_reader,
    get_settings,
)
from api.errors import bad_request, gone, not_found, service_unavailable
from api.organization_cursor import OrganizationCursorCodec, OrganizationCursorError
from api.organization_lineage_schemas import (
    OrganizationLineageCoverageOut,
    OrganizationLineageEvidenceChangeOut,
    OrganizationLineageNodeHistoryOut,
    OrganizationLineageNodeOut,
    OrganizationLineageNodesOut,
    OrganizationLineageObjectiveFactOut,
    OrganizationLineageTransitionOut,
)
from api.organization_schemas import (
    OrganizationCandidateDetailOut,
    OrganizationCandidateOut,
    OrganizationCollectiveAgencyListOut,
    OrganizationCollectiveDecisionOut,
    OrganizationCollectiveImplementationOut,
    OrganizationCoverageOut,
    OrganizationLineageEdgeOut,
    OrganizationMemberOut,
    OrganizationOperationListOut,
    OrganizationOperationOut,
    OrganizationStructuralOut,
    OrganizationSummaryOut,
)
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.organization_lineage_models import (
    OrganizationLineageEvidenceChange,
    OrganizationLineageNode,
    OrganizationLineageObjectiveFact,
    OrganizationLineageTransition,
)
from simulation.organization_lineage_ports import (
    OrganizationLineagePublicationError,
    OrganizationLineageReadPort,
    OrganizationLineageReadResult,
)
from simulation.organization_lineage_query import (
    OrganizationLineageQueryError,
    organization_lineage_publication_id,
    select_organization_lineage_node_history,
    select_organization_lineage_nodes,
)
from simulation.organization_models import (
    MAX_PAGE_ROWS,
    MAX_RESPONSE_BYTES,
    OrganizationArtifactError,
    OrganizationCandidateRecord,
    OrganizationCollectiveDecisionRecord,
    OrganizationImplementationRecord,
    OrganizationLineageEdgeRecord,
    OrganizationOperationRecord,
    OrganizationStructuralKind,
)
from simulation.organization_ports import (
    OrganizationCursor,
    OrganizationReadPort,
    OrganizationReadSession,
    organization_query_fingerprint,
)

router = APIRouter(prefix="/v1/simulations", tags=["organizations"])
_LOGGER = get_logger("api.routes.organization")
_PURPOSE_SUMMARY = "organization_summary"
_PURPOSE_CANDIDATES = "organization_candidates"
_PURPOSE_CANDIDATE = "organization_candidate"
_PURPOSE_LINEAGE = "organization_lineage"
_PURPOSE_OPERATIONS = "organization_operations"
_PURPOSE_COLLECTIVE_AGENCY = "organization_collective_agency"
_PURPOSE_HISTORY_NODES = "organization_history_nodes"
_PURPOSE_HISTORY_NODE = "organization_history_node"

_STATUS_VALUES = (
    "recognized",
    "partial",
    "disputed",
    "fragmented",
    "temporary",
    "dissolved",
)
_KIND_VALUES = (
    "continued",
    "transformed",
    "split",
    "merge",
    "dissolved",
    "emerged",
)


def _reader(reader: OrganizationReadPort | None) -> OrganizationReadPort:
    if reader is None:
        raise service_unavailable(code="organization_disabled")
    return reader


def _codec(request: Request) -> OrganizationCursorCodec:
    codec = getattr(request.app.state, "organization_cursor_codec", None)
    if not isinstance(codec, OrganizationCursorCodec):
        raise service_unavailable(code="organization_disabled")
    return codec


def _authorize(request: Request, settings: Settings) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )


def _decode_cursor(
    codec: OrganizationCursorCodec,
    token: str,
    *,
    purpose: str,
    run_id: str,
    publication_id: str,
    snapshot_digest: str,
    fingerprint: str,
) -> OrganizationCursor:
    try:
        cursor, _ = codec.decode(token, purpose=purpose)
    except OrganizationCursorError as exc:
        if exc.reason_code == "organization_cursor_expired":
            raise gone(code=exc.reason_code) from exc
        raise bad_request(code=exc.reason_code) from exc
    if (
        cursor.run_id != run_id
        or cursor.publication_id != publication_id
        or cursor.query_fingerprint != fingerprint
        or cursor.snapshot_digest != snapshot_digest
    ):
        raise bad_request(code="organization_cursor_invalid")
    return cursor


def _charge(payload: object) -> None:
    session = OrganizationReadSession(max_bytes=MAX_RESPONSE_BYTES)
    try:
        session.charge(len(json.dumps(payload, default=str).encode()))
    except OrganizationArtifactError as exc:
        raise bad_request(code=exc.code) from exc


def _candidate_out(candidate: OrganizationCandidateRecord) -> OrganizationCandidateOut:
    return OrganizationCandidateOut(
        organization_id=candidate.organization_id,
        creation_tick=candidate.creation_tick,
        first_tick=candidate.first_tick,
        last_tick=candidate.last_tick,
        status=candidate.status,
        temporal_scope=candidate.temporal_scope,
        self_identified=candidate.self_identified,
        member_count=candidate.member_count,
        role_count=candidate.count(OrganizationStructuralKind.ROLE),
        goal_count=candidate.count(OrganizationStructuralKind.GOAL),
        resource_count=candidate.count(OrganizationStructuralKind.RESOURCE),
        procedure_count=candidate.count(OrganizationStructuralKind.PROCEDURE),
        record_count=candidate.count(OrganizationStructuralKind.RECORD),
        commitment_count=candidate.count(OrganizationStructuralKind.COMMITMENT),
        identity_count=candidate.count(OrganizationStructuralKind.IDENTITY),
        structural_channel_count=candidate.structural_channel_count,
        window_indexes=candidate.window_indexes,
        operation_count=candidate.operation_count,
        contested_operation_count=candidate.contested_operation_count,
        collective_proposal_count=candidate.collective_proposal_count,
        collective_amendment_count=candidate.collective_amendment_count,
        collective_support_count=candidate.collective_support_count,
        collective_oppose_count=candidate.collective_oppose_count,
        collective_abstain_count=candidate.collective_abstain_count,
        collective_decision_count=candidate.collective_decision_count,
        collective_implementation_count=(candidate.collective_implementation_count),
        unimplemented_decision_count=candidate.unimplemented_decision_count,
        contested_decision_count=candidate.contested_decision_count,
    )


def _operation_out(
    operation: OrganizationOperationRecord,
) -> OrganizationOperationOut:
    return OrganizationOperationOut(
        operation_id=operation.operation_id,
        domain=operation.domain,
        act=operation.act,
        stance=operation.stance,
        authority_basis=operation.authority_basis,
        provenance_code=operation.provenance_code,
        outcome=operation.outcome,
        command_kind=operation.command_kind,
        target_kind=operation.target_kind,
        anchor_kind=operation.anchor_kind,
        anchor_id=operation.anchor_id,
        tick=operation.tick,
        first_tick=operation.first_tick,
        last_tick=operation.last_tick,
        support_count=operation.support_count,
        contest_count=operation.contest_count,
        resolved=operation.resolved,
    )


def _implementation_out(
    implementation: OrganizationImplementationRecord,
) -> OrganizationCollectiveImplementationOut:
    return OrganizationCollectiveImplementationOut(
        implementation_id=implementation.implementation_id,
        actor_ref=implementation.actor_ref,
        status=implementation.status,
        effect=implementation.effect,
        observed_tick=implementation.observed_tick,
        provenance_code=implementation.provenance_code,
        resolved=implementation.resolved,
    )


def _collective_decision_out(
    decision: OrganizationCollectiveDecisionRecord,
) -> OrganizationCollectiveDecisionOut:
    return OrganizationCollectiveDecisionOut(
        decision_id=decision.decision_id,
        organization_id=decision.organization_id,
        proposal_ref=decision.proposal_ref,
        revision=decision.revision,
        procedure_ref=decision.procedure_ref,
        recognition=decision.recognition,
        authority_basis=decision.authority_basis,
        support_count=decision.support_count,
        oppose_count=decision.oppose_count,
        abstain_count=decision.abstain_count,
        contest_count=decision.contest_count,
        implementation_mode=decision.implementation_mode,
        effect=decision.effect,
        target_kind=decision.target_kind,
        target_ref=decision.target_ref,
        decided_tick=decision.decided_tick,
        window_end_tick=decision.window_end_tick,
        implementation_status=decision.implementation_status,
        provenance_code=decision.provenance_code,
        resolved=decision.resolved,
        implementations=tuple(
            _implementation_out(item) for item in decision.implementations
        ),
    )


@router.get("/{run_id}/organizations")
async def organization_summary(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    payload = OrganizationSummaryOut(
        run_id=summary.run_id,
        publication_id=summary.publication_id,
        schema_version=summary.schema_version,
        generated_tick=summary.generated_tick,
        candidate_count=summary.candidate_count,
        edge_count=summary.edge_count,
        window_count=summary.window_count,
        coverage=OrganizationCoverageOut(
            observed=summary.coverage.observed,
            expected=summary.coverage.expected,
            ratio=summary.coverage.ratio,
        ),
        provenance_code=summary.provenance_code,
        snapshot_digest=summary.snapshot_digest,
        operation_count=summary.operation_count,
        collective_proposal_count=summary.collective_proposal_count,
        collective_amendment_count=summary.collective_amendment_count,
        collective_support_count=summary.collective_support_count,
        collective_oppose_count=summary.collective_oppose_count,
        collective_abstain_count=summary.collective_abstain_count,
        collective_decision_count=summary.collective_decision_count,
        collective_implementation_count=summary.collective_implementation_count,
        unimplemented_decision_count=summary.unimplemented_decision_count,
    ).model_dump()
    _charge(payload)
    _LOGGER.debug("organization_api_request route=summary run_id=%s", run_id)
    return payload


@router.get("/{run_id}/organizations/candidates")
async def organization_candidates(
    run_id: str,
    request: Request,
    response: Response,
    status: Literal[
        "recognized", "partial", "disputed", "fragmented", "temporary", "dissolved"
    ]
    | None = Query(default=None),
    limit: int = Query(default=100, ge=1),
    cursor: str | None = Query(default=None),
    publication: str = Query(default=""),
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    codec = _codec(request)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    publication_id = publication or summary.publication_id
    fingerprint = organization_query_fingerprint(
        run_id, publication_id, _PURPOSE_CANDIDATES, {"status": status}
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_CANDIDATES,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    page = _reader(reader).candidates(
        run_id, publication_id, offset, min(limit, MAX_PAGE_ROWS), status
    )
    items = tuple(
        _candidate_out(candidate)
        for candidate in page.rows
        if isinstance(candidate, OrganizationCandidateRecord)
    )
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_CANDIDATES,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.truncated
        else None
    )
    payload: dict[str, object] = {
        "publication_id": publication_id,
        "items": [item.model_dump() for item in items],
        "next_cursor": next_cursor,
        "truncated": page.truncated,
    }
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=candidates run_id=%s rows=%s",
        run_id,
        len(items),
    )
    return payload


@router.get("/{run_id}/organizations/candidates/{organization_id}")
async def organization_candidate(
    run_id: str,
    organization_id: str,
    request: Request,
    response: Response,
    publication: str = Query(default=""),
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    publication_id = publication or summary.publication_id
    candidate = _reader(reader).candidate(run_id, publication_id, organization_id)
    if candidate is None:
        raise not_found(code="organization_unknown_candidate")
    base = _candidate_out(candidate)
    detail = OrganizationCandidateDetailOut(
        **base.model_dump(),
        members=tuple(
            OrganizationMemberOut(
                member_id=member.member_id,
                status=member.status,
                basis=member.basis,
                temporal_scope=member.temporal_scope,
                first_tick=member.first_tick,
                last_tick=member.last_tick,
                expires_tick=member.expires_tick,
                strength=member.strength,
                owner_support_count=member.owner_support_count,
            )
            for member in candidate.members
        ),
        structure=tuple(
            OrganizationStructuralOut(
                kind=item.kind,
                anchor_id=item.anchor_id,
                status=item.status,
                first_tick=item.first_tick,
                last_tick=item.last_tick,
                resolved=item.resolved,
            )
            for item in candidate.structure
        ),
        operations=tuple(
            _operation_out(operation) for operation in candidate.operations
        ),
        collective_decisions=tuple(
            _collective_decision_out(item) for item in candidate.collective_decisions
        ),
    ).model_dump()
    _charge(detail)
    _LOGGER.debug("organization_api_request route=candidate run_id=%s", run_id)
    return detail


@router.get("/{run_id}/organizations/lineage")
async def organization_lineage(
    run_id: str,
    request: Request,
    response: Response,
    kind: Literal["continued", "transformed", "split", "merge", "dissolved", "emerged"]
    | None = Query(default=None),
    limit: int = Query(default=100, ge=1),
    cursor: str | None = Query(default=None),
    publication: str = Query(default=""),
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    codec = _codec(request)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    publication_id = publication or summary.publication_id
    fingerprint = organization_query_fingerprint(
        run_id, publication_id, _PURPOSE_LINEAGE, {"kind": kind}
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_LINEAGE,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    page = _reader(reader).lineage(
        run_id, publication_id, offset, min(limit, MAX_PAGE_ROWS), kind
    )
    items = tuple(
        OrganizationLineageEdgeOut(
            kind=edge.kind,
            tick=edge.tick,
            from_id=edge.from_id,
            to_id=edge.to_id,
            jaccard=edge.jaccard,
            containment=edge.containment,
        )
        for edge in page.rows
        if isinstance(edge, OrganizationLineageEdgeRecord)
    )
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_LINEAGE,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.truncated
        else None
    )
    payload: dict[str, object] = {
        "publication_id": publication_id,
        "items": [item.model_dump() for item in items],
        "next_cursor": next_cursor,
        "truncated": page.truncated,
    }
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=lineage run_id=%s rows=%s",
        run_id,
        len(items),
    )
    return payload


@router.get("/{run_id}/organizations/operations")
async def organization_operations(
    run_id: str,
    request: Request,
    response: Response,
    domain: Literal[
        "resource_control",
        "storage",
        "record_keeping",
        "membership_admission",
        "membership_departure",
        "role_assignment",
        "procedure_action",
        "internal_commitment",
    ]
    | None = Query(default=None),
    organization_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1),
    cursor: str | None = Query(default=None),
    publication: str = Query(default=""),
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    codec = _codec(request)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    publication_id = publication or summary.publication_id
    fingerprint = organization_query_fingerprint(
        run_id,
        publication_id,
        _PURPOSE_OPERATIONS,
        {"domain": domain, "organization_id": organization_id},
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_OPERATIONS,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    page = _reader(reader).operations(
        run_id,
        publication_id,
        offset,
        min(limit, MAX_PAGE_ROWS),
        domain,
        organization_id,
    )
    items = tuple(
        _operation_out(operation)
        for operation in page.rows
        if isinstance(operation, OrganizationOperationRecord)
    )
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_OPERATIONS,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.truncated
        else None
    )
    payload = OrganizationOperationListOut(
        publication_id=publication_id,
        items=items,
        next_cursor=next_cursor,
        truncated=page.truncated,
    ).model_dump()
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=operations run_id=%s domain=%s",
        run_id,
        domain or "all",
    )
    return payload


@router.get("/{run_id}/organizations/collective-agency")
async def organization_collective_agency(
    run_id: str,
    request: Request,
    response: Response,
    recognition: Literal[
        "recognized", "contested", "unrecognized", "expired", "unknown"
    ]
    | None = Query(default=None),
    organization_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1),
    cursor: str | None = Query(default=None),
    publication: str = Query(default=""),
    settings: Settings = Depends(get_settings),
    reader: OrganizationReadPort | None = Depends(get_organization_reader),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    codec = _codec(request)
    summary = _reader(reader).summary(run_id)
    if summary is None:
        raise not_found(code="organization_publication_missing")
    publication_id = publication or summary.publication_id
    fingerprint = organization_query_fingerprint(
        run_id,
        publication_id,
        _PURPOSE_COLLECTIVE_AGENCY,
        {"recognition": recognition, "organization_id": organization_id},
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_COLLECTIVE_AGENCY,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    page = _reader(reader).collective_agency(
        run_id,
        publication_id,
        offset,
        min(limit, MAX_PAGE_ROWS),
        recognition,
        organization_id,
    )
    items = tuple(
        _collective_decision_out(decision)
        for decision in page.rows
        if isinstance(decision, OrganizationCollectiveDecisionRecord)
    )
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_COLLECTIVE_AGENCY,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=summary.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.truncated
        else None
    )
    payload = OrganizationCollectiveAgencyListOut(
        publication_id=publication_id,
        items=items,
        next_cursor=next_cursor,
        truncated=page.truncated,
    ).model_dump()
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=collective_agency run_id=%s "
        "recognition=%s candidate=%s rows=%s",
        run_id,
        recognition or "all",
        "present" if organization_id else "all",
        len(items),
    )
    return payload


def _history_reader(
    reader: OrganizationLineageReadPort | None,
) -> OrganizationLineageReadPort:
    if reader is None:
        raise service_unavailable(code="organization_lineage_disabled")
    return reader


def _load_history(
    reader: OrganizationLineageReadPort, run_id: str
) -> OrganizationLineageReadResult:
    try:
        loaded = reader.load(run_id)
    except OrganizationLineagePublicationError as exc:
        if exc.reason_code in {
            "organization_lineage_store_corrupt",
            "organization_lineage_store_unreadable",
            "organization_lineage_store_symlink",
            "organization_lineage_store_oversize",
            "organization_lineage_store_unsupported_schema",
            "organization_lineage_publication_digest_mismatch",
            "organization_lineage_store_run_mismatch",
        }:
            raise service_unavailable(code=exc.reason_code) from exc
        raise bad_request(code=exc.reason_code) from exc
    if loaded is None:
        raise not_found(code="organization_lineage_publication_missing")
    return loaded


def _history_transition_out(
    row: OrganizationLineageTransition,
) -> OrganizationLineageTransitionOut:
    return OrganizationLineageTransitionOut(
        transition_id=row.transition_id,
        kind=row.kind,
        provenance=row.provenance,
        status=row.status,
        predecessor_node_ids=row.predecessor_node_ids,
        successor_node_ids=row.successor_node_ids,
        effective_tick=row.effective_tick,
        observed_boundary=row.observed_boundary,
        owner_agent_id=row.owner_agent_id,
        source_id=row.source_id,
        carrier=row.carrier,
        notices=row.notices,
    )


def _history_claim_out(
    row: OrganizationLineageEvidenceChange,
) -> OrganizationLineageEvidenceChangeOut:
    return OrganizationLineageEvidenceChangeOut(
        node_id=row.node_id,
        lane=row.lane,
        reference=row.reference,
        observed_boundary=row.observed_boundary,
        change=row.change,
        status_token=row.status_token,
        evidence_ref_digests=row.evidence_ref_digests,
        first_tick=row.first_tick,
        last_tick=row.last_tick,
        attribution=row.attribution,
    )


def _history_fact_out(
    row: OrganizationLineageObjectiveFact,
) -> OrganizationLineageObjectiveFactOut:
    return OrganizationLineageObjectiveFactOut(
        node_id=row.node_id,
        lane=row.lane,
        reference=row.reference,
        observed_boundary=row.observed_boundary,
        fact_kind=row.fact_kind,
        physical_ref=row.physical_ref,
    )


@router.get("/{run_id}/organizations/historical-lineage")
def organization_historical_lineage_nodes(
    run_id: str,
    request: Request,
    response: Response,
    as_of: int | None = Query(default=None, ge=0),
    first_seen_boundary: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    reader: OrganizationLineageReadPort | None = Depends(
        get_organization_lineage_reader
    ),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    codec = _codec(request)
    loaded = _load_history(_history_reader(reader), run_id)
    publication_id = organization_lineage_publication_id(loaded.snapshot_digest)
    fingerprint_filters: dict[str, object] = {"as_of": as_of}
    if first_seen_boundary is not None:
        fingerprint_filters["first_seen_boundary"] = first_seen_boundary
    fingerprint = organization_query_fingerprint(
        run_id,
        publication_id,
        _PURPOSE_HISTORY_NODES,
        fingerprint_filters,
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_HISTORY_NODES,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=loaded.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    try:
        page = select_organization_lineage_nodes(
            loaded.snapshot,
            as_of=as_of,
            first_seen_boundary=first_seen_boundary,
            offset=offset,
            limit=limit,
        )
    except OrganizationLineageQueryError as exc:
        if exc.reason_code == "organization_lineage_boundary_unavailable":
            raise not_found(code=exc.reason_code) from exc
        raise bad_request(code=exc.reason_code) from exc
    items = tuple(
        OrganizationLineageNodeOut(
            node_id=node.node_id,
            owner_agent_id=node.owner_agent_id,
            organization_id=node.organization_id,
            creation_tick=node.creation_tick,
            first_seen_boundary=node.first_seen_boundary,
        )
        for node in page.items
        if isinstance(node, OrganizationLineageNode)
    )
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_HISTORY_NODES,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=loaded.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.next_offset is not None
        else None
    )
    payload = OrganizationLineageNodesOut(
        snapshot_digest=loaded.snapshot_digest,
        publication_id=publication_id,
        as_of=page.as_of,
        ticks_committed=loaded.snapshot.ticks_committed,
        last_covered_boundary=loaded.snapshot.last_covered_boundary,
        coverage=tuple(
            OrganizationLineageCoverageOut(status=status, count=count)
            for status, count in page.coverage
        ),
        items=items,
        next_cursor=next_cursor,
    ).model_dump()
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=historical_lineage_nodes run_id=%s rows=%s",
        run_id,
        len(items),
    )
    return payload


@router.get("/{run_id}/organizations/historical-lineage/{node_id}")
def organization_historical_lineage_node(
    run_id: str,
    node_id: str,
    request: Request,
    response: Response,
    as_of: int | None = Query(default=None, ge=0),
    view: Literal[
        "transitions",
        "records",
        "resources",
        "roles",
        "membership_claims",
        "physical_facts",
    ] = Query(default="transitions"),
    direction: Literal["predecessors", "successors"] | None = Query(default=None),
    kind: Literal["split", "merge", "dissolve", "create_successor", "absorb"]
    | None = Query(default=None),
    depth: int | None = Query(default=None, ge=1, le=4),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    reader: OrganizationLineageReadPort | None = Depends(
        get_organization_lineage_reader
    ),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    if view != "transitions":
        if direction is not None or kind is not None or depth is not None:
            raise bad_request(code="organization_lineage_query_invalid")
    resolved_direction = "successors" if direction is None else direction
    resolved_depth = 1 if depth is None else depth
    codec = _codec(request)
    loaded = _load_history(_history_reader(reader), run_id)
    publication_id = organization_lineage_publication_id(loaded.snapshot_digest)
    fingerprint = organization_query_fingerprint(
        run_id,
        publication_id,
        _PURPOSE_HISTORY_NODE,
        {
            "as_of": as_of,
            "view": view,
            "direction": resolved_direction if view == "transitions" else None,
            "kind": kind if view == "transitions" else None,
            "depth": resolved_depth if view == "transitions" else None,
            "node_id": node_id,
            "limit": limit,
        },
    )
    offset = 0
    if cursor:
        offset = _decode_cursor(
            codec,
            cursor,
            purpose=_PURPOSE_HISTORY_NODE,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=loaded.snapshot_digest,
            fingerprint=fingerprint,
        ).offset
    try:
        page = select_organization_lineage_node_history(
            loaded.snapshot,
            node_id=node_id,
            as_of=as_of,
            view=view,
            direction=resolved_direction,
            kind=kind,
            depth=resolved_depth,
            offset=offset,
            limit=limit,
        )
    except OrganizationLineageQueryError as exc:
        if exc.reason_code in {
            "organization_lineage_boundary_unavailable",
            "organization_lineage_node_missing",
        }:
            raise not_found(code=exc.reason_code) from exc
        raise bad_request(code=exc.reason_code) from exc

    items: list[object] = []
    for row in page.items:
        if isinstance(row, OrganizationLineageTransition):
            items.append(_history_transition_out(row))
        elif isinstance(row, OrganizationLineageEvidenceChange):
            items.append(_history_claim_out(row))
        elif isinstance(row, OrganizationLineageObjectiveFact):
            items.append(_history_fact_out(row))
    next_cursor = (
        codec.encode(
            purpose=_PURPOSE_HISTORY_NODE,
            run_id=run_id,
            publication_id=publication_id,
            snapshot_digest=loaded.snapshot_digest,
            offset=page.next_offset,
            query_fingerprint=fingerprint,
        )
        if page.next_offset is not None
        else None
    )
    payload = OrganizationLineageNodeHistoryOut(
        snapshot_digest=loaded.snapshot_digest,
        publication_id=publication_id,
        node_id=node_id,
        view=view,
        as_of=page.as_of,
        ticks_committed=loaded.snapshot.ticks_committed,
        last_covered_boundary=loaded.snapshot.last_covered_boundary,
        coverage=tuple(
            OrganizationLineageCoverageOut(status=status, count=count)
            for status, count in page.coverage
        ),
        items=tuple(items),  # type: ignore[arg-type]
        next_cursor=next_cursor,
    ).model_dump()
    _charge(payload)
    _LOGGER.debug(
        "organization_api_request route=historical_lineage_node run_id=%s "
        "view=%s rows=%s",
        run_id,
        view,
        len(items),
    )
    return payload
