"""V4-67 published-image research-perspective browser acceptance."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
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
    _click,
    _wait_for,
    _wait_for_since,
)


def _digest(document: object) -> str:
    return hashlib.sha256(
        json.dumps(
            document, sort_keys=True, separators=(",", ":"), default=str
        ).encode("utf-8")
    ).hexdigest()


def _api_state(
    stack: GenerationalStack, run_id: str, tick: int
) -> dict[str, Any]:
    with httpx.Client(base_url=stack.base_url, timeout=60.0) as client:
        response = client.get(
            f"/v1/simulations/{run_id}/observer/state",
            params={"tick": tick},
            headers={"x-palimpsest-token": stack.inspection_token},
        )
    assert response.status_code == 200
    document = response.json()
    assert isinstance(document, dict)
    return document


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


def test_v467_open_ended_live_replay_and_zoom_controls(
    open_ended_benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, manifest = open_ended_benchmark_stack
    live = manifest["live"]
    finalized = manifest["finalized"]
    assert isinstance(live, dict) and isinstance(finalized, dict)
    live_run = str(live["run_id"])
    final_run = str(finalized["run_id"])
    final_tick = int(finalized["tick"])
    assert _digest(_api_state(stack, final_run, final_tick)) == finalized[
        "state_digest"
    ]

    sync_playwright = playwright_api()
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
                f"{stack.base_url}/?run_id={live_run}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "bootstrap_ready" in text)
            _click(page, console, "pause")
            start = len(console)
            _click(page, console, "previous_event")
            page.wait_for_timeout(300)
            _click(page, console, "next_event")
            _wait_for_since(
                console,
                page,
                lambda text: "playback_horizon" in text or "tick=" in text,
                start,
            )
            for control in ("zoom_in", "zoom_in", "zoom_out"):
                _click(page, console, control)
                page.wait_for_timeout(100)

            page.goto(
                f"{stack.base_url}/?run_id={final_run}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "bootstrap_ready" in text)
            _click(page, console, "pause")
            history_start = len(console)
            _click(page, console, "history_mode")
            _wait_for_since(
                console,
                page,
                lambda text: "history" in text.lower(),
                history_start,
                timeout=60.0,
            )
            for control in (
                "history_seek_start",
                "history_seek_mid",
                "history_seek_head",
            ):
                _click(page, console, control)
                page.wait_for_timeout(400)
            assert not any(
                str(item["path"]).endswith(("/tick", "/control", "/stop"))
                and item["method"] != "GET"
                for item in requests
            )
            assert all(item["method"] == "GET" for item in requests)
            assert any(
                str(item["path"]).endswith("/observer/state") for item in requests
            )
            assert _digest(_api_state(stack, final_run, final_tick)) == finalized[
                "state_digest"
            ]
            browser.close()
    except BaseException as error:
        pytest.fail(
            redact_secrets(
                f"{type(error).__name__}: {error}\n"
                + "\n".join(console[-2000:])
                + "\n--- API ---\n"
                + stack_api_logs(stack)[-12000:]
            )
        )
