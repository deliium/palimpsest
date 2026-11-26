"""Pure historical organization-lineage snapshot builder.

Consumes sealed finalized-boundary evidence only. Never feeds cognition,
admission, or stop selectors. Report statuses describe evidentiary footing,
not legitimacy, authority, or permissions.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal, cast

from simulation.organization_lineage_codec import encode_organization_lineage_snapshot
from simulation.organization_lineage_evidence import (
    OrganizationLineageBoundary,
    OrganizationLineageClaimRow,
    OrganizationLineageConceptRow,
    OrganizationLineageDeclarationReceipt,
    OrganizationLineageNativeEdge,
)
from simulation.organization_lineage_models import (
    MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES,
    ORGANIZATION_LINEAGE_NODE_PREFIX,
    ORGANIZATION_LINEAGE_POLICY_VERSION,
    ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA,
    OrganizationLineageCoverageDelta,
    OrganizationLineageEvidenceChange,
    OrganizationLineageNode,
    OrganizationLineageObjectiveFact,
    OrganizationLineageSnapshot,
    OrganizationLineageSnapshotError,
    OrganizationLineageTransition,
    TransitionKind,
)

__all__ = [
    "OrganizationLineageHistoryError",
    "OrganizationLineageSealedInput",
    "build_organization_lineage_snapshot",
    "organization_lineage_node_id",
]

_LOG: Final[logging.Logger] = logging.getLogger("analysis.organization_history")

_NATIVE_KINDS: Final[frozenset[str]] = frozenset({"split", "merge", "dissolved"})
_SPEECH_KINDS: Final[frozenset[str]] = frozenset(
    {"split", "merge", "dissolve", "create_successor", "absorb"}
)


class OrganizationLineageHistoryError(OrganizationLineageSnapshotError):
    """Fail-closed history builder error."""


def _fail(code: str) -> None:
    raise OrganizationLineageHistoryError(code)


def organization_lineage_node_id(concept_key: str) -> str:
    """Serialize a Task-2 concept key as an ``orgln-`` node identity."""

    if type(concept_key) is not str or len(concept_key) != 64:
        _fail("organization_lineage_history_invalid_concept_key")
    return f"{ORGANIZATION_LINEAGE_NODE_PREFIX}{concept_key}"


def _transition_id(
    *,
    run_id: str,
    provenance: str,
    owner_or_carrier: str,
    source_id: str,
) -> str:
    digest = hashlib.sha256(
        json.dumps(
            [run_id, provenance, owner_or_carrier, source_id],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    return f"orglt-{digest}"


@dataclass(frozen=True, slots=True)
class OrganizationLineageSealedInput:
    """In-process sealed capture prefix for historical lineage projection."""

    run_id: str
    config_fingerprint: str
    ticks_committed: int
    boundaries: tuple[OrganizationLineageBoundary, ...]
    coverage_reason: str = "complete"
    uncovered_tail_ticks: int = 0


def _concepts_by_boundary(
    boundaries: Sequence[OrganizationLineageBoundary],
) -> dict[int, dict[tuple[str, str], OrganizationLineageConceptRow]]:
    indexed: dict[int, dict[tuple[str, str], OrganizationLineageConceptRow]] = {}
    for boundary in boundaries:
        mapping: dict[tuple[str, str], OrganizationLineageConceptRow] = {}
        for concept in boundary.concepts:
            mapping[(concept.owner_agent_id, concept.organization_id)] = concept
        indexed[boundary.boundary_tick] = mapping
    return indexed


def _claims_by_boundary(
    boundaries: Sequence[OrganizationLineageBoundary],
) -> dict[int, tuple[OrganizationLineageClaimRow, ...]]:
    return {
        boundary.boundary_tick: boundary.claims for boundary in boundaries
    }


def _owner_captured(
    boundary: OrganizationLineageBoundary, owner_agent_id: str
) -> bool:
    for row in boundary.coverage:
        if row.owner_agent_id == owner_agent_id and row.status == "captured":
            return True
    return False


def _boundary_at(
    boundaries: Sequence[OrganizationLineageBoundary], tick: int
) -> OrganizationLineageBoundary | None:
    for boundary in boundaries:
        if boundary.boundary_tick == tick:
            return boundary
    return None


def _normalize_native_endpoints(
    edge: OrganizationLineageNativeEdge,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if edge.kind == "dissolved":
        # Dissolution self-marker becomes a terminal event with no successors.
        predecessors = tuple(sorted(set(edge.from_ids) | set(edge.to_ids)))
        return predecessors, ()
    return tuple(edge.from_ids), tuple(edge.to_ids)


def _speech_status(
    *,
    kind: str,
    owner_agent_id: str,
    occurrence_tick: int,
    effective_tick: int,
    observed_boundary: int,
    predecessor_ids: Sequence[str],
    successor_ids: Sequence[str],
    boundaries: Sequence[OrganizationLineageBoundary],
    concepts_index: Mapping[
        int, Mapping[tuple[str, str], OrganizationLineageConceptRow]
    ],
    claims_index: Mapping[int, Sequence[OrganizationLineageClaimRow]],
) -> Literal["evidenced", "declared", "unresolved"]:
    sample_e = _boundary_at(boundaries, effective_tick)
    sample_e1 = _boundary_at(boundaries, effective_tick + 1)
    if sample_e is None or sample_e1 is None:
        return "unresolved"
    if not (
        _owner_captured(sample_e, owner_agent_id)
        and _owner_captured(sample_e1, owner_agent_id)
    ):
        return "unresolved"

    concepts_e = concepts_index.get(effective_tick, {})
    concepts_e1 = concepts_index.get(effective_tick + 1, {})

    for pred in predecessor_ids:
        if (owner_agent_id, pred) not in concepts_e:
            return "unresolved"

    if kind in {"split", "merge", "create_successor"}:
        for succ in successor_ids:
            if (owner_agent_id, succ) in concepts_e:
                return "declared"
            concept = concepts_e1.get((owner_agent_id, succ))
            if concept is None:
                return "declared"
            pred_ticks = [
                concepts_e[(owner_agent_id, pred)].creation_tick
                for pred in predecessor_ids
            ]
            if concept.creation_tick <= max(pred_ticks):
                return "declared"

    if kind == "absorb":
        if len(successor_ids) != 1:
            return "declared"
        survivor = successor_ids[0]
        if (owner_agent_id, survivor) not in concepts_e:
            return "unresolved"
        if (owner_agent_id, survivor) not in concepts_e1:
            return "declared"

    if kind in {"split", "merge", "dissolve"}:
        native_kind = "dissolved" if kind == "dissolve" else kind
        matched = False
        for boundary in boundaries:
            if boundary.boundary_tick > observed_boundary:
                break
            if not _owner_captured(boundary, owner_agent_id):
                continue
            for edge in boundary.native_edges:
                if edge.owner_agent_id != owner_agent_id:
                    continue
                if edge.kind != native_kind:
                    continue
                if edge.source_tick != effective_tick:
                    continue
                from_ids, to_ids = _normalize_native_endpoints(edge)
                if tuple(sorted(from_ids)) != tuple(sorted(predecessor_ids)):
                    continue
                if tuple(sorted(to_ids)) != tuple(sorted(successor_ids)):
                    continue
                matched = True
                break
            if matched:
                break
        return "evidenced" if matched else "declared"

    if kind == "create_successor":
        if not successor_ids:
            return "declared"
        destination = successor_ids[0]
        dest_claims = [
            claim
            for claim in claims_index.get(effective_tick + 1, ())
            if claim.owner_agent_id == owner_agent_id
            and claim.organization_id == destination
            and claim.lane in {"record", "resource", "role"}
            and claim.last_tick == occurrence_tick
        ]
        if dest_claims:
            return "evidenced"
        return "declared"

    if kind == "absorb":
        survivor = successor_ids[0]
        for pred in predecessor_ids:
            contracted = False
            for edge in sample_e.native_edges:
                if (
                    edge.owner_agent_id == owner_agent_id
                    and edge.source_tick == effective_tick
                    and pred in edge.from_ids
                    and (
                        edge.kind == "dissolved"
                        or (edge.kind in {"merge", "split"} and survivor in edge.to_ids)
                    )
                ):
                    contracted = True
                    break
            if not contracted:
                pred_e1 = concepts_e1.get((owner_agent_id, pred))
                if pred_e1 is not None:
                    membership = [
                        claim
                        for claim in claims_index.get(effective_tick + 1, ())
                        if claim.owner_agent_id == owner_agent_id
                        and claim.organization_id == pred
                        and claim.lane == "membership"
                        and claim.status_token == "former"
                        and claim.last_tick == occurrence_tick
                        and claim.independently_evidenced is True
                    ]
                    contracted = bool(membership)
            if not contracted:
                return "declared"
            linked = [
                claim
                for claim in claims_index.get(effective_tick + 1, ())
                if claim.owner_agent_id == owner_agent_id
                and claim.organization_id == survivor
                and claim.lane in {"record", "resource", "role", "membership"}
                and claim.last_tick == occurrence_tick
            ]
            if not linked:
                return "declared"
        return "evidenced"

    return "declared"


def _build_nodes(
    boundaries: Sequence[OrganizationLineageBoundary],
) -> tuple[OrganizationLineageNode, ...]:
    first_seen: dict[str, OrganizationLineageNode] = {}
    for boundary in boundaries:
        for concept in boundary.concepts:
            node_id = organization_lineage_node_id(concept.concept_key)
            if node_id in first_seen:
                continue
            first_seen[node_id] = OrganizationLineageNode(
                node_id=node_id,
                owner_agent_id=concept.owner_agent_id,
                organization_id=concept.organization_id,
                concept_key=concept.concept_key,
                creation_tick=concept.creation_tick,
                first_seen_boundary=boundary.boundary_tick,
            )
    return tuple(sorted(first_seen.values(), key=lambda row: row.node_id))


def _build_coverage_deltas(
    boundaries: Sequence[OrganizationLineageBoundary],
) -> tuple[OrganizationLineageCoverageDelta, ...]:
    rows: list[OrganizationLineageCoverageDelta] = []
    for boundary in boundaries:
        for coverage in boundary.coverage:
            rows.append(
                OrganizationLineageCoverageDelta(
                    owner_agent_id=coverage.owner_agent_id,
                    observed_boundary=boundary.boundary_tick,
                    status=coverage.status,
                )
            )
    return tuple(
        sorted(
            rows,
            key=lambda row: (row.observed_boundary, row.owner_agent_id),
        )
    )


def _build_evidence_changes(
    *,
    boundaries: Sequence[OrganizationLineageBoundary],
    nodes: Sequence[OrganizationLineageNode],
) -> tuple[OrganizationLineageEvidenceChange, ...]:
    node_by_org = {
        (node.owner_agent_id, node.organization_id): node for node in nodes
    }
    previous: dict[tuple[str, str, str], OrganizationLineageClaimRow] = {}
    previous_owner_captured: dict[str, bool] = {}
    changes: list[OrganizationLineageEvidenceChange] = []

    for boundary in boundaries:
        captured_owners = {
            row.owner_agent_id
            for row in boundary.coverage
            if row.status == "captured"
        }
        current: dict[tuple[str, str, str], OrganizationLineageClaimRow] = {}
        for claim in boundary.claims:
            node = node_by_org.get((claim.owner_agent_id, claim.organization_id))
            if node is None:
                continue
            claim_key = (node.node_id, str(claim.lane), claim.reference)
            current[claim_key] = claim
            prior = previous.get(claim_key)
            if prior is None:
                change_kind: Literal["added", "changed"] = "added"
            elif (
                prior.status_token == claim.status_token
                and prior.evidence_ref_digests == claim.evidence_ref_digests
                and prior.first_tick == claim.first_tick
                and prior.last_tick == claim.last_tick
            ):
                continue
            else:
                change_kind = "changed"
            changes.append(
                OrganizationLineageEvidenceChange(
                    node_id=node.node_id,
                    lane=claim.lane,
                    reference=claim.reference,
                    observed_boundary=boundary.boundary_tick,
                    change=change_kind,
                    status_token=claim.status_token,
                    evidence_ref_digests=claim.evidence_ref_digests,
                    first_tick=claim.first_tick,
                    last_tick=claim.last_tick,
                    attribution=(
                        "independently_observed"
                        if claim.independently_evidenced is True
                        else "carried_or_unverified"
                    ),
                )
            )
        for claim_key, prior in previous.items():
            owner_id = prior.owner_agent_id
            if owner_id not in captured_owners:
                continue
            if not previous_owner_captured.get(owner_id, False):
                continue
            if claim_key in current:
                continue
            node = node_by_org.get((owner_id, prior.organization_id))
            if node is None:
                continue
            changes.append(
                OrganizationLineageEvidenceChange(
                    node_id=node.node_id,
                    lane=prior.lane,
                    reference=prior.reference,
                    observed_boundary=boundary.boundary_tick,
                    change="no_longer_observed",
                    status_token=prior.status_token,
                    evidence_ref_digests=prior.evidence_ref_digests,
                    first_tick=prior.first_tick,
                    last_tick=prior.last_tick,
                    attribution="carried_or_unverified",
                )
            )
        previous = current
        previous_owner_captured = {
            owner: owner in captured_owners for owner in captured_owners
        }

    return tuple(
        sorted(
            changes,
            key=lambda row: (
                row.observed_boundary,
                row.node_id,
                row.lane,
                row.reference,
                row.change,
            ),
        )
    )


def _build_objective_facts(
    *,
    boundaries: Sequence[OrganizationLineageBoundary],
    nodes: Sequence[OrganizationLineageNode],
) -> tuple[OrganizationLineageObjectiveFact, ...]:
    node_by_org = {
        (node.owner_agent_id, node.organization_id): node for node in nodes
    }
    rows: list[OrganizationLineageObjectiveFact] = []
    seen: set[tuple[object, ...]] = set()
    for boundary in boundaries:
        claim_anchors = {
            (
                claim.owner_agent_id,
                claim.organization_id,
                claim.lane,
                claim.reference,
            ): claim
            for claim in boundary.claims
            if claim.lane in {"record", "resource"}
        }
        for fact in boundary.physical_facts:
            for key, claim in claim_anchors.items():
                owner, organization_id, lane, reference = key
                if claim.status_token not in {"artifact", "repository"}:
                    continue
                node = node_by_org.get((owner, organization_id))
                if node is None:
                    continue
                artifact_match = (
                    claim.status_token == "artifact"
                    and fact.fact_kind.startswith("artifact_")
                )
                repository_match = (
                    claim.status_token == "repository"
                    and fact.fact_kind.startswith("repository_")
                )
                if not artifact_match and not repository_match:
                    continue
                fact_key = (
                    node.node_id,
                    lane,
                    reference,
                    boundary.boundary_tick,
                    fact.fact_kind,
                    fact.physical_ref,
                )
                if fact_key in seen:
                    continue
                seen.add(fact_key)
                rows.append(
                    OrganizationLineageObjectiveFact(
                        node_id=node.node_id,
                        lane=lane,
                        reference=reference,
                        observed_boundary=boundary.boundary_tick,
                        fact_kind=fact.fact_kind,
                        physical_ref=fact.physical_ref,
                    )
                )
    return tuple(
        sorted(
            rows,
            key=lambda row: (
                row.observed_boundary,
                row.node_id,
                row.lane,
                row.reference,
                row.fact_kind,
                row.physical_ref,
            ),
        )
    )


def _endpoint_token(
    *,
    run_id: str,
    carrier: str,
    speaker_agent_id: str,
    concept_id: str,
) -> str:
    namespace = "palimpsest.organization.lineage.endpoint.v1"
    kind = "direct" if carrier == "direct_delivery" else "forward"
    parts = (
        (kind, run_id, speaker_agent_id, concept_id)
        if kind == "direct"
        else (kind, run_id, concept_id)
    )
    return hashlib.sha256(
        json.dumps([namespace, *parts], separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _resolve_tokens_to_concepts(
    *,
    run_id: str,
    carrier: str,
    speaker_agent_id: str,
    tokens: Sequence[str],
    candidate_concept_ids: Sequence[str],
) -> tuple[str, ...] | None:
    if not tokens:
        return ()
    reverse: dict[str, str] = {}
    for concept_id in candidate_concept_ids:
        token = _endpoint_token(
            run_id=run_id,
            carrier=carrier,
            speaker_agent_id=speaker_agent_id,
            concept_id=concept_id,
        )
        reverse[token] = concept_id
    resolved: list[str] = []
    for token in tokens:
        matched = reverse.get(token)
        if matched is None:
            return None
        resolved.append(matched)
    return tuple(resolved)


def build_organization_lineage_snapshot(
    sealed_input: OrganizationLineageSealedInput,
) -> OrganizationLineageSnapshot:
    """Build one immutable historical lineage snapshot from a sealed prefix."""

    if type(sealed_input) is not OrganizationLineageSealedInput:
        _fail("organization_lineage_history_invalid_input")
    boundaries = sealed_input.boundaries
    if boundaries:
        expected = list(range(0, boundaries[-1].boundary_tick + 1))
        actual = [boundary.boundary_tick for boundary in boundaries]
        if actual != expected:
            _fail("organization_lineage_history_invalid_prefix")
        for boundary in boundaries:
            if boundary.run_id != sealed_input.run_id:
                _fail("organization_lineage_history_run_mismatch")

    nodes = _build_nodes(boundaries)
    nodes_by_org = {
        (node.owner_agent_id, node.organization_id): node for node in nodes
    }
    concepts_index = _concepts_by_boundary(boundaries)
    claims_index = _claims_by_boundary(boundaries)

    transitions: list[OrganizationLineageTransition] = []
    seen_native: set[tuple[str, str]] = set()
    seen_speech: dict[tuple[str, str], OrganizationLineageDeclarationReceipt] = {}

    # Native edges first.
    for boundary in boundaries:
        for edge in boundary.native_edges:
            if edge.kind not in _NATIVE_KINDS:
                continue
            key = (edge.owner_agent_id, edge.lineage_id)
            if key in seen_native:
                continue
            seen_native.add(key)
            from_ids, to_ids = _normalize_native_endpoints(edge)
            pred_nodes: list[str] = []
            succ_nodes: list[str] = []
            unresolved = False
            for organization_id in from_ids:
                node = nodes_by_org.get((edge.owner_agent_id, organization_id))
                if node is None or node.first_seen_boundary > boundary.boundary_tick:
                    unresolved = True
                    break
                pred_nodes.append(node.node_id)
            if not unresolved:
                for organization_id in to_ids:
                    node = nodes_by_org.get((edge.owner_agent_id, organization_id))
                    if (
                        node is None
                        or node.first_seen_boundary > boundary.boundary_tick
                    ):
                        unresolved = True
                        break
                    succ_nodes.append(node.node_id)
            kind = cast(
                TransitionKind,
                "dissolve" if edge.kind == "dissolved" else edge.kind,
            )
            transitions.append(
                OrganizationLineageTransition(
                    transition_id=_transition_id(
                        run_id=sealed_input.run_id,
                        provenance="native",
                        owner_or_carrier=edge.owner_agent_id,
                        source_id=edge.lineage_id,
                    ),
                    kind=kind,
                    provenance="native",
                    status="unresolved" if unresolved else "owner_observed",
                    predecessor_node_ids=tuple(pred_nodes),
                    successor_node_ids=tuple(succ_nodes),
                    effective_tick=edge.source_tick,
                    observed_boundary=boundary.boundary_tick,
                    owner_agent_id=edge.owner_agent_id,
                    source_id=edge.lineage_id,
                )
            )

    # Speech declarations: resolve directs before forwards within each batch.
    for boundary in boundaries:
        receipts = list(boundary.declarations)
        directs = [row for row in receipts if row.carrier == "direct_delivery"]
        forwards = [row for row in receipts if row.carrier == "forwarded_testimony"]
        for receipt in (*directs, *forwards):
            speech_key = (receipt.carrier, receipt.communication_id)
            prior = seen_speech.get(speech_key)
            if prior is not None:
                if prior.atom_digest != receipt.atom_digest:
                    transitions.append(
                        OrganizationLineageTransition(
                            transition_id=_transition_id(
                                run_id=sealed_input.run_id,
                                provenance="declaration",
                                owner_or_carrier=receipt.carrier,
                                source_id=f"conflict:{receipt.communication_id}",
                            ),
                            kind=cast(TransitionKind, receipt.kind),
                            provenance="declaration",
                            status="unresolved",
                            predecessor_node_ids=(),
                            successor_node_ids=(),
                            effective_tick=None,
                            observed_boundary=boundary.boundary_tick,
                            owner_agent_id=None,
                            source_id=receipt.communication_id,
                            carrier=receipt.carrier,
                            notices=("conflicting_payload",),
                        )
                    )
                continue
            seen_speech[speech_key] = receipt

            working = receipt
            if receipt.carrier == "forwarded_testimony":
                root_direct = None
                for prior_receipt in seen_speech.values():
                    if (
                        prior_receipt.carrier == "direct_delivery"
                        and prior_receipt.root_communication_id
                        == receipt.root_communication_id
                        and prior_receipt.atom_digest == receipt.atom_digest
                    ):
                        root_direct = prior_receipt
                        break
                if root_direct is None:
                    transitions.append(
                        OrganizationLineageTransition(
                            transition_id=_transition_id(
                                run_id=sealed_input.run_id,
                                provenance="declaration",
                                owner_or_carrier=receipt.carrier,
                                source_id=receipt.communication_id,
                            ),
                            kind=cast(TransitionKind, receipt.kind),
                            provenance="declaration",
                            status="unresolved",
                            predecessor_node_ids=(),
                            successor_node_ids=(),
                            effective_tick=None,
                            observed_boundary=boundary.boundary_tick,
                            owner_agent_id=None,
                            source_id=receipt.communication_id,
                            carrier=receipt.carrier,
                            notices=("unmatched_forward",),
                        )
                    )
                    continue
                working = root_direct

            owner_agent_id = working.speaker_agent_id
            effective = (
                working.occurrence_tick
                if working.effective_tick is None
                else working.effective_tick
            )
            candidate_concepts = tuple(
                sorted(
                    {
                        organization_id
                        for tick in (effective, effective + 1)
                        for (owner, organization_id) in concepts_index.get(tick, {})
                        if owner == owner_agent_id
                    }
                )
            )
            pred_ids = _resolve_tokens_to_concepts(
                run_id=sealed_input.run_id,
                carrier=working.carrier,
                speaker_agent_id=owner_agent_id,
                tokens=working.predecessor_tokens,
                candidate_concept_ids=candidate_concepts,
            )
            succ_ids = _resolve_tokens_to_concepts(
                run_id=sealed_input.run_id,
                carrier=working.carrier,
                speaker_agent_id=owner_agent_id,
                tokens=working.successor_tokens,
                candidate_concept_ids=candidate_concepts,
            )
            speech_status: Literal["evidenced", "declared", "unresolved"]
            speech_pred_nodes: tuple[str, ...]
            speech_succ_nodes: tuple[str, ...]
            if pred_ids is None or succ_ids is None:
                speech_status = "unresolved"
                speech_pred_nodes = ()
                speech_succ_nodes = ()
            else:
                speech_pred_nodes = tuple(
                    nodes_by_org[(owner_agent_id, concept_id)].node_id
                    for concept_id in pred_ids
                    if (owner_agent_id, concept_id) in nodes_by_org
                )
                speech_succ_nodes = tuple(
                    nodes_by_org[(owner_agent_id, concept_id)].node_id
                    for concept_id in succ_ids
                    if (owner_agent_id, concept_id) in nodes_by_org
                )
                if len(speech_pred_nodes) != len(pred_ids) or len(
                    speech_succ_nodes
                ) != len(succ_ids):
                    speech_status = "unresolved"
                    speech_pred_nodes = ()
                    speech_succ_nodes = ()
                else:
                    speech_status = _speech_status(
                        kind=working.kind,
                        owner_agent_id=owner_agent_id,
                        occurrence_tick=working.occurrence_tick,
                        effective_tick=effective,
                        observed_boundary=receipt.observed_boundary,
                        predecessor_ids=pred_ids,
                        successor_ids=succ_ids,
                        boundaries=boundaries,
                        concepts_index=concepts_index,
                        claims_index=claims_index,
                    )
                    if (
                        receipt.carrier == "forwarded_testimony"
                        and speech_status == "evidenced"
                    ):
                        speech_status = "declared"

            transitions.append(
                OrganizationLineageTransition(
                    transition_id=_transition_id(
                        run_id=sealed_input.run_id,
                        provenance="declaration",
                        owner_or_carrier=receipt.carrier,
                        source_id=receipt.communication_id,
                    ),
                    kind=cast(TransitionKind, receipt.kind),
                    provenance="declaration",
                    status=speech_status,
                    predecessor_node_ids=speech_pred_nodes,
                    successor_node_ids=speech_succ_nodes,
                    effective_tick=(
                        effective if speech_pred_nodes or speech_succ_nodes else None
                    ),
                    observed_boundary=receipt.observed_boundary,
                    owner_agent_id=(
                        owner_agent_id
                        if speech_pred_nodes or speech_succ_nodes
                        else None
                    ),
                    source_id=receipt.communication_id,
                    carrier=receipt.carrier,
                )
            )

    last_covered = boundaries[-1].boundary_tick if boundaries else 0
    snapshot = OrganizationLineageSnapshot(
        schema_version=ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA,
        policy_version=ORGANIZATION_LINEAGE_POLICY_VERSION,
        run_id=sealed_input.run_id,
        config_fingerprint=sealed_input.config_fingerprint,
        ticks_committed=sealed_input.ticks_committed,
        last_covered_boundary=last_covered,
        coverage_reason=sealed_input.coverage_reason,
        coverage_deltas=_build_coverage_deltas(boundaries),
        nodes=nodes,
        transitions=tuple(
            sorted(
                transitions,
                key=lambda row: (
                    row.observed_boundary,
                    row.effective_tick if row.effective_tick is not None else -1,
                    row.transition_id,
                ),
            )
        ),
        evidence_changes=_build_evidence_changes(boundaries=boundaries, nodes=nodes),
        objective_facts=_build_objective_facts(boundaries=boundaries, nodes=nodes),
    )
    encoded = encode_organization_lineage_snapshot(snapshot)
    if len(encoded) > MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES:
        _fail("organization_lineage_snapshot_budget_overflow")
    _LOG.debug(
        "organization_lineage_snapshot_built run_id=%s nodes=%s transitions=%s "
        "bytes=%s",
        snapshot.run_id,
        len(snapshot.nodes),
        len(snapshot.transitions),
        len(encoded),
    )
    return snapshot
