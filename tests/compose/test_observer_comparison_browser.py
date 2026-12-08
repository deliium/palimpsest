"""Published-image acceptance for the V4-63 comparison workspace."""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from infrastructure.settings import redact_secrets
from tests.compose.conftest import (
    GenerationalStack,
    docker_cli,
    playwright_api,
    stack_api_logs,
)
from tests.compose.test_observer_institutions_browser import (
    _authenticate,
    _controls,
    _wait_for,
)

pytestmark = pytest.mark.compose
ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "tests" / "compose" / "seed_observer_comparison.py"
_DSN = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"


def _seed(
    stack: GenerationalStack, run_id: str, *, max_ticks: int = 64
) -> dict[str, Any]:
    assert stack.comparison_root is not None
    args = [
        docker_cli(),
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={_DSN}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.comparison_root}:/comparison",
        "-v",
        f"{ROOT / 'tests'}:/app/tests:ro",
        "-e",
        "PYTHONPATH=/app",
        "-v",
        f"{SEED}:/acceptance/seed_comparison.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/seed_comparison.py",
        "--root",
        "/comparison",
        "--run-id",
        run_id,
        "--database-url",
        _DSN,
        "--max-ticks",
        str(max_ticks),
    ]
    completed = subprocess.run(
        args,
        cwd=str(ROOT),
        env=stack.env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        pytest.fail(
            redact_secrets(
                completed.stdout
                + completed.stderr
                + "\n--- API ---\n"
                + stack_api_logs(stack)
            )
        )
    for line in reversed(completed.stdout.splitlines()):
        if line.strip().startswith("{"):
            return cast(dict[str, Any], json.loads(line.strip()))
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))


def _series(
    stack: GenerationalStack,
    run_id: str,
    *,
    view: str,
    revision: str,
    scope: str,
    family: str,
    indicator: str,
    start: int = 0,
    end: int = 128,
) -> httpx.Response:
    params: dict[str, str | int] = {
        "view": view,
        "revision": revision,
        "scope": scope,
        "family": family,
        "indicator": indicator,
        "start": start,
        "end": end,
    }
    token = stack.inspection_token if view == "objective" else stack.debug_token
    return httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/comparison",
        params=params,
        headers={"x-palimpsest-token": token},
        timeout=60.0,
    )


def _catalogue(
    stack: GenerationalStack, run_id: str, *, view: str = "researcher"
) -> dict[str, Any]:
    token = stack.inspection_token if view == "objective" else stack.debug_token
    response = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/comparison",
        params={"view": view},
        headers={"x-palimpsest-token": token},
        timeout=30.0,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert isinstance(payload, dict)
    return cast(dict[str, Any], payload)


