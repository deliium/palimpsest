from __future__ import annotations

import json

import pytest

from simulation.observer_culture_knowledge import (
    CULTURE_KNOWLEDGE_API_PAGE_BYTES,
    CULTURE_KNOWLEDGE_API_PAGE_ROWS,
    CULTURE_KNOWLEDGE_GENERATION_ROWS,
    CULTURE_KNOWLEDGE_MAX_SAMPLES,
    CULTURE_KNOWLEDGE_MAX_TICKS,
    CULTURE_KNOWLEDGE_SAMPLE_INTERVAL,
    CultureBoundaryAnchor,
    CultureBoundaryRow,
    CultureDescriptor,
    CultureDistributionRow,
    CultureKnowledgeAnchorKind,
    CultureKnowledgeAxis,
    CultureKnowledgeCoverage,
    CultureKnowledgeDistributionRelation,
    CultureKnowledgeError,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeLineageRelation,
    CultureKnowledgeManifest,
    CultureKnowledgeProjection,
    CultureKnowledgeReason,
    CultureKnowledgeView,
    CultureLineageRow,
    CultureSourceDigest,
    CultureTechnologyDescriptor,
    CultureTerminalProof,
    CultureTraitRow,
    culture_boundary_id,
    culture_distribution_id,
    culture_lineage_id,
    culture_manifest_digest,
    culture_scope_revision,
    culture_trait_id,
    decode_culture_knowledge_manifest,
    encode_culture_knowledge_manifest,
)

_RUN = "run-culture-1"
_HASH_A = "a" * 64
_HASH_B = "b" * 64
_HASH_C = "c" * 64
_FAMILY = CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION
class _DescriptorUnset:
    """Sentinel type distinguishing "use the default" from an explicit None."""


_DESCRIPTOR_UNSET = _DescriptorUnset()


def _boundary_rows(
    family: CultureKnowledgeFamily = _FAMILY,
    *,
    view: CultureKnowledgeView = CultureKnowledgeView.RESEARCHER,
    owner: str | None = None,
    boundaries: tuple[int, ...] = (32, 64),
    evidence_class: CultureKnowledgeEvidenceClass = (
        CultureKnowledgeEvidenceClass.ANALYTICAL
    ),
) -> tuple[CultureBoundaryRow, ...]:
    rows = []
    for boundary in boundaries:
        rows.append(
            CultureBoundaryRow(
                id=culture_boundary_id(
                    run_id=_RUN,
                    view=view,
                    owner_id=owner,
                    family=family,
                    boundary=boundary,
                ),
                evidence_class=evidence_class,
                boundary=boundary,
                window_start=None,
                coverage=CultureKnowledgeCoverage.COMPLETE,
                reason=None,
            )
        )
    return tuple(rows)


def _anchors(
    boundaries: tuple[int, ...] = (32, 64),
) -> tuple[CultureBoundaryAnchor, ...]:
    return tuple(
        CultureBoundaryAnchor(
            boundary=boundary,
            predecessor_commit_hash=_HASH_A if boundary == 32 else _HASH_B,
            state_revision=boundary // 32,
        )
        for boundary in boundaries
    )


def _trait(
    *,
    view: CultureKnowledgeView = CultureKnowledgeView.RESEARCHER,
    owner: str | None = None,
    native_id: str = "teaching:1",
    native_kind: str = "technique",
    family: CultureKnowledgeFamily = _FAMILY,
    first_boundary: int = 32,
    label: str = "grain milling",
    evidence_class: CultureKnowledgeEvidenceClass = (
        CultureKnowledgeEvidenceClass.SUBJECTIVE
    ),
    descriptor: CultureDescriptor | _DescriptorUnset | None = _DESCRIPTOR_UNSET,
) -> CultureTraitRow:
    return CultureTraitRow(
        id=culture_trait_id(
            run_id=_RUN,
            view=view,
            owner_id=owner,
            family=family,
            native_kind=native_kind,
            native_id=native_id,
        ),
        evidence_class=evidence_class,
        label=label,
        first_boundary=first_boundary,
        descriptor=(
            CultureTechnologyDescriptor(process_code="mill_grain")
            if isinstance(descriptor, _DescriptorUnset)
            else descriptor
        ),
    )


