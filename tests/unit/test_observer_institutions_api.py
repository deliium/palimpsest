from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest
from pydantic import SecretStr

from api.errors import ApiError, not_found
from api.observer_institutions_cursor import ObserverInstitutionsCursorCodec
from api.observer_institutions_service import (
    ObserverInstitutionsOccurrenceQuery,
    ObserverInstitutionsQuery,
    ObserverInstitutionsReadService,
)
from api.observer_service import ObserverReadService
from api.presentation_static import version_payload
from infrastructure.settings import Settings
from simulation.observer_institutions import (
    InstitutionBoundary,
    InstitutionCandidateData,
    InstitutionCoverage,
    InstitutionMembershipData,
    InstitutionOccurrence,
    InstitutionRow,
    InstitutionRuleData,
    InstitutionsPublication,
    stored_families,
)

_BOUNDARY = 8
_REVISION = "b" * 64


def _coverage() -> tuple[InstitutionCoverage, ...]:
    return tuple(
        InstitutionCoverage(family, "complete") for family in stored_families()
    )


def _publication() -> InstitutionsPublication:
    rows = (
        InstitutionRow(
            row_id="org-one",
            organization_id="org-one",
            kind="candidate",
            evidence_class="analytical",
            source="organization",
            first_tick=1,
            last_tick=7,
            recorded_boundary=_BOUNDARY,
            data=InstitutionCandidateData(
                status="recognized",
                evidence_span_start=1,
                evidence_span_end=7,
            ),
        ),
        InstitutionRow(
            row_id="org-two",
            organization_id="org-two",
            kind="candidate",
            evidence_class="analytical",
            source="organization",
            first_tick=3,
            last_tick=6,
            recorded_boundary=_BOUNDARY,
            data=InstitutionCandidateData(
                status="partial",
                evidence_span_start=3,
                evidence_span_end=6,
            ),
        ),
        InstitutionRow(
            row_id="mem-one",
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
                temporal_scope="ongoing",
                support_count=2,
                contest_count=1,
            ),
        ),
        InstitutionRow(
            row_id="case-one",
            organization_id="org-one",
            kind="dispute_rule",
            evidence_class="owner_claim",
            source="dispute",
            first_tick=5,
            last_tick=5,
            recorded_boundary=_BOUNDARY,
            data=InstitutionRuleData(
                record_kind="case",
                status="open",
                currentness="current",
                owner_token="agent-a",
                authority_ref="orgc-one",
            ),
            occurrence=InstitutionOccurrence(
                event_id="evt-one", tick=5, sequence=2
            ),
        ),
    )
    return InstitutionsPublication(
        run_id="run-one",
        boundary=_BOUNDARY,
        predecessor_publication_hash=None,
        sources=(),
        coverage=_coverage(),
        rows=rows,
    )


class _Reader:
    def __init__(self, publication: InstitutionsPublication) -> None:
        self._publication = publication

    def list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]:
        if run_id != "run-one":
            return ()
        return (
            InstitutionBoundary(
                run_id=run_id,
                boundary=_BOUNDARY,
                publication_revision=self._publication.client_revision,
            ),
        )

    def read(
        self, run_id: str, boundary: int
    ) -> InstitutionsPublication | None:
        if run_id == "run-one" and boundary == _BOUNDARY:
            return self._publication
        return None


class _Observer:
    def __init__(self, *, visible: bool = True) -> None:
        self._visible = visible

    async def resolve_v4_history(
        self,
        run_id: str,
        *,
        tick: int | None,
        through_sequence: int | None,
        family: object | None,
        require_visible_event: bool = False,
    ) -> object:
        if through_sequence is not None:
            if not self._visible:
                raise not_found(code="observer_event_not_found")
            return SimpleNamespace(
                v4_proof=SimpleNamespace(
                    resolved_tick=tick,
                    resolved_through_sequence=through_sequence,
                    predecessor_commit_hash=None,
                ),
                events=(
                    SimpleNamespace(
                        tick=tick,
                        sequence=through_sequence,
                        event_id=SimpleNamespace(value="evt-one"),
                        details=SimpleNamespace(),
                    ),
                ),
            )
        return SimpleNamespace(
            v4_proof=SimpleNamespace(
                resolved_tick=tick,
                resolved_through_sequence=None,
                predecessor_commit_hash=None,
            ),
            events=(),
        )


