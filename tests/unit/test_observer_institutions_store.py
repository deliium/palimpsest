from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from persistence.observer_institutions_filesystem import (
    INSTITUTIONS_MAX_BOUNDARIES,
    FilesystemInstitutionReader,
    FilesystemInstitutionWriter,
)
from simulation.observer_institutions import (
    InstitutionCandidateData,
    InstitutionCoverage,
    InstitutionRow,
    InstitutionSource,
    InstitutionsPublication,
    stored_families,
)
from simulation.observer_institutions_codec import (
    encode_institutions_publication,
    institutions_publication_digest,
)

_DIGEST = "a" * 64


def _publication(
    boundary: int = 8, status: str = "recognized"
) -> InstitutionsPublication:
    row = InstitutionRow(
        row_id="org-one",
        organization_id="org-one",
        kind="candidate",
        evidence_class="analytical",
        source="organization",
        first_tick=0,
        last_tick=min(7, boundary),
        recorded_boundary=boundary,
        data=InstitutionCandidateData(
            status=status,
            evidence_span_start=0,
            evidence_span_end=min(7, boundary),
        ),
    )
    return InstitutionsPublication(
        run_id="run-one",
        boundary=boundary,
        predecessor_publication_hash=None,
        sources=(InstitutionSource("organization", "org-pub", _DIGEST),),
        coverage=tuple(
            InstitutionCoverage(family, "complete") for family in stored_families()
        ),
        rows=(row,),
    )


def _writer(tmp_path: Path) -> FilesystemInstitutionWriter:
    return FilesystemInstitutionWriter(tmp_path / "store")


