"""Published-image acceptance for the V4-61 institution explorer.

These lanes are opt-in. They skip with an explicit prerequisite when the API
image, Docker, Playwright, or the Godot instrumented build is absent. A skipped
lane is never reported as a passing acceptance result.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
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

pytestmark = pytest.mark.compose

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "tests" / "compose" / "seed_observer_institutions_evidence.py"
_DSN = "postgresql+asyncpg://palimpsest:palimpsest@db:5432/palimpsest_test"


def _seed_institutions(
    stack: GenerationalStack, *, run_id: str, boundary: int
) -> dict[str, Any]:
    assert stack.institutions_root is not None
    docker = docker_cli()
    args = [
        docker,
        "run",
        "--rm",
        "--network",
        f"{stack.project}_default",
        "-e",
        f"PALIMPSEST_DATABASE_URL={_DSN}",
        "-e",
        "PALIMPSEST_ENVIRONMENT=production",
        "-v",
        f"{stack.institutions_root}:/institutions",
        "-v",
        f"{SEED}:/acceptance/seed_institutions.py:ro",
        "--entrypoint",
        "/app/.venv/bin/python",
        stack.image,
        "/acceptance/seed_institutions.py",
        "--root",
        "/institutions",
        "--run-id",
        run_id,
        "--boundary",
        str(boundary),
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
        stripped = line.strip()
        if stripped.startswith("{"):
            return cast(dict[str, Any], json.loads(stripped))
    pytest.fail(redact_secrets(completed.stdout + completed.stderr))


def _headers(token: str) -> dict[str, str]:
    return {"x-palimpsest-token": token}


def _page(
    stack: GenerationalStack,
    run_id: str,
    family: str,
    *,
    boundary: int,
    organization_id: str | None = None,
    revision: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    token: str | None = None,
) -> httpx.Response:
    params: dict[str, str | int] = {"family": family}
    if family != "boundaries":
        params["boundary"] = boundary
    if organization_id is not None:
        params["organization_id"] = organization_id
    if revision is not None:
        params["revision"] = revision
    if limit is not None:
        params["limit"] = limit
    if cursor is not None:
        params["cursor"] = cursor
    return httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/institutions",
        params=params,
        headers=_headers(token or stack.debug_token),
        timeout=30.0,
    )


def _assert_no_payload_leak(
    payload: dict[str, Any], stack: GenerationalStack
) -> None:
    text = json.dumps(payload, sort_keys=True).lower()
    for forbidden in (
        "utterance",
        "speech",
        "terms_text",
        "embedding",
        "password",
        "secret",
    ):
        assert forbidden not in text, forbidden
    for credential in (
        stack.control_token,
        stack.inspection_token,
        stack.debug_token,
    ):
        assert credential.lower() not in text


def test_v461_retained_institutions_evidence(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """Serve authored rows through the production composer and real API."""

    stack = published_civilization_capture_off
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    seed = _seed_institutions(
        stack,
        run_id=expectation.run_id,
        boundary=expectation.boundary_tick,
    )
    run_id = seed["run_id"]
    boundary = int(seed["boundary"])
    organization = seed["organization_id"]
    related = seed["related_organization_id"]

    version = httpx.get(f"{stack.base_url}/version", timeout=10.0).json()
    assert version["observer_institutions_protocol"] == "observer-institutions-v1"

    boundaries = _page(stack, run_id, "boundaries", boundary=boundary)
    assert boundaries.status_code == 200, boundaries.json()
    assert boundaries.headers["cache-control"] == "no-store"
    assert any(
        int(row["data"]["boundary"]) == boundary
        for row in boundaries.json()["rows"]
    )

    organizations = _page(stack, run_id, "organizations", boundary=boundary)
    assert organizations.status_code == 200, organizations.json()
    org_page = organizations.json()
    revision = org_page["revision"]
    assert any(row["id"] == organization for row in org_page["rows"])
    assert any(row["id"] == related for row in org_page["rows"])

    membership = _page(
        stack,
        run_id,
        "membership",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
        limit=1,
    )
    assert membership.status_code == 200, membership.json()
    membership_page = membership.json()
    assert membership_page["availability"] == "complete"
    assert membership_page["next_cursor"] is not None
    follow = _page(
        stack,
        run_id,
        "membership",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
        limit=1,
        cursor=membership_page["next_cursor"],
    )
    assert follow.status_code == 200, follow.json()
    first_ids = {row["id"] for row in membership_page["rows"]}
    assert first_ids.isdisjoint({row["id"] for row in follow.json()["rows"]})
    statuses = {
        row["data"]["status"]
        for row in [*membership_page["rows"], *follow.json()["rows"]]
    }
    assert {"explicit", "disputed"} <= statuses

    unrelated = _page(
        stack,
        run_id,
        "membership",
        boundary=boundary,
        organization_id=related,
        revision=revision,
    )
    assert unrelated.status_code == 200, unrelated.json()
    assert unrelated.json()["rows"] == []

    roles = _page(
        stack,
        run_id,
        "roles",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert roles.status_code == 200, roles.json()
    assert len(roles.json()["rows"]) >= 2, "two role holders are required"

    resources = _page(
        stack,
        run_id,
        "resources",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert resources.status_code == 200, resources.json()
    assert resources.json()["rows"]

    procedures = _page(
        stack,
        run_id,
        "procedures",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert procedures.status_code == 200, procedures.json()
    assert procedures.json()["rows"]

    decisions = _page(
        stack,
        run_id,
        "decisions",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert decisions.status_code == 200, decisions.json()
    assert decisions.json()["rows"]
    role_rows = roles.json()["rows"]
    assert {row["data"]["role_ref"] for row in role_rows} == {"office-keeper"}
    assert {row["data"]["occupant_token"] for row in role_rows} >= {
        "agent-b",
        "agent-c",
    }

    for family, expected_kind in (
        ("resources", "resource"),
        ("procedures", "procedure"),
        ("decisions", "decision"),
    ):
        page = _page(
            stack,
            run_id,
            family,
            boundary=boundary,
            organization_id=organization,
            revision=revision,
        )
        assert page.status_code == 200, page.json()
        assert any(row["kind"] == expected_kind for row in page.json()["rows"])

    lineage = _page(
        stack,
        run_id,
        "lineage",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert lineage.status_code == 200, lineage.json()
    transitions = {
        row["data"]["transition_kind"] for row in lineage.json()["rows"]
    }
    assert {"split", "merge"} <= transitions
    assert seed["transition_id"] in {
        row["data"]["transition_id"] for row in lineage.json()["rows"]
    }
    assert {"split", "merge"} <= {
        row["data"].get("transition_kind") for row in lineage.json()["rows"]
    }

    disputes = _page(
        stack,
        run_id,
        "disputes_rules",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert disputes.status_code == 200, disputes.json()
    cases = [
        row
        for row in disputes.json()["rows"]
        if row["data"].get("record_kind") == "case"
    ]
    assert any(row["id"] == seed["case_row_id"] for row in cases)
    assert {"current", "not_current"} <= {
        row["data"].get("currentness") for row in cases
    }
    assert {"open", "apparently_resolved"} <= {
        row["data"].get("status") for row in cases
    }

    agreements = _page(
        stack,
        run_id,
        "agreements",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert agreements.status_code == 200, agreements.json()
    assert any(
        row["id"] == seed["agreement_row_id"]
        for row in agreements.json()["rows"]
    )

    timeline = _page(
        stack,
        run_id,
        "timeline",
        boundary=boundary,
        organization_id=organization,
        revision=revision,
    )
    assert timeline.status_code == 200, timeline.json()
    assert timeline.json()["rows"]
    assert all(
        row["display_tick"] is not None for row in timeline.json()["rows"]
    )

    for response in (
        boundaries,
        organizations,
        membership,
        roles,
        resources,
        procedures,
        decisions,
        lineage,
        disputes,
        agreements,
        timeline,
    ):
        assert response.headers["cache-control"] == "no-store"
        _assert_no_payload_leak(response.json(), stack)

    missing_revision = _page(
        stack,
        run_id,
        "membership",
        boundary=boundary,
        organization_id=organization,
    )
    assert missing_revision.status_code == 400, missing_revision.json()
    assert missing_revision.headers["cache-control"] == "no-store"

    wrong_revision = _page(
        stack,
        run_id,
        "membership",
        boundary=boundary,
        organization_id=organization,
        revision="0" * 64,
    )
    assert wrong_revision.status_code == 409, wrong_revision.json()
    assert wrong_revision.headers["cache-control"] == "no-store"

    occurrence = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/institutions/"
        f"{organization}/occurrences/{seed['case_row_id']}",
        params={"boundary": boundary, "revision": revision},
        headers=_headers(stack.debug_token),
        timeout=30.0,
    )
    assert occurrence.status_code == 200, occurrence.json()
    assert occurrence.json()["availability"] == "unavailable"


def _controls(console: list[str]) -> dict[str, tuple[float, float, float, float]]:
    found: dict[str, tuple[float, float, float, float]] = {}
    for line in console:
        if "control id=" not in line:
            continue
        values: dict[str, str] = {}
        for token in line.split():
            if "=" not in token:
                continue
            key, value = token.split("=", 1)
            values[key] = value
        if "id" not in values:
            continue
        try:
            found[values["id"]] = (
                float(values["x"]),
                float(values["y"]),
                float(values["w"]),
                float(values["h"]),
            )
        except (KeyError, ValueError):
            continue
    return found


def _click(page: Any, console: list[str], control_id: str) -> None:
    rect = _controls(console).get(control_id)
    if rect is None:
        pytest.fail(f"control missing id={control_id}")
    page.mouse.click(
        min(rect[0] + rect[2] / 2.0, 1270.0), rect[1] + rect[3] / 2.0
    )


def _paste(page: Any, value: str) -> None:
    for _ in range(2):
        page.evaluate("text => navigator.clipboard.writeText(text)", value)
        page.keyboard.press("Control+A")
        page.keyboard.press("Control+V")
        page.wait_for_timeout(150)


def _state_metric(line: str, name: str) -> int:
    for token in line.split():
        if token.startswith(f"{name}="):
            try:
                return int(token.split("=", 1)[1])
            except ValueError:
                return 0
    return 0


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
    pytest.fail(redact_secrets("\n".join(console[-5000:])))


def _authenticate(
    page: Any,
    console: list[str],
    stack: GenerationalStack,
    *,
    debug: bool,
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


def test_v461_browser_institutions_selection(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """Open the real Godot canvas and require a rendered institution selection."""

    stack = published_civilization_capture_off
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    seed = _seed_institutions(
        stack,
        run_id=expectation.run_id,
        boundary=max(1, expectation.boundary_tick - 1),
    )
    console: list[str] = []
    requests: list[dict[str, str]] = []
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
            assert not any(
                "/observer/institutions" in item["path"] for item in requests
            ), "the closed panel must not request evidence"
            if "control id=institutions_toggle" not in "\n".join(console):
                pytest.skip(
                    "Godot institutions acceptance controls are not exposed by "
                    "this Web build; the browser interaction lane is unexecuted"
                )
            page.keyboard.press("I")
            _wait_for(
                console,
                page,
                lambda text: any(
                    "institutions_state" in line
                    and _state_metric(line, "rows") >= 1
                    and _state_metric(line, "lanes") >= 1
                    for line in text.splitlines()
                ),
            )
            # Tab hit-targets are logged via call_deferred after the first paint.
            _wait_for(
                console,
                page,
                lambda text: "control id=institutions_tab_0" in text,
            )
            for index in range(9):
                _click(page, console, f"institutions_tab_{index}")
                page.wait_for_timeout(100)
            page.wait_for_timeout(300)
            opened = [
                item
                for item in requests
                if item["path"].endswith("/observer/institutions")
            ]
            families = {
                parse_qs(item["query"]).get("family", [""])[0]
                for item in opened
            }
            assert {
                "boundaries",
                "organizations",
                "membership",
                "roles",
                "resources",
                "procedures",
                "decisions",
                "lineage",
                "disputes_rules",
                "agreements",
                "timeline",
            } <= families, families

            assert not any(
                "through_sequence" in item["query"]
                for item in requests
                if "/observer/state" in item["path"]
            ), "opening and browsing must not seek"
            browser.close()
    except Exception:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))


def test_v461_browser_institutions_restricted(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """An inspection-only client sends no institution request and keeps playback."""

    stack = published_civilization_capture_off
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    _seed_institutions(
        stack,
        run_id=expectation.run_id,
        boundary=max(1, expectation.boundary_tick - 1),
    )
    restricted = _page(
        stack,
        expectation.run_id,
        "organizations",
        boundary=expectation.boundary_tick,
        token=stack.inspection_token,
    )
    assert restricted.status_code in {401, 403}, restricted.json()

    console: list[str] = []
    requests: list[str] = []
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
                lambda request: requests.append(request.url)
                if "/v1/" in request.url
                else None,
            )
            page.goto(
                f"{stack.base_url}/?run_id={expectation.run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            page.keyboard.press("I")
            _wait_for(
                console,
                page,
                lambda text: "institutions_restricted" in text,
                timeout=30.0,
            )
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline and not any(
                urlsplit(url).path.endswith("/observer/state")
                for url in requests
            ):
                page.wait_for_timeout(100)
            assert not any(
                "/observer/institutions" in urlsplit(url).path
                for url in requests
            ), "restricted client must not request institutions"
            assert any(
                urlsplit(url).path.endswith("/observer/state")
                for url in requests
            ), "ordinary inspection must stay available"
            for url in requests:
                parts = urlsplit(url)
                assert stack.debug_token not in url
                assert stack.inspection_token not in url
                assert "token=" not in parts.query.lower()
            if "institutions_restricted" not in "\n".join(console):
                pytest.skip(
                    "Godot institutions restricted-state hook is not exposed by "
                    "this Web build; the restricted interaction lane is unexecuted"
                )
            browser.close()
    except Exception:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))
