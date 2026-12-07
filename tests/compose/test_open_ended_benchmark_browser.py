"""V4-67 published-image research-perspective browser acceptance."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlsplit

import pytest

from infrastructure.settings import redact_secrets
from tests.compose.conftest import (
    GenerationalStack,
    playwright_api,
    stack_api_logs,
)
from tests.compose.start_generational import start_generational
from tests.compose.test_observer_civilization_browser import (
    _authenticate,
    _wait_for,
)


def test_v467_research_perspective_reads_are_readonly(
    published_generational_stack: GenerationalStack,
) -> None:
    stack = published_generational_stack
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    run_id = expectation.run_id
    console: list[str] = []
    requests: list[dict[str, Any]] = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                ],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.on("console", lambda message: console.append(message.text))
            page.on(
                "request",
                lambda request: (
                    requests.append(
                        {
                            "method": request.method,
                            "path": urlsplit(request.url).path,
                            "query": urlsplit(request.url).query,
                        }
                    )
                    if "/v1/" in request.url
                    else None
                ),
            )
            page.goto(
                f"{stack.base_url}/?run_id={run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            page.wait_for_timeout(300)
            page.keyboard.press("y")
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not any(
                str(item["path"]).endswith("/research/reports/collapse-recovery")
                for item in requests
            ):
                page.wait_for_timeout(100)
            collapse = [
                item
                for item in requests
                if str(item["path"]).endswith("/research/reports/collapse-recovery")
            ]
            assert collapse, redact_secrets("\n".join(console[-200:]))
            assert all(item["method"] == "GET" for item in requests)
            assert not any(
                str(item["path"]).endswith(("/tick", "/control", "/stop"))
                for item in requests
            )
            page.keyboard.press("y")
            browser.close()
    except BaseException:
        pytest.fail(
            redact_secrets(
                "\n".join(console[-2000:])
                + "\n--- API ---\n"
                + stack_api_logs(stack)[-12000:]
            )
        )
