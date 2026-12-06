"""Composition for publishing detached research-report views."""

from __future__ import annotations

from pathlib import Path

from persistence.research_report_filesystem import (
    FilesystemResearchReportPublisher,
)
from simulation.research_report_views import ResearchReportView

__all__ = ["publish_research_report_view"]


def publish_research_report_view(root: Path | str, view: ResearchReportView) -> str:
    """Publish one immutable report view; the caller owns native verification."""

    return FilesystemResearchReportPublisher(root).publish(view)
