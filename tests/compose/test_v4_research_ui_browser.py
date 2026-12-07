"""Published-image V4-66 research audit/report wiring checks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import sync_playwright

from persistence.research_report_filesystem import FilesystemResearchReportPublisher
from research_runner.research_audit_composition import create_research_audit_writer
from simulation.research_audit import ResearchAuditFinality, ResearchAuditOutcome
from tests.compose.conftest import GenerationalStack, stack_api_logs
from tests.unit.test_research_audit_launch import _assignment, _result
from tests.unit.test_research_report_publication import _view

pytestmark = pytest.mark.compose

_REQUIRED = os.environ.get("PALIMPSEST_V3_ACCEPTANCE_REQUIRED", "") == "1"
_RUN = "run-audit-1"


def _headers(token: str) -> dict[str, str]:
    return {"x-palimpsest-token": token}


def _seed(stack: GenerationalStack) -> None:
    assert stack.research_audit_root is not None
    assert stack.research_report_root is not None
    writer = create_research_audit_writer(stack.research_audit_root)
    assignment = _assignment()
    start = writer.begin(assignment)
    writer.finish(
        start,
        outcome=ResearchAuditOutcome.COMPLETED,
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=_result(),
    )
    FilesystemResearchReportPublisher(stack.research_report_root).publish(
        _view(run_id=_RUN)
    )
    for root in (stack.research_audit_root, stack.research_report_root):
        root.chmod(0o777)
        for path in root.rglob("*"):
            try:
                path.chmod(0o777 if path.is_dir() else 0o666)
            except OSError:
                pass


def test_published_image_serves_experiments_spa_route(
    benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, _manifest = benchmark_stack
    response = httpx.get(f"{stack.base_url}/research/experiments", timeout=30.0)
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    assert "<html" in response.text.lower()


def test_published_image_exposes_research_routes(
    benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, _manifest = benchmark_stack
    _seed(stack)
    experiments = httpx.get(
        f"{stack.base_url}/v1/research/experiments",
        headers=_headers(stack.debug_token),
        timeout=30.0,
    )
    audit = httpx.get(
        f"{stack.base_url}/v1/simulations/{_RUN}/research/audit",
        headers=_headers(stack.debug_token),
        timeout=30.0,
    )
    report = httpx.get(
        f"{stack.base_url}/v1/simulations/{_RUN}/research/reports/resilience",
        headers=_headers(stack.debug_token),
        timeout=30.0,
    )
    for name, response in (
        ("experiments", experiments),
        ("audit", audit),
        ("report", report),
    ):
        if response.status_code in {404, 401, 403, 503} and _REQUIRED:
            pytest.fail(
                f"required V4-66 route unavailable route={name} "
                f"status={response.status_code}"
            )
        if response.status_code != 200:
            Path("/tmp/opencode/v466-api.log").write_text(stack_api_logs(stack))
        assert response.status_code == 200, (
            name,
            response.text,
            stack_api_logs(stack)[-8000:],
        )
        assert response.headers.get("cache-control") == "no-store"
    assert experiments.json()["experiments"]
    assert audit.json()["rows"]
    assert report.json()["family"] == "resilience"


def test_published_image_requires_debug_for_research_routes(
    benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, _manifest = benchmark_stack
    denied = httpx.get(f"{stack.base_url}/v1/research/experiments", timeout=30.0)
    assert denied.status_code in {401, 403}


def test_experiments_browser_renders_authenticated_catalogue(
    benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, _manifest = benchmark_stack
    _seed(stack)
    credentials = {
        "simulation_control": "",
        "objective_inspection": "",
        "agent_visible": "",
        "subjective_debug": stack.debug_token,
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.add_init_script(
            "sessionStorage.setItem('palimpsest.research_ui.credentials.v1',"
            f"JSON.stringify({credentials!r}));"
        )
        page.goto(f"{stack.base_url}/research/experiments", wait_until="networkidle")
        page.get_by_role("heading", name="Experiments").wait_for(timeout=30_000)
        page.get_by_role(
            "cell", name="infrastructure_networks@1", exact=True
        ).wait_for(timeout=30_000)
        browser.close()