def test_publish_and_read_exact_boundary(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    publication = _publication()
    writer.publish(publication)
    writer.publish(publication)
    reader = FilesystemInstitutionReader(tmp_path / "store")
    boundaries = reader.list_boundaries("run-one")
    assert len(boundaries) == 1
    assert boundaries[0].boundary == 8
    assert boundaries[0].publication_revision == publication.client_revision
    assert reader.read("run-one", 8) == publication
    assert reader.read("run-one", 7) is None
    assert reader.list_boundaries("run-missing") == ()


def test_same_boundary_divergence_conflicts(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    writer.publish(_publication())
    with pytest.raises(ValueError, match="publication_conflict"):
        writer.publish(_publication(status="disputed"))


def test_corrupt_body_is_rejected(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    publication = _publication()
    writer.publish(publication)
    body = (
        tmp_path
        / "store"
        / "observer-institutions-v1"
        / "run-one"
        / f"{institutions_publication_digest(publication)}.json"
    )
    payload = body.read_bytes()
    body.write_bytes(payload[:-1] + b" ")
    reader = FilesystemInstitutionReader(tmp_path / "store")
    with pytest.raises(ValueError):
        reader.read("run-one", 8)


def test_index_is_sorted_and_retention_bounded(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    for boundary in range(INSTITUTIONS_MAX_BOUNDARIES):
        writer.publish(_publication(boundary=boundary))
    reader = FilesystemInstitutionReader(tmp_path / "store")
    boundaries = reader.list_boundaries("run-one")
    assert len(boundaries) == INSTITUTIONS_MAX_BOUNDARIES
    assert [item.boundary for item in boundaries] == list(
        reversed(range(INSTITUTIONS_MAX_BOUNDARIES))
    )
    with pytest.raises(ValueError, match="revision_cap"):
        writer.publish(_publication(boundary=INSTITUTIONS_MAX_BOUNDARIES))


def _write_intent(run_dir: Path, *, boundary: int, digest: str, size: int) -> None:
    (run_dir / "intent.json").write_text(
        '{"schema_version":"observer-institutions-intent-v1",'
        f'"boundary":{boundary},"digest":"{digest}","size":{size}}}',
        encoding="utf-8",
    )


def test_interrupted_intent_is_recovered(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    writer.publish(_publication())
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    orphan = run_dir / ("b" * 64 + ".json")
    orphan.write_bytes(b"partial")
    _write_intent(run_dir, boundary=9, digest="b" * 64, size=7)
    writer.publish(_publication(boundary=9))
    assert not orphan.exists()
    assert not (run_dir / "intent.json").exists()
    reader = FilesystemInstitutionReader(tmp_path / "store")
    assert reader.read("run-one", 9) is not None


def test_recovery_after_index_replacement_keeps_committed_body(
    tmp_path: Path,
) -> None:
    writer = _writer(tmp_path)
    publication = _publication()
    writer.publish(publication)
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    body = run_dir / f"{institutions_publication_digest(publication)}.json"
    # A crash after the index replacement leaves a valid body named by the
    # index plus a stale intent. Recovery must keep the committed body.
    _write_intent(
        run_dir,
        boundary=publication.boundary,
        digest=institutions_publication_digest(publication),
        size=body.stat().st_size,
    )
    writer.publish(publication)
    assert body.exists()
    assert not (run_dir / "intent.json").exists()
    reader = FilesystemInstitutionReader(tmp_path / "store")
    assert reader.read("run-one", publication.boundary) == publication


def test_recovery_after_staged_body_removes_only_the_slot(
    tmp_path: Path,
) -> None:
    writer = _writer(tmp_path)
    publication = _publication()
    writer.publish(publication)
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    staging = run_dir / (".staging-" + "c" * 64 + ".tmp")
    staging.write_bytes(b"partial")
    _write_intent(run_dir, boundary=9, digest="c" * 64, size=7)
    writer.publish(_publication(boundary=9))
    assert not staging.exists()
    assert not (run_dir / "intent.json").exists()
    reader = FilesystemInstitutionReader(tmp_path / "store")
    assert reader.read("run-one", 8) == publication


def test_recovery_keeps_body_committed_by_index(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    publication = _publication(boundary=9)
    writer.publish(publication)
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    body = run_dir / f"{institutions_publication_digest(publication)}.json"
    assert body.is_file()
    # Interruption after the index replace but before the intent clear.
    (run_dir / "intent.json").write_text(
        '{"schema_version":"observer-institutions-intent-v1",'
        '"boundary":9,"digest":"'
        + institutions_publication_digest(publication)
        + '","size":'
        + str(body.stat().st_size)
        + "}",
        encoding="utf-8",
    )
    writer.publish(publication)
    assert body.is_file()
    assert not (run_dir / "intent.json").exists()
    assert FilesystemInstitutionReader(tmp_path / "store").read("run-one", 9) == (
        publication
    )


def test_recovery_removes_staged_slot_after_rename(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    writer.publish(_publication())
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    staged = run_dir / (".staging-" + "c" * 64 + ".tmp")
    orphan = run_dir / ("c" * 64 + ".json")
    staged.write_bytes(b"staged")
    orphan.write_bytes(b"orphan")
    (run_dir / "intent.json").write_text(
        '{"schema_version":"observer-institutions-intent-v1",'
        '"boundary":10,"digest":"' + "c" * 64 + '","size":6}',
        encoding="utf-8",
    )
    writer.publish(_publication(boundary=10))
    assert not staged.exists()
    assert not orphan.exists()
    assert not (run_dir / "intent.json").exists()
    reader = FilesystemInstitutionReader(tmp_path / "store")
    assert reader.read("run-one", 10) is not None


def test_documented_encoding_is_stable(tmp_path: Path) -> None:
    writer = _writer(tmp_path)
    publication = _publication()
    writer.publish(publication)
    run_dir = tmp_path / "store" / "observer-institutions-v1" / "run-one"
    body = run_dir / f"{institutions_publication_digest(publication)}.json"
    assert body.read_bytes() == encode_institutions_publication(publication)
    assert replace(publication, client_revision="").client_revision == (
        publication.client_revision
    )
