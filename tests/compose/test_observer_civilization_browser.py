"""Published-image browser acceptance for civilization overlays/history."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
import pytest

from experiments.observer_diplomacy_conflict_publication import (
    publish_observer_diplomacy_conflict_evidence,
)
from experiments.reference_scenario import build_reference_scenario
from infrastructure.settings import redact_secrets
from persistence.borders_filesystem import create_borders_publisher
from persistence.competing_theories_filesystem import (
    FilesystemCompetingTheoriesStore,
)
from persistence.observer_diplomacy_conflict_filesystem import (
    create_observer_diplomacy_conflict_writer,
)
from persistence.organized_conflict_filesystem import (
    create_organized_conflict_publisher,
)
from persistence.science_diffusion_filesystem import (
    FilesystemScienceDiffusionStore,
)
from persistence.scientific_hypotheses_filesystem import (
    scientific_hypotheses_store_publisher,
)
from persistence.scientific_models_filesystem import (
    ScientificModelsStoreOptions,
    scientific_models_store_publisher,
)
from simulation.borders_codec import finalize_borders_snapshot
from simulation.borders_models import (
    BORDERS_SNAPSHOT_POLICY,
    BORDERS_SNAPSHOT_SCHEMA,
    BordersAgreementRow,
    BordersClaimRow,
    BordersSnapshot,
    BordersSummaryRow,
)
from simulation.competing_theories_codec import competing_theories_digest
from simulation.competing_theories_models import (
    CompetingTheoriesSnapshot,
    TheorySnapshotRow,
)
from simulation.disasters_config import DISASTERS_POLICY_ID, DisastersSpec
from simulation.disease_config import DISEASE_POLICY_ID, DiseaseMechanicsSpec
from simulation.ecological_resources_config import (
    ECOLOGICAL_RESOURCES_POLICY_ID,
    EcologicalResourceNodeSpec,
    EcologicalResourcesSpec,
)
from simulation.observer_diplomacy_conflict_evidence import (
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictLink,
    ObserverDiplomacyConflictOccurrence,
    ObserverDiplomacyConflictSourceAnchor,
)
from simulation.observer_evidence_anchor import (
    ObserverEvidenceAnchor,
    write_observer_evidence_anchor,
    write_observer_research_anchor,
)
from simulation.observer_research_modes import ObserverResearchFamily
from simulation.organized_conflict_codec import (
    finalize_organized_conflict_snapshot,
)
from simulation.organized_conflict_models import (
    ORGANIZED_CONFLICT_SNAPSHOT_POLICY,
    ORGANIZED_CONFLICT_SNAPSHOT_SCHEMA,
    OrganizedConflictEpisodeRow,
    OrganizedConflictSnapshot,
    OrganizedConflictSummaryRow,
)
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V58,
    RUNNER_SCHEMA_VERSION_V63,
    RunnerStopPolicy,
    example_collective_projects_spec,
)
from simulation.science_diffusion_codec import (
    science_diffusion_digest,
    science_diffusion_publication_id,
)
from simulation.science_diffusion_models import (
    ScienceDiffusionSnapshot,
    TransmissionRow,
    VersionRow,
)
from simulation.scientific_hypotheses_codec import (
    finalize_scientific_hypotheses_snapshot,
)
from simulation.scientific_hypotheses_models import (
    SCIENTIFIC_HYPOTHESES_POLICY_VERSION,
    SCIENTIFIC_HYPOTHESES_SNAPSHOT_VERSION,
    ScientificHypothesesSnapshot,
    ScientificHypothesisRecord,
    ScientificHypothesisSummaryRecord,
)
from simulation.scientific_models_codec import scientific_models_snapshot_digest
from simulation.scientific_models_models import (
    ScientificModelRow,
    ScientificModelsSnapshot,
)
from tests.compose.conftest import (
    GenerationalStack,
    docker_cli,
    playwright_api,
    seed_civilization,
    stack_api_logs,
)
from tests.compose.start_generational import start_generational
from tests.fakes.resilience_disaster_fixture import (
    drought_loss_rule,
    drought_schedule_entry,
)
from world.environment import example_environmental_dynamics
from world.identifiers import EntityId
from world.production import example_production_catalog
from world.supply_chain import supply_chain_production_catalog

pytestmark = pytest.mark.compose

_LOGGER = logging.getLogger("palimpsest.compose.civilization_browser")
_CONTROL_RE = re.compile(
    r"control id=(?P<id>\S+) x=(?P<x>[-\d.]+) y=(?P<y>[-\d.]+) "
    r"w=(?P<w>[-\d.]+) h=(?P<h>[-\d.]+)"
)
_RESEARCH_STATE_RE = re.compile(
    r"research_modes_state mode=(?P<mode>\S+) boundary=(?P<boundary>\d+) "
    r"rows=(?P<rows>\d+) lanes=(?P<lanes>\S*)"
)
_RESEARCH_RENDER_RE = re.compile(
    r"research_modes_rendered mode=(?P<mode>\S+) boundary=(?P<boundary>[-\d]+) "
    r"glyphs=(?P<glyphs>\d+) labels=(?P<labels>\d+) "
    r"unplaced=(?P<unplaced>\d+) omitted=(?P<omitted>\d+)"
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


def _wait_research_state(
    page: Any,
    console: list[str],
    *,
    mode: str,
    predicate: Callable[[dict[str, str]], bool] = lambda _values: True,
    timeout: float = 30.0,
) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for line in reversed(console):
            match = _RESEARCH_STATE_RE.search(line)
            if match is None or match.group("mode") != mode:
                continue
            values = match.groupdict()
            if predicate(values):
                return values
        page.wait_for_timeout(100)
    pytest.fail(
        redact_secrets(
            "\n".join(
                line
                for line in console
                if "research" in line or "perspective" in line
            )
        )
    )


def _wait_research_render(
    page: Any,
    console: list[str],
    *,
    mode: str,
    min_glyphs: int = 0,
    timeout: float = 30.0,
) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for line in reversed(console):
            match = _RESEARCH_RENDER_RE.search(line)
            if match is None or match.group("mode") != mode:
                continue
            values = match.groupdict()
            if int(values["glyphs"]) >= min_glyphs:
                return values
        page.wait_for_timeout(100)
    pytest.fail(
        redact_secrets(
            "\n".join(
                line
                for line in console
                if "research" in line or "perspective" in line
            )
        )
    )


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
        page.evaluate("text => navigator.clipboard.writeText(text)", value)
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


def _wait_for_since(
    console: list[str],
    page: Any,
    predicate: Callable[[str], bool],
    start: int,
    *,
    timeout: float = 30.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate("\n".join(console[start:])):
            return
        page.wait_for_timeout(100)
    pytest.fail(redact_secrets("\n".join(console[-200:])))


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
            _click(page, console, "civilization_population_toggle")
            missing = {str(item) for item in manifest["missing_categories"]}
            needs_locations = "locations" not in missing
            minimum_layers = 7 if needs_locations else 6
            try:
                rendered = _wait_for_render(
                    console,
                    page,
                    lambda values: (
                        int(values.get("layers", "0")) >= minimum_layers
                        and (
                            not needs_locations
                            or int(values.get("locations", "0")) > 0
                        )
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
            software_budget_ms = float(
                os.environ.get("PALIMPSEST_V467_SOFTWARE_FEEDBACK_MS", "1000")
            )
            assert p95 <= software_budget_ms, (
                f"p95_ms={p95:.1f} software_budget_ms={software_budget_ms:.1f} "
                f"timings={timings}"
            )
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


def _camera_elapsed(console: list[str], reason: str, start: int = 0) -> int | None:
    pattern = re.compile(
        r"\[observer.camera\].*reason=" + re.escape(reason) + r" elapsed_ms=(\d+)"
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
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline and not _glyph_markers(
                console[glyph_log_start:]
            ):
                page.wait_for_timeout(200)
            glyph_start = len(console)
            # The drill control opens the first coarse target in this lens; it
            # exercises the real panel action without depending on canvas
            # coordinate hit-testing or text-field keyboard focus.
            for _ in range(20):
                _click(page, console, "multiscale_drill")
                page.wait_for_timeout(100)
                page.keyboard.press("g" if _ % 2 else "Shift+G")
                page.wait_for_timeout(100)
                if any(
                    "coarse_drill" in line or "multiscale_scope" in line
                    for line in console[glyph_start:]
                ):
                    break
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
                    row for row in _visible_rows(console) if row["kind"] == "event"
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
                    earlier = [row for row in event_rows if int(row["tick"]) < terminal]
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
            page.wait_for_timeout(2000)
            rows_before_seek = len(_row_markers(console))
            visible_receipt = next(
                (
                    row
                    for row in reversed(_visible_rows(console))
                    if int(row["tick"]) == receipt["tick"]
                    and int(row["sequence"]) == receipt["sequence"]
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

                def _camera_settled(
                    _text: str, start: int = warm_start
                ) -> bool:
                    return "camera settled" in "\n".join(console[start:])

                _wait_for(console, page, _camera_settled)
                page.wait_for_timeout(100)
            settle_start = len(console)
            page.keyboard.press("Escape")
            page.keyboard.press("Alt+2")
            _wait_for(
                console,
                page,
                lambda text: (
                    "reason=transition_done elapsed_ms="
                    in "\n".join(console[settle_start:])
                ),
            )
            settle_ms = _camera_elapsed(console, "transition_done", settle_start)
            assert settle_ms is not None and settle_ms <= 500.0, (
                f"camera_settle_ms={settle_ms}"
            )
            _LOGGER.info("[observer.browser] camera_settle elapsed_ms=%s", settle_ms)
            assert state_requests == sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            ), "lens switching must not request a new frame"
            assert all(item["method"] == "GET" for item in requests)
            assert all(
                str(item["path"]).startswith(f"/v1/simulations/{run_id}/")
                or str(item["path"]) == "/version"
                for item in requests
            ), [item["path"] for item in requests]

            for index in range(4):
                _press_lens(page, console, "world" if index % 2 == 0 else "location")
                page.wait_for_timeout(300)
            page.wait_for_timeout(200)
            timings: list[float] = []
            for index in range(20):
                lens = "world" if index % 2 == 0 else "location"
                started = time.monotonic()
                marker = _press_lens(page, console, lens)
                elapsed = marker.get("elapsed_ms")
                timings.append(
                    float(elapsed) if elapsed else (time.monotonic() - started) * 1000.0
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
        pytest.fail(redact_secrets("\n".join(console[-3000:])))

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
            _settle_console(console, page, quiet_ms=500)
            settled_count = len(requests)
            settled_since = time.monotonic()
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                page.wait_for_timeout(100)
                if len(requests) != settled_count:
                    settled_count = len(requests)
                    settled_since = time.monotonic()
                elif (time.monotonic() - settled_since) >= 1.0:
                    break
            state_requests = sum(
                1 for item in requests if str(item["path"]).endswith("/observer/state")
            )
            for lens in ("agent", "location", "settlement", "region", "world"):
                _click_lens(page, console, lens)
            _settle_console(console, page, quiet_ms=500)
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
            _settle_console(console, page, quiet_ms=500)
            revoke_requests = len(requests)
            _ensure_lens(page, console, "world")
            page.wait_for_timeout(300)
            assert all(
                stack.debug_token != item["token"]
                for item in requests[revoke_requests:]
            ), "debug credential survived revocation"
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                revoked_rows = _row_markers(console)[rows_before_revoke:]
                if not any(
                    row["kind"] in {"trade", "organization", "run", "claim"}
                    for row in revoked_rows
                ):
                    break
                page.wait_for_timeout(100)
            revoked_rows = _row_markers(console)[rows_before_revoke:]
            assert not any(
                row["kind"] in {"trade", "organization", "run", "claim"}
                for row in revoked_rows
            ), "optional evidence rows survived debug revocation"
            browser.close()
    except BaseException as exc:
        pytest.fail(
            f"{type(exc).__name__}: {exc}\n"
            + redact_secrets("\n".join(console[-3000:]))
        )


_EXACT_RE = re.compile(
    r"history_exact tick=(?P<tick>\d+) population=(?P<population>\S*) "
    r"migration_links=(?P<links>\S*) migration_rows=(?P<rows>\S*) "
    r"lanes=(?P<lanes>\S*)"
)
_MARKERS_RE = re.compile(
    r"history_markers_visible count=(?P<count>\d+) rows=(?P<rows>\S*)"
)
_MARKER_CONTROL_RE = re.compile(
    r"control id=(?P<id>history_marker_row_\d+) .*"
    r"tick=(?P<tick>\d+) boundary=(?P<boundary>-?\d+) "
    r"type=(?P<type>\S+) event=(?P<event>\S+)"
)


def _state_summary(world: dict[str, Any]) -> dict[str, str]:
    """Exact-B occupancy and active-journey summary matching the client."""
    location_ids = {str(row["location_id"]) for row in world.get("locations", [])}
    living = {location_id: 0 for location_id in location_ids}
    flows: dict[tuple[str, str, str], int] = {}
    for agent in world.get("agents", []):
        entity_location = str(agent.get("location_id") or "")
        if agent.get("life_status") == "alive" and entity_location in living:
            living[entity_location] += 1
        journey = agent.get("journey")
        if not isinstance(journey, dict):
            continue
        origin = str(journey.get("origin_location_id") or entity_location)
        destination = str(journey.get("destination_location_id") or "")
        phase = str(journey.get("phase") or "")
        if origin in location_ids and destination in location_ids:
            key = (origin, destination, phase)
            flows[key] = flows.get(key, 0) + 1
    population = ",".join(
        f"{location_id}={count}" for location_id, count in sorted(living.items())
    )
    links = ",".join(
        f"{origin}>{destination}={count}:{phase}"
        for (origin, destination, phase), count in sorted(flows.items())
    )
    return {"population": population, "migration_links": links}


def _exact_rows(console: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in console:
        match = _EXACT_RE.search(line)
        if match is None:
            continue
        rows.append(
            {
                "tick": int(match.group("tick")),
                "population": match.group("population"),
                "migration_links": match.group("links"),
                "migration_rows": match.group("rows"),
                "lanes": match.group("lanes"),
            }
        )
    return rows


def _latest_exact(console: list[str]) -> dict[str, Any] | None:
    rows = _exact_rows(console)
    return rows[-1] if rows else None


def _wait_seek_ready(
    console: list[str], page: Any, tick: int, *, timeout: float = 60.0
) -> None:
    deadline = time.monotonic() + timeout
    needle = f"history_seek_state requested={tick} displayed={tick} status=ready"
    while time.monotonic() < deadline:
        if any(needle in line for line in console):
            return
        page.wait_for_timeout(100)
    pytest.fail(
        f"history seek not ready tick={tick}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _wait_exact(
    console: list[str], page: Any, tick: int, *, timeout: float = 120.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for row in reversed(_exact_rows(console)):
            if row["tick"] == tick:
                return row
        page.wait_for_timeout(100)
    pytest.fail(
        f"exact history render missing tick={tick}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _wait_exact_lane(
    console: list[str],
    page: Any,
    tick: int,
    needle: str,
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for row in reversed(_exact_rows(console)):
            if row["tick"] == tick and needle in row["lanes"]:
                return row
        page.wait_for_timeout(100)
    pytest.fail(
        f"exact history render missing tick={tick} lane={needle}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _wait_exact_after(
    console: list[str],
    page: Any,
    tick: int,
    after: int,
    *,
    timeout: float = 120.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for row in reversed(_exact_rows(console[after:])):
            if row["tick"] == tick:
                return row
        page.wait_for_timeout(100)
    pytest.fail(
        f"exact history render missing tick={tick} after={after}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _wait_migration_settled(
    console: list[str],
    page: Any,
    tick: int,
    *,
    after: int = 0,
    timeout: float = 120.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        requested = -1
        for index in range(min(after, len(console)), len(console)):
            if "lane_requested lane=migration" in console[index]:
                requested = index
        finished = -1
        if requested >= 0:
            for index in range(requested + 1, len(console)):
                if "lane_finished lane=migration" in console[index]:
                    finished = index
        if finished >= 0:
            for row in reversed(_exact_rows(console[finished:])):
                if row["tick"] != tick:
                    continue
                if (
                    "migration=available" in row["lanes"]
                    or "migration=unavailable" in row["lanes"]
                ):
                    return row
        page.wait_for_timeout(100)
    pytest.fail(
        f"migration lane did not settle at tick={tick}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _assert_exact_state(row: dict[str, Any], world: dict[str, Any], tick: int) -> None:
    assert row["tick"] == tick
    summary = _state_summary(world)
    assert row["population"] == summary["population"]
    assert row["migration_links"] == summary["migration_links"]


def _set_history_tick(page: Any, console: list[str], tick: int) -> None:
    rect = _controls(console).get("history_tick_text")
    if rect is None:
        pytest.fail("control missing id=history_tick_text")
    page.mouse.click(rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.type(str(tick))
    page.keyboard.press("Enter")
    _click(page, console, "history_seek_tick")


def _seek_history_tick(page: Any, console: list[str], tick: int) -> dict[str, Any]:
    _set_history_tick(page, console, tick)
    try:
        return _wait_exact(console, page, tick)
    except BaseException:
        # A marker refresh can supersede a seek under full-suite load. Retry
        # once with the same exact tick rather than accepting a stale frame.
        page.wait_for_timeout(500)
        _set_history_tick(page, console, tick)
        return _wait_exact(console, page, tick)


def _seek_generation(page: Any, console: list[str], index: int) -> None:
    rect = _controls(console).get("history_generation_index")
    if rect is None:
        pytest.fail("control missing id=history_generation_index")
    page.mouse.click(rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.type(str(index))
    _click(page, console, "history_generation_seek")


def _generation_markers(
    base: str, run_id: str, token: str, head: int
) -> list[dict[str, Any]]:
    response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/generation-markers",
        params={"tick": head, "from_tick": 0, "to_tick": head, "limit": 100},
        headers={"x-palimpsest-token": token},
        timeout=60.0,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["availability"] == "available"
    return list(body["markers"])


def _overlay(
    base: str,
    run_id: str,
    token: str,
    tick: int,
    *,
    layer: str = "migration",
    evidence_class: str = "OBJECTIVE",
) -> dict[str, Any]:
    response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/civilization/overlays",
        params={
            "tick": tick,
            "layer": layer,
            "evidence_class": evidence_class,
            "limit": 100,
        },
        headers={"x-palimpsest-token": token},
        timeout=60.0,
    )
    assert response.status_code == 200
    return cast(dict[str, Any], response.json())


def _arrival_row(
    body: dict[str, Any], origin: str, destination: str, tick: int
) -> dict[str, Any] | None:
    for row in body.get("rows", []):
        if (
            str(row.get("origin_location_id")) == origin
            and str(row.get("destination_location_id")) == destination
            and row.get("arrived_tick") == tick
            and int(row.get("arrival_count", 0)) >= 1
        ):
            return cast(dict[str, Any], row)
    return None


def _arrival_in_any_page(
    base: str,
    run_id: str,
    token: str,
    tick: int,
    origin: str,
    destination: str,
    arrival_tick: int,
) -> bool:
    """Mirror the bounded client paging before calling an arrival dropped."""
    after_key: Any = None
    for _ in range(4):
        params: dict[str, Any] = {
            "tick": tick,
            "layer": "migration",
            "evidence_class": "OBJECTIVE",
            "limit": 25,
        }
        if after_key is not None:
            params["cursor"] = after_key
        response = httpx.get(
            f"{base}/v1/simulations/{run_id}/observer/civilization/overlays",
            params=params,
            headers={"x-palimpsest-token": token},
            timeout=60.0,
        )
        assert response.status_code == 200
        body = response.json()
        if body.get("availability") != "available":
            return False
        if _arrival_row(body, origin, destination, arrival_tick) is not None:
            return True
        after_key = body.get("next_cursor")
        if after_key is None:
            break
    return False


def _marker_rows(console: list[str]) -> list[list[str]]:
    for line in reversed(console):
        match = _MARKERS_RE.search(line)
        if match is None:
            continue
        raw = match.group("rows")
        if raw == "":
            return []
        return [item.split("|") for item in raw.split(";")]
    return []


def _wait_marker_event(
    console: list[str],
    page: Any,
    *,
    event_id: str,
    tick: int,
    boundary: int,
    timeout: float = 120.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for row in _marker_rows(console):
            if len(row) == 5 and row[4] == event_id:
                assert row[0] == "movement"
                assert row[2] == str(tick)
                assert row[3] == str(boundary)
                return
        page.wait_for_timeout(100)
    pytest.fail(
        f"marker event missing event_id={event_id}\n"
        + redact_secrets("\n".join(console[-120:]))
    )


def _wait_generation_page(
    console: list[str], page: Any, *, after: int = 0, timeout: float = 120.0
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(
            "marker_page state=available" in line or "marker_page state=partial" in line
            for line in console[after:]
        ):
            return
        page.wait_for_timeout(100)
    pytest.fail(
        "admitted generation page missing\n" + redact_secrets("\n".join(console[-120:]))
    )


def _marker_control(
    console: list[str], tick: int, boundary: int, event_id: str
) -> str | None:
    for line in reversed(console):
        match = _MARKER_CONTROL_RE.search(line)
        if match is None:
            continue
        if (
            int(match.group("tick")) == tick
            and int(match.group("boundary")) == boundary
            and match.group("event") == event_id
        ):
            return match.group("id")
    return None


def _wait_marker_control(
    console: list[str],
    page: Any,
    *,
    tick: int,
    boundary: int,
    event_id: str,
    timeout: float = 60.0,
) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        control = _marker_control(console, tick, boundary, event_id)
        if control is not None:
            return control
        page.wait_for_timeout(100)
    pytest.fail(
        f"marker control missing tick={tick} boundary={boundary} "
        f"event={event_id}\n" + redact_secrets("\n".join(console[-120:]))
    )


def _settle_console(
    console: list[str], page: Any, *, quiet_ms: int = 400, max_ms: int = 5000
) -> None:
    """Wait for marker-list rebuilds to stop shifting click coordinates."""
    deadline = time.monotonic() + max_ms / 1000.0
    last_length = len(console)
    stable_since = time.monotonic()
    while time.monotonic() < deadline:
        page.wait_for_timeout(100)
        if len(console) != last_length:
            last_length = len(console)
            stable_since = time.monotonic()
        elif (time.monotonic() - stable_since) * 1000.0 >= quiet_ms:
            return


def _click_marker_and_wait(
    console: list[str],
    page: Any,
    *,
    tick: int,
    boundary: int,
    event_id: str,
    expected_control: str = "history_marker_row_0",
) -> int:
    """Click a proven marker row, retrying if the list rebuilt underneath it."""
    for attempt in range(2):
        _settle_console(console, page)
        control = _wait_marker_control(
            console, page, tick=tick, boundary=boundary, event_id=event_id
        )
        assert control == expected_control, control
        start = len(console)
        _click(page, console, control)
        try:
            _wait_for(
                console[start:],
                page,
                lambda text: f"history_marker_seek boundary={boundary}" in text,
                timeout=10.0,
            )
            return start
        except BaseException:
            if attempt == 1:
                raise
    raise AssertionError("marker click retry exhausted")


def _set_network_latency(page: Any, session: Any, milliseconds: int) -> None:
    session.send(
        "Network.emulateNetworkConditions",
        {
            "offline": False,
            "latency": milliseconds,
            "downloadThroughput": -1,
            "uploadThroughput": -1,
            "connectionType": "cellular3g",
        },
    )


def _apply_credentials(
    page: Any,
    console: list[str],
    inspection: str,
    debug: str,
) -> None:
    _click(page, console, "credentials_inspection")
    page.wait_for_timeout(200)
    _paste(page, inspection)
    _click(page, console, "credentials_debug")
    page.wait_for_timeout(200)
    _paste(page, debug)
    _click(page, console, "credentials_apply")
    _wait_for(
        console,
        page,
        lambda text: "credentials_applied ok=true" in text,
        timeout=30.0,
    )


def _request_url_is_clean(url: str, *secrets: str) -> bool:
    return all(secret not in url for secret in secrets if secret)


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
    head = int(manifest["boundary_tick"])
    headers = {"x-palimpsest-token": stack.inspection_token}

    def state(tick: int) -> dict[str, Any]:
        response = httpx.get(
            f"{base}/v1/simulations/{run_id}/observer/state",
            params={"tick": tick, "layout_id": "regional-migration-ay-v1"},
            headers=headers,
            timeout=60.0,
        )
        assert response.status_code == 200
        world = cast(dict[str, Any], response.json()["world"])
        assert int(world["tick"]) == tick
        return world

    beginning = state(0)
    middle = state(max(1, head // 2))
    terminal = state(head)
    markers = _generation_markers(base, run_id, stack.inspection_token, head)
    later = [
        (position, marker)
        for position, marker in enumerate(markers)
        if int(marker["generation_index"]) >= 1
        and 0 <= int(marker["seek_tick"]) <= head
    ]
    assert later, f"no admitted later generation: {markers}"
    _, later_marker = later[0]
    later_tick = int(later_marker["seek_tick"])
    later_world = state(later_tick)

    journal = _visible_journal(base, run_id, stack.inspection_token)
    movement_types = {"JOURNEY_ARRIVED", "EXCHANGE_COMPLETED"}
    arrival: dict[str, Any] = {}
    for block_start in range(0, head + 1, 32):
        window_start = max(0, block_start - 1)
        window_end = min(head - 1, block_start + 30)
        window = sorted(
            (row for row in journal if window_start <= int(row["tick"]) <= window_end),
            key=lambda row: (int(row["tick"]), int(row["sequence"])),
        )
        movement = [row for row in window if row.get("type") in movement_types]
        if not movement or movement[0].get("type") != "JOURNEY_ARRIVED":
            continue
        candidate = movement[0]
        candidate_tick = int(candidate["tick"])
        if candidate_tick + 34 >= head:
            continue
        if not candidate.get("origin_location_id") or not (
            candidate.get("destination_location_id")
        ):
            continue
        if window.index(candidate) >= 44:
            continue
        arrival = candidate
        break
    assert arrival, "producer journal has no leading JOURNEY_ARRIVED marker"
    arrival_tick = int(arrival["tick"])
    arrival_boundary = arrival_tick + 1
    origin = str(arrival["origin_location_id"])
    destination = str(arrival["destination_location_id"])
    arrival_body = _overlay(base, run_id, stack.inspection_token, arrival_boundary)
    arrival_row = _arrival_row(arrival_body, origin, destination, arrival_tick)
    assert arrival_row is not None
    expected_row = (
        f"{origin}>{destination}={int(arrival_row['arrival_count'])}@{arrival_tick}"
    )
    dropped_tick = head
    for probe_tick in range(arrival_boundary + 33, head + 1):
        body = _overlay(base, run_id, stack.inspection_token, probe_tick)
        if body.get("availability") != "available":
            continue
        if not _arrival_in_any_page(
            base,
            run_id,
            stack.inspection_token,
            probe_tick,
            origin,
            destination,
            arrival_tick,
        ):
            dropped_tick = probe_tick
            break
    console: list[str] = []
    requests: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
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
            page.on("console", lambda message: console.append(message.text))
            page.on(
                "request",
                lambda request: (
                    requests.append(
                        {
                            "method": request.method,
                            "path": urlsplit(request.url).path,
                            "query": urlsplit(request.url).query,
                            "url": request.url,
                        }
                    )
                    if "/v1/" in request.url
                    else None
                ),
            )
            page.on(
                "response",
                lambda response: (
                    statuses.append(
                        {
                            "method": response.request.method,
                            "path": urlsplit(response.url).path,
                            "status": response.status,
                        }
                    )
                    if "/v1/" in response.url
                    else None
                ),
            )
            page.goto(url, wait_until="domcontentloaded")
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            _click(page, console, "history_mode")
            entry = _wait_exact(console, page, head)
            _assert_exact_state(entry, terminal, head)

            _click(page, console, "history_seek_start")
            begin = _wait_exact(console, page, 0)
            _wait_seek_ready(console, page, 0)
            _assert_exact_state(begin, beginning, 0)
            mid_tick = max(1, head // 2)
            _click(page, console, "history_seek_mid")
            mid = _wait_exact(console, page, mid_tick)
            _wait_seek_ready(console, page, mid_tick)
            _assert_exact_state(mid, middle, mid_tick)
            marker_start = len(console)
            _click(page, console, "history_seek_head")
            returned = _wait_exact(console, page, head)
            _wait_seek_ready(console, page, head)
            _assert_exact_state(returned, terminal, head)
            assert returned["population"] == entry["population"]
            assert returned["migration_links"] == entry["migration_links"]
            _wait_generation_page(console, page, after=marker_start)

            _seek_generation(page, console, int(later_marker["generation_index"]))
            generation = _wait_exact(console, page, later_tick)
            _assert_exact_state(generation, later_world, later_tick)

            _click(page, console, "history_seek_start")
            _wait_exact(console, page, 0)
            _wait_seek_ready(console, page, 0)
            for _ in range(33):
                _click(page, console, "history_seek_step")
            _wait_exact(console, page, 33)
            _wait_seek_ready(console, page, 33)
            period_start = len(console)
            _click(page, console, "history_seek_period")
            period_again = _wait_exact_after(console, page, 32, period_start)
            _assert_exact_state(period_again, state(32), 32)

            boundary_world = state(arrival_boundary)
            _click(page, console, "history_seek_start")
            _wait_exact(console, page, 0)
            _wait_seek_ready(console, page, 0)
            for _ in range(arrival_boundary):
                _click(page, console, "history_seek_step")
            _wait_exact(console, page, arrival_boundary)
            _wait_seek_ready(console, page, arrival_boundary)
            retained = _wait_exact_lane(
                console, page, arrival_boundary, "migration=available"
            )
            _assert_exact_state(retained, boundary_world, arrival_boundary)
            assert expected_row in retained["migration_rows"].split(",")

            block_start = (arrival_boundary // 32) * 32
            for category in ("population", "environment", "infrastructure", "movement"):
                _click(page, console, f"history_marker_{category}")
            alt = (
                block_start
                if block_start != arrival_boundary
                else (block_start + 1 if block_start + 1 <= head else block_start - 1)
            )
            _click(page, console, "history_seek_start")
            _wait_exact(console, page, 0)
            _wait_seek_ready(console, page, 0)
            for _ in range(alt):
                _click(page, console, "history_seek_step")
            _wait_exact(console, page, alt)
            _wait_marker_event(
                console,
                page,
                event_id=str(arrival["event_id"]),
                tick=arrival_tick,
                boundary=arrival_boundary,
            )
            control = _wait_marker_control(
                console,
                page,
                tick=arrival_tick,
                boundary=arrival_boundary,
                event_id=str(arrival["event_id"]),
            )
            assert control == "history_marker_row_0", control
            marker_start = _click_marker_and_wait(
                console,
                page,
                tick=arrival_tick,
                boundary=arrival_boundary,
                event_id=str(arrival["event_id"]),
            )
            marker_landing = _wait_exact_after(
                console, page, arrival_boundary, marker_start
            )
            _assert_exact_state(marker_landing, boundary_world, arrival_boundary)

            marker_filter_start = len(console)
            _click(page, console, "history_marker_movement")
            _wait_for(
                console[marker_filter_start:],
                page,
                lambda text: all(
                    row[-1] != str(arrival["event_id"]) for row in _marker_rows(console)
                ),
            )

            dropped_world = state(dropped_tick)
            seek_start = len(console)
            _seek_history_tick(page, console, dropped_tick)
            dropped = _wait_migration_settled(
                console, page, dropped_tick, after=seek_start
            )
            _assert_exact_state(dropped, dropped_world, dropped_tick)
            # Migration lane rows can lag one paint behind a seek; wait until the
            # UI retained set matches the API's paged overlay at this tick.
            api_retains = _arrival_in_any_page(
                base,
                run_id,
                stack.inspection_token,
                dropped_tick,
                origin,
                destination,
                arrival_tick,
            )
            deadline = time.monotonic() + 120.0
            retained_rows: list[str] = []
            while time.monotonic() < deadline:
                retained_rows = [
                    row for row in dropped["migration_rows"].split(",") if row
                ]
                if (expected_row in retained_rows) is api_retains:
                    break
                if "control id=history_refresh" in "\n".join(console):
                    refresh_at = len(console)
                    _click(page, console, "history_refresh")
                    dropped = _wait_migration_settled(
                        console, page, dropped_tick, after=refresh_at
                    )
                    _assert_exact_state(dropped, dropped_world, dropped_tick)
                else:
                    page.wait_for_timeout(200)
                    settled_at = len(console)
                    dropped = _wait_migration_settled(
                        console,
                        page,
                        dropped_tick,
                        after=max(seek_start, settled_at - 1),
                    )
            retained_rows = [
                row for row in dropped["migration_rows"].split(",") if row
            ]
            if api_retains:
                assert expected_row in retained_rows
            else:
                assert expected_row not in retained_rows
            assert expected_row not in dropped["migration_links"].split(",")
            assert all(item["method"] == "GET" for item in requests)
            assert all(
                str(item["path"]).startswith(f"/v1/simulations/{run_id}/")
                for item in requests
            )
            assert all(item["status"] in {200, 401, 503} for item in statuses)
            latest_exact = _latest_exact(console)
            assert latest_exact is not None
            assert latest_exact["tick"] == dropped_tick
            browser.close()
    except BaseException as exc:
        pytest.fail(
            f"{type(exc).__name__}: {exc}\n"
            + redact_secrets("\n".join(console[-3000:]))
        )
    finally:
        assert all(
            _request_url_is_clean(
                str(item["url"]), stack.inspection_token, stack.debug_token
            )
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
    headers = {"x-palimpsest-token": stack.inspection_token}

    def state(tick: int) -> dict[str, Any]:
        response = httpx.get(
            f"{base}/v1/simulations/{run_id}/observer/state",
            params={"tick": tick},
            headers=headers,
            timeout=60.0,
        )
        assert response.status_code == 200
        world = cast(dict[str, Any], response.json()["world"])
        assert int(world["tick"]) == tick
        return world

    run_response = httpx.get(
        f"{base}/v1/simulations/{run_id}/observer/run",
        headers=headers,
        timeout=60.0,
    )
    assert run_response.status_code == 200
    head = int(run_response.json()["tick"])
    assert head > 0
    terminal = state(head)
    beginning = state(0)
    middle = state(max(1, head // 2))
    before_journal = _visible_journal(base, run_id, stack.inspection_token)
    before_identity = (
        len(before_journal),
        before_journal[-1]["tick"] if before_journal else -1,
        before_journal[-1]["sequence"] if before_journal else -1,
    )

    console: list[str] = []
    requests: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    url = f"{base}/?run_id={run_id}&tick={head}"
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
                            "url": request.url,
                        }
                    )
                    if "/v1/" in request.url
                    else None
                ),
            )
            page.on(
                "response",
                lambda response: (
                    statuses.append(
                        {
                            "method": response.request.method,
                            "path": urlsplit(response.url).path,
                            "status": response.status,
                        }
                    )
                    if "/v1/" in response.url
                    else None
                ),
            )
            page.goto(url, wait_until="domcontentloaded")
            _authenticate(page, console, stack, debug=False)
            _wait_for(console, page, lambda text: "map_built" in text)
            _click(page, console, "history_mode")
            entry = _wait_exact(console, page, head)
            _assert_exact_state(entry, terminal, head)
            assert not any(
                "representations/ANALYTICAL" in str(item["path"])
                or "historical-lineage" in str(item["path"])
                for item in requests
            ), "debug lanes must not be requested without debug"

            _click(page, console, "history_seek_start")
            begin = _wait_exact(console, page, 0)
            _wait_seek_ready(console, page, 0)
            _assert_exact_state(begin, beginning, 0)
            mid_tick = max(1, head // 2)
            _click(page, console, "history_seek_mid")
            mid = _wait_exact(console, page, mid_tick)
            _wait_seek_ready(console, page, mid_tick)
            _assert_exact_state(mid, middle, mid_tick)
            _click(page, console, "history_seek_head")
            _wait_exact(console, page, head)
            _wait_seek_ready(console, page, head)

            toggle_start = len(console)
            _click(page, console, "history_layer_settlements")
            latest = _wait_exact_after(console, page, head, toggle_start, timeout=60.0)
            assert not any(
                "representations/ANALYTICAL" in str(item["path"]) for item in requests
            ), "debug lanes must not be requested without debug"
            assert latest["tick"] == head

            _apply_credentials(page, console, stack.inspection_token, stack.debug_token)
            gated = _wait_exact_lane(console, page, head, "settlements=unavailable")
            _assert_exact_state(gated, terminal, head)
            assert "settlements=available" not in gated["lanes"]

            cdp = page.context.new_cdp_session(page)
            cdp.send("Network.enable")
            _set_network_latency(page, cdp, 2500)
            _click(page, console, "history_layer_settlements")
            _click(page, console, "history_layer_settlements")
            revoke_start = len(console)
            _apply_credentials(page, console, stack.inspection_token, "")
            _set_network_latency(page, cdp, 0)
            page.wait_for_timeout(1000)
            revoked = _wait_exact_lane(console, page, head, "settlements=off")
            _assert_exact_state(revoked, terminal, head)
            assert not any(
                "settlements=available" in row["lanes"]
                for row in _exact_rows(console[revoke_start:])
            )
            delayed = [
                item
                for item in requests
                if "/civilization/overlays" in str(item["path"])
                and "layer=settlements" in str(item["query"])
            ]
            assert delayed, "no delayed analytical read was issued"

            burst_start = len(console)
            _set_network_latency(page, cdp, 600)
            _set_history_tick(page, console, 0)
            _set_history_tick(page, console, mid_tick)
            _set_history_tick(page, console, head)
            settled = False
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                if any(
                    f"requested={head} displayed={head} status=ready" in line
                    for line in console[burst_start:]
                ):
                    settled = True
                    break
                page.wait_for_timeout(200)
            if not settled:
                _set_history_tick(page, console, head)
            _wait_for(
                console[burst_start:],
                page,
                lambda text: f"requested={head} displayed={head} status=ready" in text,
                timeout=180.0,
            )
            final = _wait_exact_after(console, page, head, burst_start, timeout=180.0)
            _assert_exact_state(final, terminal, head)
            seeks = [
                line
                for line in console[burst_start:]
                if "history_seek_state" in line and "status=ready" in line
            ]
            assert seeks
            final_seek = seeks[-1]
            assert f"requested={head} displayed={head}" in final_seek
            latest_exact = _latest_exact(console)
            assert latest_exact is not None
            assert latest_exact["tick"] == head

            assert all(item["method"] == "GET" for item in requests)
            assert all(item["status"] in {200, 401, 503} for item in statuses)
            storage = page.evaluate(
                "() => JSON.stringify({local: {...localStorage},"
                " session: {...sessionStorage}})"
            )
            assert stack.inspection_token not in storage
            assert stack.debug_token not in storage
            browser.close()
    except BaseException as exc:
        pytest.fail(
            f"{type(exc).__name__}: {exc}\n"
            + redact_secrets("\n".join(console[-3000:]))
        )
    finally:
        assert all(
            _request_url_is_clean(
                str(item["url"]), stack.inspection_token, stack.debug_token
            )
            for item in requests
        )

    after_journal = _visible_journal(base, run_id, stack.inspection_token)
    after_identity = (
        len(after_journal),
        after_journal[-1]["tick"] if after_journal else -1,
        after_journal[-1]["sequence"] if after_journal else -1,
    )
    assert before_identity == after_identity
    assert state(head) == terminal


def _wait_control(
    page: Any, console: list[str], control_id: str, timeout: float = 15.0
) -> tuple[float, float, float, float]:
    return _wait_control_since(page, console, control_id, 0, timeout)


def _wait_control_since(
    page: Any,
    console: list[str],
    control_id: str,
    start: int,
    timeout: float = 15.0,
) -> tuple[float, float, float, float]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for line in reversed(console[start:]):
            match = _CONTROL_RE.search(line)
            if match is not None and match.group("id") == control_id:
                return (
                    float(match.group("x")),
                    float(match.group("y")),
                    float(match.group("w")),
                    float(match.group("h")),
                )
        page.wait_for_timeout(50)
    pytest.fail(redact_secrets("\n".join(console[-120:])))


def _publish_v458_sources(
    stack: GenerationalStack,
    *,
    run_id: str,
    boundary_tick: int,
    occurrence: dict[str, Any],
) -> tuple[str, str]:
    token = "b" * 16
    assert stack.borders_root is not None
    assert stack.organized_conflict_root is not None
    assert stack.diplomacy_conflict_root is not None
    for root in (
        stack.borders_root,
        stack.organized_conflict_root,
        stack.diplomacy_conflict_root,
    ):
        for parent in (root, *root.parents):
            if str(parent).startswith("/tmp/pytest-of-"):
                parent.chmod(0o755)
    claim = BordersClaimRow(
        "bdc-" + token,
        "bown-" + token,
        "bdc-" + token,
        ("bloc-" + token,),
        (),
        "claimed",
        0.8,
    )
    agreement = BordersAgreementRow(
        "bda-" + token,
        "bdc-" + token,
        "bcp-" + token,
        ("passage",),
        "apparent_acceptance",
        "recognized",
    )
    borders = finalize_borders_snapshot(
        BordersSnapshot(
            schema_version=BORDERS_SNAPSHOT_SCHEMA,
            policy_version=BORDERS_SNAPSHOT_POLICY,
            catalog_version="metric-catalog-v1",
            run_id=run_id,
            publication_id="bd-pub-pending",
            digest="0" * 64,
            summary=BordersSummaryRow(
                run_id=run_id,
                publication_id="bd-pub-pending",
                digest="0" * 64,
                schema_version=BORDERS_SNAPSHOT_SCHEMA,
                policy_version=BORDERS_SNAPSHOT_POLICY,
                catalog_version="metric-catalog-v1",
                claim_count=1,
                agreement_count=1,
            ),
            claims=(claim,),
            agreements=(agreement,),
        )
    )
    create_borders_publisher(stack.borders_root).publish(borders)

    episode = OrganizedConflictEpisodeRow(
        episode_id="oc-" + token,
        classification="coordinated_conflict",
        start_tick=max(0, boundary_tick - 1),
        end_tick=boundary_tick,
        participant_tokens=("a" * 16,),
        opponent_tokens=("c" * 16,),
        side_count=1,
        hostile_event_count=1,
        active_window_count=1,
    )
    conflict = finalize_organized_conflict_snapshot(
        OrganizedConflictSnapshot(
            schema_version=ORGANIZED_CONFLICT_SNAPSHOT_SCHEMA,
            policy_version=ORGANIZED_CONFLICT_SNAPSHOT_POLICY,
            run_id=run_id,
            publication_id="oc-pub-" + token,
            digest="0" * 64,
            summary=OrganizedConflictSummaryRow(
                episode_count=1,
                coordinated_episode_count=1,
                participant_count=1,
            ),
            episodes=(episode,),
            coverage="complete",
        )
    )
    create_organized_conflict_publisher(stack.organized_conflict_root).publish(conflict)
    for root in (
        stack.borders_root,
        stack.organized_conflict_root,
    ):
        for path in root.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
            else:
                path.chmod(0o644)

    event_id = str(occurrence["event_id"])
    tick = int(occurrence["tick"])
    sequence = int(occurrence["sequence"])
    evidence = ObserverDiplomacyConflictEvidence(
        run_id=run_id,
        boundary_tick=boundary_tick,
        predecessor_commit_hash="a" * 64,
        sources=(
            ObserverDiplomacyConflictSourceAnchor(
                source_family="borders",
                publication_id=borders.publication_id,
                digest=borders.digest,
            ),
            ObserverDiplomacyConflictSourceAnchor(
                source_family="organized_conflict",
                publication_id=conflict.publication_id,
                digest=conflict.digest,
            ),
        ),
        links=(
            ObserverDiplomacyConflictLink(
                row_id=agreement.agreement_token,
                link_kind="declared",
                occurrence=ObserverDiplomacyConflictOccurrence(
                    event_id=event_id, tick=tick, sequence=sequence
                ),
            ),
            ObserverDiplomacyConflictLink(
                row_id=episode.episode_id,
                link_kind="committed_member",
                episode_id=episode.episode_id,
                occurrence=ObserverDiplomacyConflictOccurrence(
                    event_id=event_id, tick=tick, sequence=sequence
                ),
            ),
        ),
    )
    publish_observer_diplomacy_conflict_evidence(
        evidence,
        create_observer_diplomacy_conflict_writer(stack.diplomacy_conflict_root),
    )
    return agreement.agreement_token, episode.episode_id


def test_v458_retained_diplomacy_conflict_evidence(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """Prove authored retained evidence through the real authenticated API.

    The browser selection/jump lane remains an explicit unexecuted gate; this
    test stops at the produced-artifact read boundary.
    """

    stack = published_civilization_capture_off
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    run_id = expectation.run_id
    boundary = expectation.boundary_tick
    journal = _visible_journal(stack.base_url, run_id, stack.inspection_token)
    occurrence = next(
        (row for row in journal if int(row["tick"]) < boundary),
        None,
    )
    assert occurrence is not None, "history fixture requires a committed receipt"
    agreement_id, episode_id = _publish_v458_sources(
        stack, run_id=run_id, boundary_tick=boundary, occurrence=occurrence
    )
    headers = {"x-palimpsest-token": stack.debug_token}
    overview = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/diplomacy-conflict",
        params={"family": "border_agreements", "tick": boundary},
        headers=headers,
        timeout=30.0,
    )
    assert overview.status_code == 200, overview.json()
    page = overview.json()
    assert any(row["row_id"] == agreement_id for row in page["items"]), page
    revision = page["revision"]
    lineage = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/diplomacy-conflict/"
        f"border_agreements/{agreement_id}/lineage",
        params={"tick": boundary, "revision": revision},
        headers=headers,
        timeout=30.0,
    )
    assert lineage.status_code == 200, lineage.json()
    assert any(link["event"] is not None for link in lineage.json()["links"])

    conflict_overview = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/diplomacy-conflict",
        params={"family": "organized_conflict", "tick": boundary},
        headers=headers,
        timeout=30.0,
    )
    assert conflict_overview.status_code == 200, conflict_overview.json()
    conflict_page = conflict_overview.json()
    assert any(row["row_id"] == episode_id for row in conflict_page["items"])
    conflict_lineage = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/diplomacy-conflict/"
        f"organized_conflict/{episode_id}/lineage",
        params={
            "tick": boundary,
            "revision": conflict_page["revision"],
        },
        headers=headers,
        timeout=30.0,
    )
    assert conflict_lineage.status_code == 200, conflict_lineage.json()
    assert any(
        link["relation"] == "committed_member" and link["event"] is not None
        for link in conflict_lineage.json()["links"]
    )


def test_v458_browser_diplomacy_conflict_selection(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """Select real retained rows and jump to the proven committed occurrence."""

    stack = published_civilization_capture_off
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    journal = _visible_journal(
        stack.base_url, expectation.run_id, stack.inspection_token
    )
    occurrence = next(
        (row for row in journal if int(row["tick"]) < expectation.boundary_tick),
        None,
    )
    assert occurrence is not None
    _publish_v458_sources(
        stack,
        run_id=expectation.run_id,
        boundary_tick=expectation.boundary_tick,
        occurrence=occurrence,
    )
    console: list[str] = []
    requests: list[dict[str, object]] = []
    sidecar_status: list[int] = []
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
            page.on(
                "response",
                lambda response: (
                    sidecar_status.append(response.status)
                    if "/observer/diplomacy-conflict" in response.url
                    else None
                ),
            )
            page.goto(
                f"{stack.base_url}/?run_id={expectation.run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            page.keyboard.press("Escape")
            assert not any(
                "/observer/diplomacy-conflict" in str(item["path"]) for item in requests
            ), "the closed panel must not request evidence"
            page.keyboard.press("Escape")
            page.keyboard.press("Alt+D")
            panel_start = len(console)
            rect = _wait_control_since(
                page, console, "diplomacy_category_agreement", panel_start
            )
            page.wait_for_timeout(500)
            page.mouse.click(rect[0] + 20.0, rect[1] + rect[3] / 2.0)
            _wait_for(console, page, lambda text: "diplomacy_state" in text)
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not any(
                "diplomacy_state" in line and "rows=1" in line for line in console
            ):
                page.wait_for_timeout(100)
            assert any(
                "diplomacy_state" in line and "rows=1" in line for line in console
            ), "\n".join(console[-200:])
            assert sidecar_status and sidecar_status[-1] == 200, sidecar_status
            # The sidecar page loader emits rows in several passes; let the last
            # pass settle before reading a click coordinate.
            settle_deadline = time.monotonic() + 5.0
            while time.monotonic() < settle_deadline:
                before_console = len(console)
                page.wait_for_timeout(300)
                if len(console) == before_console:
                    break
            row_rect = _wait_control(page, console, "diplomacy_row_0")
            page.mouse.click(
                row_rect[0] + row_rect[2] / 2.0,
                row_rect[1] + row_rect[3] / 2.0,
            )
            _wait_for(
                console,
                page,
                lambda text: "diplomacy_lineage" in text and "events=yes" in text,
            )
            assert any(
                "/border_agreements/" in str(item["path"]) for item in requests
            ), "selection must request lineage"
            for attempt in range(2):
                _settle_console(console, page)
                go_rect = _wait_control(page, console, "diplomacy_go_event")
                page.mouse.click(go_rect[0] + 20.0, go_rect[1] + go_rect[3] / 2.0)
                deadline = time.monotonic() + 10.0
                matched = False
                while time.monotonic() < deadline:
                    if any(
                        f"tick={int(occurrence['tick'])}" in str(item["query"])
                        and f"through_sequence={int(occurrence['sequence'])}"
                        in str(item["query"])
                        for item in requests
                        if str(item["path"]).endswith("/observer/state")
                    ):
                        matched = True
                        break
                    page.wait_for_timeout(100)
                if matched:
                    break
                if attempt == 1:
                    break
            assert any(
                f"tick={int(occurrence['tick'])}" in str(item["query"])
                and f"through_sequence={int(occurrence['sequence'])}"
                in str(item["query"])
                for item in requests
                if str(item["path"]).endswith("/observer/state")
            ), "Go to event must seek the verified receipt"
            browser.close()
    except BaseException as exc:
        pytest.fail(
            f"{type(exc).__name__}: {exc}\n"
            + redact_secrets("\n".join(console[-2000:]))
            + f"\nsidecar_status={sidecar_status}"
            + "\n--- API ---\n"
            + stack_api_logs(stack)[-12000:]
        )


def test_v458_browser_diplomacy_conflict_capture_off(
    published_civilization_capture_off: GenerationalStack,
) -> None:
    """Inspection-only sessions restrict debug lanes and send no credentials in URLs."""

    stack = published_civilization_capture_off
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
                            "path": urlsplit(request.url).path,
                            "query": urlsplit(request.url).query,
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
            _wait_for(console, page, lambda text: "version_loaded" in text)
            page.keyboard.press("Escape")
            page.keyboard.press("Alt+D")
            panel_start = len(console)
            claim = _wait_control_since(
                page, console, "diplomacy_category_claim", panel_start
            )
            page.wait_for_timeout(500)
            page.mouse.click(claim[0] + 20.0, claim[1] + claim[3] / 2.0)
            page.wait_for_timeout(800)
            assert not any(
                "/observer/diplomacy-conflict" in str(item["path"]) for item in requests
            ), "a debug retained lane must not request without a debug credential"
            assert any("restricted" in line for line in console), "\n".join(
                console[-120:]
            )
            route = _wait_control_since(
                page, console, "diplomacy_family_route_blockages", panel_start
            )
            page.mouse.click(route[0] + 20.0, route[1] + route[3] / 2.0)
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline and not any(
                "/observer/diplomacy-conflict" in str(item["path"]) for item in requests
            ):
                page.wait_for_timeout(100)
            route_requests = [
                item
                for item in requests
                if "/observer/diplomacy-conflict" in str(item["path"])
            ]
            assert len(route_requests) == 1, route_requests
            assert "family=route_blockages" in str(route_requests[0]["query"])
            for item in requests:
                assert "token=" not in str(item["query"])
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))


def _commit_hash_before(
    stack: GenerationalStack, run_id: str, boundary: int
) -> str:
    docker = docker_cli()
    command = [docker, "compose", "-p", stack.project]
    for compose_file in stack.compose_files:
        command.extend(["-f", str(compose_file)])
    command.extend(
        [
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "palimpsest",
            "-d",
            "palimpsest_test",
            "-tAc",
            "select commit_hash from tick_commits where run_id="
            f"'{run_id}' and tick={boundary - 1} limit 1",
        ]
    )
    completed = subprocess.run(
        command, check=True, capture_output=True, text=True
    )
    return completed.stdout.strip()


def _seed_hypothesis(
    stack: GenerationalStack,
    *,
    run_id: str,
    boundary: int,
    declared_location_id: str | None = None,
) -> None:
    predecessor = _commit_hash_before(stack, run_id, boundary)
    print("v460_seed", run_id, boundary, predecessor)
    summary = ScientificHypothesisSummaryRecord(
        window_tick=boundary,
        window_count=1,
        coverage="complete",
        availability="available",
        owner_count=1,
        hypothesis_count=1,
        active_count=1,
        supported_count=1,
        contradicted_count=0,
        inconclusive_count=0,
        revision_count=0,
        trial_count=0,
        matched_count=0,
        mismatched_count=0,
    )
    record = ScientificHypothesisRecord(
        window_index=0,
        window_tick=boundary,
        hypothesis_token="h" * 32,
        claim_token="c" * 32,
        causal_hypothesis_token="d" * 32,
        status="supported",
        predicted_outcome="success",
        confidence_milli=500,
        condition_count=1 if declared_location_id else 0,
        condition_pairs=(
            (("location", declared_location_id),)
            if declared_location_id
            else ()
        ),
        support_count=1,
        contradiction_count=0,
        revision_count=0,
        source_kind="observed",
        active=True,
        created_tick=0,
        coverage="complete",
    )
    snapshot = finalize_scientific_hypotheses_snapshot(
        ScientificHypothesesSnapshot(
            snapshot_version=SCIENTIFIC_HYPOTHESES_SNAPSHOT_VERSION,
            policy_version=SCIENTIFIC_HYPOTHESES_POLICY_VERSION,
            run_id=run_id,
            generated_from_tick=boundary,
            summary=summary,
            hypotheses=(record,),
        )
    )
    assert stack.hypotheses_root is not None
    scientific_hypotheses_store_publisher(stack.hypotheses_root).publish(snapshot)
    write_observer_research_anchor(
        stack.hypotheses_root,
        ObserverResearchFamily.SCIENCE_HYPOTHESES,
        ObserverEvidenceAnchor(
            run_id=run_id,
            publication_id=snapshot.publication_id,
            publication_digest=snapshot.internal_digest.removeprefix("sha256:"),
            boundary_tick=boundary,
            predecessor_commit_hash=predecessor,
        ),
    )
    for path in stack.hypotheses_root.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)


def _seed_science_publications(
    stack: GenerationalStack,
    *,
    run_id: str,
    boundary: int,
    declared_location_id: str,
) -> None:
    """Publish all four retained science families at one proved boundary."""

    predecessor = _commit_hash_before(stack, run_id, boundary)
    _seed_hypothesis(
        stack,
        run_id=run_id,
        boundary=boundary,
        declared_location_id=declared_location_id,
    )
    assert stack.models_root is not None
    assert stack.diffusion_root is not None
    assert stack.theories_root is not None

    model = ScientificModelRow(
        owner_token="o" * 32,
        model_token="m" * 32,
        hypothesis_token="h" * 32,
        target_kind="resource_quantity",
        unit_token="liters",
        horizon_ticks=2,
        predictor_variant="baseline",
        lifecycle="active",
        revision_tokens=(),
    )
    models = ScientificModelsSnapshot(
        schema_version="scientific-models-snapshot-v1",
        policy_version="scientific-models-publication.v1",
        run_token=run_id,
        publication_id=f"spub-{boundary:010d}",
        finalized_through_tick=boundary,
        coverage_status="complete",
        models=(model,),
    )
    receipt = scientific_models_store_publisher(
        stack.models_root,
        options=ScientificModelsStoreOptions(enabled=True),
    ).publish(models)
    assert receipt.stored, receipt
    write_observer_evidence_anchor(
        stack.models_root,
        ObserverEvidenceAnchor(
            run_id=run_id,
            publication_id=models.publication_id,
            publication_digest=scientific_models_snapshot_digest(models),
            boundary_tick=boundary,
            predecessor_commit_hash=predecessor,
        ),
    )

    diffusion_draft = ScienceDiffusionSnapshot(
        run_id=run_id,
        publication_id="sdf-" + "0" * 64,
        policy_version="science-diffusion-policy.v1",
        input_revision="2" * 64,
        boundary_tick=boundary,
        versions=(
            VersionRow(
                row_key="v1",
                kind="hypothesis",
                revision_index=0,
                first_observed_boundary=0,
            ),
            VersionRow(
                row_key="v2",
                kind="hypothesis",
                revision_index=1,
                first_observed_boundary=0,
            ),
        ),
        transmissions=(
            TransmissionRow(
                row_key="t1",
                occurrence_key="occ1",
                tick=0,
                confirmation_boundary=1,
                stage="teach",
                from_version_key="v1",
                to_version_key="v2",
                source_owner_key="owner-a",
                recipient_owner_key="owner-b",
                carrier_kind="speech",
                carrier_key="talk-1",
                content_revision=0,
                context_flags=(),
                exclusions=(),
            ),
        ),
    )
    diffusion = replace(
        diffusion_draft,
        publication_id=science_diffusion_publication_id(diffusion_draft),
    )
    diffusion_receipt = FilesystemScienceDiffusionStore(
        stack.diffusion_root
    ).publish(diffusion)
    assert diffusion_receipt.stored, diffusion_receipt
    write_observer_research_anchor(
        stack.diffusion_root,
        ObserverResearchFamily.SCIENCE_DIFFUSION,
        ObserverEvidenceAnchor(
            run_id=run_id,
            publication_id=diffusion.publication_id,
            publication_digest=science_diffusion_digest(diffusion),
            boundary_tick=boundary,
            predecessor_commit_hash=predecessor,
        ),
    )

    theory = CompetingTheoriesSnapshot(
        run_id=run_id,
        publication_id="cth-" + "3" * 32,
        support=(
            TheorySnapshotRow(
                section="support",
                window_start=0,
                window_end=1,
                theory_id="theory-a",
                row_key="support-1",
                fields=(
                    ("support_type", "declared"),
                    ("stance", "support"),
                    ("supporter_token", "owner-a"),
                ),
            ),
        ),
    )
    theory_receipt = FilesystemCompetingTheoriesStore(
        stack.theories_root
    ).publish(theory)
    assert theory_receipt.status == "published", theory_receipt
    write_observer_research_anchor(
        stack.theories_root,
        ObserverResearchFamily.SCIENCE_THEORIES,
        ObserverEvidenceAnchor(
            run_id=run_id,
            publication_id=theory.publication_id,
            publication_digest=competing_theories_digest(theory),
            boundary_tick=boundary,
            predecessor_commit_hash=predecessor,
        ),
    )
    for root in (stack.diffusion_root, stack.theories_root, stack.models_root):
        for path in root.rglob("*"):
            path.chmod(0o755 if path.is_dir() else 0o644)


def _start_config_run(
    stack: GenerationalStack,
    *,
    config: object,
    run_id: str,
) -> None:
    from simulation.runner_serialization import (
        encode_runner_config,
        runner_config_fingerprint,
    )

    payload = encode_runner_config(config)  # type: ignore[arg-type]
    body = {
        "run_id": run_id,
        "config_schema_version": config.schema_version,  # type: ignore[attr-defined]
        "config_fingerprint": runner_config_fingerprint(config),  # type: ignore[arg-type]
        "config_payload_b64": base64.b64encode(payload).decode("ascii"),
    }
    control = {"x-palimpsest-token": stack.control_token}
    with httpx.Client(base_url=stack.base_url, timeout=120.0) as client:
        created = client.post("/v1/simulations", json=body, headers=control)
        if created.status_code not in {200, 201}:
            pytest.fail(
                redact_secrets(
                    created.text + "\n--- API ---\n" + stack_api_logs(stack)
                )
            )
        started = client.post(f"/v1/simulations/{run_id}/start", headers=control)
        if started.status_code not in {200, 202}:
            pytest.fail(redact_secrets(started.text))
        for _ in range(int(config.stop_policy.max_ticks)):  # type: ignore[attr-defined]
            ticked = client.post(f"/v1/simulations/{run_id}/tick", headers=control)
            if ticked.status_code != 200:
                pytest.fail(redact_secrets(ticked.text))


def _start_drought_run(
    stack: GenerationalStack,
) -> tuple[str, int]:
    run_id = "v460-drought"
    base = build_reference_scenario().config
    resource_ids = ("res-grove-food", "res-spring-water")
    nodes = tuple(
        EcologicalResourceNodeSpec(
            resource_id=EntityId(resource_id),
            minimum_capacity_tenths=5,
            withdrawal_allowance_tenths=0,
            recovery_tenths_per_idle_tick=1,
        )
        for resource_id in resource_ids
    )
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V63,
        stop_policy=RunnerStopPolicy(max_ticks=8),
        environmental_dynamics=example_environmental_dynamics(),
        agents=tuple(
            replace(
                agent,
                cognition=replace(
                    agent.cognition,
                    production_catalog=supply_chain_production_catalog(
                        example_production_catalog()
                    ),
                ),
            )
            for agent in base.agents
        ),
        ecological_resources=EcologicalResourcesSpec(
            policy_id=ECOLOGICAL_RESOURCES_POLICY_ID,
            nodes=nodes,
        ),
        disasters=DisastersSpec(
            policy_id=DISASTERS_POLICY_ID,
            rules=(drought_loss_rule(resource_id="res-spring-water"),),
            schedule=(drought_schedule_entry(),),
        ),
        v4_capability_flags=replace(
            base.v4_capability_flags,
            supply_chains=True,
            ecological_feedback=True,
            disasters=True,
        ),
    )
    _start_config_run(stack, config=config, run_id=run_id)
    return run_id, 8


def _start_disease_run(
    stack: GenerationalStack,
    *,
    max_ticks: int = 32,
) -> tuple[str, int]:
    base = build_reference_scenario().config
    config = replace(
        base,
        schema_version=RUNNER_SCHEMA_VERSION_V58,
        stop_policy=RunnerStopPolicy(max_ticks=max_ticks),
        collective_projects=example_collective_projects_spec(),
        disease_mechanics=DiseaseMechanicsSpec(
            policy_id=DISEASE_POLICY_ID,
            initial_latent_entity_ids=(EntityId("body-mira"),),
            exposure_chance_milli=1000,
            transmission_chance_milli=1000,
            symptom_chance_milli=1000,
            mortality_chance_milli=0,
            latent_ticks=1,
            active_ticks=2,
            immunity_after_recovery=True,
        ),
        v4_capability_flags=replace(
            base.v4_capability_flags,
            epidemics=True,
            infrastructure_networks=True,
        ),
    )
    run_id = "v460-disease"
    _start_config_run(stack, config=config, run_id=run_id)
    return run_id, max_ticks


def test_v460_research_modes_authorization_and_history(
    published_generational_stack: GenerationalStack,
) -> None:
    """Real API lanes keep ecology inspection-only and science/epidemic debug-only."""

    stack = published_generational_stack
    docker_cli()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    run_id, boundary = expectation.run_id, expectation.boundary_tick
    _seed_hypothesis(stack, run_id=run_id, boundary=boundary)
    inspection = {"x-palimpsest-token": stack.inspection_token}
    debug = {"x-palimpsest-token": stack.debug_token}
    base = f"{stack.base_url}/v1/simulations/{run_id}/observer/research-modes"

    ecology = httpx.get(
        base,
        params={
            "family": "ecology_changes",
            "boundary": boundary,
            "window_start": max(0, boundary - 32),
        },
        headers=inspection,
        timeout=60.0,
    )
    assert ecology.status_code == 200
    assert ecology.headers["cache-control"] == "no-store"
    ecology_body = ecology.json()
    assert ecology_body["family"] == "ecology_changes"
    assert ecology_body["evidence_class"] == "objective"
    assert ecology_body["availability"] in {"available", "partial", "disabled"}
    assert ecology_body["window_start"] == max(0, boundary - 32)

    denied = httpx.get(
        base,
        params={"family": "science_hypotheses", "boundary": boundary},
        headers=inspection,
        timeout=30.0,
    )
    assert denied.status_code in {401, 403}

    science = httpx.get(
        base,
        params={"family": "science_hypotheses", "boundary": boundary},
        headers=debug,
        timeout=60.0,
    )
    assert science.status_code == 200
    science_body = science.json()
    assert science_body["evidence_class"] == "subjective_evidence"
    assert science_body["availability"] in {
        "available",
        "partial",
        "disabled",
        "boundary_unavailable",
        "not_captured",
    }

    epidemic = httpx.get(
        base,
        params={
            "family": "epidemic_infections",
            "boundary": boundary,
        },
        headers=debug,
        timeout=60.0,
    )
    assert epidemic.status_code == 200, epidemic.text
    epidemic_body = epidemic.json()
    assert epidemic_body["evidence_class"] == "restricted_objective"
    assert epidemic_body["availability"] in {"available", "disabled"}

    events = httpx.get(
        f"{stack.base_url}/v1/simulations/{run_id}/observer/events",
        params={
            "event_type": "experiment_resolved",
            "from_tick": 0,
            "to_tick": max(0, boundary - 1),
            "limit": 25,
        },
        headers=inspection,
        timeout=60.0,
    )
    assert events.status_code == 200
    assert events.json()["event_window"] == {
        "from_tick": 0,
        "to_tick": max(0, boundary - 1),
    }


def test_v460_browser_research_modes_open_and_request(
    published_generational_stack: GenerationalStack,
) -> None:
    """The real Web client opens the workspace and issues one bounded scope."""

    stack = published_generational_stack
    sync_playwright = playwright_api()
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    run_id, boundary = expectation.run_id, expectation.boundary_tick
    _seed_hypothesis(stack, run_id=run_id, boundary=boundary)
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
                        f"v460_response path={urlsplit(response.url).path} "
                        f"status={response.status}"
                    )
                    if "research-modes" in response.url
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
            assert not any(
                str(item["path"]).endswith("/observer/research-modes")
                for item in requests
            ), "the closed workspace must issue no research traffic"
            page.keyboard.press("r")
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not any(
                str(item["path"]).endswith("/observer/research-modes")
                for item in requests
            ):
                page.wait_for_timeout(100)
            research = [
                item
                for item in requests
                if str(item["path"]).endswith("/observer/research-modes")
            ]
            assert research, "\n".join(console[-200:])
            assert any(
                "family=science_hypotheses" in str(item["query"])
                for item in research
            )
            assert any("boundary=" in str(item["query"]) for item in research)
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))


def test_v460_browser_research_modes_history(
    published_research_modes_stack: GenerationalStack,
) -> None:
    """SCIENCE and ECOLOGY draw real retained/replayed evidence across history."""

    stack = published_research_modes_stack
    run_id, boundary = _start_drought_run(stack)
    _seed_science_publications(
        stack,
        run_id=run_id,
        boundary=boundary,
        declared_location_id="loc-camp",
    )
    debug = {"x-palimpsest-token": stack.debug_token}
    inspection = {"x-palimpsest-token": stack.inspection_token}
    base = f"{stack.base_url}/v1/simulations/{run_id}/observer/research-modes"
    for family in (
        "science_hypotheses",
        "science_models",
        "science_diffusion",
        "science_theories",
    ):
        response = httpx.get(
            base,
            params={"family": family, "boundary": boundary},
            headers=debug,
            timeout=60.0,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["availability"] in {"available", "partial"}, body
        assert body["rows"], (family, body)
    earlier = httpx.get(
        base,
        params={"family": "science_hypotheses", "boundary": boundary - 1},
        headers=debug,
        timeout=60.0,
    )
    assert earlier.status_code == 200
    assert earlier.json()["availability"] == "boundary_unavailable"
    for family in ("ecology_changes", "ecology_disasters"):
        response = httpx.get(
            base,
            params={
                "family": family,
                "boundary": boundary,
                "window_start": 0,
            },
            headers=inspection,
            timeout=60.0,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["availability"] in {"available", "partial"}, body
        assert body["rows"], (family, body)

    sync_playwright = playwright_api()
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
            page.keyboard.press("Escape")
            if "research_focus_back" in _controls(console):
                _click(page, console, "research_focus_back")
                page.wait_for_timeout(300)
            assert not any(
                str(item["path"]).endswith("/observer/research-modes")
                for item in requests
            )
            page.keyboard.press("r")
            _wait_control_since(page, console, "research_mode_SCIENCE", 0)
            _click(page, console, "research_mode_SCIENCE")
            science = _wait_research_state(
                page,
                console,
                mode="SCIENCE",
                predicate=lambda values: "science_hypotheses=" in values["lanes"],
            )
            assert int(science["boundary"]) == boundary
            _wait_research_render(page, console, mode="SCIENCE", min_glyphs=1)

            _click(page, console, "research_mode_ECOLOGY")
            ecology = _wait_research_state(
                page,
                console,
                mode="ECOLOGY",
                predicate=lambda values: "ecology_changes=" in values["lanes"],
            )
            assert int(ecology["boundary"]) == boundary
            _wait_research_render(page, console, mode="ECOLOGY", min_glyphs=2)

            _click(page, console, "history_mode")
            _wait_exact(console, page, boundary)
            _seek_history_tick(page, console, 2)
            play_mark = len(console)
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not any(
                "research_history_play" in line
                for line in console[play_mark:]
            ):
                _click(page, console, "research_history_play")
                page.wait_for_timeout(300)
            assert any(
                "research_history_play" in line for line in console[play_mark:]
            ), "\n".join(console[-200:])
            _wait_for(
                console,
                page,
                lambda text: "research_history_step displayed=5" in text,
            )
            _wait_for(
                console,
                page,
                lambda text: "research_history_pause" in text,
            )
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))


def test_v460_browser_research_modes_agent_isolation(
    published_research_modes_stack: GenerationalStack,
) -> None:
    """A painted epidemic view clears and cancels privileged work on perspective."""

    stack = published_research_modes_stack
    run_id, boundary = _start_disease_run(stack)
    debug = {"x-palimpsest-token": stack.debug_token}
    inspection = {"x-palimpsest-token": stack.inspection_token}
    base = f"{stack.base_url}/v1/simulations/{run_id}/observer/research-modes"
    for family in (
        "epidemic_infections",
        "epidemic_symptoms",
        "epidemic_spread",
    ):
        params = {"family": family, "boundary": boundary}
        if family != "epidemic_infections":
            params["window_start"] = 0
        response = httpx.get(base, params=params, headers=debug, timeout=60.0)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["availability"] == "available", body
        assert body["rows"], (family, body)
    denied = httpx.get(
        base,
        params={
            "family": "epidemic_infections",
            "boundary": boundary,
        },
        headers=inspection,
        timeout=30.0,
    )
    assert denied.status_code in {401, 403}
    agent_visible = httpx.get(
        base,
        params={
            "family": "epidemic_infections",
            "boundary": boundary,
        },
        headers={
            "x-palimpsest-token": stack.env["PALIMPSEST_ACCEPT_AGENT_VISIBLE"]
        },
        timeout=30.0,
    )
    assert agent_visible.status_code in {401, 403}

    sync_playwright = playwright_api()
    console: list[str] = []
    requests: list[dict[str, object]] = []
    held: list[Any] = []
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
                f"{stack.base_url}/?run_id={run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate(page, console, stack)
            _wait_for(console, page, lambda text: "map_built" in text)
            _wait_for(console, page, lambda text: "version_loaded" in text)
            page.keyboard.press("Escape")
            if "research_focus_back" in _controls(console):
                _click(page, console, "research_focus_back")
                page.wait_for_timeout(300)
            page.keyboard.press("r")
            _wait_control_since(page, console, "research_mode_EPIDEMIC", 0)

            def _hold_spread(route: Any) -> None:
                if "family=epidemic_spread" in route.request.url:
                    held.append(route)
                    return
                route.continue_()

            page.route("**/observer/research-modes**", _hold_spread)
            _click(page, console, "research_mode_EPIDEMIC")
            _wait_research_state(
                page,
                console,
                mode="EPIDEMIC",
                predicate=lambda values: (
                    "epidemic_infections=available/" in values["lanes"]
                    and int(values["rows"]) > 0
                ),
            )
            _wait_research_render(page, console, mode="EPIDEMIC", min_glyphs=1)
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline and not held:
                page.wait_for_timeout(100)
            assert held, "\n".join(console[-200:])

            switch_mark = len(requests)
            _click(page, console, "perspective_agent_id")
            _paste(page, "agent-1")
            _click(page, console, "perspective_apply")
            _wait_for(
                console,
                page,
                lambda text: "perspective_entered agent_id=agent-1" in text,
            )
            _wait_for(
                console,
                page,
                lambda text: "cleared reason=perspective" in text,
            )
            cleared_at = len(console)
            held[0].abort()
            page.wait_for_timeout(1500)
            late = "\n".join(console[cleared_at:])
            assert "research_modes_state" not in late
            assert "research_modes_rendered" not in late
            assert "epidemic_" not in late
            assert not any(
                "/observer/research-modes" in str(item["path"])
                for item in requests[switch_mark:]
            )

            _click(page, console, "perspective_clear")
            _click(page, console, "perspective_agent_id")
            _paste(page, "agent-2")
            _click(page, console, "perspective_apply")
            _wait_for(
                console,
                page,
                lambda text: "perspective_entered agent_id=agent-2" in text,
            )
            assert any("map_built" in line for line in console)
            browser.close()
    except BaseException:
        pytest.fail(redact_secrets("\n".join(console[-2000:])))
