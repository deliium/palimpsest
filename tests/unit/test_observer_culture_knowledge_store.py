from __future__ import annotations

from pathlib import Path

import pytest

from persistence.observer_culture_knowledge_filesystem import (
    CultureKnowledgeFilesystemError,
    create_culture_knowledge_reader,
    create_culture_knowledge_writer,
)
from simulation.observer_culture_knowledge import (
    CultureBoundaryAnchor,
    CultureBoundaryRow,
    CultureKnowledgeCoverage,
    CultureKnowledgeEvidenceClass,
    CultureKnowledgeFamily,
    CultureKnowledgeManifest,
    CultureKnowledgeProjection,
    CultureKnowledgeView,
    CultureTechnologyDescriptor,
    CultureTerminalProof,
    CultureTraitRow,
    culture_boundary_id,
    culture_trait_id,
    encode_culture_knowledge_manifest,
)

pytestmark = pytest.mark.unit
_RUN = "run-culture-store"
_HASH = "a" * 64
_FAMILY = CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION


def _trait_id(view: CultureKnowledgeView, owner: str | None = None) -> str:
    return culture_trait_id(
        run_id=_RUN,
        view=view,
        owner_id=owner,
        family=_FAMILY,
        native_kind="technique",
        native_id="teaching:1",
        native_owner=owner,
    )


def _projection(
    view: CultureKnowledgeView, owner: str | None = None
) -> CultureKnowledgeProjection:
    boundary_id = culture_boundary_id(
        run_id=_RUN,
        view=view,
        owner_id=owner,
        family=_FAMILY,
        boundary=32,
    )
    return CultureKnowledgeProjection(
        family=_FAMILY,
        view=view,
        owner_id=owner,
        anchors=(
            CultureBoundaryAnchor(
                boundary=32,
                predecessor_commit_hash=_HASH,
                state_revision=1,
            ),
        ),
        boundaries=(
            CultureBoundaryRow(
                id=boundary_id,
                evidence_class=(
                    CultureKnowledgeEvidenceClass.SUBJECTIVE
                    if view is CultureKnowledgeView.AGENT
                    else CultureKnowledgeEvidenceClass.ANALYTICAL
                ),
                boundary=32,
                window_start=None,
                coverage=CultureKnowledgeCoverage.COMPLETE,
                reason=None,
            ),
        ),
        traits=(
            CultureTraitRow(
                id=_trait_id(view, owner),
                evidence_class=(
                    CultureKnowledgeEvidenceClass.SUBJECTIVE
                    if view is CultureKnowledgeView.AGENT
                    else CultureKnowledgeEvidenceClass.ANALYTICAL
                ),
                label="grain milling",
                first_boundary=32,
                descriptor=CultureTechnologyDescriptor(process_code="mill_grain"),
            ),
        ),
        distribution=(),
        lineage=(),
    )


def _manifest() -> CultureKnowledgeManifest:
    return CultureKnowledgeManifest(
        run_id=_RUN,
        terminal=CultureTerminalProof(
            boundary=32,
            predecessor_commit_hash=_HASH,
            state_revision=1,
            event_count=4,
        ),
        projections=(_projection(CultureKnowledgeView.RESEARCHER),),
    )


def test_durable_round_trip_and_scope_isolation(tmp_path: Path) -> None:
    writer = create_culture_knowledge_writer(tmp_path)
    reader = create_culture_knowledge_reader(tmp_path)
    manifest = _manifest()

    writer.publish(manifest)

    scopes = reader.list_scopes(_RUN)
    assert len(scopes) == 1
    stored = reader.read(
        _RUN,
        _FAMILY,
        CultureKnowledgeView.RESEARCHER,
        None,
        scopes[0].revision,
    )
    assert stored is not None
    assert stored.projection == manifest.projections[0]
    assert stored.manifest_digest == manifest.internal_digest
    assert (
        reader.read(
            _RUN, _FAMILY, CultureKnowledgeView.AGENT, "agent-a", scopes[0].revision
        )
        is None
    )
    writer.publish(manifest)
    assert (tmp_path / "state.json").is_file()
    assert any((tmp_path / "scopes").iterdir())


def test_revision_mismatch_and_tamper_fail_closed(tmp_path: Path) -> None:
    writer = create_culture_knowledge_writer(tmp_path)
    reader = create_culture_knowledge_reader(tmp_path)
    manifest = _manifest()
    writer.publish(manifest)
    scope = reader.list_scopes(_RUN)[0]

    with pytest.raises(CultureKnowledgeFilesystemError):
        reader.read(_RUN, _FAMILY, CultureKnowledgeView.RESEARCHER, None, "b" * 64)

    blob = next((tmp_path / "scopes").iterdir())
    blob.write_bytes(b"tampered")
    with pytest.raises(CultureKnowledgeFilesystemError):
        reader.read(
            _RUN, _FAMILY, CultureKnowledgeView.RESEARCHER, None, scope.revision
        )


def test_conflicting_boundary_is_rejected(tmp_path: Path) -> None:
    writer = create_culture_knowledge_writer(tmp_path)
    manifest = _manifest()
    writer.publish(manifest)

    conflicting = CultureKnowledgeManifest(
        run_id=_RUN,
        terminal=CultureTerminalProof(
            boundary=32,
            predecessor_commit_hash=_HASH,
            state_revision=1,
            event_count=9,
        ),
        projections=(_projection(CultureKnowledgeView.RESEARCHER),),
    )
    with pytest.raises(CultureKnowledgeFilesystemError):
        writer.publish(conflicting)
    assert encode_culture_knowledge_manifest(manifest) == (
        encode_culture_knowledge_manifest(_manifest())
    )


def test_wrong_run_is_rejected(tmp_path: Path) -> None:
    writer = create_culture_knowledge_writer(tmp_path)
    manifest = _manifest()
    writer.publish(manifest)
    wrong_run = CultureKnowledgeManifest(
        run_id="run-other",
        terminal=manifest.terminal,
        projections=manifest.projections,
    )
    with pytest.raises(CultureKnowledgeFilesystemError):
        writer.publish(wrong_run)
