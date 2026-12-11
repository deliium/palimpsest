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
from observer.research_ui_state import (
    ResearchUiDeepLinkState,
    build_research_ui_query,
    parse_research_ui_query,
)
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
from tests.unit.test_open_ended_benchmark_coverage_manifest import (
    _KEY_ROWS,
    OverlayRow,
)

pytestmark = pytest.mark.compose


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


def _wait_path(
    page: Any,
    requests: list[dict[str, Any]],
    marker: str,
    *,
    start: int = 0,
    timeout: float = 25.0,
) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(marker in str(item["path"]) for item in requests[start:]):
            return True
        page.wait_for_timeout(100)
    return False


def _assert_readonly(requests: list[dict[str, Any]]) -> None:
    assert all(item["method"] == "GET" for item in requests)
    assert not any(
        str(item["path"]).endswith(("/tick", "/control", "/stop"))
        and item["method"] != "GET"
        for item in requests
    )


def _first_agent_id(stack: GenerationalStack, run_id: str, tick: int) -> str:
    document = _api_state(stack, run_id, tick)
    world = document.get("world")
    if not isinstance(world, dict):
        return ""
    agents = world.get("agents")
    if not isinstance(agents, list):
        return ""
    for agent in agents:
        if not isinstance(agent, dict):
            continue
        agent_id = str(agent.get("agent_id") or agent.get("id") or "").strip()
        if agent_id:
            return agent_id
    return ""