def _projection(
    *,
    view: CultureKnowledgeView = CultureKnowledgeView.RESEARCHER,
    owner: str | None = None,
    boundaries: tuple[int, ...] = (32, 64),
    anchors: tuple[CultureBoundaryAnchor, ...] | None = None,
    traits: tuple[CultureTraitRow, ...] | None = None,
    distribution: tuple[CultureDistributionRow, ...] | None = None,
    lineage: tuple[CultureLineageRow, ...] | None = None,
    source_digests: tuple[CultureSourceDigest, ...] = (),
) -> CultureKnowledgeProjection:
    rows = _boundary_rows(
        view=view,
        owner=owner,
        boundaries=boundaries,
        evidence_class=(
            CultureKnowledgeEvidenceClass.SUBJECTIVE
            if view is CultureKnowledgeView.AGENT
            else (
                CultureKnowledgeEvidenceClass.OBJECTIVE
                if view is CultureKnowledgeView.OBJECTIVE
                else CultureKnowledgeEvidenceClass.ANALYTICAL
            )
        ),
    )
    trait = _trait(view=view, owner=owner)
    if traits is None:
        traits = (trait,)
    if distribution is None:
        distribution = (
            CultureDistributionRow(
                id=culture_distribution_id(
                    run_id=_RUN,
                    view=view,
                    owner_id=owner,
                    family=_FAMILY,
                    trait_id=trait.id,
                    axis=CultureKnowledgeAxis.GEOGRAPHIC,
                    anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                    anchor_id="loc-kiln",
                    relation=(CultureKnowledgeDistributionRelation.OBSERVED_EXECUTION),
                ),
                evidence_class=(
                    CultureKnowledgeEvidenceClass.ANALYTICAL
                    if view is CultureKnowledgeView.RESEARCHER
                    else CultureKnowledgeEvidenceClass.SUBJECTIVE
                ),
                trait_id=trait.id,
                axis=CultureKnowledgeAxis.GEOGRAPHIC,
                anchor_kind=CultureKnowledgeAnchorKind.LOCATION,
                anchor_id="loc-kiln",
                count=2,
                eligible=3,
                relation=(CultureKnowledgeDistributionRelation.OBSERVED_EXECUTION),
            ),
        )
    if lineage is None:
        lineage = (
            CultureLineageRow(
                id=culture_lineage_id(
                    run_id=_RUN,
                    view=view,
                    owner_id=owner,
                    family=_FAMILY,
                    trait_id=trait.id,
                    source_id=None,
                    target_id=trait.id,
                    relation=CultureKnowledgeLineageRelation.ORIGIN,
                    observed_boundary=32,
                ),
                evidence_class=(
                    CultureKnowledgeEvidenceClass.ANALYTICAL
                    if view is CultureKnowledgeView.RESEARCHER
                    else CultureKnowledgeEvidenceClass.SUBJECTIVE
                ),
                trait_id=trait.id,
                source_id=None,
                source_label=None,
                target_id=trait.id,
                target_label=trait.label,
                relation=CultureKnowledgeLineageRelation.ORIGIN,
                observed_boundary=32,
                window_start=None,
                native_tick=31,
            ),
        )
    return CultureKnowledgeProjection(
        family=_FAMILY,
        view=view,
        owner_id=owner,
        anchors=_anchors(boundaries) if anchors is None else anchors,
        boundaries=rows,
        traits=traits,
        distribution=distribution,
        lineage=lineage,
        source_digests=source_digests,
    )


def _terminal(boundary: int = 64) -> CultureTerminalProof:
    return CultureTerminalProof(
        boundary=boundary,
        predecessor_commit_hash=_HASH_B if boundary == 64 else _HASH_A,
        state_revision=boundary // 32,
        event_count=9,
    )


def _manifest(
    *,
    projections: tuple[CultureKnowledgeProjection, ...] | None = None,
    terminal: CultureTerminalProof | None = None,
) -> CultureKnowledgeManifest:
    return CultureKnowledgeManifest(
        run_id=_RUN,
        terminal=_terminal() if terminal is None else terminal,
        projections=(_projection(),) if projections is None else projections,
    )


def test_manifest_round_trip_is_canonical_and_detached() -> None:
    manifest = _manifest()
    encoded = encode_culture_knowledge_manifest(manifest)

    decoded = decode_culture_knowledge_manifest(encoded)

    assert decoded == manifest
    assert encode_culture_knowledge_manifest(decoded) == encoded
    assert decoded.internal_digest == culture_manifest_digest(decoded)
    pretty = json.dumps(json.loads(encoded), indent=2).encode()
    with pytest.raises(CultureKnowledgeError):
        decode_culture_knowledge_manifest(pretty)


