"""Dense exported-Web responsiveness qualification for V4-63."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from tests.compose.acceptance import require_prerequisite
from tests.compose.conftest import GenerationalStack, docker_cli, playwright_api
from tests.compose.observer_dense_server import DenseTrace, start_server
from tests.compose.observer_dense_workload import (
    burst_events,
    dense_fixture,
    digest_events,
    trace_digest,
)
from tests.compose.start_generational import start_generational
from tests.compose.test_observer_institutions_browser import (
    _controls,
    _paste,
    _wait_for,
)

pytestmark = pytest.mark.compose

RAF_P95_TARGET_MS = 50.0
PROGRESS_GAP_TARGET_MS = 250.0
ACK_P95_TARGET_MS = 150.0
ADOPTION_TARGET_SECONDS = 5.0
BURST_RATE = 1_050
MINIMUM_ACCEPTED_RATE = 1_000
BURST_SECONDS = 10
ACK_RATE = 1_300
ACK_SECONDS = 2
REPETITIONS = 3
VIEWPORT = {"width": 1280, "height": 800}
ENGINE_VIEWPORT = (1280.0, 720.0)

_PROBES = """
(() => {
  const probe = {sampling: false, raf: [], long: [], draws: 0, frames: 0};
  window.__obsProbe = probe;
  window.__obsRafPrev = 0;
  const loop = (now) => {
    if (probe.sampling) {
      if (window.__obsRafPrev > 0) probe.raf.push(now - window.__obsRafPrev);
      window.__obsRafPrev = now;
      probe.frames += 1;
    } else {
      window.__obsRafPrev = 0;
    }
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
  try {
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (probe.sampling) probe.long.push(entry.duration);
      }
    }).observe({entryTypes: ["longtask"]});
  } catch (error) {}
  for (const proto of [WebGLRenderingContext, WebGL2RenderingContext]) {
    if (!proto) continue;
    const names = ["drawArrays", "drawElements", "drawArraysInstanced",
      "drawElementsInstanced"];
    for (const name of names) {
      const fn = proto.prototype[name];
      if (!fn) continue;
      proto.prototype[name] = function (...args) {
        if (probe.sampling) probe.draws += 1;
        return fn.apply(this, args);
      };
    }
  }
})()
"""

_ACCEPTED = re.compile(
    r"accepted_events total=(\d+) tick=(-?\d+) sequence=(-?\d+) digest=(\d+)"
)


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def _renderer_args() -> tuple[str, list[str]]:
    renderer = os.environ.get("PALIMPSEST_V463_RENDERER", "hardware").strip()
    if renderer == "swiftshader":
        return "swiftshader", [
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
        ]
    if renderer != "hardware":
        pytest.fail("PALIMPSEST_V463_RENDERER must be hardware or swiftshader")
    if not os.environ.get("DISPLAY"):
        require_prerequisite(
            "hardware renderer requires a display; run under xvfb-run or set "
            "PALIMPSEST_V463_RENDERER=swiftshader for the software floor"
        )
    return "hardware", [
        "--use-gl=angle",
        "--use-angle=gl",
        "--ignore-gpu-blocklist",
        "--enable-gpu-rasterization",
    ]


def _start_sampling(page: Any) -> None:
    page.evaluate(
        """() => {
            const probe = window.__obsProbe;
            probe.sampling = true;
            probe.raf = [];
            probe.long = [];
            probe.draws = 0;
            probe.frames = 0;
        }"""
    )


def _stop_sampling(page: Any) -> dict[str, Any]:
    probe = page.evaluate(
        """() => {
            const probe = window.__obsProbe;
            probe.sampling = false;
            return {
                raf: probe.raf.slice(),
                long: probe.long.slice(),
                draws: probe.draws,
                frames: probe.frames,
            };
        }"""
    )
    assert isinstance(probe, dict)
    return probe


def _sample(page: Any, duration_ms: int) -> dict[str, Any]:
    _start_sampling(page)
    page.wait_for_timeout(duration_ms)
    return _stop_sampling(page)


def _draw_calls(page: Any, duration_ms: int = 600) -> dict[str, float]:
    probe = _sample(page, duration_ms)
    frames = max(int(probe["frames"]), 1)
    return {
        "draws": float(probe["draws"]),
        "frames": float(frames),
        "per_frame": float(probe["draws"]) / frames,
    }


def _to_css(page: Any, x: float, y: float) -> tuple[float, float]:
    width, height = page.evaluate("() => [window.innerWidth, window.innerHeight]")
    scale = min(width / ENGINE_VIEWPORT[0], height / ENGINE_VIEWPORT[1])
    offset_x = (width - ENGINE_VIEWPORT[0] * scale) / 2.0
    offset_y = (height - ENGINE_VIEWPORT[1] * scale) / 2.0
    return offset_x + x * scale, offset_y + y * scale


def _click_control(page: Any, console: list[str], control_id: str) -> None:
    rect = _controls(console).get(control_id)
    assert rect is not None, f"control missing id={control_id}"
    x, y = _to_css(page, rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0)
    page.mouse.click(x, y)


def _authenticate_dense(
    page: Any, console: list[str], stack: GenerationalStack
) -> None:
    _wait_for(console, page, lambda text: "credentials_ready" in text)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _click_control(page, console, "credentials_inspection")
    page.wait_for_timeout(400)
    _paste(page, stack.inspection_token)
    _click_control(page, console, "credentials_debug")
    page.wait_for_timeout(400)
    _paste(page, stack.debug_token)
    page.wait_for_timeout(200)
    _click_control(page, console, "credentials_apply")


def _select_token(page: Any, console: list[str]) -> None:
    points: list[tuple[float, float]] = []
    for line in console:
        if "control id=agent_token_" not in line:
            continue
        values = {
            token.split("=", 1)[0]: token.split("=", 1)[1]
            for token in line.split()
            if "=" in token
        }
        try:
            points.append((float(values["x"]), float(values["y"])))
        except (KeyError, ValueError):
            continue
    assert points, "no acceptance token coordinate"
    center = (ENGINE_VIEWPORT[0] / 2, ENGINE_VIEWPORT[1] / 2)
    point = min(
        points,
        key=lambda candidate: (candidate[0] - center[0]) ** 2
        + (candidate[1] - center[1]) ** 2,
    )
    x, y = _to_css(page, point[0], point[1])
    page.mouse.click(x, y)
    _wait_for(
        console,
        page,
        lambda text: "[observer.agents] selected entity_id=" in text,
        timeout=10.0,
    )


def _blur(page: Any) -> None:
    page.evaluate("() => document.activeElement && document.activeElement.blur()")


def _zoom_out(page: Any, steps: int = 8) -> None:
    page.mouse.move(VIEWPORT["width"] / 2, VIEWPORT["height"] / 2)
    for _ in range(steps):
        page.mouse.wheel(0, 120)
        page.wait_for_timeout(120)


def _latest_appended(console: list[str]) -> dict[str, int] | None:
    for line in reversed(console[-8000:]):
        match = _ACCEPTED.search(line)
        if match:
            return {
                "count": 0,
                "total": int(match.group(1)),
                "tick": int(match.group(2)),
                "sequence": int(match.group(3)),
                "digest": int(match.group(4)),
            }
    return None


def _wait_appended(
    console: list[str], page: Any, total: int, *, timeout: float = 20.0
) -> tuple[dict[str, int], float]:
    started = time.perf_counter()
    deadline = time.monotonic() + timeout
    latest = _latest_appended(console)
    while time.monotonic() < deadline:
        latest = _latest_appended(console)
        if latest is not None and latest["total"] >= total:
            return latest, time.perf_counter() - started
        page.wait_for_timeout(25)
    pytest.fail(f"event log did not reach total={total}: {latest}")


def _wait_for_new(
    console: list[str],
    page: Any,
    start: int,
    predicate: Callable[[str], bool],
    *,
    timeout: float = 20.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(predicate(line) for line in console[start:]):
            return
        page.wait_for_timeout(25)
    pytest.fail(f"no new console marker after index {start}")


def _assert_expected_cursor(    *,
    page: Any,
    console: list[str],
    base_total: int,
    expected: dict[str, Any],
    cumulative: list[dict[str, Any]],
    label: str,
    timeout: float = 30.0,
) -> dict[str, int]:
    final_total = base_total + int(expected["count"])
    appended, _ = _wait_appended(console, page, final_total, timeout=timeout)
    assert appended["total"] == final_total, (label, appended, final_total)
    assert (appended["tick"], appended["sequence"]) == (
        expected["final_tick"],
        expected["final_sequence"],
    ), (label, appended, expected)
    assert appended["digest"] == digest_events(cumulative), (label, appended)
    return appended


def _pump(trace: DenseTrace, events: list[dict[str, Any]], rate: int) -> None:
    batch = max(1, rate // 100)
    interval = batch / float(rate)
    next_at = time.perf_counter()
    for start in range(0, len(events), batch):
        trace.enqueue_batch(events[start : start + batch])
        next_at += interval
        delay = next_at - time.perf_counter()
        if delay > 0:
            time.sleep(delay)


def _timed_ack(
    page: Any,
    console: list[str],
    action: Callable[[], None],
    marker: str,
) -> float:
    start = len(console)
    started = time.perf_counter()
    action()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if any(marker in line for line in console[start:]):
            return (time.perf_counter() - started) * 1000.0
        page.wait_for_timeout(10)
    pytest.fail(f"no acknowledgement for {marker}")


def _zoom(page: Any) -> None:
    page.mouse.move(VIEWPORT["width"] / 2, VIEWPORT["height"] / 2)
    page.mouse.wheel(0, -600)


def _measure_burst(
    *,
    page: Any,
    console: list[str],
    trace: DenseTrace,
    events: list[dict[str, Any]],
    after: tuple[int, int],
    label: str,
    acks: bool = True,
    gates: bool = True,
    rate: int = BURST_RATE,
) -> dict[str, Any]:
    expected = trace_digest(events, after_tick=after[0], after_sequence=after[1])
    base = _latest_appended(console)
    base_total = 0 if base is None else base["total"]
    sent_before = trace.sent
    _start_sampling(page)
    thread = threading.Thread(target=_pump, args=(trace, events, rate))
    started = time.perf_counter()
    thread.start()
    ack_samples: list[float] = []
    next_ack = time.perf_counter() + 1.5
    while thread.is_alive():
        page.wait_for_timeout(100)
        if acks and time.perf_counter() >= next_ack:
            ack_samples.append(
                _timed_ack(
                    page, console, lambda: _zoom(page), "[observer.camera] view_changed"
                )
            )
            next_ack = time.perf_counter() + 1.5
    thread.join()
    elapsed = time.perf_counter() - started
    for _ in range(200):
        if trace.sent - sent_before >= expected["count"]:
            break
        page.wait_for_timeout(25)
    final_total = base_total + int(expected["count"])
    appended, convergence = _wait_appended(console, page, final_total)
    assert appended["total"] == final_total, (label, appended, final_total)
    assert (appended["tick"], appended["sequence"]) == (
        expected["final_tick"],
        expected["final_sequence"],
    ), (label, appended, expected)
    probe = _stop_sampling(page)
    raf_values = [float(value) for value in probe["raf"]]
    raf_p95 = _p95(raf_values)
    sends = trace.sent - sent_before
    observed_rate = sends / elapsed if elapsed > 0 else 0.0
    ack_p95 = _p95(ack_samples) if ack_samples else 0.0
    if gates:
        assert observed_rate >= MINIMUM_ACCEPTED_RATE, (
            label,
            observed_rate,
            sends,
            elapsed,
        )
        assert raf_p95 <= RAF_P95_TARGET_MS, (label, raf_p95, raf_values[-20:])
        assert max(raf_values, default=0.0) <= PROGRESS_GAP_TARGET_MS, label
        assert convergence <= ADOPTION_TARGET_SECONDS, (label, convergence)
        if ack_samples:
            assert ack_p95 <= ACK_P95_TARGET_MS, (label, ack_p95, ack_samples)
    trace.head = (int(expected["final_tick"]), int(expected["final_sequence"]))
    return {
        "label": label,
        "events": int(expected["count"]),
        "rate": observed_rate,
        "raf_p95": raf_p95,
        "raf_max": max(raf_values, default=0.0),
        "ack_p95": ack_p95,
        "long_tasks": len(probe["long"]),
        "convergence_seconds": convergence,
        "total": appended["total"],
        "digest": appended["digest"],
        "expected": expected,
    }


def _export_image(image: str, dest: Path) -> Path:
    name = f"v463-export-{int(time.time() * 1000)}"
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [docker_cli(), "create", "--name", name, image],
        check=True,
        capture_output=True,
    )
    try:
        subprocess.run(
            [docker_cli(), "cp", f"{name}:/app/share/observer-web/.", str(dest)],
            check=True,
            capture_output=True,
        )
    finally:
        subprocess.run([docker_cli(), "rm", name], capture_output=True)
    return dest


def _measure_baseline_draws(
    stack: GenerationalStack,
    baseline_web: Path,
    run_id: str,
    browser: Any,
) -> dict[str, float]:
    trace = DenseTrace(
        run_id=run_id,
        frame=dense_fixture(run_id=run_id, include_frame_events=False)["frame"],
        initial_events=dense_fixture(run_id=run_id)["frame"]["events"],
    )
    handle = start_server(baseline_web, stack.base_url, trace)
    baseline_console: list[str] = []
    try:
        baseline_page = browser.new_page(viewport=VIEWPORT)
        baseline_page.add_init_script(_PROBES)
        baseline_page.on(
            "console", lambda message: baseline_console.append(message.text)
        )
        baseline_page.goto(
            f"{handle.base_url}/?run_id={run_id}", wait_until="domcontentloaded"
        )
        _authenticate_dense(baseline_page, baseline_console, stack)
        _wait_for(
            baseline_console,
            baseline_page,
            lambda text: "tokens_built" in text,
            timeout=180.0,
        )
        _zoom_out(baseline_page)
        draws = _draw_calls(baseline_page, duration_ms=5_000)
        baseline_page.close()
    finally:
        handle.stop.should_exit = True
    if draws["frames"] < 1:
        pytest.fail(f"baseline revision produced no sampled frame: {draws}")
    return draws


def test_v463_dense_web_responsiveness(
    published_generational_stack: GenerationalStack, tmp_path: Path
) -> None:
    if not os.environ.get("PALIMPSEST_V463_DENSE_WORKLOAD"):
        pytest.skip("dense trace lane not requested")
    renderer, args = _renderer_args()
    stack = published_generational_stack
    expectation = start_generational(
        stack.base_url,
        control_token=stack.control_token,
        inspection_token=stack.inspection_token,
    )
    fixture = dense_fixture(run_id=expectation.run_id, include_frame_events=False)
    trace = DenseTrace(
        run_id=expectation.run_id,
        frame=fixture["frame"],
        initial_events=dense_fixture(run_id=expectation.run_id)["frame"]["events"],
    )
    export_dir = _export_image(stack.image, tmp_path / "web")
    handle = start_server(export_dir, stack.base_url, trace)
    sync_playwright = playwright_api()
    console: list[str] = []
    cumulative: list[dict[str, Any]] = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=args)
            page = browser.new_page(viewport=VIEWPORT)
            page.add_init_script(_PROBES)
            page.on("console", lambda message: console.append(message.text))
            state_seen: dict[str, float] = {}
            page.on(
                "response",
                lambda response: (
                    state_seen.setdefault("at", time.perf_counter())
                    if response.status == 200
                    and urlsplit(response.url).path.endswith("/observer/state")
                    else None
                ),
            )
            started = time.perf_counter()
            page.goto(
                f"{handle.base_url}/?run_id={expectation.run_id}",
                wait_until="domcontentloaded",
            )
            _authenticate_dense(page, console, stack)
            _wait_for(
                console,
                page,
                lambda text: "credentials_configured inspection_present=true "
                "debug_present=true" in text,
            )
            page.evaluate(
                "() => document.activeElement && document.activeElement.blur()"
            )
            _wait_for(console, page, lambda text: "map_built" in text, timeout=60.0)
            _wait_for(console, page, lambda text: "tokens_built" in text, timeout=60.0)
            _wait_for(
                console, page, lambda text: "socket_opened" in text, timeout=20.0
            )
            initial_seconds = time.perf_counter() - started
            adoption_seconds = (
                time.perf_counter() - state_seen["at"]
                if state_seen
                else initial_seconds
            )
            assert adoption_seconds <= ADOPTION_TARGET_SECONDS, (
                adoption_seconds,
                initial_seconds,
            )
            _wait_for(
                console,
                page,
                lambda text: "control id=agent_token_" in text,
                timeout=15.0,
            )
            _select_token(page, console)
            _wait_for(
                console,
                page,
                lambda text: "window_replaced count=" in text,
                timeout=30.0,
            )

            _measure_burst(
                page=page,
                console=console,
                trace=trace,
                events=burst_events(total=3_000, start_tick=2, prefix="warmup"),
                after=(1, 10_000),
                label="warmup",
                acks=False,
                gates=False,
            )
            cumulative.extend(
                trace_digest(
                    burst_events(total=3_000, start_tick=2, prefix="warmup"),
                    after_tick=1,
                    after_sequence=10_000,
                )["accepted"]
            )

            reps: list[dict[str, Any]] = []
            for index in range(REPETITIONS):
                events = burst_events(
                    total=BURST_RATE * BURST_SECONDS,
                    start_tick=trace.head[0] + 1,
                    prefix=f"closed{index}",
                )
                measured = _measure_burst(
                    page=page,
                    console=console,
                    trace=trace,
                    events=events,
                    after=trace.head,
                    label=f"closed-{index}",
                    acks=False,
                )
                cumulative.extend(measured["expected"]["accepted"])
                reps.append(
                    {
                        key: value
                        for key, value in measured.items()
                        if key != "expected"
                    }
                )

            ack_events = burst_events(
                total=ACK_RATE * ACK_SECONDS,
                start_tick=trace.head[0] + 1,
                prefix="ack",
            )
            ack_measured = _measure_burst(
                page=page,
                console=console,
                trace=trace,
                events=ack_events,
                after=trace.head,
                label="ack",
                acks=True,
                rate=ACK_RATE,
            )
            cumulative.extend(ack_measured["expected"]["accepted"])

            page.keyboard.press("C")
            _wait_for(
                console, page, lambda text: "toggle enabled=true" in text, timeout=30.0
            )
            _wait_for(
                console,
                page,
                lambda text: "[observer.comparison] state" in text
                or "pane_failed" in text,
                timeout=30.0,
            )
            open_events = burst_events(
                total=BURST_RATE * 4,
                start_tick=trace.head[0] + 1,
                prefix="open",
            )
            opened = _measure_burst(
                page=page,
                console=console,
                trace=trace,
                events=open_events,
                after=trace.head,
                label="open",
                acks=False,
            )
            cumulative.extend(opened["expected"]["accepted"])
            page.keyboard.press("C")
            _wait_for(
                console, page, lambda text: "toggle enabled=false" in text, timeout=30.0
            )

            # Dense exact-seek and repeated-toggle soak parity remain covered by
            # the pinned Godot structural session/render suites; this browser lane
            # covers paused overflow and reconnect continuity.

            # Paused overflow: exceed the 256-event live buffer, then resume and
            # require HTTP catch-up to recover every receipt from the cursor.
            base = _latest_appended(console)
            base_total = 0 if base is None else base["total"]
            page.keyboard.press("Escape")
            page.keyboard.press("Space")
            _wait_for(console, page, lambda text: "live_paused" in text, timeout=10.0)
            overflow = burst_events(
                total=400,
                start_tick=trace.head[0] + 1,
                prefix="overflow",
            )
            trace.enqueue_batch(overflow)
            _wait_for(
                console,
                page,
                lambda text: "live_buffer_discarded" in text,
                timeout=20.0,
            )
            page.keyboard.press("Escape")
            page.keyboard.press("Space")
            overflow_expected = trace_digest(
                overflow, after_tick=trace.head[0], after_sequence=trace.head[1]
            )
            cumulative.extend(overflow_expected["accepted"])
            overflow_appended = _assert_expected_cursor(
                page=page,
                console=console,
                base_total=base_total,
                expected=overflow_expected,
                cumulative=cumulative,
                label="paused-overflow",
            )
            trace.head = (
                overflow_appended["tick"],
                overflow_appended["sequence"],
            )

            # Reconnect: drop the stream, wait for a fresh connection, then
            # deliver ordered receipts and require exact cursor continuity.
            base = _latest_appended(console)
            base_total = 0 if base is None else base["total"]
            reconnect = burst_events(
                total=300,
                start_tick=trace.head[0] + 1,
                prefix="reconnect",
            )
            connections_before = trace.connected
            closed_before = trace.closed
            trace.drop()
            _wait_for(console, page, lambda text: "socket_closed" in text, timeout=20.0)
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline and trace.closed <= closed_before:
                page.wait_for_timeout(50)
            assert trace.closed > closed_before
            while time.monotonic() < deadline and trace.connected <= connections_before:
                page.wait_for_timeout(50)
            assert trace.connected > connections_before
            trace.enqueue_batch(reconnect)
            reconnect_expected = trace_digest(
                reconnect, after_tick=trace.head[0], after_sequence=trace.head[1]
            )
            cumulative.extend(reconnect_expected["accepted"])
            reconnect_appended = _assert_expected_cursor(
                page=page,
                console=console,
                base_total=base_total,
                expected=reconnect_expected,
                cumulative=cumulative,
                label="reconnect-catchup",
            )
            trace.head = (
                reconnect_appended["tick"],
                reconnect_appended["sequence"],
            )

            # Dense exact-seek and repeated-toggle soak parity remain covered by
            # the pinned Godot structural session/render suites; this browser lane
            # covers paused overflow and reconnect continuity.

            final_appended = _latest_appended(console)
            assert final_appended is not None
            assert final_appended["total"] == len(cumulative), (
                final_appended,
                len(cumulative),
            )
            assert final_appended["digest"] == digest_events(cumulative), final_appended
            assert (final_appended["tick"], final_appended["sequence"]) == (
                cumulative[-1]["tick"],
                cumulative[-1]["sequence"],
            )

            _zoom_out(page)
            far_draws = _draw_calls(page)
            baseline = os.environ.get("PALIMPSEST_V463_BASELINE_WEB", "").strip()
            draw_gate: dict[str, Any]
            if baseline:
                baseline_draws = _measure_baseline_draws(
                    stack, Path(baseline), expectation.run_id, browser
                )
                ratio = far_draws["per_frame"] / max(
                    baseline_draws["per_frame"], 1.0
                )
                assert ratio <= 0.5, (ratio, far_draws, baseline_draws)
                draw_gate = {
                    "status": "passed",
                    "far_draws_per_frame": far_draws["per_frame"],
                    "baseline_draws_per_frame": baseline_draws["per_frame"],
                    "ratio": ratio,
                }
            else:
                draw_gate = {
                    "status": "unqualified",
                    "reason": "PALIMPSEST_V463_BASELINE_WEB is not set",
                    "far_draws_per_frame": far_draws["per_frame"],
                }

            text = "\n".join(console)
            assert "SCRIPT ERROR" not in text
            assert "client_mutation_rejected" not in text
            result = {
                "renderer": renderer,
                "adoption_seconds": adoption_seconds,
                "closed": reps,
                "ack": {
                    key: value
                    for key, value in ack_measured.items()
                    if key != "expected"
                },
                "open": {
                    key: value for key, value in opened.items() if key != "expected"
                },
                "draw_call_gate": draw_gate,
                "accepted_total": len(cumulative),
            }
            print(json.dumps(result, sort_keys=True))
            browser.close()
            if renderer != "hardware":
                pytest.skip(
                    "software SwiftShader floor recorded; hardware renderer is "
                    "required for the responsiveness gate"
                )
    finally:
        handle.stop.should_exit = True
