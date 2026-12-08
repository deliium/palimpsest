from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest

from api.errors import ApiError
from api.observer_culture_cursor import ObserverCultureCursorCodec
from api.observer_culture_service import (
    ObserverCulturePage,
    ObserverCultureQuery,
    ObserverCultureReadService,
)
from api.observer_service import ObserverReadService
from persistence.observer_culture_knowledge_filesystem import (
    CultureKnowledgeFilesystemError,
)
from simulation.observer_culture_knowledge import (
    CultureBoundaryAnchor,
    CultureBoundaryRow,
    CultureDistributionRow,
    CultureKnowledgeAnchorKind,
    CultureKnowledgeAxis,
    CultureKnowledgeCoverage,
    CultureKnowledgeDistributionRelation,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeLineageRelation,
    CultureKnowledgeProjection,
    CultureKnowledgeScopeRef,
    CultureKnowledgeSection,
    CultureKnowledgeStoredScope,
    CultureKnowledgeView,
    CultureLineageRow,
    CultureTechnologyDescriptor,
    CultureTraitRow,
    culture_boundary_id,
    culture_distribution_id,
    culture_lineage_id,
    culture_scope_revision,
    culture_trait_id,
)

pytestmark = pytest.mark.unit
_RUN = "run-culture-api"
_FAMILY = CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION
_HASH_32 = "a" * 64
_HASH_64 = "b" * 64


def _rows(page: ObserverCulturePage) -> tuple[dict[str, object], ...]:
    return tuple(cast(dict[str, object], row) for row in page.rows)


def _revision(page: ObserverCulturePage) -> str:
    value = page.payload["revision"]
    assert isinstance(value, str)
    return value


def _cursor(page: ObserverCulturePage) -> str | None:
    value = page.payload["next_cursor"]
    assert value is None or isinstance(value, str)
    return value


def _trait(native_id: str, first: int) -> CultureTraitRow:
    return CultureTraitRow(
        id=culture_trait_id(
            run_id=_RUN,
            view=CultureKnowledgeView.RESEARCHER,
            owner_id=None,
            family=_FAMILY,
            native_kind="technique",
            native_id=native_id,
        ),
        evidence_class=CultureKnowledgeEvidenceClass.SUBJECTIVE,
        label=native_id,
        first_boundary=first,
        descriptor=CultureTechnologyDescriptor(process_code="mill_grain"),
    )


def _projection() -> CultureKnowledgeProjection:
    boundaries = tuple(
        CultureBoundaryRow(
            id=culture_boundary_id(
                run_id=_RUN,
                view=CultureKnowledgeView.RESEARCHER,
                owner_id=None,
                family=_FAMILY,
                boundary=boundary,
            ),
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            boundary=boundary,
            window_start=None,
            coverage=CultureKnowledgeCoverage.COMPLETE,
            reason=None,
        )
        for boundary in (32, 64)
    )
    first = _trait("technique-1", 32)
    second = _trait("technique-2", 64)
    distribution = CultureDistributionRow(
        id=culture_distribution_id(
            run_id=_RUN,
            view=CultureKnowledgeView.RESEARCHER,
            owner_id=None,
            family=_FAMILY,
            trait_id=first.id,
            axis=CultureKnowledgeAxis.GEOGRAPHIC,
            anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
            anchor_id="loc-a",
            relation=CultureKnowledgeDistributionRelation.PRESENT,
        ),
        evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
        trait_id=first.id,
        axis=CultureKnowledgeAxis.GEOGRAPHIC,
        anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
        anchor_id="loc-a",
        count=1,
        eligible=None,
        relation=CultureKnowledgeDistributionRelation.PRESENT,
    )
    lineage = CultureLineageRow(
        id=culture_lineage_id(
            run_id=_RUN,
            view=CultureKnowledgeView.RESEARCHER,
            owner_id=None,
            family=_FAMILY,
            trait_id=second.id,
            source_id=first.id,
            target_id=second.id,
            relation=CultureKnowledgeLineageRelation.REVISION,
            observed_boundary=64,
        ),
        evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
        trait_id=second.id,
        source_id=first.id,
        source_label=first.label,
        target_id=second.id,
        target_label=second.label,
        relation=CultureKnowledgeLineageRelation.REVISION,
        observed_boundary=64,
        window_start=None,
        native_tick=63,
    )
    return CultureKnowledgeProjection(
        family=_FAMILY,
        view=CultureKnowledgeView.RESEARCHER,
        owner_id=None,
        anchors=(
            CultureBoundaryAnchor(32, _HASH_32, 1),
            CultureBoundaryAnchor(64, _HASH_64, 2),
        ),
        boundaries=boundaries,
        traits=(first, second),
        distribution=(distribution,),
        lineage=(lineage,),
    )


