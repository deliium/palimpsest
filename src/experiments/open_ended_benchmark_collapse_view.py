"""Map a native CollapseRecoveryReport to a bounded research report view."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Final

from analysis.collapse_recovery_report import CollapseRecoveryReport
from experiments.research_report_publication import build_research_report_view
from simulation.research_report_views import (
    ResearchReportEvidenceClass,
    ResearchReportFamily,
    ResearchReportRow,
    ResearchReportSection,
    ResearchReportView,
)

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_collapse_view"
)

_METHOD_ID: Final[str] = "collapse-recovery-report-v1"
_METHOD_VERSION: Final[str] = "1"


class CollapseViewError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _sequence(value: object) -> Sequence[object]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return value
    return ()


def _section(
    *,
    section_id: str,
    unit: str,
    window_start: int,
    window_end: int,
    rows: Sequence[ResearchReportRow],
    eligible: int | None = None,
    observed: int | None = None,
    excluded: int | None = None,
    coverage_reason: str | None = None,
) -> ResearchReportSection:
    return ResearchReportSection(
        section_id=section_id,
        evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
        method_id=_METHOD_ID,
        method_version=_METHOD_VERSION,
        unit=unit,
        window_start=window_start,
        window_end=window_end,
        eligible=eligible,
        observed=observed,
        excluded=excluded,
        coverage_reason=coverage_reason,
        rows=tuple(rows),
    )


def _rows_from_windows(
    windows: Sequence[Mapping[str, object]], *, prefix: str
) -> tuple[ResearchReportRow, ...]:
    rows: list[ResearchReportRow] = []
    for window_index, window in enumerate(windows):
        scope = str(window.get("scope", "run"))
        start = _int_value(window.get("start_tick", 0))
        end = _int_value(window.get("end_tick", start))
        complete = bool(window.get("complete", False))
        axes = window.get("axes")
        if not isinstance(axes, Sequence) or isinstance(axes, (str, bytes)):
            continue
        for axis_index, axis in enumerate(axes):
            if not isinstance(axis, Mapping):
                continue
            axis_name = str(axis.get("axis", "unknown"))
            values = (
                ("group", str(axis.get("group", "unknown"))),
                ("coverage", str(axis.get("coverage", "unknown"))),
                ("value", str(axis.get("value", ""))),
                ("denominator", str(axis.get("denominator", ""))),
                ("rate_milli", str(axis.get("rate_milli", ""))),
                ("comparison", str(axis.get("comparison", ""))),
            )
            rows.append(
                ResearchReportRow(
                    row_id=f"{prefix}-w{window_index:04d}-a{axis_index:04d}",
                    label=f"{scope}:{axis_name}",
                    values=values,
                    window_start=start,
                    window_end=end,
                    coverage_reason=(None if complete else "window_incomplete"),
                )
            )
    return tuple(rows)


def _rows_from_episodes(
    episodes: Sequence[Mapping[str, object]],
) -> tuple[ResearchReportRow, ...]:
    rows: list[ResearchReportRow] = []
    for index, episode in enumerate(episodes):
        start = _int_value(episode.get("onset_end", 0))
        end = _int_value(episode.get("last_assessed_end", start))
        rows.append(
            ResearchReportRow(
                row_id=f"episode-{index:04d}",
                label=(
                    f"{episode.get('scope', 'run')}:"
                    f"{episode.get('disposition', 'unknown')}"
                ),
                values=(
                    ("onset_end", str(episode.get("onset_end", ""))),
                    ("confirmed_end", str(episode.get("confirmed_end", ""))),
                    ("baseline_end", str(episode.get("baseline_end", ""))),
                    ("disposition", str(episode.get("disposition", ""))),
                    (
                        "contributing_axes",
                        ",".join(
                            str(item)
                            for item in _sequence(episode.get("contributing_axes"))
                        ),
                    ),
                ),
                window_start=start,
                window_end=max(start, end),
                coverage_reason=(
                    None
                    if episode.get("censor_reason") is None
                    else str(episode.get("censor_reason"))
                ),
            )
        )
    return tuple(rows)


def _rows_from_lineage(
    lineage: Mapping[str, object],
) -> tuple[ResearchReportRow, ...]:
    rows: list[ResearchReportRow] = []
    nodes = lineage.get("nodes")
    if isinstance(nodes, Sequence) and not isinstance(nodes, (str, bytes)):
        for index, node in enumerate(nodes):
            if not isinstance(node, Mapping):
                continue
            start = int(node.get("window_start", 0))
            end = int(node.get("window_end", start))
            rows.append(
                ResearchReportRow(
                    row_id=f"node-{index:04d}",
                    label=f"node:{node.get('node_id', index)}",
                    values=(
                        ("member_count", str(node.get("member_count", ""))),
                        (
                            "end_living_count",
                            str(node.get("end_living_count", "")),
                        ),
                        ("lane_count", str(node.get("lane_count", ""))),
                    ),
                    window_start=start,
                    window_end=max(start, end),
                )
            )
    edges = lineage.get("edges")
    if isinstance(edges, Sequence) and not isinstance(edges, (str, bytes)):
        for index, edge in enumerate(edges):
            if not isinstance(edge, Mapping):
                continue
            start = int(edge.get("from_window_start", 0))
            end = int(edge.get("to_window_end", start))
            rows.append(
                ResearchReportRow(
                    row_id=f"edge-{index:04d}",
                    label=f"edge:{edge.get('from_id', '')}->{edge.get('to_id', '')}",
                    values=(
                        ("kind", str(edge.get("kind", ""))),
                        (
                            "raw_shared_count",
                            str(edge.get("raw_shared_count", "")),
                        ),
                        (
                            "unambiguous_shared_count",
                            str(edge.get("unambiguous_shared_count", "")),
                        ),
                    ),
                    window_start=start,
                    window_end=max(start, end),
                )
            )
    return tuple(rows)


def build_collapse_view(
    report: CollapseRecoveryReport,
    *,
    boundary: int,
    report_schema: str,
    report_digest: str,
    dataset_versions: tuple[tuple[str, str], ...],
    dataset_digests: tuple[str, ...],
    audit_report_digest: str | None = None,
    coverage_reason: str | None = None,
) -> ResearchReportView:
    """Build a byte-stable analytical view or fail closed on missing evidence."""
    if type(report) is not CollapseRecoveryReport:
        raise TypeError("report must be CollapseRecoveryReport")
    if report.committed_through < 0:
        raise CollapseViewError("invalid_committed_through")
    if boundary != report.committed_through:
        raise CollapseViewError("boundary_mismatch")
    windows = tuple(report.windows)
    if not windows:
        raise CollapseViewError("missing_native_windows")
    window_start = min(int(window.get("start_tick", 0)) for window in windows)
    window_end = max(int(window.get("end_tick", 0)) for window in windows)
    axes_rows = _rows_from_windows(windows, prefix="axis")
    episode_rows = _rows_from_episodes(report.episodes)
    lineage_rows = _rows_from_lineage(report.lineage)
    sections = (
        _section(
            section_id="collapse-recovery-axes",
            unit="count",
            window_start=window_start,
            window_end=window_end,
            rows=axes_rows,
            eligible=len(windows),
            observed=len(axes_rows),
            coverage_reason=coverage_reason or report.capture_reason,
        ),
        _section(
            section_id="collapse-recovery-episodes",
            unit="episode",
            window_start=window_start,
            window_end=window_end,
            rows=episode_rows,
            eligible=len(windows),
            observed=len(episode_rows),
            coverage_reason=coverage_reason or report.capture_reason,
        ),
        _section(
            section_id="collapse-recovery-lineage",
            unit="edge",
            window_start=window_start,
            window_end=window_end,
            rows=lineage_rows,
            eligible=len(lineage_rows),
            observed=len(lineage_rows),
            coverage_reason=coverage_reason or report.capture_reason,
        ),
    )
    view = build_research_report_view(
        run_id=report.run_id,
        family=ResearchReportFamily.COLLAPSE_RECOVERY,
        boundary=boundary,
        report_schema=report_schema,
        report_digest=report_digest,
        dataset_versions=dataset_versions,
        dataset_digests=dataset_digests,
        audit_report_digest=audit_report_digest,
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage_reason or report.capture_reason,
        sections=sections,
    )
    _LOG.info(
        "collapse_report_view_built run_id=%s boundary=%s sections=%s rows=%s",
        report.run_id,
        boundary,
        len(sections),
        len(axes_rows) + len(episode_rows) + len(lineage_rows),
    )
    return view


def publish_collapse_view(
    report: CollapseRecoveryReport,
    *,
    publisher: Callable[[ResearchReportView], str],
    boundary: int,
    report_schema: str,
    report_digest: str,
    dataset_versions: tuple[tuple[str, str], ...],
    dataset_digests: tuple[str, ...],
    audit_report_digest: str | None = None,
    coverage_reason: str | None = None,
) -> str:
    """Map and hand one verified native report to the caller's publisher.

    The caller owns native verification and the report root. The publisher is
    injected so the experiments package does not import the research runner.
    """
    if not callable(publisher):
        raise TypeError("publisher must be callable")
    view = build_collapse_view(
        report,
        boundary=boundary,
        report_schema=report_schema,
        report_digest=report_digest,
        dataset_versions=dataset_versions,
        dataset_digests=dataset_digests,
        audit_report_digest=audit_report_digest,
        coverage_reason=coverage_reason,
    )
    digest = publisher(view)
    if type(digest) is not str or not digest:
        raise CollapseViewError("publisher_digest_invalid")
    return digest


__all__ = ["CollapseViewError", "build_collapse_view", "publish_collapse_view"]
