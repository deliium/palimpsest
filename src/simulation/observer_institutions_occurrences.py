"""Exact committed legal-occurrence binding for institution rows.

This module belongs to ``simulation`` because only the simulation layer may
import cognition frame parsers. It never mutates a publication.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from agents.cognition.legal_dispute_communication import (
    parse_dispute_frame_relation,
)
from simulation.observer_institutions import (
    InstitutionOccurrence,
    InstitutionRow,
)

__all__ = ["attach_case_occurrences"]


def attach_case_occurrences(
    rows: Sequence[InstitutionRow],
    *,
    events: Sequence[object],
    case_index: Mapping[str, str],
    case_parties: Mapping[str, frozenset[str]],
) -> tuple[InstitutionRow, ...]:
    """Attach an exact committed occurrence to eligible legal case rows."""

    if not case_index:
        return tuple(rows)
    occurrence_by_case: dict[str, InstitutionOccurrence] = {}
    for event in events:
        details = getattr(event, "details", None)
        utterance = getattr(details, "utterance", None)
        content = getattr(utterance, "content", None)
        relations = getattr(content, "relations", ()) or ()
        event_tick = getattr(event, "tick", None)
        sequence = getattr(event, "sequence", None)
        event_id = getattr(getattr(event, "event_id", None), "value", None)
        if not (
            type(event_tick) is int
            and type(sequence) is int
            and isinstance(event_id, str)
        ):
            continue
        for relation in relations:
            frame = parse_dispute_frame_relation(relation)
            if frame is None or frame.case_ref is None:
                continue
            row_id = case_index.get(frame.case_ref)
            if row_id is None:
                continue
            parties = case_parties.get(frame.case_ref, frozenset())
            if frame.party_ref is not None and frame.party_ref not in parties:
                continue
            occurrence_by_case.setdefault(
                row_id,
                InstitutionOccurrence(
                    event_id=event_id, tick=event_tick, sequence=sequence
                ),
            )
    if not occurrence_by_case:
        return tuple(rows)
    return tuple(
        row
        if row.row_id not in occurrence_by_case
        else InstitutionRow(
            row_id=row.row_id,
            organization_id=row.organization_id,
            kind=row.kind,
            evidence_class=row.evidence_class,
            source=row.source,
            first_tick=row.first_tick,
            last_tick=row.last_tick,
            recorded_boundary=row.recorded_boundary,
            data=row.data,
            occurrence=occurrence_by_case[row.row_id],
        )
        for row in rows
    )