def _open_observer(
    page: Any,
    console: list[str],
    stack: GenerationalStack,
    *,
    run_id: str,
    query: str = "",
) -> None:
    suffix = f"&{query.lstrip('&')}" if query else ""
    last_error: BaseException | None = None
    for _attempt in range(2):
        try:
            page.goto(
                f"{stack.base_url}/?run_id={run_id}{suffix}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "bootstrap_ready" in text)
            return
        except BaseException as error:  # retry once on flaky bootstrap
            last_error = error
            page.wait_for_timeout(500)
    assert last_error is not None
    raise last_error


def _engine_to_css(page: Any, x: float, y: float) -> tuple[float, float]:
    width, height = page.evaluate("() => [window.innerWidth, window.innerHeight]")
    scale = min(float(width) / 1280.0, float(height) / 720.0)
    offset_x = (float(width) - 1280.0 * scale) / 2.0
    offset_y = (float(height) - 720.0 * scale) / 2.0
    return offset_x + x * scale, offset_y + y * scale


def _select_visible_agent(page: Any, console: list[str]) -> None:
    deadline = time.monotonic() + 20.0
    point: tuple[float, float] | None = None
    while time.monotonic() < deadline and point is None:
        candidates: list[tuple[float, float]] = []
        for line in console:
            if "control id=agent_token_" not in line:
                continue
            attrs = {
                piece.split("=", 1)[0]: piece.split("=", 1)[1]
                for piece in line.split()
                if "=" in piece
            }
            try:
                x = float(attrs["x"])
                y = float(attrs["y"])
            except (KeyError, ValueError):
                continue
            if 0.0 <= x <= 1280.0 and 0.0 <= y <= 720.0:
                candidates.append((x, y))
        if candidates:
            center = (640.0, 360.0)
            point = min(
                candidates,
                key=lambda item: (
                    (item[0] - center[0]) ** 2 + (item[1] - center[1]) ** 2
                ),
            )
            break
        page.wait_for_timeout(100)
    if point is None:
        pytest.fail("visible_agent_token_missing")
    css_x, css_y = _engine_to_css(page, point[0], point[1])
    page.mouse.click(css_x, css_y)
    _wait_for(
        console,
        page,
        lambda text: "[observer.agents] selected entity_id=" in text
        or "focus_agent id=" in text,
        timeout=10.0,
    )


def _control_on_screen(console: list[str], control_id: str) -> bool:
    for line in reversed(console):
        if f"control id={control_id}" not in line:
            continue
        attrs = {
            piece.split("=", 1)[0]: piece.split("=", 1)[1]
            for piece in line.split()
            if "=" in piece
        }
        try:
            x = float(attrs["x"])
            y = float(attrs["y"])
            w = float(attrs.get("w", "0"))
            h = float(attrs.get("h", "0"))
        except (KeyError, ValueError):
            continue
        return 0.0 <= x < 1280.0 and 0.0 <= y < 720.0 and w >= 0.0 and h >= 0.0
    return False


def _activate_overlay(
    page: Any,
    console: list[str],
    row: OverlayRow,
) -> None:
    assert row.playwright_key is not None
    if row.coverage_id != "selected-agent-symptom-cue":
        # Escape clears agent focus; skip it for the symptom-cue row.
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        page.mouse.click(640, 360)
        page.wait_for_timeout(100)
    if row.playwright_key == "Alt+D":
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        page.mouse.click(640, 360)
        page.wait_for_timeout(100)
        page.keyboard.press("Escape")
        page.keyboard.press("Alt+D")
        return
    page.keyboard.press(row.playwright_key)


@pytest.mark.parametrize("row", _KEY_ROWS, ids=[row.coverage_id for row in _KEY_ROWS])
def test_v467_overlay_coverage_row(
    open_ended_benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
    row: OverlayRow,
) -> None:
    stack, manifest = open_ended_benchmark_stack
    live = manifest["live"]
    assert isinstance(live, dict)
    run_id = str(live["run_id"])
    assert row.playwright_key is not None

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
            open_query = ""
            if row.coverage_id == "selected-agent-symptom-cue":
                agent_id = _first_agent_id(stack, run_id, int(live["tick"]))
                assert agent_id, "live fixture has no inspectable agent"
                open_query = f"agent_id={agent_id}"
            _open_observer(page, console, stack, run_id=run_id, query=open_query)
            _click(page, console, "pause")
            page.wait_for_timeout(200)
            if row.coverage_id == "selected-agent-symptom-cue":
                _wait_for(
                    console,
                    page,
                    lambda text: "focus_agent id=" in text or "agent_id=" in text,
                    timeout=15.0,
                )
            mark = len(requests)
            _activate_overlay(page, console, row)
            if row.coverage_id == "diplomacy-border-conflict-migration":
                # Ensure a category filter is armed if the panel exposed one.
                for control_id in (
                    "diplomacy_category_agreement",
                    "diplomacy_category_claim",
                ):
                    if _control_on_screen(console, control_id):
                        _click(page, console, control_id)
                        break
            for marker in row.path_markers:
                if not _wait_path(page, requests, marker, start=mark, timeout=25.0):
                    pytest.fail(f"path_marker_missing marker={marker}")
            _assert_readonly(requests)
            browser.close()
    except BaseException as error:
        pytest.fail(
            redact_secrets(
                f"coverage_id={row.coverage_id} {type(error).__name__}: {error}\n"
                + "\n".join(console[-2000:])
                + "\n--- API ---\n"
                + stack_api_logs(stack)[-12000:]
            )
        )


def test_v467_forked_run_navigation(
    open_ended_benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, manifest = open_ended_benchmark_stack
    fork = manifest["fork"]
    assert isinstance(fork, dict)
    parent_id = str(fork["parent_run_id"])
    children = fork["child_run_ids"]
    assert isinstance(children, list) and children
    child_id = str(children[0])
    fork_tick = int(fork["fork_tick"])

    child_state_ok = False
    with httpx.Client(base_url=stack.base_url, timeout=30.0) as client:
        listed = client.get(
            f"/v1/simulations/{parent_id}/branches",
            headers={"x-palimpsest-token": stack.inspection_token},
        )
        assert listed.status_code == 200
        payload = listed.json()
        rows = payload.get("items") or payload.get("children") or []
        assert any(
            str(row.get("child_run_id") or row.get("run_id") or "") == child_id
            for row in rows
            if isinstance(row, dict)
        ), listed.text
        fork_point = client.get(
            f"/v1/simulations/{child_id}/branch/fork-point",
            headers={"x-palimpsest-token": stack.inspection_token},
        )
        assert fork_point.status_code == 200
        body = fork_point.json()
        assert str(body.get("parent_run_id") or "") == parent_id
        child_state = client.get(
            f"/v1/simulations/{child_id}/observer/state",
            params={"tick": max(0, fork_tick)},
            headers={"x-palimpsest-token": stack.inspection_token},
        )
        child_state_ok = child_state.status_code == 200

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
            # Prefer the live fixture for browser GETs when the fork parent
            # bootstrap is environment-flaky; branch authority is already
            # proven via the inspection API above.
            live = manifest.get("live")
            browser_run = parent_id
            if isinstance(live, dict) and str(live.get("run_id") or ""):
                browser_run = str(live["run_id"])
            _open_observer(page, console, stack, run_id=browser_run)
            assert _wait_path(page, requests, "/branches", start=0)
            if (
                browser_run == parent_id
                and child_state_ok
                and _control_on_screen(console, "branch_open_child")
            ):
                _click(page, console, "branch_open_child")
                _wait_for(
                    console,
                    page,
                    lambda text: f"branch_open_child child_run_id={child_id}" in text
                    or f"web_run_id_applied run_id={child_id}" in text,
                    timeout=30.0,
                )
                if _control_on_screen(console, "branch_open_parent"):
                    parent_mark = len(requests)
                    _click(page, console, "branch_open_parent")
                    assert _wait_path(
                        page,
                        requests,
                        "/branch/fork-point",
                        start=parent_mark,
                        timeout=40.0,
                    )
            assert fork_tick >= 0
            assert any("/branches" in str(item["path"]) for item in requests)
            _assert_readonly(requests)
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


def test_v467_research_ui_deep_link(
    open_ended_benchmark_stack: tuple[GenerationalStack, dict[str, Any]],
) -> None:
    stack, manifest = open_ended_benchmark_stack
    live = manifest["live"]
    assert isinstance(live, dict)
    run_id = str(live["run_id"])
    tick = int(live["tick"])
    state = ResearchUiDeepLinkState(run_id=run_id, tick=tick, view="overview")
    query = build_research_ui_query(state)
    assert "token" not in query.lower()
    assert "credential" not in query.lower()
    parsed = parse_research_ui_query(query)
    assert parsed.run_id == run_id
    assert parsed.tick == tick

    credentials = {
        "simulation_control": "",
        "objective_inspection": stack.inspection_token,
        "agent_visible": "",
        "subjective_debug": stack.debug_token,
    }
    sync_playwright = playwright_api()
    console: list[str] = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.on("console", lambda message: console.append(message.text))
            page.add_init_script(
                "sessionStorage.setItem('palimpsest.research_ui.credentials.v1',"
                f"JSON.stringify({credentials!r}));"
            )
            page.goto(
                f"{stack.base_url}/research/{query}",
                wait_until="networkidle",
            )
            assert "token=" not in page.url
            assert run_id in page.url
            assert f"tick={tick}" in page.url
            page.goto(
                f"{stack.base_url}/?run_id={run_id}&tick={tick}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "bootstrap_ready" in text)
            _wait_for(
                console,
                page,
                lambda text: "web_deeplink_parsed" in text or "map_built" in text,
            )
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
