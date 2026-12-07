"""Composition for publishing detached research-report views."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from persistence.research_report_filesystem import (
    FilesystemResearchReportPublisher,
)
from simulation.research_report_views import ResearchReportView

__all__ = [
    "publish_research_report_view",
    "publish_research_report_views",
]


def publish_research_report_view(root: Path | str, view: ResearchReportView) -> str:
    """Publish one immutable report view; the caller owns native verification."""

    return FilesystemResearchReportPublisher(root).publish(view)


def publish_research_report_views(
    root: Path | str, views: Sequence[ResearchReportView]
) -> tuple[str, ...]:
    """Publish every selected view from one run through one shared publisher."""

    publisher = FilesystemResearchReportPublisher(root)
    return tuple(publisher.publish(view) for view in views)
