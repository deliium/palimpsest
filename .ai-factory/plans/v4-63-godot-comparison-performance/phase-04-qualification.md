# Phase 4: Browser qualification and handoff

Plan: [index.md](index.md) · Tasks: 10–12 · Depends on: Tasks 1–6 for comparison qualification; Tasks 7–9 additionally for dense rendering qualification

## Objective

Prove the end-to-end comparison and performance envelope on the pinned, exported, prebuilt Web observer, with separate evidence for authorization, correctness and responsiveness.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `tests/compose/test_observer_browser.py` | Published assets, pinned engine, Playwright ANGLE/SwiftShader and real observer boot. |
| `tests/compose/test_observer_culture_knowledge_browser.py`, `tests/compose/seed_observer_culture_knowledge.py`, `tests/compose/start_generational.py` | Authenticated real canvas and retained evidence using disposable durable runs and an optional mounted store. |
| `clients/godot-observer/tests/run_protocol.gd`, `clients/godot-observer/scripts/net/fixture_player.gd` | Existing headless registration and display-fixture entrypoint; fixture playback alone bypasses network ingress. |
| `docs/development.md` | Fresh class-registration pass, coverage-enabled Python suite, required Compose, pinned Web export commands and prerequisite reporting. |

## Files to Change

| Path | Action / role |
|---|---|
| `tests/compose/seed_observer_comparison.py`, `tests/compose/test_observer_comparison_browser.py`, `tests/compose/start_generational.py` | New trusted seeder and real auth comparison; extend fixture-only store mounts if needed. |
| `tests/compose/observer_dense_workload.py`, `tests/compose/test_observer_render_performance_browser.py` | New deterministic accepted-wire trace generator and repeatable browser latency, parity and bounds qualification. |
| `tests/integration/test_observer_comparison_publication.py`, `tests/architecture/test_observer_comparison_boundaries.py` | Durable publication/proof and dependency boundary checks. |
| `docs/godot-observer.md`, `docs/observer.md`, `docs/configuration.md`, `docs/development.md` | Research workflow, security, settings and qualification receipt through the docs checkpoint. |

## Task 10: Qualify exactness and published comparison

### Implementation steps and contracts

1. Build two real finalized runs of different horizons with retained evidence through `research_runner.observer_comparison_composition.run_and_publish_observer_comparison` and a private writable seeder mount paired with a read-only API mount. Start from native V3/V4 fixture specs; use admitted ordinary commands through existing deterministic intervention fixtures where native evidence must be guaranteed (e.g. use separate pair-group interactions for two overlapping candidates, a real accepted exchange, and an applied scheduled disaster). Use actual native detector IDs and journal/replay proof. Split positive evidence across compatible runs rather than force every channel onto one config; require a recorded fixture/family/scope matrix with at least one complete native value per lane for each scope type in the native tests, and paired browser values for at least population and one researcher-only family. Include confirmed zero, a missing observation, and a censored shock. Assert per-boundary anchor mismatch fails even when terminal proof matches; seed no run against a non-disposable database.
2. In Playwright against the tested runtime image, open **Compare** from the canvas, show both operands, change time/family, select a same-run candidate pair and a different-run pair, and exercise every tab's applicable coverage state. Check native values against the producer output, same-origin calls, stage/revision/gap labels, one shared time block across uneven pane pages, race/retry, unchanged primary cursor and continued map interaction. With distinct inspection/debug tokens, keep objective A visible while researcher B is denied; hold an authorized response, change credentials/perspective, then release it and assert no repaint. The repository has no per-run ACL; test closed requests and rejections across views and pinned identities. Run the usual asset checks and Web no-thread check.
3. Keep transport/protocol and trust pins asserted: no new event/command/result/runner versions, persistence migration, observer semantic types or metric catalog entries; assert accepted v1 frame/reducer semantics using existing regression fixtures. Assert new ports stay inward-facing and routers never import the producer or analysis. Prove rejected store corruption and mismatched durable head anchors at the trusted input boundary.

### Errors, tests, and acceptance

Missing prerequisites produce explicit `unexecuted` with reason; a skipped browser test is not a passed release gate. Run:

```sh
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_observer_comparison*.py tests/architecture/test_observer_comparison_boundaries.py
uv run --frozen --python 3.12.14 pytest -m integration -q tests/integration/test_observer_comparison_publication.py
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src
uv run --frozen --python 3.12.14 lint-imports
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-63-observer-web .
docker build -t palimpsest-api:v463 .
PALIMPSEST_API_IMAGE=palimpsest-api:v463 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --python 3.12.14 pytest -m compose -q tests/compose/test_observer_browser.py tests/compose/test_observer_comparison_browser.py
```

Set `PALIMPSEST_TEST_DATABASE_URL` for a disposable `palimpsest_test` database for integration, and use the existing test marks/coverage configuration. Use the existing stack prerequisites and attest the source and engine at measured qualification. Acceptance: the intended capability is usable from a fresh browser and retained/private data is authorized per operand.

