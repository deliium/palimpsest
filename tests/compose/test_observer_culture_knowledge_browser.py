"""Published-image acceptance for the V4-62 culture workspace."""

from __future__ import annotations

import json
import subprocess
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
from tests.compose.start_generational import start_generational
from tests.compose.test_observer_institutions_browser import (
    _authenticate,
    _click,
    _wait_for,
)

pytestmark = pytest.mark.compose
ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "tests" / "compose" / "seed_observer_culture_knowledge.py"
_DSN = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"


def _seed(stack: GenerationalStack, run_id: str) -> dict[str, Any]:
    assert stack.culture_knowledge_root is not None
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
        f"{stack.culture_knowledge_root}:/culture-knowledge",
        "-v",
        f"{ROOT / 'tests'}:/app/tests:ro",
        "-e",
        "PYTHONPATH=/app",
        "-v",
        f"{SEED}:/acceptance/seed_culture.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/seed_culture.py",
        "--root",
        "/culture-knowledge",
        "--run-id",
        run_id,
        "--database-url",
        _DSN,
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


def _page(
    stack: GenerationalStack,
    run_id: str,
    *,
    family: str,
    section: str,
    view: str = "researcher",
    owner_id: str | None = None,
    boundary: int | None = None,
    trait_id: str | None = None,
    revision: str | None = None,
) -> httpx.Response:
    params: dict[str, str | int] = {
        "family": family,
        "section": section,
        "view": view,
    }
    if owner_id is not None:
        params["owner_id"] = owner_id
    if boundary is not None:
        params["boundary"] = boundary
    if trait_id is not None:
        params["trait_id"] = trait_id
    if revision is not None:
        params["revision"] = revision
    token = stack.inspection_token if view == "objective" else stack.debug_token
    return httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/culture-knowledge",
        params=params,
        headers={"x-palimpsest-token": token},
        timeout=30.0,
    )


def test_v462_browser_culture_knowledge(
    published_culture_knowledge_stack: GenerationalStack,
) -> None:
    stack = published_culture_knowledge_stack
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    seed = _seed(stack, expectation.run_id)
    version = httpx.get(f"{stack.base_url}/version", timeout=30.0).json()
    assert (
        version.get("observer_culture_knowledge_protocol")
        == "observer-culture-knowledge-v1"
    ), version
    boundary = int(seed["boundary"])
    families = [
        "technology_diffusion",
        "scientific_models",
        "cultural_narratives",
        "vocabulary",
        "ideology_like_clusters",
        "religion_like_clusters",
        "institutional_norms",
    ]
    for family in families:
        page = _page(
            stack,
            str(seed["run_id"]),
            family=family,
            section="boundaries",
        )
        assert page.status_code == 200, page.json()
        assert page.json()["coverage"] in {"complete", "partial", "unavailable"}
        traits = _page(
            stack,
            str(seed["run_id"]),
            family=family,
            section="traits",
            boundary=boundary,
        )
        assert traits.status_code == 200, traits.json()
        assert traits.json()["rows"], (family, traits.json())
        if family in {"ideology_like_clusters", "religion_like_clusters"}:
            assert all(
                row["evidence_class"] == "ANALYTICAL"
                for row in traits.json()["rows"]
            ), family
    objective = _page(
        stack,
        str(seed["run_id"]),
        family="technology_diffusion",
        section="traits",
        view="objective",
        boundary=boundary,
    )
    assert objective.status_code == 200, objective.json()
    assert all(
        row["evidence_class"] == "OBJECTIVE" for row in objective.json()["rows"]
    )
    limit = _page(
        stack,
        str(seed["run_id"]),
        family="scientific_models",
        section="traits",
        view="objective",
        boundary=boundary,
    )
    assert limit.status_code == 200, limit.json()
    assert limit.json()["coverage"] == "unavailable"
    assert limit.json()["reason"] == "researcher_only"
    assert limit.json()["rows"] == []
    state = httpx.get(
        f"{stack.base_url}/v1/simulations/{seed['run_id']}/observer/state",
        headers={"x-palimpsest-token": stack.inspection_token},
        timeout=30.0,
    )
    assert state.status_code == 200, state.text + "\n" + stack_api_logs(stack)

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
        page.goto(
            f"{stack.base_url}/?run_id={seed['run_id']}",
            wait_until="domcontentloaded",
        )
        _authenticate(page, console, stack, debug=True)
        _wait_for(console, page, lambda text: "map_built" in text)
        _wait_for(console, page, lambda text: "version_loaded" in text)
        if "control id=culture_toggle" in "\n".join(console):
            _click(page, console, "culture_toggle")
        page.wait_for_timeout(300)
        page.keyboard.press("K")
        try:
            _wait_for(
                console,
                page,
                lambda text: "[observer.culture_knowledge] state" in text,
                timeout=15.0,
            )
        except BaseException:
            text = "\n".join(console)
            culture = [
                line for line in text.splitlines() if "culture_knowledge" in line
            ]
            culture_requests = [
                item
                for item in requests
                if item["path"].endswith("/observer/culture-knowledge")
            ]
            pytest.fail(
                "culture browser state missing; lines="
                + repr(culture[-8:])
                + " requests="
                + repr(culture_requests[-3:])
            )
        opened = [
            item
            for item in requests
            if item["path"].endswith("/observer/culture-knowledge")
        ]
        assert opened
        assert {
            parse_qs(item["query"]).get("family", [""])[0] for item in opened
        } <= set(families)

        _wait_for(
            console,
            page,
            lambda text: "state section=traits" in text,
            timeout=30.0,
        )
        page.keyboard.press("T")
        _wait_for(
            console,
            page,
            lambda text: "culture_trait_selected" in text
            and "culture_distribution coverage=" in text,
            timeout=30.0,
        )
        page.keyboard.press("P")
        _wait_for(
            console,
            page,
            lambda text: "culture_play_started" in text,
            timeout=30.0,
        )
        _wait_for(
            console,
            page,
            lambda text: "culture_play_accepted" in text,
            timeout=60.0,
        )
        page.keyboard.press("P")
        mark = len(console)
        page.keyboard.press("T")
        _wait_for(
            console,
            page,
            lambda text: "culture_trait_selected" in "\n".join(console[mark:])
            and "culture_distribution coverage=" in "\n".join(console[mark:]),
            timeout=30.0,
        )
        mark = len(console)
        page.keyboard.press("L")
        _wait_for(
            console,
            page,
            lambda text: "culture_lineage" in "\n".join(console[mark:]),
            timeout=30.0,
        )

        _click(page, console, "history_mode")
        _wait_for(
            console,
            page,
            lambda text: "history_exited" in text,
            timeout=30.0,
        )
        browser.close()


def test_v462_browser_culture_knowledge_restricted(
    published_culture_knowledge_stack: GenerationalStack,
) -> None:
    stack = published_culture_knowledge_stack
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    sync_playwright = playwright_api()
    console: list[str] = []
    requests: list[str] = []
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
                requests.append(urlsplit(request.url).path)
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
        page.keyboard.press("K")
        page.wait_for_timeout(1500)
        assert not any(
            path.endswith("/observer/culture-knowledge") for path in requests
        )
        browser.close()