def _service(
    *, observable: _Observer | None = None
) -> ObserverInstitutionsReadService:
    return ObserverInstitutionsReadService(
        _Reader(_publication()),
        cast(ObserverReadService, observable or _Observer()),
        ObserverInstitutionsCursorCodec(b"k" * 32),
    )


@pytest.mark.asyncio
async def test_organizations_and_membership_pages() -> None:
    service = _service()
    organizations = await service.read(
        "run-one",
        ObserverInstitutionsQuery(family="organizations", boundary=_BOUNDARY),
    )
    assert [row.id for row in organizations.rows] == ["org-one", "org-two"]
    membership = await service.read(
        "run-one",
        ObserverInstitutionsQuery(
            family="membership",
            boundary=_BOUNDARY,
            organization_id="org-one",
            revision=organizations.revision,
        ),
    )
    assert len(membership.rows) == 1
    assert membership.rows[0].data["status"] == "disputed"
    assert membership.revision == _publication().client_revision


@pytest.mark.asyncio
async def test_pagination_is_scope_bound() -> None:
    service = _service()
    first = await service.read(
        "run-one",
        ObserverInstitutionsQuery(
            family="organizations", boundary=_BOUNDARY, limit=1
        ),
    )
    assert len(first.rows) == 1
    assert first.next_cursor is not None
    second = await service.read(
        "run-one",
        ObserverInstitutionsQuery(
            family="organizations",
            boundary=_BOUNDARY,
            limit=1,
            cursor=first.next_cursor,
        ),
    )
    assert [row.id for row in second.rows] == ["org-two"]
    with pytest.raises(ApiError) as excinfo:
        await service.read(
            "run-one",
            ObserverInstitutionsQuery(
                family="membership",
                boundary=_BOUNDARY,
                organization_id="org-one",
                revision=_publication().client_revision,
                cursor=first.next_cursor,
            ),
        )
    assert excinfo.value.status == 400


@pytest.mark.asyncio
async def test_unknown_candidate_and_revision_mismatch() -> None:
    service = _service()
    with pytest.raises(ApiError) as excinfo:
        await service.read(
            "run-one",
            ObserverInstitutionsQuery(
                family="membership",
                boundary=_BOUNDARY,
                organization_id="org-missing",
                revision=_publication().client_revision,
            ),
        )
    assert excinfo.value.status == 404
    with pytest.raises(ApiError) as excinfo:
        await service.read(
            "run-one",
            ObserverInstitutionsQuery(
                family="organizations",
                boundary=_BOUNDARY,
                revision="a" * 64,
            ),
        )
    assert excinfo.value.status == 409


@pytest.mark.asyncio
async def test_unpublished_boundary_is_unavailable() -> None:
    service = _service()
    result = await service.read(
        "run-one",
        ObserverInstitutionsQuery(family="organizations", boundary=7),
    )
    assert result.availability == "unavailable"
    assert result.reason_code == "not_captured"


@pytest.mark.asyncio
async def test_occurrence_requires_visible_exact_event() -> None:
    service = _service()
    result = await service.read_occurrence(
        "run-one",
        ObserverInstitutionsOccurrenceQuery(
            boundary=_BOUNDARY,
            revision=_publication().client_revision,
            organization_id="org-one",
            row_id="case-one",
        ),
    )
    assert result.availability == "available"
    assert result.target is not None
    assert result.target.tick == 5
    hidden = await _service(observable=_Observer(visible=False)).read_occurrence(
        "run-one",
        ObserverInstitutionsOccurrenceQuery(
            boundary=_BOUNDARY,
            revision=_publication().client_revision,
            organization_id="org-one",
            row_id="case-one",
        ),
    )
    assert hidden.availability == "unavailable"
    assert hidden.reason_code == "no_visible_occurrence"


