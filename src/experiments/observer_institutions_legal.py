"""Qualified legal/agreement projection for the institutions explorer.

Only same-owner, typed authority references are accepted. A redacted publication
alone can never prove that a case belongs to a candidate; the caller supplies
the pre-redaction owner/concept associations built by the organization harvest.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

__all__ = [
    "CURRENTNESS_BY_STATUS",
    "LegalAssociation",
    "associate_agreements",
    "associate_commitments",
    "associate_disputes",
    "associate_formal_rules",
    "currentness_for_status",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.observer_institutions_legal"
)

CURRENTNESS_BY_STATUS: Final[dict[str, str]] = {
    "open": "current",
    "evidence_gathering": "current",
    "rule_cited": "current",
    "mediation_referenced": "current",
    "resolution_proposed": "current",
    "contested": "current",
    "reopened": "current",
    "apparently_resolved": "not_current",
    "withdrawn": "not_current",
    "abandoned": "not_current",
    "expired": "not_current",
}


def currentness_for_status(status: object) -> str:
    """Classify a native case status without inventing a verdict."""

    if type(status) is not str:
        return "unknown"
    return CURRENTNESS_BY_STATUS.get(status, "unknown")


@dataclass(frozen=True, slots=True)
class LegalAssociation:
    """One owner-attributed legal/agreement record scoped to a candidate."""

    organization_id: str
    owner_id: str
    record_kind: str
    status: str
    currentness: str
    first_tick: int
    last_tick: int
    source: str
    parent_ref: str | None = None
    authority_ref: str | None = None
    case_ref: str | None = None
    party_ids: tuple[str, ...] = ()


def _unique_org(
    values: set[str],
) -> str | None:
    return next(iter(values)) if len(values) == 1 else None


def associate_disputes(
    rows: object,
    *,
    owner_reference_map: Mapping[tuple[str, str], str],
) -> tuple[LegalAssociation, ...]:
    """Associate native dispute rows through same-owner typed references.

    ``owner_reference_map`` maps ``(owner_id, authority_reference_id)`` to one
    analytical candidate. A reference that resolves to zero or multiple
    candidates stays unlinked.
    """

    cases = tuple(getattr(rows, "cases", ()) or ())
    if not cases:
        return ()
    references = tuple(getattr(rows, "authority_references", ()) or ())
    refs_by_case: dict[tuple[str, str], list[object]] = {}
    for reference in references:
        key = (
            str(getattr(reference, "owner_id", "")),
            str(getattr(reference, "case_ref", "")),
        )
        refs_by_case.setdefault(key, []).append(reference)

    associations: list[LegalAssociation] = []
    organization_by_case: dict[tuple[str, str], str] = {}
    parties_by_case: dict[tuple[str, str], tuple[str, ...]] = {}
    for case in cases:
        owner_id = str(getattr(case, "owner_id", ""))
        case_ref = str(getattr(case, "case_ref", ""))
        orgs: set[str] = set()
        authority_ref: str | None = None
        for reference in refs_by_case.get((owner_id, case_ref), ()):
            reference_id = str(getattr(reference, "reference_id", ""))
            org = owner_reference_map.get((owner_id, reference_id))
            if org is not None:
                orgs.add(org)
                authority_ref = reference_id
        organization_id = _unique_org(orgs)
        if organization_id is None:
            continue
        status = str(getattr(case, "status", "unknown"))
        first_tick = int(getattr(case, "first_tick", 0))
        last_tick = int(getattr(case, "last_tick", first_tick))
        party_ids = tuple(str(item) for item in getattr(case, "party_ids", ()))
        organization_by_case[(owner_id, case_ref)] = organization_id
        parties_by_case[(owner_id, case_ref)] = party_ids
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="case",
                status=status,
                currentness=currentness_for_status(status),
                first_tick=first_tick,
                last_tick=last_tick,
                source="dispute",
                authority_ref=authority_ref,
                case_ref=case_ref,
                party_ids=party_ids,
            )
        )

    def _org_for(owner: str, case_ref: str) -> str | None:
        return organization_by_case.get((owner, case_ref))

    for claim in tuple(getattr(rows, "claims", ()) or ()):
        owner_id = str(getattr(claim, "owner_id", ""))
        case_ref = str(getattr(claim, "case_ref", ""))
        organization_id = _org_for(owner_id, case_ref)
        if organization_id is None:
            continue
        kind = (
            "counterclaim"
            if getattr(claim, "counters_claim_ref", None) is not None
            else "claim"
        )
        first_tick = int(getattr(claim, "first_tick", 0))
        last_tick = int(getattr(claim, "last_tick", first_tick))
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind=kind,
                status="reported",
                currentness="current",
                first_tick=first_tick,
                last_tick=last_tick,
                source="dispute",
                parent_ref=case_ref,
                case_ref=case_ref,
            )
        )

    for reference in tuple(getattr(rows, "rule_references", ()) or ()):
        owner_id = str(getattr(reference, "owner_id", ""))
        case_ref = str(getattr(reference, "case_ref", ""))
        organization_id = _org_for(owner_id, case_ref)
        if organization_id is None:
            continue
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="rule_reference",
                status=str(getattr(reference, "status", "reported")),
                currentness="current",
                first_tick=0,
                last_tick=0,
                source="dispute",
                parent_ref=case_ref,
                case_ref=case_ref,
            )
        )

    for resolution in tuple(getattr(rows, "resolutions", ()) or ()):
        owner_id = str(getattr(resolution, "owner_id", ""))
        case_ref = str(getattr(resolution, "case_ref", ""))
        organization_id = _org_for(owner_id, case_ref)
        if organization_id is None:
            continue
        status = str(getattr(resolution, "status", "proposed"))
        first_tick = int(getattr(resolution, "first_tick", 0))
        last_tick = int(getattr(resolution, "last_tick", first_tick))
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="proposal",
                status=status,
                currentness=(
                    "not_current" if status == "expired" else "current"
                ),
                first_tick=first_tick,
                last_tick=last_tick,
                source="dispute",
                parent_ref=case_ref,
                case_ref=case_ref,
            )
        )

    for response in tuple(getattr(rows, "responses", ()) or ()):
        owner_id = str(getattr(response, "owner_id", ""))
        case_ref = str(getattr(response, "case_ref", ""))
        organization_id = _org_for(owner_id, case_ref)
        if organization_id is None:
            continue
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="response",
                status=str(getattr(response, "kind", "reported")),
                currentness="current",
                first_tick=int(getattr(response, "tick", 0)),
                last_tick=int(getattr(response, "tick", 0)),
                source="dispute",
                parent_ref=case_ref,
                case_ref=case_ref,
            )
        )

    _LOG.debug(
        "observer_institutions_disputes cases=%s associated=%s",
        len(cases),
        len({row.organization_id for row in associations}),
    )
    return tuple(associations)


def associate_formal_rules(
    rows: object,
    *,
    owner_default_org: Mapping[str, str],
) -> tuple[LegalAssociation, ...]:
    """Associate rules only when one owner has one exact contributing concept."""

    associations: list[LegalAssociation] = []
    for rule in tuple(getattr(rows, "rules", ()) or ()):
        owner_id = str(getattr(rule, "owner_id", ""))
        organization_id = owner_default_org.get(owner_id)
        if organization_id is None:
            continue
        status = str(getattr(rule, "status", "unknown"))
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="rule",
                status=status,
                currentness="current",
                first_tick=0,
                last_tick=0,
                source="formal_rule",
                authority_ref=str(getattr(rule, "rule_id", "")) or None,
            )
        )
    for response in tuple(getattr(rows, "responses", ()) or ()):
        owner_id = str(getattr(response, "owner_id", ""))
        organization_id = owner_default_org.get(owner_id)
        if organization_id is None:
            continue
        tick = int(getattr(response, "tick", 0))
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="rule_response",
                status=str(getattr(response, "kind", "reported")),
                currentness="current",
                first_tick=tick,
                last_tick=tick,
                source="formal_rule",
                parent_ref=str(getattr(response, "rule_id", "")) or None,
            )
        )
    return tuple(associations)


def associate_agreements(
    diplomacy_rows: object | None,
    *,
    owner_party_map: Mapping[tuple[str, str], str],
) -> tuple[LegalAssociation, ...]:
    """Associate treaties and instruments through exact typed organization parties."""

    if diplomacy_rows is None:
        return ()
    associations: list[LegalAssociation] = []
    for treaty in tuple(getattr(diplomacy_rows, "treaties", ()) or ()):
        owner_id = str(getattr(treaty, "owner_token", ""))
        parties = tuple(str(item) for item in getattr(treaty, "party_tokens", ()))
        orgs = {
            org
            for party in parties
            if (org := owner_party_map.get((owner_id, party))) is not None
        }
        organization_id = _unique_org(orgs)
        if organization_id is None:
            continue
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="agreement",
                status="reported",
                currentness="current",
                first_tick=int(getattr(treaty, "opened_tick", 0)),
                last_tick=int(getattr(treaty, "last_tick", 0)),
                source="diplomacy",
                authority_ref=str(getattr(treaty, "current_version_id", ""))
                or None,
            )
        )
    for instrument in tuple(getattr(diplomacy_rows, "instruments", ()) or ()):
        if getattr(instrument, "instrument_kind", None) not in {
            "agreement",
            "promise",
        }:
            continue
        owner_id = str(getattr(instrument, "owner_token", ""))
        parties = tuple(
            str(item) for item in getattr(instrument, "party_tokens", ())
        )
        orgs = {
            org
            for party in parties
            if (org := owner_party_map.get((owner_id, party))) is not None
        }
        organization_id = _unique_org(orgs)
        if organization_id is None:
            continue
        opened = int(getattr(instrument, "opened_tick", 0))
        end_value = getattr(instrument, "end_tick", None)
        associations.append(
            LegalAssociation(
                organization_id=organization_id,
                owner_id=owner_id,
                record_kind="agreement",
                status=str(getattr(instrument, "instrument_kind", "reported")),
                currentness="current",
                first_tick=opened,
                last_tick=int(end_value) if isinstance(end_value, int) else opened,
                source="diplomacy",
                authority_ref=str(getattr(instrument, "instrument_id", ""))
                or None,
            )
        )
    return tuple(associations)


def associate_commitments(
    owner_rows: Sequence[object],
    *,
    owner_concept_map: Mapping[tuple[str, str], str],
) -> tuple[LegalAssociation, ...]:
    """Project native internal commitments as agreement records."""

    associations: list[LegalAssociation] = []
    for owner in owner_rows:
        owner_id = str(getattr(owner, "owner_id", ""))
        for concept in tuple(getattr(owner, "concepts", ()) or ()):
            concept_id = str(getattr(concept, "organization_id", ""))
            organization_id = owner_concept_map.get((owner_id, concept_id))
            if organization_id is None:
                continue
            for commitment in tuple(getattr(owner, "commitments", ()) or ()):
                if (
                    str(getattr(commitment, "owner_id", "")) != owner_id
                    or str(getattr(commitment, "organization_id", ""))
                    != concept_id
                ):
                    continue
                first_tick = int(getattr(commitment, "first_tick", 0))
                last_tick = int(getattr(commitment, "last_tick", first_tick))
                associations.append(
                    LegalAssociation(
                        organization_id=organization_id,
                        owner_id=owner_id,
                        record_kind="commitment",
                        status=str(getattr(commitment, "status", "unknown")),
                        currentness="current",
                        first_tick=first_tick,
                        last_tick=last_tick,
                        source="commitment",
                        authority_ref=str(
                            getattr(commitment, "commitment_id", "")
                        )
                        or None,
                    )
                )
    return tuple(associations)
