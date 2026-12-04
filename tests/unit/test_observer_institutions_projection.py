from __future__ import annotations

import json
from dataclasses import replace

import pytest

from simulation.observer_institutions import (
    InstitutionAgreementData,
    InstitutionCandidateData,
    InstitutionCoverage,
    InstitutionDecisionData,
    InstitutionLineageData,
    InstitutionMembershipData,
    InstitutionOccurrence,
    InstitutionProcedureData,
    InstitutionPublicationError,
    InstitutionReferencedRecordData,
    InstitutionRoleData,
    InstitutionRow,
    InstitutionRuleData,
    InstitutionSource,
    InstitutionsPublication,
    institution_client_revision,
    stored_families,
)
from simulation.observer_institutions_codec import (
    InstitutionsCodecError,
    decode_institutions_publication,
    encode_institutions_publication,
    institutions_publication_digest,
)

_BOUNDARY = 8
_DIGEST = "a" * 64


def _coverage(*, unavailable: str | None = None) -> tuple[InstitutionCoverage, ...]:
    return tuple(
        InstitutionCoverage(
            family=family,
            availability="unavailable" if family == unavailable else "complete",
            reason="not_captured" if family == unavailable else None,
        )
        for family in stored_families()
    )


def _candidate() -> InstitutionRow:
    return InstitutionRow(
        row_id="org-one",
        organization_id="org-one",
        kind="candidate",
        evidence_class="analytical",
        source="organization",
        first_tick=1,
        last_tick=7,
        recorded_boundary=_BOUNDARY,
        data=InstitutionCandidateData(
            status="emerged", evidence_span_start=1, evidence_span_end=7
        ),
    )


def _publication(
    rows: tuple[InstitutionRow, ...] | None = None,
    *,
    coverage: tuple[InstitutionCoverage, ...] | None = None,
) -> InstitutionsPublication:
    return InstitutionsPublication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        sources=(InstitutionSource("organization", "org-pub-1", _DIGEST),),
        coverage=_coverage() if coverage is None else coverage,
        rows=(_candidate(),) if rows is None else rows,
    )


def test_empty_complete_publication_round_trips() -> None:
    publication = _publication(rows=())
    encoded = encode_institutions_publication(publication)
    decoded = decode_institutions_publication(encoded)
    assert decoded == publication
    assert encode_institutions_publication(decoded) == encoded
    assert decoded.client_revision == institution_client_revision(decoded)
    assert len(decoded.client_revision) == 64


def test_all_row_kinds_round_trip() -> None:
    rows = (
        _candidate(),
        InstitutionRow(
            row_id="mem-1",
            organization_id="org-one",
            kind="membership",
            evidence_class="owner_claim",
            source="organization",
            first_tick=2,
            last_tick=7,
            recorded_boundary=_BOUNDARY,
            data=InstitutionMembershipData(
                member_token="agent-a",
                status="disputed",
                basis="observed",
                temporal_scope="open",
                support_count=2,
                contest_count=1,
                expiry_tick=None,
            ),
        ),
        InstitutionRow(
            row_id="role-1",
            organization_id="org-one",
            kind="role",
            evidence_class="owner_claim",
            source="office",
            first_tick=2,
            last_tick=6,
            recorded_boundary=_BOUNDARY,
            data=InstitutionRoleData(
                role_ref="role-keeper",
                record_kind="succession",
                status="observed",
                owner_token="agent-a",
                occupant_token="agent-b",
                predecessor_ref="agent-c",
                occupant_ref="agent-b",
            ),
        ),
        InstitutionRow(
            row_id="res-1",
            organization_id="org-one",
            kind="resource",
            evidence_class="owner_claim",
            source="organization",
            first_tick=2,
            last_tick=4,
            recorded_boundary=_BOUNDARY,
            data=InstitutionReferencedRecordData(
                reference="store-a",
                reference_kind="resource_reference",
                status="claimed",
            ),
        ),
        InstitutionRow(
            row_id="proc-1",
            organization_id="org-one",
            kind="procedure",
            evidence_class="owner_claim",
            source="organization",
            first_tick=3,
            last_tick=3,
            recorded_boundary=_BOUNDARY,
            data=InstitutionProcedureData(
                reference="procedure-record", status="reported"
            ),
        ),
        InstitutionRow(
            row_id="dec-1",
            organization_id="org-one",
            kind="decision",
            evidence_class="owner_claim",
            source="organization",
            first_tick=4,
            last_tick=4,
            recorded_boundary=_BOUNDARY,
            data=InstitutionDecisionData(
                decision_kind="collective_decision",
                status="recognized",
                support_count=3,
                contest_count=1,
                parent_ref=None,
            ),
        ),
        InstitutionRow(
            row_id="lin-1",
            organization_id="org-one",
            kind="lineage",
            evidence_class="owner_claim",
            source="organization_lineage",
            first_tick=5,
            last_tick=5,
            recorded_boundary=_BOUNDARY,
            data=InstitutionLineageData(
                transition_id="trn-1",
                transition_kind="split",
                provenance="native",
                predecessor_ids=("org-one",),
                successor_ids=("org-two", "org-three"),
            ),
        ),
        InstitutionRow(
            row_id="case-1",
            organization_id="org-one",
            kind="dispute_rule",
            evidence_class="owner_claim",
            source="dispute",
            first_tick=6,
            last_tick=6,
            recorded_boundary=_BOUNDARY,
            data=InstitutionRuleData(
                record_kind="case",
                status="open",
                currentness="current",
                owner_token="agent-a",
                parent_ref=None,
                authority_ref="role-keeper",
            ),
            occurrence=InstitutionOccurrence(
                event_id="evt-case", tick=6, sequence=2
            ),
        ),
        InstitutionRow(
            row_id="agr-1",
            organization_id="org-one",
            kind="agreement",
            evidence_class="owner_claim",
            source="diplomacy",
            first_tick=7,
            last_tick=7,
            recorded_boundary=_BOUNDARY,
            data=InstitutionAgreementData(
                instrument_kind="treaty_version",
                status="proposed",
                parent_ref=None,
            ),
        ),
    )
    publication = _publication(rows=rows)
    decoded = decode_institutions_publication(
        encode_institutions_publication(publication)
    )
    assert decoded.rows == rows
    assert decoded == publication


