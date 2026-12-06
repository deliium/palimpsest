"""Build detached research-report views from finalized native evidence."""

from __future__ import annotations

from dataclasses import replace

from simulation.research_report_views import (
    RESEARCH_REPORT_VIEW_SCHEMA,
    ResearchReportFamily,
    ResearchReportSection,
    ResearchReportView,
    research_report_view_revision,
)

__all__ = ["build_research_report_view"]


def build_research_report_view(
    *,
    run_id: str,
    family: ResearchReportFamily,
    boundary: int,
    report_schema: str,
    report_digest: str,
    dataset_versions: tuple[tuple[str, str], ...],
    dataset_digests: tuple[str, ...],
    audit_report_digest: str | None,
    window_start: int,
    window_end: int,
    coverage_reason: str | None,
    sections: tuple[ResearchReportSection, ...],
) -> ResearchReportView:
    """Build one canonical view; the caller supplies native section rows."""

    draft = ResearchReportView(
        schema_version=RESEARCH_REPORT_VIEW_SCHEMA,
        revision="0" * 64,
        run_id=run_id,
        family=family,
        boundary=boundary,
        report_schema=report_schema,
        report_digest=report_digest,
        dataset_versions=dataset_versions,
        dataset_digests=dataset_digests,
        audit_report_digest=audit_report_digest,
        window_start=window_start,
        window_end=window_end,
        coverage_reason=coverage_reason,
        sections=sections,
    )
    return replace(draft, revision=research_report_view_revision(draft))
