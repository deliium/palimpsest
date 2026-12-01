"""Published-image browser acceptance for civilization overlays/history."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from infrastructure.settings import redact_secrets
from tests.compose.conftest import (
    GenerationalStack,
    docker_cli,
    playwright_api,
    seed_civilization,
    stack_api_logs,
)
from tests.compose.start_generational import start_generational

pytestmark = pytest.mark.compose

_LOGGER = logging.getLogger("palimpsest.compose.civilization_browser")
_CONTROL_RE = re.compile(
    r"control id=(?P<id>\S+) x=(?P<x>[-\d.]+) y=(?P<y>[-\d.]+) "
    r"w=(?P<w>[-\d.]+) h=(?P<h>[-\d.]+)"
)


def _controls(console: list[str]) -> dict[str, tuple[float, float, float, float]]:
    found: dict[str, tuple[float, float, float, float]] = {}
    for line in console:
        match = _CONTROL_RE.search(line)
        if match is None:
            continue
        found[match.group("id")] = (
            float(match.group("x")),
            float(match.group("y")),
            float(match.group("w")),
            float(match.group("h")),
        )
    return found


def _click(page: Any, console: list[str], control_id: str) -> None:
    rect = _controls(console).get(control_id)
    if rect is None:
        pytest.fail(f"control missing id={control_id}")
    page.mouse.click(min(rect[0] + rect[2] / 2.0, 1270.0), rect[1] + rect[3] / 2.0)


def _authenticate(
    page: Any,
    console: list[str],
    stack: GenerationalStack,
    *,
    debug: bool = True,
) -> None:
    _wait_for(console, page, lambda text: "credentials_ready" in text)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _click(page, console, "credentials_inspection")
    page.wait_for_timeout(300)
    _paste(page, stack.inspection_token)
    if debug:
        _click(page, console, "credentials_debug")
        page.wait_for_timeout(300)
        _paste(page, stack.debug_token)
    page.wait_for_timeout(200)
    _click(page, console, "credentials_apply")


def _paste(page: Any, value: str) -> None:
    for _ in range(2):
        page.evaluate(
            "text => navigator.clipboard.writeText(text)", value
        )
        page.keyboard.press("Control+A")
        page.keyboard.press("Control+V")
        page.wait_for_timeout(150)


def _heap_used(page: Any) -> int | None:
    """Chromium JS heap sample; ``None`` when the runtime does not expose it."""
    value = page.evaluate(
        "() => (performance && performance.memory)"
        " ? performance.memory.usedJSHeapSize : null"
    )
    return None if value is None else int(value)


def _wait_for(
    console: list[str],
    page: Any,
    predicate: Callable[[str], bool],
    *,
    timeout: float = 120.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate("\n".join(console)):
            return
        page.wait_for_timeout(100)
    pytest.fail(redact_secrets("\n".join(console[-100:])))


def _rendered_values(console: list[str]) -> dict[str, str]:
    for line in reversed(console):
        if "civilization_rendered" not in line:
            continue
        values: dict[str, str] = {}
        for token in line.split():
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            values[key] = value
        if values:
            return values
    return {}


def _line_values(console: list[str], marker: str) -> dict[str, str]:
    for line in reversed(console):
        if marker not in line:
            continue
        values: dict[str, str] = {}
        for token in line.split():
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            values[key] = value
        if values:
            return values
    return {}


def _wait_for_render(
    console: list[str],
    page: Any,
    predicate: Callable[[dict[str, str]], bool],
    *,
    timeout: float = 120.0,
) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        values = _rendered_values(console)
        if predicate(values):
            return values
        page.wait_for_timeout(100)
    pytest.fail(redact_secrets("\n".join(console[-100:])))


def _expect_asset(url: str, media_type: str, *, minimum: int = 1) -> None:
    response = httpx.get(url, timeout=30.0)
    assert response.status_code == 200
    assert response.headers["content-type"].split(";", 1)[0] == media_type
    assert len(response.content) >= minimum


def test_civilization_browser_history_and_assets(
    published_civilization_stack: GenerationalStack,
) -> None:
    stack = published_civilization_stack
    docker_cli()
    sync_playwright = playwright_api()
    base = stack.base_url
    _expect_asset(f"{base}/", "text/html")
    _expect_asset(f"{base}/index.js", "text/javascript")
    _expect_asset(f"{base}/index.wasm", "application/wasm", minimum=4096)
    _expect_asset(f"{base}/index.pck", "application/octet-stream")
    version = httpx.get(f"{base}/version", timeout=10.0).json()
    assert version["protocol_version"] == "observer-protocol-v1"
    assert version["export_engine"] == "4.7.2-stable"

    manifest = json.loads(seed_civilization(stack))
    run_id = str(manifest["run_id"])
    boundary = int(manifest["boundary_tick"])
    assert run_id.startswith("civ-real-")
    assert boundary == 256
    assert int(manifest["boundary_count"]) == 257
    if manifest["missing_categories"]:
        _LOGGER.warning(
            "civilization_real_producer_missing categories=%s",
            ",".join(str(item) for item in manifest["missing_categories"]),
        )

    inspection = {"x-palimpsest-token": stack.inspection_token}
    debug = {"x-palimpsest-token": stack.debug_token}
    map_response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/civilization/map",
        params={"section": "locations", "tick": boundary, "limit": 100},
        headers=inspection,
        timeout=60.0,
    )
    assert map_response.status_code == 200
    assert map_response.json()["coverage"]["state"] != "disabled"
    catalogue = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/civilization/catalogue",
        params={"evidence_class": "ANALYTICAL", "limit": 100},
        headers=debug,
        timeout=60.0,
    )
    assert catalogue.status_code == 200
    assert catalogue.json()["availability"] == "available"
    assert catalogue.json()["boundaries"]
    markers = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/civilization/markers",
        params={
            "evidence_class": "OBJECTIVE",
            "from_tick": boundary - 10,
            "to_tick": boundary + 1,
            "limit": 100,
        },
        headers=inspection,
        timeout=60.0,
    )
    assert markers.status_code == 200, markers.text
    assert markers.json()["requested_window"]["end_tick"] == boundary + 1

    console: list[str] = []
    requests: list[dict[str, object]] = []
    layers = ",".join(
        (
            "population",
            "locations",
            "regions",
            "routes",
            "settlements",
            "trade",
            "projects",
            "records",
            "repositories",
            "culture",
            "technology",
            "migration",
            "social_groups",
            "institutions",
        )
    )
    url = (
        f"{base}/?run_id={run_id}&layout_id=regional-migration-ay-v1"
        f"&civilization_layers={layers}"
    )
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

            def _request(request: Any) -> None:
                if "/v1/" not in request.url:
                    return
                requests.append(
                    {
                        "method": request.method,
                        "path": urlsplit(request.url).path,
                        "query": urlsplit(request.url).query,
                        "token": request.headers.get("x-palimpsest-token", ""),
                    }
                )

            page.on("request", _request)
            page.goto(f"{url}&civilization_detail=full", wait_until="domcontentloaded")
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            try:
                rendered = _wait_for_render(
                    console,
                    page,
                    lambda values: (
                        int(values.get("layers", "0")) >= 7
                        and int(values.get("locations", "0")) > 0
                        and int(values.get("regions", "0")) > 0
                        and int(values.get("routes", "0")) > 0
                        and int(values.get("settlements", "0")) > 0
                        and int(values.get("repositories", "0")) > 0
                        and int(values.get("records", "0")) > 0
                    ),
                )
            except BaseException:
                pytest.fail(
                    redact_secrets(
                        "\n".join(console[-200:])
                        + "\n--- REQUESTS ---\n"
                        + json.dumps(requests[-100:], indent=2)
                    )
                )
            assert stack.civilization_root is not None
            page.screenshot(
                path=str(stack.civilization_root.parent / "civilization.png")
            )
            full_digest = rendered["digest"]

            # Warmed local control-to-visible busy/cleared feedback budget.
            def _feedback_count() -> int:
                return sum(
                    1
                    for line in console
                    if "civilization_layer " in line
                    or "civilization_layer_cleared" in line
                    or "civilization_rendered" in line
                )

            for _ in range(2):
                before = _feedback_count()
                _click(page, console, "civilization_population_toggle")
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline and _feedback_count() == before:
                    page.wait_for_timeout(10)
            timings: list[float] = []
            for _ in range(20):
                before = _feedback_count()
                started = time.monotonic()
                _click(page, console, "civilization_population_toggle")
                deadline = started + 2.0
                while time.monotonic() < deadline and _feedback_count() == before:
                    page.wait_for_timeout(10)
                timings.append((time.monotonic() - started) * 1000.0)
            p95 = sorted(timings)[18]
            assert p95 <= 250.0, f"p95_ms={p95:.1f} timings={timings}"
            _LOGGER.info(
                "[observer.browser] civilization_control_to_visible "
                "samples=%s p95_ms=%.1f max_ms=%.1f warm=warm",
                len(timings),
                p95,
                max(timings),
            )
            console.clear()
            page.goto(
                f"{url}&civilization_detail=aggregate",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            aggregate = _wait_for_render(
                console,
                page,
                lambda values: (
                    int(values.get("layers", "0")) >= 7
                    and int(values.get("locations", "0")) > 0
                    and int(values.get("regions", "0")) > 0
                    and int(values.get("routes", "0")) > 0
                    and int(values.get("settlements", "0")) > 0
                    and int(values.get("repositories", "0")) > 0
                    and int(values.get("records", "0")) > 0
                    and values.get("lod") == "aggregate"
                ),
            )
            assert aggregate["digest"] == full_digest, (
                f"full={rendered} aggregate={aggregate}"
            )
            console.clear()
            heap_before = _heap_used(page)
            page.goto(
                f"{base}/?run_id={run_id}&layout_id=regional-migration-ay-v1"
                "&civilization_detail=full&civilization_seek_cycles=50",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(
                console,
                page,
                lambda text: "civilization_seeks_done" in text,
                timeout=120.0,
            )
            seeks = _line_values(console, "civilization_seeks_done")
            assert int(seeks["count"]) == 50
            assert int(seeks["inflight"]) <= 2
            assert int(seeks["queued"]) <= 14
            assert int(seeks["states"]) <= 14
            heap_after = _heap_used(page)
            heap_delta = (
                None
                if heap_before is None or heap_after is None
                else heap_after - heap_before
            )
            _LOGGER.info(
                "[observer.browser] civilization_seek_playback "
                "count=%s elapsed_ms=%s inflight=%s queued=%s states=%s "
                "heap_before=%s heap_after=%s heap_delta=%s warm=warm",
                seeks["count"],
                seeks["elapsed_ms"],
                seeks["inflight"],
                seeks["queued"],
                seeks["states"],
                heap_before,
                heap_after,
                heap_delta,
            )
            browser.close()
    except BaseException:
        pytest.fail(
            redact_secrets(
                "\n".join(console[-400:]) + "\n--- API ---\n" + stack_api_logs(stack)
            )
        )

    assert requests
    assert all(item["method"] == "GET" for item in requests)
    assert any("/observer/civilization/map" in str(item["path"]) for item in requests)
    assert all(
        stack.debug_token != item["token"]
        for item in requests
        if "/observer/civilization/map" in str(item["path"])
    )
    assert any(
        "/observer/civilization/overlays" in str(item["path"]) for item in requests
    )
    assert int(rendered["locations"]) > 0
    assert int(rendered["settlements"]) > 0
    assert int(rendered["public_acts"]) > 0
    assert int(rendered["repositories"]) > 0
    assert int(rendered["records"]) > 0


def test_capture_off_browser_remains_objective_only(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    stack = published_civilization_capture_off
    docker_cli()
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    inspection = {"x-palimpsest-token": stack.inspection_token}
    catalogue = httpx.get(
        f"{stack.base_url}/v1/simulations/{expectation.run_id}/observer/civilization/catalogue",
        params={"evidence_class": "ANALYTICAL"},
        headers=inspection,
        timeout=30.0,
    )
    assert catalogue.status_code in {401, 403, 404}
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
        console: list[str] = []
        page.on("console", lambda message: console.append(message.text))
        page.goto(
            f"{stack.base_url}/?run_id={expectation.run_id}",
            wait_until="domcontentloaded",
        )
        try:
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
        finally:
            browser.close()


_LENS_RE = re.compile(
    r"lens_rendered transition=(?P<transition>\d+) lens=(?P<lens>\w+) "
    r"sections=(?P<sections>\d+) glyphs=(?P<glyphs>\d+) links=(?P<links>\d+)"
    r"(?: labels=(?P<labels>\d+) coverage=\S+ elapsed_ms=(?P<elapsed_ms>\d+))?"
)


def _lens_markers(console: list[str]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in console:
        match = _LENS_RE.search(line)
        if match is not None:
            found.append(match.groupdict())
    return found


_ROW_RE = re.compile(
    r"control id=(?P<id>multiscale_row_\S+) x=(?P<x>[-\d.]+) y=(?P<y>[-\d.]+) "
    r"w=(?P<w>[-\d.]+) h=(?P<h>[-\d.]+) kind=(?P<kind>\w+) "
    r"tick=(?P<tick>-?\d+) sequence=(?P<sequence>-?\d+)"
)
_PANEL_RE = re.compile(
    r"multiscale_panel rect=\[P: \((?P<x>[-\d.]+), (?P<y>[-\d.]+)\), "
    r"S: \((?P<w>[-\d.]+), (?P<h>[-\d.]+)\)\]"
)
_GLYPH_RE = re.compile(
    r"control id=multiscale_glyph_(?P<id>\S+) x=(?P<x>[-\d.]+) "
    r"y=(?P<y>[-\d.]+) w=0 h=0 kind=(?P<kind>\w+)"
)


def _row_markers(console: list[str]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in console:
        match = _ROW_RE.search(line)
        if match is not None:
            found.append(match.groupdict())
    return found


def _camera_elapsed(
    console: list[str], reason: str, start: int = 0
) -> int | None:
    pattern = re.compile(
        r"\[observer.camera\].*reason="
        + re.escape(reason)
        + r" elapsed_ms=(\d+)"
    )
    for line in reversed(console[start:]):
        match = pattern.search(line)
        if match is not None:
            return int(match.group(1))
    return None


def _glyph_markers(console: list[str]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for line in console:
        match = _GLYPH_RE.search(line)
        if match is not None:
            found.append(match.groupdict())
    return found


def _visible_rows(console: list[str]) -> list[dict[str, str]]:
    panel = None
    for line in reversed(console):
        match = _PANEL_RE.search(line)
        if match is not None:
            panel = match.groupdict()
            break
    if panel is None:
        return []
    left = float(panel["x"])
    top = float(panel["y"])
    right = left + float(panel["w"])
    bottom = top + float(panel["h"])
    return [
        row
        for row in _row_markers(console)
        if float(row["x"]) >= left
        and float(row["y"]) >= top
        and float(row["x"]) + float(row["w"]) <= right
        and float(row["y"]) + float(row["h"]) <= bottom
    ]


def _click_row(page: Any, row: dict[str, str]) -> None:
    page.mouse.click(
        min(float(row["x"]) + float(row["w"]) / 2.0, 1270.0),
        float(row["y"]) + float(row["h"]) / 2.0,
    )


def _wait_for_lens(
    page: Any, console: list[str], lens: str, start: int = 0
) -> dict[str, str]:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        markers = _lens_markers(console)
        if len(markers) > start and markers[-1]["lens"] == lens:
            return markers[-1]
        page.wait_for_timeout(10)
    pytest.fail(redact_secrets("\n".join(console[-160:])))


def _ensure_lens(page: Any, console: list[str], lens: str) -> dict[str, str]:
    markers = _lens_markers(console)
    if markers and markers[-1]["lens"] == lens:
        return markers[-1]
    return _click_lens(page, console, lens)


def _press_lens(page: Any, console: list[str], lens: str) -> dict[str, str]:
    markers = _lens_markers(console)
    if markers and markers[-1]["lens"] == lens:
        return markers[-1]
    before = len(markers)
    shortcut = {
        "agent": "Alt+1",
        "location": "Alt+2",
        "settlement": "Alt+3",
        "region": "Alt+4",
        "world": "Alt+5",
    }
    page.keyboard.press(shortcut[lens])
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        markers = _lens_markers(console)
        if len(markers) > before and markers[-1]["lens"] == lens:
            return markers[-1]
        page.wait_for_timeout(10)
    pytest.fail(redact_secrets("\n".join(console[-120:])))


def _click_lens(page: Any, console: list[str], lens: str) -> dict[str, str]:
    before = len(_lens_markers(console))
    shortcut = {
        "agent": "Alt+1",
        "location": "Alt+2",
        "settlement": "Alt+3",
        "region": "Alt+4",
        "world": "Alt+5",
    }
    page.keyboard.press("Escape")
    page.keyboard.press(shortcut[lens])
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        markers = _lens_markers(console)
        if len(markers) > before and markers[-1]["lens"] == lens:
            return markers[-1]
        page.wait_for_timeout(10)
    pytest.fail(redact_secrets("\n".join(console[-120:])))


def _visible_journal(base: str, run_id: str, token: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    after_tick = 0
    after_sequence = 0
    headers = {"x-palimpsest-token": token}
    for _ in range(32):
        response = httpx.get(
            f"{base}/v1/simulations/{run_id}/observer/events",
            params={
                "after_tick": after_tick,
                "after_sequence": after_sequence,
                "limit": 50,
                "include_scan_cursor": "true",
            },
            headers=headers,
            timeout=60.0,
        )
        assert response.status_code == 200
        page = response.json()
        rows.extend(page["events"])
        cursor = page.get("scan_cursor")
        if cursor is None or len(page["events"]) < 50:
            break
        after_tick = int(cursor["after_tick"])
        after_sequence = int(cursor["after_sequence"])
    return rows


def test_multiscale_browser_real_history(
    published_civilization_stack: GenerationalStack,
) -> None:
    stack = published_civilization_stack
    docker_cli()
    sync_playwright = playwright_api()
    base = stack.base_url
    _expect_asset(f"{base}/", "text/html")
    _expect_asset(f"{base}/index.js", "text/javascript")
    _expect_asset(f"{base}/index.wasm", "application/wasm", minimum=4096)
    _expect_asset(f"{base}/index.pck", "application/octet-stream")
    version = httpx.get(f"{base}/version", timeout=10.0).json()
    assert version["export_engine"] == "4.7.2-stable"
    manifest = json.loads(seed_civilization(stack))
    run_id = str(manifest["run_id"])
    assert run_id.startswith("civ-real-")
    published_boundary = int(manifest["boundary_tick"])
    assert published_boundary >= 256, f"boundary_tick={published_boundary}"
    published_response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/state",
        params={
            "tick": published_boundary,
            "layout_id": "regional-migration-ay-v1",
        },
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=60.0,
    )
    assert published_response.status_code == 200
    terminal = min(17, published_boundary)
    terminal_response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/state",
        params={"tick": terminal, "layout_id": "regional-migration-ay-v1"},
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=60.0,
    )
    assert terminal_response.status_code == 200
    terminal_world = terminal_response.json()["world"]
    journal = _visible_journal(base, run_id, stack.inspection_token)
    seen_bodies = {
        str(row.get("actor_id") or row.get("target_id"))
        for row in journal
        if (row.get("actor_id") or row.get("target_id")) and int(row["tick"]) < terminal
    }
    body = ""
    for agent in terminal_world["agents"]:
        if (
            agent.get("entity_id") in seen_bodies
            and agent.get("location_id")
            and agent.get("life_status") == "alive"
        ):
            location = next(
                (
                    item
                    for item in terminal_world["locations"]
                    if item["location_id"] == agent["location_id"]
                ),
                None,
            )
            if location is not None and location.get("region_id") is not None:
                body = str(agent["entity_id"])
                break
    if body == "":
        pytest.fail(
            "multiscale prerequisite missing a living mapped body with events "
            f"terminal={terminal} journal={len(journal)}"
        )
    full_state = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/state",
        params={"tick": terminal, "layout_id": "regional-migration-ay-v1"},
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=60.0,
    )
    assert full_state.status_code == 200
    assert int(full_state.json()["world"]["tick"]) == terminal

    console: list[str] = []
    requests: list[dict[str, object]] = []
    url = (
        f"{base}/?run_id={run_id}&layout_id=regional-migration-ay-v1"
        f"&tick={terminal}&agent_id={body}"
    )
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
                            "token": request.headers.get("x-palimpsest-token", ""),
                        }
                    )
                    if "/v1/" in request.url
                    else None
                ),
            )
            page.goto(url, wait_until="domcontentloaded")
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "lens_rendered" in text)
            page.wait_for_timeout(300)
            _click_lens(page, console, "agent")
            _click_lens(page, console, "agent")
            page.wait_for_timeout(300)
            glyph_log_start = len(console)
            _ensure_lens(page, console, "world")
            page.wait_for_timeout(500)
            glyphs = [
                glyph
                for glyph in _glyph_markers(console[glyph_log_start:])
                if glyph["kind"] in {"agent", "location", "settlement", "region"}
                and 600.0 < float(glyph["x"]) < 950.0
                and 150.0 < float(glyph["y"]) < 650.0
            ]
            glyph_start = len(console)
            if glyphs:
                glyph = glyphs[-1]
                page.mouse.click(float(glyph["x"]), float(glyph["y"]))
            else:
                page.keyboard.press("g")
            _wait_for(
                console,
                page,
                lambda text: "multiscale_scope" in "\n".join(console[glyph_start:]),
            )
            _click_lens(page, console, "agent")
            page.wait_for_timeout(300)
            _click(page, console, "multiscale_details")
            receipt_row: dict[str, str] | None = None
            receipt: dict[str, int] | None = None
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline and receipt_row is None:
                event_rows = [
                    row
                    for row in _visible_rows(console)
                    if row["kind"] == "event"
                ]
                for row in reversed(event_rows):
                    tick = int(row["tick"])
                    sequence = int(row["sequence"])
                    if tick >= terminal:
                        continue
                    if any(
                        int(other["tick"]) == tick and int(other["sequence"]) > sequence
                        for other in journal
                    ):
                        receipt_row = row
                        receipt = {"tick": tick, "sequence": sequence}
                        break
                if receipt_row is None:
                    earlier = [
                        row for row in event_rows if int(row["tick"]) < terminal
                    ]
                    if earlier:
                        receipt_row = earlier[-1]
                        receipt = {
                            "tick": int(earlier[-1]["tick"]),
                            "sequence": int(earlier[-1]["sequence"]),
                        }
                if receipt_row is None:
                    page.wait_for_timeout(10)
            if receipt_row is None or receipt is None:
                pytest.fail(
                    "multiscale prerequisite receipt row is missing "
                    + redact_secrets("\n".join(console[-200:]))
                )
            prefix_state = httpx.get(
                f"{base}/v1/simulations/{run_id}/observer/state",
                params={
                    "tick": receipt["tick"],
                    "through_sequence": receipt["sequence"],
                    "layout_id": "regional-migration-ay-v1",
                },
                headers={"x-palimpsest-token": stack.inspection_token},
                timeout=60.0,
            )
            assert prefix_state.status_code == 200
            prefix_world_tick = int(prefix_state.json()["world"]["tick"])
            assert prefix_world_tick in {
                receipt["tick"],
                receipt["tick"] + 1,
            }, f"prefix_tick={prefix_world_tick} receipt_tick={receipt['tick']}"
            _click(page, console, "multiscale_research")
            page.wait_for_timeout(500)
            rows_before_seek = len(_row_markers(console))
            visible_receipt = next(
                (
                    row
                    for row in reversed(_visible_rows(console))
                    if row["id"] == receipt_row["id"]
                ),
                receipt_row,
            )
            _click_row(page, visible_receipt)
            _wait_for(
                console,
                page,
                lambda text: (
                    f"seek_started tick={int(receipt['tick'])} "
                    f"sequence={int(receipt['sequence'])}" in text
                ),
            )
            _wait_for(
                console,
                page,
                lambda text: "multiscale_evidence_cleared scope=prefix" in text,
            )
            deadline = time.monotonic() + 10.0
            prefix_rows: list[dict[str, str]] = []
            while time.monotonic() < deadline:
                prefix_rows = _row_markers(console)[rows_before_seek:]
                if any(
                    int(row["tick"]) == int(receipt["tick"])
                    and int(row["sequence"]) == int(receipt["sequence"])
                    for row in prefix_rows
                ):
                    break
                page.wait_for_timeout(10)
            assert any(
                int(row["tick"]) == int(receipt["tick"])
                and int(row["sequence"]) == int(receipt["sequence"])
                for row in prefix_rows
            ), "prefix receipt did not reload"
            assert not any(
                int(row["tick"]) == int(receipt["tick"])
                and int(row["sequence"]) > int(receipt["sequence"])
                for row in prefix_rows
            ), "later same-tick event survived the prefix seek"
            assert not any(
                row["kind"] in {"trade", "organization", "run", "claim"}
                for row in prefix_rows
            ), "prefix scope retained optional evidence rows"
            state_requests = sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            )
            for lens in ("agent", "location", "settlement", "region", "world"):
                marker = _click_lens(page, console, lens)
                assert marker["lens"] == lens
            lens_before_zoom = len(_lens_markers(console))
            _click(page, console, "zoom_in")
            page.wait_for_timeout(350)
            assert len(_lens_markers(console)) == lens_before_zoom, (
                "optical zoom changed the lens"
            )
            _ensure_lens(page, console, "world")
            page.wait_for_timeout(300)
            for warm in ("Alt+2", "Alt+5"):
                warm_start = len(console)
                page.keyboard.press(warm)
                _wait_for(
                    console,
                    page,
                    lambda text, start=warm_start: "camera settled"
                    in "\n".join(console[start:]),
                )
                page.wait_for_timeout(100)
            settle_start = len(console)
            page.keyboard.press("Escape")
            page.keyboard.press("Alt+2")
            _wait_for(
                console,
                page,
                lambda text: "reason=transition_done elapsed_ms="
                in "\n".join(console[settle_start:]),
            )
            settle_ms = _camera_elapsed(console, "transition_done", settle_start)
            assert settle_ms is not None and settle_ms <= 500.0, (
                f"camera_settle_ms={settle_ms}"
            )
            _LOGGER.info(
                "[observer.browser] camera_settle elapsed_ms=%s", settle_ms
            )
            assert state_requests == sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            ), "lens switching must not request a new frame"
            assert all(item["method"] == "GET" for item in requests)
            assert all(
                str(item["path"]).startswith(f"/v1/simulations/{run_id}/")
                or str(item["path"]) == "/version"
                for item in requests
            ), [item["path"] for item in requests]
            assert all(
                stack.debug_token != item["token"]
                for item in requests
                if "/observer/events" in str(item["path"])
            )

            for index in range(4):
                _press_lens(
                    page, console, "world" if index % 2 == 0 else "location"
                )
                page.wait_for_timeout(300)
            page.wait_for_timeout(200)
            timings: list[float] = []
            for index in range(20):
                lens = "world" if index % 2 == 0 else "location"
                started = time.monotonic()
                marker = _press_lens(page, console, lens)
                elapsed = marker.get("elapsed_ms")
                timings.append(
                    float(elapsed)
                    if elapsed
                    else (time.monotonic() - started) * 1000.0
                )
                settle_before = len(console)
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline:
                    tail = "\n".join(console[settle_before:])
                    if "camera settled" in tail or "camera interrupted" in tail:
                        break
                    page.wait_for_timeout(10)
            p95 = sorted(timings)[18]
            assert p95 <= 250.0, f"p95_ms={p95:.1f} timings={timings}"
            _LOGGER.info(
                "[observer.browser] multiscale_transition samples=%s "
                "p95_ms=%.1f max_ms=%.1f",
                len(timings),
                p95,
                max(timings),
            )
            for index in range(50):
                lens = "region" if index % 2 == 0 else "world"
                _click_lens(page, console, lens)
            _wait_for(
                console,
                page,
                lambda text: "lens_rendered" in text and "lens=world" in text,
            )

            delayed_start = len(console)

            def _delay(route: Any) -> None:
                time.sleep(0.2)
                route.continue_()

            page.route("**/observer/events*", _delay)
            try:
                for _index in range(8):
                    _click_lens(page, console, "agent")
                    _click_lens(page, console, "world")
                page.wait_for_timeout(1500)
            finally:
                page.unroute("**/observer/events*", _delay)
            inflight = [
                line
                for line in console[delayed_start:]
                if "multiscale_inflight" in line
            ]
            for line in inflight:
                assert "count=1" in line or "count=0" in line
                pending = re.search(r"pending=(\d+)", line)
                if pending is not None:
                    assert int(pending.group(1)) <= 1, line
            assert "camera settled" in "\n".join(
                console
            ) or "camera interrupted" in "\n".join(console)
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-300:])))

    assert _lens_markers(console)


def test_multiscale_browser_capture_off(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    stack = published_civilization_capture_off
    docker_cli()
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    console: list[str] = []
    requests: list[dict[str, object]] = []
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
                            "token": request.headers.get("x-palimpsest-token", ""),
                        }
                    )
                    if "/v1/" in request.url
                    else None
                ),
            )
            page.goto(
                f"{stack.base_url}/?run_id={expectation.run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "lens_rendered" in text)
            _click(page, console, "pause")
            page.wait_for_timeout(500)
            state_requests = sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            )
            for lens in ("agent", "location", "settlement", "region", "world"):
                _click_lens(page, console, lens)
            assert state_requests == sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            ), "capture-off lens switching must not request a new frame"
            assert all(item["method"] == "GET" for item in requests)
            assert all(stack.debug_token != item["token"] for item in requests)
            assert all("token=" not in str(item["path"]) for item in requests)
            storage = page.evaluate(
                "() => [Object.keys(window.localStorage),"
                " Object.keys(window.sessionStorage)].flat()"
                ".filter((key) => /token|credential/i.test(key))"
            )
            assert storage == []
            assert not any(
                "events" in str(item["path"]) and "disease" in str(item["path"])
                for item in requests
            )

            _authenticate(page, console, stack, debug=True)
            _click(page, console, "multiscale_details")
            _click(page, console, "multiscale_research")
            page.wait_for_timeout(600)
            rows_before_revoke = len(_row_markers(console))
            _click(page, console, "multiscale_details")
            _click(page, console, "credentials_forget")
            _authenticate(page, console, stack, debug=False)
            page.wait_for_timeout(600)
            revoke_requests = len(requests)
            _ensure_lens(page, console, "world")
            page.wait_for_timeout(300)
            assert all(
                stack.debug_token != item["token"]
                for item in requests[revoke_requests:]
            ), "debug credential survived revocation"
            revoked_rows = _row_markers(console)[rows_before_revoke:]
            assert not any(
                row["kind"] in {"trade", "organization", "run", "claim"}
                for row in revoked_rows
            ), "optional evidence rows survived debug revocation"
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-300:])))


def _set_history_tick(page: Any, console: list[str], tick: int) -> None:
    rect = _controls(console).get("history_tick")
    if rect is None:
        pytest.fail("control missing id=history_tick")
    page.mouse.click(rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.type(str(tick))
    page.keyboard.press("Enter")


def _wait_history_ready(console: list[str], page: Any) -> None:
    _wait_for(
        console,
        page,
        lambda text: "history_seek_state" in text and "status=ready" in text,
    )


def test_history_map_browser_real_replay(
    published_civilization_stack: GenerationalStack,
) -> None:
    stack = published_civilization_stack
    docker_cli()
    sync_playwright = playwright_api()
    base = stack.base_url
    _expect_asset(f"{base}/", "text/html")
    _expect_asset(f"{base}/index.js", "text/javascript")
    _expect_asset(f"{base}/index.wasm", "application/wasm", minimum=4096)
    _expect_asset(f"{base}/index.pck", "application/octet-stream")
    version = httpx.get(f"{base}/version", timeout=10.0).json()
    assert version["export_engine"] == "4.7.2-stable"
    manifest = json.loads(seed_civilization(stack))
    run_id = str(manifest["run_id"])
    head = int(version.get("observer_head_tick", 256))
    state = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/state",
        params={"tick": head, "layout_id": "regional-migration-ay-v1"},
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=60.0,
    )
    assert state.status_code == 200
    head = int(state.json()["world"]["tick"])
    controls: list[str] = []
    requests: list[dict[str, object]] = []
    url = f"{base}/?run_id={run_id}&layout_id=regional-migration-ay-v1&tick={head}"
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
            page.on("console", lambda message: controls.append(message.text))
            page.on(
                "request",
                lambda request: requests.append(
                    {"method": request.method, "path": urlsplit(request.url).path}
                )
                if "/v1/" in request.url
                else None,
            )
            page.goto(url, wait_until="domcontentloaded")
            _authenticate(page, controls, stack)
            _wait_for(controls, page, lambda text: "map_built" in text)
            _click(page, controls, "history_mode")
            _wait_history_ready(controls, page)

            targets = sorted({1, max(1, head // 2), head, max(1, head - 1)})
            for tick in targets:
                start = len(controls)
                _set_history_tick(page, controls, tick)
                _click(page, controls, "history_seek_tick")
                _wait_for(
                    controls,
                    page,
                    lambda text: "history_render tick=" in text,
                )
                _wait_history_ready(controls, page)
                assert any(
                    f"history_render tick={tick} " in line for line in controls[start:]
                ), f"history render missing tick={tick}"

            backward = max(0, head // 2)
            start = len(controls)
            _set_history_tick(page, controls, backward)
            _click(page, controls, "history_seek_tick")
            _wait_history_ready(controls, page)
            _set_history_tick(page, controls, head)
            _click(page, controls, "history_seek_tick")
            _wait_history_ready(controls, page)
            _set_history_tick(page, controls, backward)
            _click(page, controls, "history_seek_tick")
            _wait_history_ready(controls, page)
            assert any(
                f"history_render tick={backward} " in line for line in controls[start:]
            )
            assert all(item["method"] == "GET" for item in requests)
            _click(page, controls, "history_mode")
            browser.close()
    finally:
        assert all(
            "x-palimpsest-token=" not in str(item.get("path", ""))
            for item in requests
        )


def test_history_map_browser_capture_off(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    stack = published_civilization_capture_off
    docker_cli()
    sync_playwright = playwright_api()
    base = stack.base_url
    expectation = start_generational(
        base,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    run_id = expectation.run_id
    console: list[str] = []
    requests: list[dict[str, object]] = []
    url = f"{base}/?run_id={run_id}"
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
                lambda request: requests.append(
                    {"method": request.method, "path": urlsplit(request.url).path}
                )
                if "/v1/" in request.url
                else None,
            )
            page.goto(url, wait_until="domcontentloaded")
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
            _click(page, console, "history_mode")
            _wait_history_ready(console, page)
            debug_paths = [
                item
                for item in requests
                if "representations/ANALYTICAL" in str(item["path"])
            ]
            assert debug_paths == [], "debug lanes must not be requested without debug"
            assert all(item["method"] == "GET" for item in requests)
            _click(page, console, "history_mode")
            browser.close()
    finally:
        assert not any("analy" in str(item.get("path", "")) for item in requests)