@pytest.mark.asyncio
async def test_boundaries_directory() -> None:
    result = await _service().read(
        "run-one",
        ObserverInstitutionsQuery(family="boundaries", boundary=0),
    )
    assert len(result.rows) == 1
    assert result.rows[0].data["boundary"] == _BOUNDARY


@pytest.mark.asyncio
async def test_detail_requires_revision() -> None:
    with pytest.raises(ApiError) as excinfo:
        await _service().read(
            "run-one",
            ObserverInstitutionsQuery(
                family="membership",
                boundary=_BOUNDARY,
                organization_id="org-one",
            ),
        )
    assert excinfo.value.status == 400


class _MutableReader(_Reader):
    def __init__(self, publication: InstitutionsPublication) -> None:
        super().__init__(publication)
        self.boundaries = [
            InstitutionBoundary(
                run_id="run-one",
                boundary=_BOUNDARY,
                publication_revision=publication.client_revision,
            ),
            InstitutionBoundary("run-one", 7, "d" * 64),
        ]

    def list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]:
        return tuple(self.boundaries)


@pytest.mark.asyncio
async def test_stale_directory_continuation_is_rejected() -> None:
    reader = _MutableReader(_publication())
    service = ObserverInstitutionsReadService(
        reader,
        cast(ObserverReadService, _Observer()),
        ObserverInstitutionsCursorCodec(b"k" * 32),
    )
    first = await service.read(
        "run-one",
        ObserverInstitutionsQuery(family="boundaries", boundary=0, limit=1),
    )
    assert first.next_cursor is not None
    reader.boundaries.insert(
        0,
        InstitutionBoundary(
            run_id="run-one", boundary=9, publication_revision="c" * 64
        ),
    )
    with pytest.raises(ApiError) as excinfo:
        await service.read(
            "run-one",
            ObserverInstitutionsQuery(
                family="boundaries",
                boundary=0,
                limit=1,
                cursor=first.next_cursor,
            ),
        )
    assert excinfo.value.status == 409


class _CorruptReader:
    def list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]:
        raise ValueError("observer_institutions_index_corrupt")

    def read(self, run_id: str, boundary: int) -> None:
        del run_id, boundary
        raise ValueError("observer_institutions_index_corrupt")


@pytest.mark.asyncio
async def test_corrupt_publication_is_unavailable_source() -> None:
    service = ObserverInstitutionsReadService(
        _CorruptReader(),
        cast(ObserverReadService, _Observer()),
        ObserverInstitutionsCursorCodec(b"k" * 32),
    )
    for query in (
        ObserverInstitutionsQuery(family="organizations", boundary=_BOUNDARY),
        ObserverInstitutionsQuery(family="boundaries", boundary=0),
    ):
        with pytest.raises(ApiError) as excinfo:
            await service.read("run-one", query)
        assert excinfo.value.status == 503


@pytest.mark.asyncio
async def test_institution_errors_are_not_cached() -> None:
    from starlette.requests import Request

    from api.app import _api_error_exception_handler
    from api.errors import bad_request

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/v1/simulations/run-one/observer/institutions",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("test", 80),
            "client": ("test", 1),
        }
    )
    response = await _api_error_exception_handler(
        request, bad_request(code="invalid_observer_institutions_query")
    )
    assert response.headers["cache-control"] == "no-store"


def test_version_only_advertises_attached_debug_feature() -> None:
    enabled = Settings(
        api_debug_enabled=True, api_debug_credential=SecretStr("d" * 32)
    )
    assert version_payload(enabled)["observer_institutions_protocol"] == ""
    assert version_payload(
        enabled, observer_institutions_attached=True
    )["observer_institutions_protocol"] == "observer-institutions-v1"
    disabled = Settings()
    assert version_payload(
        disabled, observer_institutions_attached=True
    )["observer_institutions_protocol"] == ""
