# mypy: ignore-errors
"""Authorized research audit/report HTTP routes."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from api.errors import ApiError, api_error_handler
from api.routes.research_audit import router as audit_router
from api.routes.research_reports import router as reports_router
from infrastructure.settings import Settings
from persistence.research_report_filesystem import FilesystemResearchReportPublisher
from research_runner.research_audit_composition import create_research_audit_writer
from simulation.research_audit import ResearchAuditFinality, ResearchAuditOutcome
from simulation.research_report_views import (
    ResearchReportRow,
    research_report_view_revision,
)
from tests.unit.test_research_audit_launch import _assignment, _result
from tests.unit.test_research_report_publication import _view

pytestmark = pytest.mark.unit

TOKEN = "test-debug-token-0123456789abcdef"
HEADERS = {"x-palimpsest-token": TOKEN}
RUN = "run-audit-1"


def _settings(audit_root: Path, report_root: Path) -> Settings:
    return Settings(
        api_debug_enabled=True,
        api_debug_credential=SecretStr(TOKEN),
        research_audit_root=audit_root,
        research_report_root=report_root,
        research_cursor_key=SecretStr("research-cursor-key-0123456789abcdef"),
    )


def _app(audit_root: Path, report_root: Path) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.include_router(audit_router)
    app.include_router(reports_router)
    from api.dependencies import get_settings

    settings = _settings(audit_root, report_root)
    app.dependency_overrides[get_settings] = lambda: settings
    return app


def _seed_audit(root: Path) -> None:
    writer = create_research_audit_writer(root)
    assignment = _assignment()
    start = writer.begin(assignment)
    writer.finish(
        start,
        outcome=ResearchAuditOutcome.COMPLETED,
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=_result(),
    )


@pytest.mark.asyncio
async def test_audit_and_report_routes_require_debug(tmp_path: Path) -> None:
    audit_root = tmp_path / "audit"
    report_root = tmp_path / "reports"
    _seed_audit(audit_root)
    FilesystemResearchReportPublisher(report_root).publish(_view(run_id=RUN))
    app = _app(audit_root, report_root)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )
    async with client:
        denied = await client.get(f"/v1/simulations/{RUN}/research/audit")
        allowed = await client.get(
            f"/v1/simulations/{RUN}/research/audit", headers=HEADERS
        )
        report = await client.get(
            f"/v1/simulations/{RUN}/research/reports/resilience", headers=HEADERS
        )
        experiments = await client.get("/v1/research/experiments", headers=HEADERS)
    assert denied.status_code in {401, 403}
    assert allowed.status_code == 200
    assert allowed.json()["rows"]
    assert allowed.headers["cache-control"] == "no-store"
    assert report.status_code == 200
    assert report.json()["family"] == "resilience"
    assert experiments.status_code == 200
    assert "infrastructure_networks@1" in {
        item["experiment_id"] for item in experiments.json()["experiments"]
    }


@pytest.mark.asyncio
async def test_missing_report_is_explicit(tmp_path: Path) -> None:
    app = _app(tmp_path / "audit", tmp_path / "reports")
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )
    async with client:
        response = await client.get(
            f"/v1/simulations/{RUN}/research/reports/ideology-like",
            headers=HEADERS,
        )
    assert response.status_code == 404
    assert response.json()["code"] == "research_report_not_published"


def _multi_row_view() -> object:
    view = _view(run_id=RUN)
    section = view.sections[0]
    rows = tuple(
        ResearchReportRow(
            row_id=f"row-{index}",
            label=f"label-{index}",
            values=(("value", str(index)),),
            window_start=0,
            window_end=32,
        )
        for index in range(3)
    )
    draft = replace(view, sections=(replace(section, rows=rows),))
    return replace(draft, revision=research_report_view_revision(draft))


@pytest.mark.asyncio
async def test_report_section_cursor_is_scoped_and_paginates(tmp_path: Path) -> None:
    report_root = tmp_path / "reports"
    FilesystemResearchReportPublisher(report_root).publish(_multi_row_view())
    app = _app(tmp_path / "audit", report_root)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )
    path = f"/v1/simulations/{RUN}/research/reports/resilience"
    async with client:
        first = await client.get(
            path, params={"section": "response", "limit": 1}, headers=HEADERS
        )
        token = first.json()["next_cursor"]
        second = await client.get(
            path,
            params={"section": "response", "limit": 1, "cursor": token},
            headers=HEADERS,
        )
        wrong_section = await client.get(
            path,
            params={"section": "other", "limit": 1, "cursor": token},
            headers=HEADERS,
        )
        cursor_without_section = await client.get(
            path, params={"limit": 1, "cursor": token}, headers=HEADERS
        )
    assert first.status_code == 200
    assert [row["row_id"] for row in first.json()["sections"][0]["rows"]] == ["row-0"]
    assert token
    assert second.status_code == 200
    assert [row["row_id"] for row in second.json()["sections"][0]["rows"]] == ["row-1"]
    assert wrong_section.status_code in {400, 404}
    assert cursor_without_section.status_code == 400
