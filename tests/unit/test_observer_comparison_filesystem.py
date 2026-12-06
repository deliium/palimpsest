# mypy: ignore-errors
"""Filesystem comparison store: immutable, view-scoped, and no-clobber."""

from __future__ import annotations

import json

import pytest

from experiments.observer_comparison_capture import ComparisonCaptureEvidence
from experiments.observer_comparison_publication import (
    build_observer_comparison_snapshots,
)
from persistence.observer_comparison_filesystem import (
    COMPARISON_STORE_NAMESPACE,
    FilesystemComparisonPublisher,
    FilesystemComparisonReader,
    comparison_run_dirname,
)
from simulation.observer_comparison import (
    ComparisonArtifactError,
    ComparisonPublication,
    ComparisonView,
    encode_comparison_snapshot,
)
from tests.unit.test_observer_comparison_publication import _evidence


def _publish(
    publisher: FilesystemComparisonPublisher, evidence: ComparisonCaptureEvidence
):
    bundle = build_observer_comparison_snapshots(evidence)
    refs = []
    for snapshot in (bundle.objective, bundle.researcher):
        refs.append(
            publisher.publish(
                ComparisonPublication(
                    snapshot=snapshot,
                    payload=encode_comparison_snapshot(snapshot),
                    created_at_utc="2026-12-05T00:00:00+00:00",
                )
            )
        )
    return bundle, refs


def test_view_specific_latest_and_exact_reads(tmp_path) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    reader = FilesystemComparisonReader(tmp_path)
    bundle, refs = _publish(publisher, _evidence())
    objective = reader.latest(bundle.objective.run_id, ComparisonView.OBJECTIVE)
    researcher = reader.latest(bundle.objective.run_id, ComparisonView.RESEARCHER)
    assert objective == bundle.objective
    assert researcher == bundle.researcher
    assert (
        reader.read(
            bundle.objective.run_id,
            ComparisonView.OBJECTIVE,
            refs[0].revision,
        )
        == bundle.objective
    )
    assert len(reader.revisions(bundle.objective.run_id, ComparisonView.OBJECTIVE)) == 1
    assert (
        len(reader.revisions(bundle.objective.run_id, ComparisonView.RESEARCHER)) == 1
    )


def test_same_digest_is_idempotent(tmp_path) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    evidence = _evidence()
    bundle = build_observer_comparison_snapshots(evidence)
    first = publisher.publish(
        ComparisonPublication(
            snapshot=bundle.objective,
            payload=encode_comparison_snapshot(bundle.objective),
            created_at_utc="2026-12-05T00:00:00+00:00",
        )
    )
    second = publisher.publish(
        ComparisonPublication(
            snapshot=bundle.objective,
            payload=encode_comparison_snapshot(bundle.objective),
            created_at_utc="2026-12-05T00:00:01+00:00",
        )
    )
    assert first == second


def test_researcher_publication_does_not_move_objective_latest(tmp_path) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    reader = FilesystemComparisonReader(tmp_path)
    evidence = _evidence()
    bundle, _refs = _publish(publisher, evidence)
    objective_before = reader.latest(bundle.objective.run_id, ComparisonView.OBJECTIVE)
    frames = list(evidence.frames)
    frames = [
        frame
        if frame.owner is None
        else frame.__class__(
            boundary_tick=frame.boundary_tick,
            revision=frame.revision,
            body_projection_hash=frame.body_projection_hash,
            history_length=frame.history_length,
            ecology_channel=frame.ecology_channel,
            bodies=frame.bodies,
            stocks=frame.stocks,
            owner=frame.owner.__class__(
                owners=frame.owner.owners,
                cultural_traits=(
                    *frame.owner.cultural_traits,
                    ("agent-1", "practice:extra"),
                ),
                cultural_observed_owner_ids=frame.owner.cultural_observed_owner_ids,
                culture_channel=frame.owner.culture_channel,
                forecasts=frame.owner.forecasts,
                science_observed_owner_ids=frame.owner.science_observed_owner_ids,
                science_channel=frame.owner.science_channel,
            ),
        )
        for frame in frames
    ]
    changed = ComparisonCaptureEvidence(
        run_id=evidence.run_id,
        head_boundary=evidence.head_boundary,
        predecessor_commit_hash=evidence.predecessor_commit_hash,
        frames=tuple(frames),
        batches=evidence.batches,
        seal_reason=None,
    )
    changed_bundle = build_observer_comparison_snapshots(changed)
    assert changed_bundle.objective == bundle.objective
    publisher.publish(
        ComparisonPublication(
            snapshot=changed_bundle.researcher,
            payload=encode_comparison_snapshot(changed_bundle.researcher),
            created_at_utc="2026-12-05T00:00:02+00:00",
        )
    )
    assert reader.latest(bundle.objective.run_id, ComparisonView.OBJECTIVE) == (
        objective_before
    )
    assert (
        reader.latest(bundle.objective.run_id, ComparisonView.RESEARCHER)
        == changed_bundle.researcher
    )


