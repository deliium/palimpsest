"""Explicit finalization-time publication of diplomacy/conflict provenance.

The builder consumes already-committed events and optional detached harvests.
It never re-runs cognition, never invents an occurrence, and never mutates a
native publication.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Final

from agents.cognition.diplomacy_communication import (
    TreatyAct,
    diplomacy_frame_party_matches,
    parse_diplomacy_frame_relation,
    parse_treaty_frame_relations,
    treaty_frame_party_matches,
)
from simulation.observer_diplomacy_conflict_evidence import (
    ObserverDiplomacyConflictDelivery,
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictEvidenceWritePort,
    ObserverDiplomacyConflictLink,
    ObserverDiplomacyConflictOccurrence,
    ObserverDiplomacyConflictSourceAnchor,
)
from world.events import Asked, Talked, Told

__all__ = [
    "build_observer_diplomacy_conflict_evidence",
    "publish_observer_diplomacy_conflict_evidence",
]

_COMMUNICATION_DETAILS: Final[tuple[type[object], ...]] = (Talked, Asked, Told)
_TREATY_RESPONSE_ACTS: Final[frozenset[TreatyAct]] = frozenset(
    {TreatyAct.TREATY_ACCEPT, TreatyAct.TREATY_ACCEDE, TreatyAct.TREATY_REJECT}
)
_TREATY_REPORT_ACTS: Final[frozenset[TreatyAct]] = frozenset(
    {TreatyAct.TREATY_RECOLLECT, TreatyAct.TREATY_INTERPRET}
)


def _token(value: object) -> str:
    return hashlib.sha256(
        f"palimpsest.observer_diplomacy.delivery.v1|{value}".encode()
    ).hexdigest()[:32]


def _delivery_row_id(event_id: str, recipient: str) -> str:
    return "dlv-" + _token(f"{event_id}|{recipient}")


def _sender_token(event: object) -> str | None:
    actor = getattr(event, "actor_id", None)
    value = getattr(actor, "value", actor)
    return value if isinstance(value, str) and value else None


def _recipient_token(details: object) -> str | None:
    recipient = getattr(details, "recipient_id", None)
    value = getattr(recipient, "value", recipient)
    return value if isinstance(value, str) and value else None


def _relation_tuple(details: object) -> tuple[object, ...]:
    utterance = getattr(details, "utterance", None)
    content = getattr(utterance, "content", None)
    relations = getattr(content, "relations", ()) or ()
    return tuple(relations)


def _committed_occurrence(event: object) -> ObserverDiplomacyConflictOccurrence:
    event_id = getattr(getattr(event, "event_id", None), "value", None)
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("observer_diplomacy_event_identity")
    tick = getattr(event, "tick", None)
    sequence = getattr(event, "sequence", None)
    if type(tick) is not int or type(sequence) is not int:
        raise ValueError("observer_diplomacy_event_identity")
    return ObserverDiplomacyConflictOccurrence(
        event_id=event_id, tick=tick, sequence=sequence
    )


def _treaty_link_kind(act: TreatyAct) -> str:
    if act in _TREATY_RESPONSE_ACTS:
        return "responded"
    if act in _TREATY_REPORT_ACTS:
        return "reported"
    return "declared"


def _diplomacy_link_kind(act: object) -> str:
    value = getattr(act, "value", "")
    if value in {"dip_accept", "dip_reject", "dip_withdraw"}:
        return "responded"
    if value in {"dip_report"}:
        return "reported"
    return "declared"


def build_observer_diplomacy_conflict_evidence(
    *,
    run_id: str,
    boundary_tick: int,
    predecessor_commit_hash: str,
    committed_events: Sequence[object],
    sources: Sequence[ObserverDiplomacyConflictSourceAnchor] = (),
    organized_conflict_harvest: object | None = None,
    scanned_from_tick: int = 0,
    scanned_through_tick: int | None = None,
) -> ObserverDiplomacyConflictEvidence:
    """Build bounded provenance from exact committed occurrences only."""

    links: dict[
        tuple[str, str, str, str, int, int],
        ObserverDiplomacyConflictLink,
    ] = {}
    deliveries: dict[str, ObserverDiplomacyConflictDelivery] = {}
    complete = scanned_through_tick is not None
    through = boundary_tick if scanned_through_tick is None else scanned_through_tick

    for event in committed_events:
        details = getattr(event, "details", None)
        if not isinstance(details, _COMMUNICATION_DETAILS):
            continue
        sender = _sender_token(event)
        recipient = _recipient_token(details)
        if sender is None or recipient is None:
            continue
        occurrence = _committed_occurrence(event)
        relations = _relation_tuple(details)
        treaty = parse_treaty_frame_relations(relations)
        if treaty is not None and treaty_frame_party_matches(treaty, sender):
            row_id = treaty.treaty_ref
            if row_id is not None:
                key = (
                    row_id,
                    _treaty_link_kind(treaty.act),
                    "",
                    treaty.version_ref or "",
                    occurrence.tick,
                    occurrence.sequence,
                )
                links[key] = ObserverDiplomacyConflictLink(
                    row_id=row_id,
                    link_kind=_treaty_link_kind(treaty.act),
                    to_version_id=treaty.version_ref,
                    occurrence=occurrence,
                )
            delivery_id = _delivery_row_id(occurrence.event_id, recipient)
            deliveries[delivery_id] = ObserverDiplomacyConflictDelivery(
                row_id=delivery_id,
                event_id=occurrence.event_id,
                tick=occurrence.tick,
                sequence=occurrence.sequence,
                sender_token=sender,
                recipient_token=recipient,
                act=treaty.act.value,
                frame_kind="trt_v1",
                complete=complete,
                scanned_from_tick=scanned_from_tick,
                scanned_through_tick=through,
            )
            continue
        for relation in relations:
            frame = parse_diplomacy_frame_relation(
                getattr(relation, "subject", ""),
                getattr(relation, "predicate", ""),
                getattr(relation, "object", ""),
            )
            if frame is None or not diplomacy_frame_party_matches(frame, sender):
                continue
            row_id = frame.instrument_ref
            if row_id is not None:
                kind = _diplomacy_link_kind(frame.act)
                key = (
                    row_id,
                    kind,
                    "",
                    "",
                    occurrence.tick,
                    occurrence.sequence,
                )
                links[key] = ObserverDiplomacyConflictLink(
                    row_id=row_id,
                    link_kind=kind,
                    occurrence=occurrence,
                )
            delivery_id = _delivery_row_id(occurrence.event_id, recipient)
            deliveries[delivery_id] = ObserverDiplomacyConflictDelivery(
                row_id=delivery_id,
                event_id=occurrence.event_id,
                tick=occurrence.tick,
                sequence=occurrence.sequence,
                sender_token=sender,
                recipient_token=recipient,
                act=frame.act.value,
                frame_kind="dip_v1",
                complete=complete,
                scanned_from_tick=scanned_from_tick,
                scanned_through_tick=through,
            )

    members = getattr(organized_conflict_harvest, "member_rows", ()) or ()
    candidates = {
        str(getattr(candidate, "candidate_key", "")): candidate
        for candidate in getattr(organized_conflict_harvest, "candidates", ()) or ()
    }
    event_by_index = {index: event for index, event in enumerate(committed_events)}
    for candidate_key, group in members:
        candidate = candidates.get(str(candidate_key))
        if candidate is None:
            continue
        episode_id = getattr(candidate, "candidate_id", "")
        classification = getattr(candidate, "classification", "")
        if not episode_id or classification not in {
            "coordinated_conflict",
            "persistent_inter_group_conflict",
        }:
            continue
        for row in group:
            sequence = getattr(row, "sequence", None)
            if type(sequence) is not int:
                continue
            event = event_by_index.get(sequence)
            if event is None:
                continue
            if int(getattr(event, "tick", -1)) != int(getattr(row, "tick", -2)):
                continue
            occurrence = _committed_occurrence(event)
            key = (
                episode_id,
                "committed_member",
                "",
                "",
                occurrence.tick,
                occurrence.sequence,
            )
            links[key] = ObserverDiplomacyConflictLink(
                row_id=episode_id,
                link_kind="committed_member",
                episode_id=episode_id,
                occurrence=occurrence,
            )

    return ObserverDiplomacyConflictEvidence(
        run_id=run_id,
        boundary_tick=boundary_tick,
        predecessor_commit_hash=predecessor_commit_hash,
        sources=tuple(sources),
        links=tuple(links.values()),
        deliveries=tuple(deliveries.values()),
        complete=complete,
    ).with_publication_cap()


def publish_observer_diplomacy_conflict_evidence(
    evidence: ObserverDiplomacyConflictEvidence,
    write_port: ObserverDiplomacyConflictEvidenceWritePort,
) -> None:
    """Publish one evidence revision atomically; never clobber a different one."""

    if type(evidence) is not ObserverDiplomacyConflictEvidence:
        raise TypeError("evidence must be ObserverDiplomacyConflictEvidence")
    write_port.publish(evidence)