## Task 11: Measure Web responsiveness under load

### Implementation steps and contracts

1. `observer_dense_workload.py` emits deterministic, protocol-valid 5,000 agents, 2,000 static icons (through real item/structure fields), both tightly packed and spread across valid locations, plus 10,000 ordered visible events with repeat and unplaced cases. Qualify the production client parse/frame/adopt path with the exact dense initial state, then deliver ≥1,000 events/sec for 10 seconds using a deterministic same-origin intercepted HTTP/WS trace. Split scenarios: uninterrupted burst with zoom and select/follow, paused overflow/reconnect with HTTP catch-up, and exact dense seek plus fresh live resumption. Replay HTTP frames, event pages, tick envelopes and disconnects with the same canonical occurrences; emit an independently computed expected cursor/model digest for each. Require receipt counts, exact final digest (calculated once outside timing), reconnect cursor and phase-specific expected state; request success alone does not prove all events passed the reducer. Round-trip against current wire validators, leaving production parser limits and frame schemas unchanged. Retain the separate real-stack comparison/boot lane; no direct scene mutation as a transport substitute.
2. Record browser `requestAnimationFrame` intervals, `PerformanceObserver` long tasks, producer-send timestamps, scripted input-to-ack timings, time until exact cursor and render presentation are stable, and sampled structural counters. Report separately for HTTP/hello JSON parse and frame adoption, initial render plan, sustained stream, and seek/catch-up; do not exclude the first dense frame by warming up with it inside the measured run. Use lightweight opt-in measurement probes or existing test diagnostics; no new production mutation hook. Count actual map rendering calls in a settled matched static frame with viewport rendering counters or WebGL draw-call instrumentation (same method on both revisions); do not substitute sprite count. Use 1280×800 CSS pixels, DPR 1, existing Chromium ANGLE/SwiftShader switches, a disposable warmup and three measured repetitions. Record environment, image, reference parent and engine version. A baseline timeout is not a fabricated draw-call number; run the separate static comparison or report the relative gate unqualified. Detect under-delivery from the harness and mark/re-run invalid repetitions rather than claiming the observer passed with a smaller workload.
3. Initial acceptance budgets for the reference qualification host (targets, not claims): all structural caps from Phase 3, no browser exception or lost/stale accepted event, final cursor converges within 5 seconds after final receipt, no post-bootstrap progress gap over 250 ms and steady-burst RAF p95 ≤50 ms. Require scripted zoom/filter/selection acknowledgement p95 ≤150 ms during burst, and at least 50% fewer map draw calls in the matched far-view static dense frame. Measure once with comparison open and recent data loaded, and once closed; both must pass absolute gates. Report status and measured percentiles per repetition and raw trace counts. Investigate the stage causing a miss; do not weaken thresholds or change the workload silently. Explicitly state device/renderer coverage; do not imply all hardware is qualified.
4. Recheck normal-sized and history/reconnect lanes via ordinary real fixtures: identical committed frame/seek/event identities and read-only interaction. Run a sustained soak repeating source resets/zoom/compare toggles and show bounded node/queue counts return to idle; no new redundant source connections.

### Errors, tests, and acceptance

Run `PALIMPSEST_API_IMAGE=palimpsest-api:v463 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --python 3.12.14 pytest -m compose -q tests/compose/test_observer_render_performance_browser.py` once Tasks 7–10 are complete. Distinguish overload/recovery, rejected fixture, browser hang, performance gate failure, and absent prerequisites. Use metadata-only performance artifacts outside the repository unless a project qualification receipt needs summary values. Acceptance: demonstrate responsive controls and exact eventual state with thousands of actual parsed objects/events, measured on the Web export.

## Task 12: Document and reconcile release scope

### Implementation steps and contracts

Through the required `$aif-docs` checkpoint document how to open Compare, choose subjects/views/revisions, read shared time blocks and interpret indicators and gaps. Explain existing deployment-wide credentials, independent objective/researcher revisions, and unplaced/censored/debug-only evidence. Include a runnable example using the supported `research_runner` composition entrypoint, the optional API environment and read-only mount, and the default zero-install prebuilt Web path with no store. Document actual workload budgets, observed evidence, verification commands and environment. Link delivery to M8 through the roadmap workflow only after verification; record unrelated pre-existing failures separately if encountered.

### Errors, tests, and acceptance

Check changed links and the endpoint/settings/units against implementation. Run the relevant documentation and compatibility checks plus `git diff --check`. The verification receipt must identify exact build, image, pins, passed checks, failed checks and unexecuted lanes; claim browser qualification only when executed successfully. Acceptance: a researcher can use the tool in an ordinary browser and understand data and display limitations without a composite score or inferred causality.

## Phase Risks and Mitigations

- Small fixtures prove semantics but not responsiveness; separate full transport load and authenticated real-stack proof are required.
- Headless machine results are reference measurements; report the environment and any unmet gates.

## Phase Completion Checklist

- Verify Tasks 10–12 and record measured outcomes before checklist completion.