def test_v463_browser_comparison(
    published_generational_stack: GenerationalStack,
) -> None:
    stack = published_generational_stack
    seed_a = _seed(stack, f"cmp-a-{uuid.uuid4().hex[:12]}", max_ticks=64)
    seed_b = _seed(stack, f"cmp-b-{uuid.uuid4().hex[:12]}", max_ticks=96)
    version = httpx.get(f"{stack.base_url}/version", timeout=30.0).json()
    assert version.get("observer_comparison_protocol") == "observer-comparison.v1"
    manifest = httpx.get(
        f"{stack.base_url}/v1/simulations/{seed_a['run_id']}/observer/manifest",
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=30.0,
    )
    assert manifest.status_code == 200, manifest.text

    catalogue = httpx.get(
        f"{stack.base_url}/v1/simulations/{seed_a['run_id']}/observer/comparison",
        params={"view": "objective"},
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=30.0,
    )
    assert catalogue.status_code == 200, catalogue.text
    body = catalogue.json()
    assert body["revision"] == seed_a["objective_revision"]
    assert body["scopes"][0]["scope"] == f"run:{seed_a['run_id']}"
    assert "living_bodies" in {
        indicator["indicator_id"] for indicator in body["indicators"]
    }

    for seed in (seed_a, seed_b):
        population = _series(
            stack,
            str(seed["run_id"]),
            view="objective",
            revision=str(seed["objective_revision"]),
            scope=f"run:{seed['run_id']}",
            family="population",
            indicator="living_bodies",
        )
        assert population.status_code == 200, population.text
        rows = population.json()["rows"]
        assert rows and rows[0]["value"] == 5, rows
        assert population.headers["cache-control"] == "no-store"

    researcher = _series(
        stack,
        str(seed_a["run_id"]),
        view="researcher",
        revision=str(seed_a["researcher_revision"]),
        scope=f"run:{seed_a['run_id']}",
        family="institutions",
        indicator="owner_recognized_institution_concepts",
    )
    assert researcher.status_code == 200, researcher.text
    assert researcher.json()["coverage"] in {"complete", "partial", "unavailable"}

    catalogue_a = _catalogue(stack, str(seed_a["run_id"]))
    candidate_scopes = [
        str(scope["scope"])
        for scope in catalogue_a["scopes"]
        if scope.get("kind") == "candidate"
    ]

    sync_playwright = playwright_api()
    console: list[str] = []
    requests: list[dict[str, str]] = []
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
                        "path": urlsplit(request.url).path,
                        "query": urlsplit(request.url).query,
                    }
                )
                if "/v1/" in request.url
                else None
            ),
        )
        page.on(
            "response",
            lambda response: (
                console.append(
                    "HTTP_ERROR "
                    f"{response.status} "
                    f"{urlsplit(response.url).path}?"
                    f"{urlsplit(response.url).query}"
                )
                if response.status >= 400
                else None
            ),
        )
        page.goto(
            f"{stack.base_url}/?run_id={seed_a['run_id']}",
            wait_until="domcontentloaded",
        )
        _authenticate(page, console, stack, debug=True)
        try:
            _wait_for(console, page, lambda text: "map_built" in text)
        except BaseException:
            pytest.fail(
                redact_secrets(
                    "\n".join(console[-8000:])
                    + "\n--- API ---\n"
                    + stack_api_logs(stack)[-12000:]
                )
            )
        _wait_for(console, page, lambda text: "version_loaded" in text)
        page.wait_for_timeout(500)
        state_before = len(
            [item for item in requests if item["path"].endswith("/observer/state")]
        )
        page.keyboard.press("C")
        _wait_for(
            console,
            page,
            lambda text: "[observer.comparison] state" in text,
            timeout=30.0,
        )
        page.wait_for_timeout(300)
        comparison_requests = [
            item for item in requests if item["path"].endswith("/observer/comparison")
        ]
        assert comparison_requests
        assert any(
            parse_qs(item["query"]).get("view", [""])[0] == "researcher"
            for item in comparison_requests
        ), comparison_requests[-4:]
        state_requests = [
            item for item in requests if item["path"].endswith("/observer/state")
        ]
        assert len(state_requests) == state_before

        _wait_for(
            console, page, lambda text: "control id=comparison_run_b" in text
        )

        def settle() -> None:
            last = len(console)
            stable = time.monotonic()
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                page.wait_for_timeout(100)
                if len(console) != last:
                    last = len(console)
                    stable = time.monotonic()
                elif (time.monotonic() - stable) >= 0.4:
                    return

        def click_control(control_id: str) -> None:
            settle()
            rect = _controls(console)[control_id]
            page.mouse.click(
                rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
            )

        def set_text(control_id: str, value: str) -> None:
            settle()
            rect = _controls(console)[control_id]
            page.mouse.click(
                rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
            )
            page.keyboard.press("Control+A")
            page.keyboard.type(value)
            page.keyboard.press("Enter")
            page.keyboard.press("Tab")
            page.wait_for_timeout(100)

        def wait_request(predicate: Any, label: str) -> None:
            for _ in range(100):
                if any(
                    item["path"].endswith("/observer/comparison")
                    and predicate(parse_qs(item["query"]))
                    for item in requests
                ):
                    return
                page.wait_for_timeout(100)
            pytest.fail(
                f"no comparison request for {label}; recent={requests[-12:]}"
                "\n--- CONSOLE ---\n"
                + redact_secrets("\n".join(console[-400:]))
            )

        set_text("comparison_run_b", str(seed_b["run_id"]))
        set_text("comparison_scope_b", f"run:{seed_b['run_id']}")
        click_control("comparison_refresh")
        wait_request(
            lambda query: seed_b["run_id"] in str(query.get("scope", [""])[0]),
            "second run",
        )

        set_text("comparison_run_a", str(seed_a["run_id"]))
        set_text("comparison_run_b", str(seed_a["run_id"]))
        if len(candidate_scopes) >= 2:
            pair_scopes = {candidate_scopes[0], candidate_scopes[1]}
            set_text("comparison_scope_a", candidate_scopes[0])
            set_text("comparison_scope_b", candidate_scopes[1])
        else:
            pair_scopes = {f"run:{seed_a['run_id']}"}
            set_text("comparison_scope_a", f"run:{seed_a['run_id']}")
            set_text("comparison_scope_b", f"run:{seed_a['run_id']}")
        click_control("comparison_refresh")
        wait_request(
            lambda query: str(query.get("scope", [""])[0]) in pair_scopes,
            "same-run pair",
        )

        set_text("comparison_start_text", "0")
        set_text("comparison_end_text", "64")
        click_control("comparison_refresh")
        wait_request(
            lambda query: str(query.get("end", [""])[0]) == "64",
            "shared time bounds",
        )

        browser.close()
