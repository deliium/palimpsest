"""Tests for the native collapse-recovery report view mapping."""

from __future__ import annotations

import pytest

from analysis.collapse_recovery_report import CollapseRecoveryReport
from experiments.open_ended_benchmark_collapse_view import (
    CollapseViewError,
    build_collapse_view,
)
from simulation.research_report_views import ResearchReportFamily, ResearchReportView


def _report(**overrides: object) -> CollapseRecoveryReport:
    payload = {
        "schema_version": "collapse-recovery-report-v1",
        "policy_version": "collapse-recovery.v1",
        "run_id": "run-1",
        "config_fingerprint": "a" * 64,
        "window_ticks": 32,
        "committed_through": 64,
        "captured_through": 64,
        "capture_reason": None,
        "windows": (
            {
                "scope": "run",
                "start_tick": 0,
                "end_tick": 33,
                "complete": True,
                "axes": (
                    {
                        "axis": "population",
                        "group": "demographic",
                        "coverage": "available",
                        "value": 12,
                        "denominator": 12,
                        "rate_milli": 1000,
                        "comparison": "baseline",
                    },
                ),
                "technique": {},
            },
        ),
        "episodes": (
            {
                "scope": "run",
                "onset_end": 33,
                "confirmed_end": 40,
                "baseline_end": 0,
                "disposition": "recovered",
                "last_assessed_end": 64,
                "contributing_axes": ("population",),
                "censor_reason": None,
            },
        ),
        "lineage": {
            "nodes": (
                {
                    "node_id": "civ-1",
                    "window_start": 0,
                    "window_end": 32,
                    "member_count": 3,
                    "end_living_count": 3,
                    "lane_count": 2,
                },
            ),
            "edges": (
                {
                    "from_id": "civ-1",
                    "to_id": "civ-2",
                    "kind": "continuation",
                    "from_window_start": 0,
                    "from_window_end": 32,
                    "to_window_start": 32,
                    "to_window_end": 64,
                    "raw_shared_count": 3,
                    "unambiguous_shared_count": 3,
                },
            ),
        },
    }
    payload.update(overrides)
    return CollapseRecoveryReport(**payload)  # type: ignore[arg-type]


def _view(report: CollapseRecoveryReport) -> ResearchReportView:
    return build_collapse_view(
        report,
        boundary=64,
        report_schema="collapse-recovery-report-v1",
        report_digest="b" * 64,
        dataset_versions=(("collapse-recovery", "1"),),
        dataset_digests=("c" * 64,),
    )


def test_collapse_view_is_byte_stable_and_analytical() -> None:
    first = _view(_report())
    second = _view(_report())
    assert first.revision == second.revision
    assert first.family is ResearchReportFamily.COLLAPSE_RECOVERY
    assert [section.section_id for section in first.sections] == [
        "collapse-recovery-axes",
        "collapse-recovery-episodes",
        "collapse-recovery-lineage",
    ]
    assert first.sections[0].rows[0].values[0] == ("group", "demographic")
    assert "score" not in first.sections[0].unit


def test_collapse_view_preserves_no_episode_runs() -> None:
    view = _view(_report(episodes=()))
    assert view.sections[1].rows == ()
    assert view.sections[1].observed == 0


def test_missing_native_windows_or_boundary_mismatch_fails_closed() -> None:
    with pytest.raises(CollapseViewError, match="missing_native_windows"):
        _view(_report(windows=()))
    with pytest.raises(CollapseViewError, match="boundary_mismatch"):
        build_collapse_view(
            _report(),
            boundary=63,
            report_schema="collapse-recovery-report-v1",
            report_digest="b" * 64,
            dataset_versions=(("collapse-recovery", "1"),),
            dataset_digests=("c" * 64,),
        )


def test_invalid_report_digest_fails_closed() -> None:
    with pytest.raises(Exception, match="digest"):
        build_collapse_view(
            _report(),
            boundary=64,
            report_schema="collapse-recovery-report-v1",
            report_digest="not-a-digest",
            dataset_versions=(("collapse-recovery", "1"),),
            dataset_digests=("c" * 64,),
        )


def test_publish_injects_publisher_and_rejects_missing_native_windows() -> None:
    from experiments.open_ended_benchmark_collapse_view import publish_collapse_view

    published: list[ResearchReportView] = []

    def _publish(view: ResearchReportView) -> str:
        published.append(view)
        return "d" * 64

    digest = publish_collapse_view(
        _report(),
        publisher=_publish,
        boundary=64,
        report_schema="collapse-recovery-report-v1",
        report_digest="b" * 64,
        dataset_versions=(("collapse-recovery", "1"),),
        dataset_digests=("c" * 64,),
    )
    assert digest == "d" * 64
    assert len(published) == 1
    with pytest.raises(CollapseViewError):
        publish_collapse_view(
            _report(windows=()),
            publisher=lambda _view: "d" * 64,
            boundary=64,
            report_schema="collapse-recovery-report-v1",
            report_digest="b" * 64,
            dataset_versions=(("collapse-recovery", "1"),),
            dataset_digests=("c" * 64,),
        )
