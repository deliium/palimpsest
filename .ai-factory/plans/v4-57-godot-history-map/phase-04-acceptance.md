# Phase 4: Replay parity, real Web acceptance, and documentation

Plan: [index.md](index.md)  
Tasks: 7–9  
Depends on: Phase 3 / Tasks 5–6

## Objective

Prove historical rendering through the shipped controls and export against independently
queried observer history, preserving legacy playback and the read-only trust boundary.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `clients/godot-observer/tests/run_protocol.gd` | Registers Godot headless suites, including observer playback and multiscale behavior. |
| `tests/compose/test_observer_civilization_browser.py`, `tests/compose/conftest.py` | Real Chromium input and `published_civilization_stack`; existing capture-off stack and generational helpers. |
| `tests/compose/start_civilization.py` | Durable 256-tick run with capture cadence 1 and explicitly checked movement receipts; the existing browser case expects 257 captured boundaries. |
| `clients/godot-observer/export/pins.env`, `.github/workflows/observer-image.yml` | Pinned `4.7.2-stable` Web export and required civilization browser file selection. |
| `docs/observer.md` §§ Demographic and generation projections, Bounded playback, V4 representations | Exact boundary and sidecar contracts. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `clients/godot-observer/tests/test_history_map_integration.gd`, `clients/godot-observer/tests/run_protocol.gd` | Create / modify | Drive composed UI/session/renderer and register the integration suite; earlier phases register their own suites. |
| `tests/compose/test_observer_civilization_browser.py` | Modify | Exercise real history and capture-off history in the existing required CI lane. |
| `docs/observer.md`, `docs/organization-lineage.md`, `docs/civilization-analytics.md`, `docs/godot-observer.md`, `docs/godot-civilization-overlays.md`, `docs/development.md` | Modify | Additive selectors, researcher behavior, exact evidence sources and limitations, acceptance commands. |

## Task 7: Prove exact replay and legacy playback parity

1. In `test_history_map_integration.gd`, drive the real session signals and history controls with accepted observer frame fixtures at 0 and consecutive boundaries that change occupancy, journey, and structure state. Read the map's rendered model independently of the slider text. Exercise forward, non-adjacent backward, repeated seeks, and generation/period jumps to the same tick. For a given accepted frame, assert the same location aggregates and exact journey endpoints on every path. At no point may an intermediate draw contain a blended value or destination occupancy for an in-flight participant. Do not use live observation recomputation as the parity oracle: compare to the historical observer state contract.
2. Cover open from live, from a full replay boundary with a resume cursor, and from a genuine event prefix; transport/parse failures; retry; fast seeks; and leaving history during a pending seek. First render a positive gated row, switch or revoke debug while another page is outstanding, and prove an old reply cannot restore the row. When replacing debug with a valid credential, only a matching reply under the new credential may restore it. Exercise inspection replacement and removal separately; no `state_live` or live socket is allowed while history owns the session. Check ordinary event-prefix seeks, V4-56 camera/lenses and live resume after exit. Add a typed retained gap between two captured boundaries: all three world frames remain exact, and at the gap the outer evidence rows are cleared instead of carried across.
3. Use transport doubles to count actual requests, maximum concurrency, and cache bounds under at least 50 alternating scrub inputs. Assert latest target wins and optional lane timeouts never block accepted objective frames. Assert read-only GETs, no raw events, no credential values in URLs, no scientific mutations or configuration changes.