def test_quota_rejects_new_revisions_without_evicting(tmp_path, monkeypatch) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    reader = FilesystemComparisonReader(tmp_path)
    evidence = _evidence()
    bundle = build_observer_comparison_snapshots(evidence)
    publisher.publish(
        ComparisonPublication(
            snapshot=bundle.objective,
            payload=encode_comparison_snapshot(bundle.objective),
            created_at_utc="2026-12-05T00:00:00+00:00",
        )
    )
    monkeypatch.setattr(
        "persistence.observer_comparison_filesystem.COMPARISON_MAX_REVISIONS", 1
    )
    changed = ComparisonCaptureEvidence(
        run_id=evidence.run_id,
        head_boundary=evidence.head_boundary,
        predecessor_commit_hash=evidence.predecessor_commit_hash,
        frames=evidence.frames,
        batches=evidence.batches,
        seal_reason="capture_cap",
    )
    changed_bundle = build_observer_comparison_snapshots(changed)
    with pytest.raises(ComparisonArtifactError, match="store_quota"):
        publisher.publish(
            ComparisonPublication(
                snapshot=changed_bundle.objective,
                payload=encode_comparison_snapshot(changed_bundle.objective),
                created_at_utc="2026-12-05T00:00:03+00:00",
            )
        )
    assert reader.latest(bundle.objective.run_id, ComparisonView.OBJECTIVE) == (
        bundle.objective
    )


def test_path_escape_and_wrong_run_are_rejected(tmp_path) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    with pytest.raises(ComparisonArtifactError, match="store_invalid_run"):
        comparison_run_dirname("../escape")
    bundle = build_observer_comparison_snapshots(_evidence())
    publisher.publish(
        ComparisonPublication(
            snapshot=bundle.objective,
            payload=encode_comparison_snapshot(bundle.objective),
            created_at_utc="2026-12-05T00:00:00+00:00",
        )
    )
    reader = FilesystemComparisonReader(tmp_path)
    with pytest.raises(ComparisonArtifactError, match="store_not_found"):
        reader.read("other-run", ComparisonView.OBJECTIVE, bundle.objective.revision)


def test_corrupt_revision_fails_closed(tmp_path) -> None:
    publisher = FilesystemComparisonPublisher(tmp_path)
    bundle = build_observer_comparison_snapshots(_evidence())
    publisher.publish(
        ComparisonPublication(
            snapshot=bundle.objective,
            payload=encode_comparison_snapshot(bundle.objective),
            created_at_utc="2026-12-05T00:00:00+00:00",
        )
    )
    path = (
        tmp_path
        / COMPARISON_STORE_NAMESPACE
        / comparison_run_dirname(bundle.objective.run_id)
        / "objective"
        / f"{bundle.objective.revision}.json"
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    data["snapshot"]["head_boundary"] = 999
    path.write_text(json.dumps(data), encoding="utf-8")
    reader = FilesystemComparisonReader(tmp_path)
    with pytest.raises(ComparisonArtifactError):
        reader.read(
            bundle.objective.run_id,
            ComparisonView.OBJECTIVE,
            bundle.objective.revision,
        )