class _Reader:
    def __init__(self, projection: CultureKnowledgeProjection) -> None:
        self.projection = projection
        self.revision = culture_scope_revision(_RUN, projection)
        self.calls: list[tuple[object, object, object]] = []
        self.ref = CultureKnowledgeScopeRef(
            run_id=_RUN,
            family=projection.family,
            view=projection.view,
            owner_id=None,
            terminal_boundary=64,
            revision=self.revision,
        )

    def list_scopes(self, run_id: str) -> tuple[CultureKnowledgeScopeRef, ...]:
        assert run_id == _RUN
        return (self.ref,)

    def read(
        self,
        run_id: str,
        family: CultureKnowledgeFamily,
        view: CultureKnowledgeView,
        owner_id: str | None,
        revision: str,
    ) -> CultureKnowledgeStoredScope | None:
        assert run_id == _RUN
        assert family is self.projection.family
        self.calls.append((family, view, owner_id))
        if revision != self.revision:
            raise CultureKnowledgeFilesystemError("culture_knowledge_revision_changed")
        return CultureKnowledgeStoredScope(
            ref=self.ref,
            projection=self.projection,
            manifest_digest="c" * 64,
        )


class _Observer:
    def __init__(self, *, mismatch: bool = False) -> None:
        self.mismatch = mismatch

    async def resolve_v4_history(
        self,
        run_id: str,
        tick: int,
        through_sequence: int | None,
        family: object,
    ) -> object:
        return SimpleNamespace(
            v4_proof=SimpleNamespace(
                resolved_tick=tick,
                resolved_through_sequence=None,
                predecessor_commit_hash=(_HASH_32 if tick == 32 else _HASH_64)
                if not self.mismatch
                else "d" * 64,
            )
        )


def _service(*, mismatch: bool = False) -> ObserverCultureReadService:
    return ObserverCultureReadService(
        _Reader(_projection()),
        cast(ObserverReadService, _Observer(mismatch=mismatch)),
        ObserverCultureCursorCodec(b"k" * 32),
    )


@pytest.mark.asyncio
async def test_boundaries_and_future_exclusion() -> None:
    service = _service()
    boundaries = await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.BOUNDARIES,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
        ),
    )
    assert [row["boundary"] for row in _rows(boundaries)] == [32, 64]
    assert boundaries.payload["boundary"] is None

    traits = await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.TRAITS,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
            boundary=32,
            revision=_revision(boundaries),
        ),
    )
    assert [row["label"] for row in _rows(traits)] == ["technique-1"]

    future = await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.DISTRIBUTION,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
            boundary=32,
            trait_id=_trait("technique-2", 64).id,
            revision=_revision(boundaries),
        ),
    )
    assert future.rows == ()
    assert future.payload["reason"] == "trait_not_yet_observed"


@pytest.mark.asyncio
async def test_revision_proof_and_scope_fail_closed() -> None:
    service = _service()
    with pytest.raises(ApiError) as stale:
        await service.read(
            _RUN,
            ObserverCultureQuery(
                section=CultureKnowledgeSection.TRAITS,
                family=_FAMILY,
                view=CultureKnowledgeView.RESEARCHER,
                boundary=32,
                revision="f" * 64,
            ),
        )
    assert stale.value.code == "observer_culture_revision_changed"

    with pytest.raises(ApiError) as proof:
        await _service(mismatch=True).read(
            _RUN,
            ObserverCultureQuery(
                section=CultureKnowledgeSection.TRAITS,
                family=_FAMILY,
                view=CultureKnowledgeView.RESEARCHER,
                boundary=32,
            ),
        )
    assert proof.value.code == "observer_culture_boundary_mismatch"

    with pytest.raises(ApiError) as family:
        await service.read(
            _RUN,
            ObserverCultureQuery(
                section=CultureKnowledgeSection.TRAITS,
                family=CultureKnowledgeFamily.VOCABULARY,
                view=CultureKnowledgeView.RESEARCHER,
                boundary=32,
            ),
        )
    assert family.value.code == "observer_culture_scope_unavailable"


@pytest.mark.asyncio
async def test_cursor_pages_without_repeating_rows() -> None:
    service = _service()
    first = await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.BOUNDARIES,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
            limit=1,
        ),
    )
    assert len(first.rows) == 1
    assert first.payload["next_cursor"]
    second = await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.BOUNDARIES,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
            limit=1,
            revision=_revision(first),
            cursor=_cursor(first),
        ),
    )
    assert [row["boundary"] for row in _rows(second)] == [64]
    assert second.payload["next_cursor"] is None


@pytest.mark.asyncio
async def test_selected_scope_reads_only_the_requested_partition() -> None:
    reader = _Reader(_projection())
    service = ObserverCultureReadService(
        reader,
        cast(ObserverReadService, _Observer()),
        ObserverCultureCursorCodec(b"k" * 32),
    )
    await service.read(
        _RUN,
        ObserverCultureQuery(
            section=CultureKnowledgeSection.BOUNDARIES,
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
        ),
    )
    assert reader.calls == [(_FAMILY, CultureKnowledgeView.RESEARCHER, None)]