**Verification:** Run `"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit` and `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; require `godot_protocol_tests failed=0`. Run `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/architecture tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py`. Expected: exact replay semantics and legacy regressions pass. Use allowlisted status, count and timing diagnostics only; no raw frames, marker text, credentials or evidence payloads.

## Task 8: Qualify the historical map in the prebuilt Godot Web export

1. Add `test_history_map_browser_real_replay` to the existing civilization browser file. Confirm HTML, JS, WASM and PCK are served and `/version` attests `4.7.2-stable`. Use the real durable published run and separately fetch the public state and generation markers. Select beginning, middle and terminal ticks, an admitted later-generation landing tick, and a deterministic period boundary. Assert independently returned observer summaries against drawn map summaries at each completed seek, including a backward seek and return to the same boundary. Use the real canvas controls and existing opt-in browser probe conventions (rectangles and render acknowledgments); never inject desired cursor, marker or layer state. If the existing producer does not contain a later-generation marker, use its existing companion generational fixture for that check and require a real positive marker there.
2. Require a **positive retained migration read** through the actual browser history lane. Find a real `JOURNEY_ARRIVED` in the producer's visible journal and select a covered boundary whose exact-B objective migration overlay independently returns the corresponding arrival count and endpoints. Assert the browser displays the row at that boundary, drops it outside the trailing receipt window, and never blends it into active journey state. Use the same event for the marker proof: enable Movement and exchange, navigate to its bounded marker page, verify the event's post-commit destination, then disable the category and verify the marker disappears. Do not require an emergent analytical candidate. This fixture intentionally captures every boundary; the internal gap is covered by Task 7, not asserted on this run.
3. Add `test_history_map_browser_capture_off` using `published_civilization_capture_off` and the existing generational run setup. Verify exact scrubbing with inspection alone, explicit retained-data unavailability and no optional debug GET until debug is configured. Grant and revoke debug and assert no old reply is accepted and the objective map remains; Task 7 separately proves clearing positive gated rows. Capture only method, route family, response status and local request counters for browser requests; assert no science write requests or credentials in URLs/local storage. Compare state/event identities before and after via independent inspection. During a burst with an artificially delayed browser read, verify the final canvas tick is the last requested tick and the view never presents stale evidence under the new row labels.

**Verification:** `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 PALIMPSEST_API_IMAGE="$IMAGE" PALIMPSEST_API_PUBLISH_PORT=8080 uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q tests/compose/test_observer_civilization_browser.py`. Use an attested image from the existing workflow; both new cases must execute without skips for Web acceptance. Missing prerequisites are unexecuted. Collect seek-to-exact-render timing as a diagnostic, not a universal throughput promise. No runtime logging beyond allowlisted counts, fixed statuses and durations.

## Task 9: Document navigation and evidence semantics

1. Run the mandatory `aif-docs` checkpoint. Document mode entry/exit, requested versus displayed tick, generation admission versus pedigree, fixed and named period controls, deterministic event-to-boundary links, and marker preferences. Explain the optional paired inclusive selector, response window confirmation and cursor/paging rules in `docs/observer.md`, and prebuilt Web deployment and existing credentials in `docs/godot-observer.md`. Document the three optional filtered-reader selectors in their existing contract pages (`docs/observer.md`, `docs/organization-lineage.md`, `docs/civilization-analytics.md`), including preservation of unfiltered queries.
2. Document exact-boundary snapshots, selected comparison boundary, window coverage, all nine source and evidence classes, debug/capture prerequisites, incomplete/unplaced data, marker pagination caps, and why the client shows an unavailable state rather than filling history. State the distinction between replayed objective state and separately published analytical claims. Document the actual headless, Python and browser commands and their execution status.

**Verification:** `git diff --check`, headless command from Task 7, and browser command from Task 8. Compare all named controls/statuses with the implementation and ensure legacy protocol/export instructions still apply. No new runtime logging.

## Phase Risks and Mitigations

- A mocked browser frame can hide real export/input problems: require real WebGL input and independent verified replay GETs.
- An emergent result is not guaranteed by a seed: use real runs for temporal/coverage parity and typed headless cases for positive render semantics.

## Phase Completion Checklist

- Required headless, compatibility and real browser lanes pass for certification.
- Documentation matches implemented controls and exact coverage; update Tasks 7–9 in `index.md` only.