def test_unknown_decoder_keys_and_duplicate_ids_fail_closed() -> None:
    encoded = encode_culture_knowledge_manifest(_manifest())
    document = json.loads(encoded)
    document["unexpected"] = True
    with pytest.raises(CultureKnowledgeError):
        decode_culture_knowledge_manifest(
            (
                json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode()
        )

    rows = _boundary_rows()
    duplicate = CultureBoundaryRow(
        id=rows[0].id,
        evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
        boundary=33,
        window_start=None,
        coverage=CultureKnowledgeCoverage.COMPLETE,
        reason=None,
    )
    with pytest.raises(CultureKnowledgeError):
        CultureKnowledgeProjection(
            family=_FAMILY,
            view=CultureKnowledgeView.RESEARCHER,
            owner_id=None,
            anchors=_anchors(),
            boundaries=(rows[0], duplicate),
            traits=(),
            distribution=(),
            lineage=(),
        )


def test_equal_native_labels_and_ids_are_owner_scoped() -> None:
    a = culture_trait_id(
        run_id=_RUN,
        view=CultureKnowledgeView.AGENT,
        owner_id="agent-a",
        family=_FAMILY,
        native_kind="technique",
        native_id="teaching:1",
    )
    b = culture_trait_id(
        run_id=_RUN,
        view=CultureKnowledgeView.AGENT,
        owner_id="agent-b",
        family=_FAMILY,
        native_kind="technique",
        native_id="teaching:1",
    )
    researcher = culture_trait_id(
        run_id=_RUN,
        view=CultureKnowledgeView.RESEARCHER,
        owner_id=None,
        family=_FAMILY,
        native_kind="technique",
        native_id="teaching:1",
    )

    assert len({a, b, researcher}) == 3
    assert a.startswith("trait:technology_diffusion:")


def test_scope_revision_ignores_private_proof_and_other_partitions() -> None:
    projection = _projection(
        source_digests=(
            CultureSourceDigest(source="practical_knowledge", digest=_HASH_C),
        )
    )
    revision = culture_scope_revision(_RUN, projection)
    assert len(revision) == 64

    other_proof = _projection(
        source_digests=(
            CultureSourceDigest(source="practical_knowledge", digest=_HASH_B),
        ),
    )
    assert culture_scope_revision(_RUN, other_proof) == revision

    agent = _projection(view=CultureKnowledgeView.AGENT, owner="agent-a")
    combined = _manifest(projections=(projection, agent))
    assert culture_scope_revision(_RUN, combined.projections[0]) == revision
    assert combined.projection(_FAMILY, CultureKnowledgeView.AGENT, "agent-a") == agent
    assert combined.projection(_FAMILY, CultureKnowledgeView.AGENT, "agent-b") is None


def test_scope_revision_changes_with_public_rows_only() -> None:
    projection = _projection()
    changed = _projection(
        distribution=(
            CultureDistributionRow(
                id=culture_distribution_id(
                    run_id=_RUN,
                    view=CultureKnowledgeView.RESEARCHER,
                    owner_id=None,
                    family=_FAMILY,
                    trait_id=_trait().id,
                    axis=CultureKnowledgeAxis.SOCIAL,
                    anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                    anchor_id="agent-a",
                    relation=CultureKnowledgeDistributionRelation.CARRIER,
                ),
                evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
                trait_id=_trait().id,
                axis=CultureKnowledgeAxis.SOCIAL,
                anchor_kind=CultureKnowledgeAnchorKind.AGENT,
                anchor_id="agent-a",
                count=1,
                eligible=None,
                relation=CultureKnowledgeDistributionRelation.CARRIER,
            ),
        )
    )

    assert culture_scope_revision(_RUN, changed) != culture_scope_revision(
        _RUN, projection
    )


def test_coverage_reason_and_future_evidence_rules() -> None:
    with pytest.raises(CultureKnowledgeError):
        CultureBoundaryRow(
            id=culture_boundary_id(
                run_id=_RUN,
                view=CultureKnowledgeView.RESEARCHER,
                owner_id=None,
                family=_FAMILY,
                boundary=32,
            ),
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            boundary=32,
            window_start=None,
            coverage=CultureKnowledgeCoverage.COMPLETE,
            reason=CultureKnowledgeReason.CAPTURE_GAP,
        )
    with pytest.raises(CultureKnowledgeError):
        CultureBoundaryRow(
            id=culture_boundary_id(
                run_id=_RUN,
                view=CultureKnowledgeView.RESEARCHER,
                owner_id=None,
                family=_FAMILY,
                boundary=32,
            ),
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            boundary=32,
            window_start=None,
            coverage=CultureKnowledgeCoverage.UNAVAILABLE,
            reason=None,
        )
    with pytest.raises(CultureKnowledgeError):
        CultureLineageRow(
            id=culture_lineage_id(
                run_id=_RUN,
                view=CultureKnowledgeView.RESEARCHER,
                owner_id=None,
                family=_FAMILY,
                trait_id=_trait().id,
                source_id=None,
                target_id=_trait().id,
                relation=CultureKnowledgeLineageRelation.ORIGIN,
                observed_boundary=32,
            ),
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            trait_id=_trait().id,
            source_id=None,
            source_label=None,
            target_id=_trait().id,
            target_label="grain milling",
            relation=CultureKnowledgeLineageRelation.ORIGIN,
            observed_boundary=32,
            window_start=None,
            native_tick=32,
        )


def test_distribution_count_cannot_exceed_eligible() -> None:
    with pytest.raises(CultureKnowledgeError):
        CultureDistributionRow(
            id=culture_distribution_id(
                run_id=_RUN,
                view=CultureKnowledgeView.RESEARCHER,
                owner_id=None,
                family=_FAMILY,
                trait_id=_trait().id,
                axis=CultureKnowledgeAxis.GEOGRAPHIC,
                anchor_kind=None,
                anchor_id=None,
                relation=CultureKnowledgeDistributionRelation.PRESENT,
            ),
            evidence_class=CultureKnowledgeEvidenceClass.ANALYTICAL,
            trait_id=_trait().id,
            axis=CultureKnowledgeAxis.GEOGRAPHIC,
            anchor_kind=None,
            anchor_id=None,
            count=5,
            eligible=4,
            relation=CultureKnowledgeDistributionRelation.PRESENT,
        )


def test_partition_and_generation_budgets_are_closed() -> None:
    assert CULTURE_KNOWLEDGE_MAX_TICKS == 512
    assert CULTURE_KNOWLEDGE_SAMPLE_INTERVAL == 32
    assert CULTURE_KNOWLEDGE_MAX_SAMPLES == 17
    assert CULTURE_KNOWLEDGE_API_PAGE_ROWS == 25
    assert CULTURE_KNOWLEDGE_API_PAGE_BYTES == 256 * 1024
    assert CULTURE_KNOWLEDGE_GENERATION_ROWS == 65_536

    trait = _trait(
        view=CultureKnowledgeView.AGENT,
        owner="agent-a",
        family=CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
        native_kind="norm",
        native_id="norm-0",
        descriptor=None,
    )
    traits = tuple(
        sorted(
            (
                _trait(
                    view=CultureKnowledgeView.AGENT,
                    owner="agent-a",
                    family=CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
                    native_kind="norm",
                    native_id=f"norm-{index}",
                    descriptor=None,
                )
                for index in range(1536)
            ),
            key=lambda row: (row.first_boundary, row.id),
        )
    )
    projection = CultureKnowledgeProjection(
        family=CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
        view=CultureKnowledgeView.AGENT,
        owner_id="agent-a",
        anchors=_anchors((32,)),
        boundaries=_boundary_rows(
            family=CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
            view=CultureKnowledgeView.AGENT,
            owner="agent-a",
            boundaries=(32,),
            evidence_class=CultureKnowledgeEvidenceClass.SUBJECTIVE,
        ),
        traits=traits,
        distribution=(),
        lineage=(),
    )
    assert len(projection.traits) == 1536
    with pytest.raises(CultureKnowledgeError):
        CultureKnowledgeManifest(
            run_id=_RUN,
            terminal=CultureTerminalProof(
                boundary=32,
                predecessor_commit_hash=_HASH_A,
                state_revision=1,
                event_count=1,
            ),
            projections=(
                CultureKnowledgeProjection(
                    family=CultureKnowledgeFamily.INSTITUTIONAL_NORMS,
                    view=CultureKnowledgeView.AGENT,
                    owner_id="agent-a",
                    anchors=_anchors((32,)),
                    boundaries=projection.boundaries,
                    traits=(trait, *traits),
                    distribution=(),
                    lineage=(),
                ),
            ),
        )
