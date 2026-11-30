# mypy: ignore-errors
"""Organization-lineage filesystem store and publication bridge tests."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import persistence.organization_lineage_filesystem as lineage_fs
from experiments.organization_lineage_capture import OrganizationLineageCaptureResult
from experiments.organization_lineage_publication import publish_organization_lineage
from persistence.organization_filesystem import (
    create_organization_publisher,
    create_organization_reader,
)
from persistence.organization_lineage_filesystem import (
    ORGANIZATION_LINEAGE_STORE_NAMESPACE,
    create_organization_lineage_publisher,
    create_organization_lineage_reader,
    organization_lineage_run_dirname,
)
from simulation.models import RunId
from simulation.organization_codec import (
    compute_organization_publication_id,
    encode_organization_snapshot,
)
from simulation.organization_lineage_codec import (
    encode_organization_lineage_snapshot,
    organization_lineage_snapshot_digest,
)
from simulation.organization_lineage_models import OrganizationLineageSnapshot
from simulation.organization_lineage_ports import OrganizationLineagePublicationError
from simulation.organization_ports import OrganizationPublication
from simulation.runner_models import RunnerStopReasonCode, SimulationRunnerResult
from tests.unit.organization_artifact_helpers import example_snapshot

pytestmark = pytest.mark.unit

_RUN = "run-lineage-store-1"
_CONFIG = "config-fingerprint-1"


def _empty_snapshot(
    *,
    run_id: str = _RUN,
    ticks: int = 2,
    last_covered: int | None = None,
    coverage_reason: str = "complete",
) -> OrganizationLineageSnapshot:
    covered = ticks if last_covered is None else last_covered
    return OrganizationLineageSnapshot(
        schema_version="organization-lineage-snapshot-v1",
        policy_version="organization-lineage.v1",
        run_id=run_id,
        config_fingerprint=_CONFIG,
        ticks_committed=ticks,
        last_covered_boundary=covered,
        coverage_reason=coverage_reason,
        coverage_deltas=(),
        nodes=(),
        transitions=(),
        evidence_changes=(),
        objective_facts=(),
    )


def _runner_result(
    *,
    run_id: str = _RUN,
    ticks: int = 2,
    stop_reason: RunnerStopReasonCode = RunnerStopReasonCode.MAX_TICKS,
) -> SimulationRunnerResult:
    return SimulationRunnerResult(
        run_id=RunId(run_id),
        ticks_committed=ticks,
        stop_reason=stop_reason,
        attempt_receipts=(),
    )


def _capture(
    snapshot: OrganizationLineageSnapshot,
    *,
    status: str = "complete",
    result: SimulationRunnerResult | None = None,
) -> OrganizationLineageCaptureResult:
    return OrganizationLineageCaptureResult(
        result=result
        or _runner_result(
            run_id=snapshot.run_id, ticks=snapshot.ticks_committed
        ),
        status=status,  # type: ignore[arg-type]
        snapshot=snapshot,
    )


def test_complete_round_trip(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _empty_snapshot()
    digest = publish_organization_lineage(_capture(snapshot), publisher)
    loaded = reader.load(_RUN)
    assert loaded is not None
    assert loaded.snapshot_digest == digest
    assert loaded.snapshot == snapshot
    assert encode_organization_lineage_snapshot(loaded.snapshot) == (
        encode_organization_lineage_snapshot(snapshot)
    )


def test_partial_and_covered_empty_round_trip(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _empty_snapshot(
        ticks=4, last_covered=1, coverage_reason="partial"
    )
    digest = publish_organization_lineage(
        _capture(snapshot, status="partial"), publisher
    )
    loaded = reader.load(_RUN)
    assert loaded is not None
    assert loaded.snapshot_digest == digest
    assert loaded.snapshot.coverage_reason == "partial"
    assert loaded.snapshot.nodes == ()
    assert loaded.snapshot.transitions == ()


def test_identical_retry_is_idempotent(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    snapshot = _empty_snapshot()
    first = publisher.publish(snapshot)
    second = publisher.publish(snapshot)
    assert first == second == organization_lineage_snapshot_digest(snapshot)


def test_conflicting_bytes_fail(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    publisher.publish(_empty_snapshot(ticks=2))
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_publication_conflict",
    ):
        publisher.publish(_empty_snapshot(ticks=3))


def test_forged_failed_run_is_rejected(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    snapshot = _empty_snapshot()
    failed = _runner_result(stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE)
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_publication_failed_run",
    ):
        publish_organization_lineage(
            _capture(snapshot, result=failed), publisher
        )


def test_missing_publication_returns_none(tmp_path: Path) -> None:
    reader = create_organization_lineage_reader(tmp_path)
    assert reader is not None
    assert reader.load(_RUN) is None


def test_corrupt_and_oversize_fail_closed(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _empty_snapshot()
    publisher.publish(snapshot)
    path = (
        tmp_path
        / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        / organization_lineage_run_dirname(_RUN)
        / "snapshot.json"
    )
    path.write_bytes(b"{not-json")
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_store_corrupt",
    ):
        reader.load(_RUN)

    path.write_bytes(b"x" * (16 * 1024 * 1024 + 5 * 1024))
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_store_oversize",
    ):
        reader.load(_RUN)


def test_symlink_rejected(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _empty_snapshot()
    publisher.publish(snapshot)
    run_dir = (
        tmp_path
        / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        / organization_lineage_run_dirname(_RUN)
    )
    real = run_dir / "snapshot.json"
    decoy = tmp_path / "decoy.json"
    decoy.write_bytes(real.read_bytes())
    real.unlink()
    real.symlink_to(decoy)
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_store_symlink",
    ):
        reader.load(_RUN)


def test_post_link_fsync_failure_leaves_snapshot_and_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _empty_snapshot()

    calls = {"n": 0}
    original = lineage_fs._fsync_parents

    def _flaky(path: Path, *, root: Path) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("fsync failed")
        return original(path, root=root)

    monkeypatch.setattr(lineage_fs, "_fsync_parents", _flaky)
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_store_durability",
    ):
        publisher.publish(snapshot)

    loaded = reader.load(_RUN)
    assert loaded is not None
    digest = publisher.publish(snapshot)
    assert digest == loaded.snapshot_digest


def test_coexists_with_legacy_v3_publication(tmp_path: Path) -> None:
    lineage_publisher = create_organization_lineage_publisher(tmp_path)
    org_publisher = create_organization_publisher(tmp_path)
    org_reader = create_organization_reader(tmp_path)
    lineage_reader = create_organization_lineage_reader(tmp_path)
    assert lineage_publisher is not None and org_publisher is not None
    assert lineage_reader is not None and org_reader is not None

    legacy = example_snapshot()
    publication_id = compute_organization_publication_id(legacy)
    from dataclasses import replace

    published = replace(legacy, publication_id=publication_id)
    payload = encode_organization_snapshot(published)
    org_publisher.publish(
        OrganizationPublication(
            run_id=published.run_id,
            publication_id=publication_id,
            snapshot_digest=hashlib.sha256(payload).hexdigest(),
            payload=payload,
            generated_tick=published.generated_tick,
        )
    )

    lineage_snapshot = _empty_snapshot(run_id=published.run_id, ticks=2)
    lineage_publisher.publish(lineage_snapshot)

    summary = org_reader.summary(published.run_id)
    assert summary is not None
    assert summary.schema_version == "organization-snapshot-v3"
    loaded = lineage_reader.load(published.run_id)
    assert loaded is not None
    assert loaded.snapshot == lineage_snapshot


def test_interrupted_pre_link_leaves_no_visible_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    reader = create_organization_lineage_reader(tmp_path)
    assert publisher is not None and reader is not None

    def _boom(*_args, **_kwargs):
        raise OSError("link failed early")

    monkeypatch.setattr(os, "link", _boom)
    with pytest.raises(OSError):
        publisher.publish(_empty_snapshot())
    assert reader.load(_RUN) is None
    # Staging temps cleaned.
    run_dir = (
        tmp_path
        / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        / organization_lineage_run_dirname(_RUN)
    )
    leftovers = list(run_dir.glob(".snapshot.json.*.tmp")) if run_dir.exists() else []
    assert leftovers == []


def test_bridge_rejects_status_mismatch(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    snapshot = _empty_snapshot(coverage_reason="partial")
    with pytest.raises(
        OrganizationLineagePublicationError,
        match="organization_lineage_publication_status_mismatch",
    ):
        publish_organization_lineage(_capture(snapshot, status="complete"), publisher)


def test_create_helpers_accept_none() -> None:
    assert create_organization_lineage_publisher(None) is None
    assert create_organization_lineage_reader(None) is None


def test_concurrent_conflict_uses_existing_digest(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    snapshot = _empty_snapshot()
    publisher.publish(snapshot)

    # Simulate a racing writer that finds the target already linked with same bytes.
    link = MagicMock(side_effect=FileExistsError())
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(os, "link", link)
        digest = publisher.publish(snapshot)
    assert digest == organization_lineage_snapshot_digest(snapshot)


def test_reader_reuses_validated_decode_only_for_identical_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    snapshot = _empty_snapshot()
    publish_organization_lineage(_capture(snapshot), publisher)
    reader = create_organization_lineage_reader(tmp_path)
    assert reader is not None

    calls = 0
    original = lineage_fs._decode_envelope

    def counting(payload: bytes, *, expected_run_id: str):
        nonlocal calls
        calls += 1
        return original(payload, expected_run_id=expected_run_id)

    monkeypatch.setattr(lineage_fs, "_decode_envelope", counting)
    first = reader.load(_RUN)
    second = reader.load(_RUN)
    assert first == second
    assert calls == 1

    # Changed physical bytes must bypass the cached decode.
    target = (
        tmp_path
        / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        / organization_lineage_run_dirname(_RUN)
        / "snapshot.json"
    )
    changed = _empty_snapshot(ticks=3, last_covered=3)
    target.write_bytes(
        lineage_fs._encode_envelope(
            changed, organization_lineage_snapshot_digest(changed)
        )
    )
    third = reader.load(_RUN)
    assert third is not None and third != first
    assert calls == 2


def test_reader_does_not_serve_stale_data_after_file_changes(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    publish_organization_lineage(_capture(_empty_snapshot()), publisher)
    reader = create_organization_lineage_reader(tmp_path)
    assert reader is not None
    assert reader.load(_RUN) is not None

    target = (
        tmp_path
        / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        / organization_lineage_run_dirname(_RUN)
        / "snapshot.json"
    )
    target.write_text("{}", encoding="utf-8")
    with pytest.raises(OrganizationLineagePublicationError):
        reader.load(_RUN)

    target.unlink()
    assert reader.load(_RUN) is None


def test_reader_cache_is_bounded_and_evicts_oldest(tmp_path: Path) -> None:
    publisher = create_organization_lineage_publisher(tmp_path)
    assert publisher is not None
    for index in range(3):
        snapshot = _empty_snapshot(run_id=f"run-cache-{index}")
        publish_organization_lineage(
            _capture(snapshot), publisher
        )
    reader = create_organization_lineage_reader(tmp_path)
    assert reader is not None
    assert reader.load("run-cache-0") is not None
    assert reader.load("run-cache-1") is not None
    assert reader.load("run-cache-2") is not None
    assert len(reader._cache) == 2
    assert reader._cache_bytes <= 2 * lineage_fs._MAX_READ_BYTES
    # The oldest entry was evicted but is still readable from disk.
    assert reader.load("run-cache-0") is not None
