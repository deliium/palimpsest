# mypy: ignore-errors
"""Research-report view contract and immutable store tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from persistence.research_report_filesystem import (
    FilesystemResearchReportPublisher,
    FilesystemResearchReportReader,
)
from simulation.research_report_views import (
    RESEARCH_REPORT_VIEW_SCHEMA,
    ResearchReportEvidenceClass,
    ResearchReportFamily,
    ResearchReportRow,
    ResearchReportSection,
    ResearchReportView,
    decode_research_report_view,
    encode_research_report_view,
    research_report_view_revision,
)

pytestmark = pytest.mark.unit


def _digest(n: int) -> str:
    return f"{n:064x}"


def _view(
    *,
    run_id: str = "run-1",
    family: ResearchReportFamily = ResearchReportFamily.RESILIENCE,
) -> ResearchReportView:
    section = ResearchReportSection(
        section_id="response",
        evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
        method_id="resilience",
        method_version="1",
        unit="count",
        window_start=0,
        window_end=32,
        eligible=8,
        observed=6,
        excluded=2,
        coverage_reason="partial",
        rows=(
            ResearchReportRow(
                row_id="row-1",
                label="food",
                values=(("retained", "0.75"), ("unit", "ratio")),
                window_start=0,
                window_end=32,
            ),
        ),
    )
    draft = ResearchReportView(
        schema_version=RESEARCH_REPORT_VIEW_SCHEMA,
        revision="0" * 64,
        run_id=run_id,
        family=family,
        boundary=32,
        report_schema="societal-resilience-report-v1",
        report_digest=_digest(1),
        dataset_versions=(("resilience", "1"),),
        dataset_digests=(_digest(2),),
        audit_report_digest=_digest(3),
        window_start=0,
        window_end=32,
        coverage_reason=None,
        sections=(section,),
    )
    return replace(draft, revision=research_report_view_revision(draft))


def test_view_round_trip_is_canonical() -> None:
    view = _view()
    encoded = encode_research_report_view(view)
    assert decode_research_report_view(encoded) == view
    assert research_report_view_revision(view) == view.revision
    with pytest.raises(ValueError):
        encode_research_report_view(replace(view, revision=_digest(9)))


def test_store_keeps_exact_revisions_and_latest_pointer(tmp_path: Path) -> None:
    publisher = FilesystemResearchReportPublisher(tmp_path)
    first = _view()
    publisher.publish(first)
    reader = FilesystemResearchReportReader(tmp_path)
    assert (
        reader.latest_revision("run-1", ResearchReportFamily.RESILIENCE)
        == first.revision
    )
    assert reader.read("run-1", ResearchReportFamily.RESILIENCE) == first

    second = _view(family=ResearchReportFamily.COLLAPSE_RECOVERY)
    publisher.publish(second)
    assert reader.read("run-1", ResearchReportFamily.COLLAPSE_RECOVERY) == second
    assert reader.read("run-1", ResearchReportFamily.RESILIENCE) == first
    assert (
        reader.read(
            "run-1",
            ResearchReportFamily.RESILIENCE,
            revision=first.revision,
        )
        == first
    )


def test_store_rejects_cross_family_read(tmp_path: Path) -> None:
    publisher = FilesystemResearchReportPublisher(tmp_path)
    view = _view()
    publisher.publish(view)
    reader = FilesystemResearchReportReader(tmp_path)
    with pytest.raises(ValueError):
        reader.read(
            "run-1",
            ResearchReportFamily.IDEOLOGY_LIKE,
            revision=view.revision,
        )