def test_unrecognized_field_is_rejected() -> None:
    payload = json.loads(encode_institutions_publication(_publication()))
    payload["sneaky"] = True
    with pytest.raises(InstitutionsCodecError):
        decode_institutions_publication(payload)


def test_forbidden_field_is_rejected() -> None:
    payload = json.loads(encode_institutions_publication(_publication()))
    payload["rows"][0]["verdict"] = "guilty"
    with pytest.raises(InstitutionsCodecError):
        decode_institutions_publication(payload)


def test_duplicate_rows_are_rejected() -> None:
    with pytest.raises(InstitutionPublicationError):
        _publication(rows=(_candidate(), _candidate()))


def test_reversed_span_is_rejected() -> None:
    with pytest.raises(InstitutionPublicationError):
        InstitutionCandidateData(
            status="emerged", evidence_span_start=5, evidence_span_end=4
        )


def test_future_evidence_is_rejected() -> None:
    with pytest.raises(InstitutionPublicationError):
        _publication(
            rows=(
                replace(
                    _candidate(),
                    last_tick=_BOUNDARY + 1,
                    recorded_boundary=_BOUNDARY + 1,
                ),
            )
        )


def test_future_occurrence_is_rejected() -> None:
    with pytest.raises(InstitutionPublicationError):
        InstitutionRow(
            row_id="case-1",
            organization_id="org-one",
            kind="dispute_rule",
            evidence_class="owner_claim",
            source="dispute",
            first_tick=6,
            last_tick=6,
            recorded_boundary=_BOUNDARY,
            data=InstitutionRuleData(
                record_kind="case",
                status="open",
                currentness="current",
            ),
            occurrence=InstitutionOccurrence(
                event_id="evt-case", tick=_BOUNDARY, sequence=0
            ),
        )


def test_occurrence_is_limited_to_disputes() -> None:
    with pytest.raises(InstitutionPublicationError):
        replace(
            _candidate(),
            occurrence=InstitutionOccurrence(
                event_id="evt-case", tick=1, sequence=0
            ),
        )


def test_wrong_lineage_arity_is_rejected() -> None:
    with pytest.raises(InstitutionPublicationError):
        InstitutionLineageData(
            transition_id="trn-1",
            transition_kind="split",
            provenance="native",
            predecessor_ids=("org-one",),
            successor_ids=("org-two",),
        )


def test_dangling_organization_is_rejected() -> None:
    row = replace(_candidate(), organization_id="org-missing")
    with pytest.raises(InstitutionPublicationError):
        _publication(rows=(row,))


def test_candidate_scope_must_match_its_own_id() -> None:
    row = replace(_candidate(), organization_id="org-other")
    with pytest.raises(InstitutionPublicationError):
        _publication(rows=(row,))


def test_missing_coverage_family_is_rejected() -> None:
    coverage = _coverage()[:-1]
    with pytest.raises(InstitutionPublicationError):
        _publication(coverage=coverage)


def test_hidden_occurrence_does_not_affect_client_revision() -> None:
    case = InstitutionRow(
        row_id="case-1",
        organization_id="org-one",
        kind="dispute_rule",
        evidence_class="owner_claim",
        source="dispute",
        first_tick=6,
        last_tick=6,
        recorded_boundary=_BOUNDARY,
        data=InstitutionRuleData(
            record_kind="case", status="open", currentness="current"
        ),
        occurrence=InstitutionOccurrence(event_id="evt-a", tick=6, sequence=0),
    )
    second_case = replace(
        case,
        occurrence=InstitutionOccurrence(
            event_id="evt-b", tick=6, sequence=3
        ),
    )
    with_case = _publication(rows=(_candidate(), case))
    with_other_case = _publication(rows=(_candidate(), second_case))
    assert with_case.client_revision == with_other_case.client_revision
    assert institutions_publication_digest(
        with_case
    ) != institutions_publication_digest(with_other_case)


def test_integer_and_token_limits_are_enforced() -> None:
    with pytest.raises(InstitutionPublicationError):
        InstitutionOccurrence(
            event_id="evt-a", tick=2**53, sequence=0
        )
    with pytest.raises(InstitutionPublicationError):
        InstitutionOccurrence(
            event_id="x" * 129, tick=1, sequence=0
        )


def test_publication_sources_and_coverage_are_canonical() -> None:
    coverage = tuple(reversed(_coverage()))
    publication = _publication(coverage=coverage)
    assert tuple(item.family for item in publication.coverage) == stored_families()
    decoded = decode_institutions_publication(
        encode_institutions_publication(publication)
    )
    assert decoded.coverage == publication.coverage
