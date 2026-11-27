# mypy: ignore-errors
"""Filesystem revision store tests for civilization analytics."""

from __future__ import annotations

import json
import os

import pytest

from persistence.civilization_analytics_filesystem import (
    CIVILIZATION_ANALYTICS_MAX_REVISIONS,
    create_civilization_analytics_publisher,
    create_civilization_analytics_reader,
)
from simulation.civilization_analytics_codec import (
    encode_civilization_analytics_snapshot,
)
from simulation.civilization_analytics_ports import (
    CivilizationAnalyticsPublicationError,
)
from tests.unit.test_civilization_analytics_snapshot import _snapshot

pytestmark = pytest.mark.unit


def test_publish_and_load_roundtrip(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    reader = create_civilization_analytics_reader(tmp_path)
    assert publisher is not None and reader is not None
    snapshot = _snapshot()
    ref = publisher.publish(snapshot)
    loaded = reader.load(ref)
    assert loaded == snapshot
    assert reader.load(ref.__class__(run_id="other", digest=ref.digest)) is None


def test_retry_is_idempotent(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    snapshot = _snapshot()
    first = publisher.publish(snapshot)
    second = publisher.publish(snapshot)
    assert first == second


def test_quota_is_bounded(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    for index in range(CIVILIZATION_ANALYTICS_MAX_REVISIONS):
        publisher.publish(_snapshot(ticks=32 + index))
    with pytest.raises(CivilizationAnalyticsPublicationError) as exc:
        publisher.publish(_snapshot(ticks=200))
    assert exc.value.reason_code == "civilization_analytics_store_quota"


def test_reader_never_creates_directories(tmp_path) -> None:
    root = tmp_path / "absent"
    reader = create_civilization_analytics_reader(root)
    assert reader is not None
    ref = _snapshot()
    from simulation.civilization_analytics_codec import (
        civilization_analytics_snapshot_digest,
    )
    from simulation.civilization_analytics_models import (
        CivilizationAnalyticsSnapshotRef,
    )

    loaded = reader.load(
        CivilizationAnalyticsSnapshotRef(
            run_id=ref.run_id,
            digest=civilization_analytics_snapshot_digest(ref),
        )
    )
    assert loaded is None
    assert not root.exists()


def test_corrupt_document_is_surfaced(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    reader = create_civilization_analytics_reader(tmp_path)
    assert publisher is not None and reader is not None
    ref = publisher.publish(_snapshot())
    target = next(tmp_path.rglob(f"{ref.digest}.json"))
    target.write_bytes(b"not-json")
    with pytest.raises(CivilizationAnalyticsPublicationError):
        reader.load(ref)


def test_symlink_target_is_rejected(tmp_path) -> None:
    from simulation.civilization_analytics_codec import (
        civilization_analytics_snapshot_digest,
    )
    from simulation.civilization_analytics_models import (
        CivilizationAnalyticsSnapshotRef,
    )

    snapshot = _snapshot()
    digest = civilization_analytics_snapshot_digest(snapshot)
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    run_dir = tmp_path / "civilization-analytics-store-v1"
    run_dir.mkdir(parents=True, exist_ok=True)
    from persistence.civilization_analytics_filesystem import (
        civilization_analytics_run_dirname,
    )

    target_dir = run_dir / civilization_analytics_run_dirname(snapshot.run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.json"
    outside.write_bytes(encode_civilization_analytics_snapshot(snapshot))
    os.symlink(outside, target_dir / f"{digest}.json")
    reader = create_civilization_analytics_reader(tmp_path)
    assert reader is not None
    with pytest.raises(CivilizationAnalyticsPublicationError):
        reader.load(
            CivilizationAnalyticsSnapshotRef(run_id=snapshot.run_id, digest=digest)
        )


def test_envelope_is_canonical_json(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    ref = publisher.publish(_snapshot())
    target = next(tmp_path.rglob(f"{ref.digest}.json"))
    payload = json.loads(target.read_text("utf-8"))
    assert set(payload) == {"schema_version", "snapshot_digest", "snapshot"}
    assert payload["snapshot_digest"] == ref.digest


def test_scan_budget_rejects_junk_entries(tmp_path) -> None:
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    from persistence.civilization_analytics_filesystem import (
        civilization_analytics_run_dirname,
    )

    run_dir = (
        tmp_path
        / "civilization-analytics-store-v1"
        / civilization_analytics_run_dirname("run-1")
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    for index in range(129):
        (run_dir / f"junk-{index:03d}").write_text("x")
    with pytest.raises(CivilizationAnalyticsPublicationError) as exc:
        publisher.publish(_snapshot())
    assert exc.value.reason_code == "civilization_analytics_store_scan_budget"
