# Phase 3: Compatibility, Web acceptance and documentation

Plan: [index.md](index.md)  
Tasks: 7–9  
Depends on: Phase 2 / Tasks 4–6

## Objective

Prove the five-lens experience in the real prebuilt Web export, including a
capture-off run and a trusted produced history, and document exactly what
each lens can and cannot assert.

## Current-Code Evidence

| Path | Symbols or sections | Why it matters |
|---|---|---|
| `clients/godot-observer/export/pins.env`, `clients/godot-observer/project.godot`, `clients/godot-observer/export_presets.cfg` | `GODOT_VERSION=4.7.2-stable`, Compatibility project, Web preset | Use the same editor, GDScript and Web templates. |
| `.github/workflows/observer-image.yml` | pinned headless protocol job, image checks, required client acceptance/no skips | Existing CI already supplies the prebuilt, editor-free image and runs the target browser file. |
| `tests/compose/test_observer_civilization_browser.py`, `tests/compose/conftest.py` | `_controls`, `_click`, `_wait_for`, `published_civilization_stack`, `seed_civilization` | Real browser input and trusted durable producer; existing capture-off setup and asset checks. |
| `tests/compose/start_civilization.py`, `src/api/observer_service.py` | `start_civilization`, `resolve_objective_history` | The producer guarantees a terminal boundary, not a suitable agent receipt there; the last event of a tick normalizes to the next full boundary. |
| `clients/godot-observer/scripts/view/world_view.gd`, `clients/godot-observer/scripts/net/session.gd` | `semantic_digest`, `playback_snapshot` | Prove render-only behavior and bound work without dumping evidence. |
| `clients/godot-observer/tests/test_civilization_playback.gd`, `tests/unit/test_observer_scale_mirror.py` | accepted-frame playback and semantic parity; mirrored scale thresholds | Existing regressions that must remain green. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `clients/godot-observer/tests/test_multiscale_navigation.gd`, `clients/godot-observer/tests/test_multiscale_rendering.gd`, `clients/godot-observer/tests/test_multiscale_source.gd` | Modify | Exercise the same normal UI/session/world lifecycle end-to-end. |
| `clients/godot-observer/scripts/ui/multiscale_panel.gd`, `clients/godot-observer/scripts/view/multiscale_layer.gd` | Modify | Add safe acceptance instrumentation and bounded input/render counters. |
| `tests/compose/test_observer_civilization_browser.py` | Modify | Add named real-history and capture-off Web cases to existing required CI selection. |
| `docs/godot-observer.md`, `docs/godot-civilization-overlays.md`, `docs/development.md` | Modify | Document lenses, source/coverage rules, and repeatable acceptance commands. |

## Task 7: Prove compatibility and presentation-only behavior

### Intent and implementation

1. In the headless suite, drive the actual composition entry points with an
   accepted full frame, a partial prefix and a cold source replacement. At
   each cursor switch lenses during paused/playback states, rapid seek A → B
   → A, and branch/run replacement. Compare accepted frame cursor, canonical
   world semantics, existing playback detail/transport settings, and reducer
   output through a matched event stream with the scale bar untouched versus
   exercised. Exclude only camera, scale chrome, and new display-only state
   from the equality. Preserve event seek/focus and coarse hit behavior.
2. Assert no new HTTP calls for frame or mutation because of a scale switch
   (the allowed bounded GETs are Task 4 and Task 5 only). Run a credential
   replacement/revocation race with queued and completed old responses;
   neither old rows nor old availability can reappear. Check offline and
   unsupported V4 discovery paths. Preserve population profile parity.
3. Expose existing-style opt-in browser control rectangles and a one-per-
   transition rendered marker during verification only. Use a monotonic
   local transition number, lens, section/coverage codes, glyph/link/label
   counts, camera transition state and request in-flight/queue counters.
   Emit a `lens rendered` marker only after the new lens has drawn, on a
   path active for Agent/Location as well as the coarse layer;
   emit a separate camera settled/interrupted marker. No credentials,
   owner/subject IDs, row data, event payloads, or raw cursors in new logs.

### Contract, failures and verification

- Reuse accepted-frame semantics for any comparison/digest; do not add scale
  to scientific input, runner result, replay hashes, API/observer protocol,
  or persistence. Source: Original Request and `.ai-factory/ARCHITECTURE.md`
  §§ Objective authority and runtime, Versioned Extension Contract.
- Run the pinned headless editor registration and protocol suite from Task 9,
  then `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/architecture tests/unit/test_observer_scale_mirror.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py`.
  Expect transport/cursor/semantics parity and no protocol or legacy-profile
  change; a failure blocks browser certification.

## Task 8: Qualify the published zero-install Web experience

### Intent and implementation

1. Add `test_multiscale_browser_real_history` to
   `tests/compose/test_observer_civilization_browser.py`. Reuse
   `published_civilization_stack` and ordinary `seed_civilization(stack)`
   (the `civ-real-` durable run, terminal boundary 256). Verify actual
   HTML/JS/WASM/PCK and `/version` export engine `4.7.2-stable`; drive the WebGL
   canvas via real UI controls and keyboard instead of injecting lens state
   or screenshots as a substitute. Obtain the test scope independently with
   inspection GETs: page the visible journal (50 rows per page, at most 32
   pages within the producer horizon) in ascending order. Choose the first
   actor/target receipt with a later visible sequence in the same tick and
   a body present at its following full boundary. Confirm both the explicit
   prefix and the full boundary through state GETs. The body must have a
   mapped location and region there for the drill test. Assert this
   prerequisite with a scrubbed diagnostic if it fails; do not substitute a
   final-event seek or skip. Use the matching location-map GET to assert
   physical counts. Terminal boundary 256 validates the producer and
   publication; it is not assumed to contain a usable live body and event.
2. Traverse Agent → Location → Settlement → Region → World and back using
   controls, scope targets and at least one coarse-glyph drill. Check an
   individual event matches the independently selected receipt at the
   following full boundary, its row seeks to the genuine prefix, the
   later same-tick event stays out of the visible result set, and
   prefix scope clears retained evidence. The same round trip at a full
   boundary does not seek, and the matched return preserves selection. Probe
   one interrupted camera transition and an optical zoom that leaves lens
   unchanged. Test the source capability and correct coverage against the
   real produced history rather than demanding a particular emergent
   institution, organization, or trade corridor. Positive exact-pinned
   analytical and claims rendering uses constructed, typed headless fixtures
   from Tasks 5–6 if absent in the real run; label those as presentation proofs.
3. Add `test_multiscale_browser_capture_off` in the same file, using the
   existing capture-off stack and `start_generational` helper. Open every
   lens with inspection only, check objective facts and truthful unavailable
   lanes, then apply/revoke debug and verify no rows or old replies survive.
   Observe only GET for `/v1/` from the browser; distinguish inspection vs
   debug by equality checks in memory and redact assertions/logs. Assert
   no credentials in URLs or browser storage, no disease/raw-event routes,
   and no new frame/seek call caused by switching lenses.
4. In the real-history case take 20 warmed actual UI lens transitions at a
   fixed paused boundary and assert control-to-first-render p95 ≤250 ms
   (order statistic 19 of 20), without waiting on optional HTTP. Measure
   camera settling separately: one non-interrupted 220 ms tween completes
   within 500 ms on the warmed runner. Exercise 50 rapid alternating
   presentation switches and a delayed GET while playback/seek advances.
   Assert one in-flight multiscale read, one latest pending scope, configured
   row/render caps, and final rows belong to the newest accepted scope.
   No scale data may delay an accepted playback frame.

### Contract, failures and verification

- Reuse the workflow's required browser file and pinned image job. Existing
  stack bootstrap writes for test setup are outside browser network assertions;
  compare browser traffic only. Do not change `export/pins.env`, Web
  compatibility options, runtime assets, CI image build or `run.sh` launch
  requirements. Source: Original Request; `.github/workflows/observer-image.yml`
  required client acceptance; `docs/development.md` civilization acceptance.
- Run `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 PALIMPSEST_API_IMAGE="$IMAGE" PALIMPSEST_API_PUBLISH_PORT=8080 uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q tests/compose/test_observer_civilization_browser.py`
  with `IMAGE` set to the built observer image, or run the workflow's exact
  acceptance command. Both named cases and the existing cases must execute
  without skips; record browser, rendered p95, settle timing, and cap
  observations. Missing Docker/image/Playwright/pinned export is
  `UNEXECUTED`, never a pass. Failure logs contain no credentials or payload.

## Task 9: Document navigation and hand off verification

### Intent and implementation

1. Run the configured mandatory documentation checkpoint via `aif-docs`,
   scoped to the three pages in **Files to Change**. Document scale bar,
   keyboard/drill, explicit scope and reframe, exact events, active journey
   vs arrival distinctions, and the view's separate optical zoom, legacy
   population profile, playback LOD and simulation fidelity.
2. Document settlement anchoring and fallback, the Agent actor/target body
   filter and recent-tail/partial history semantics, evidence classes, trade window
   and organization ranking rules, explicit publication-only claim lookup,
   partial-prefix behavior, debug access, missing/partial coverage, and
   unplaced rows. State that the base frame is still required at every lens;
   measured draw limits do not qualify a population ceiling or change a
   simulation treatment. Keep existing `./run.sh` and credentials guidance.
3. Update `docs/development.md` with commands and verification status; include
   the existing editor registration pass followed by the protocol suite,
   the exact browser gate from Task 8, and reproducible expected thresholds.
   Record what ran versus environment-blocked; do not invent measurements.

### Contract, failures and verification

- Run `"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit`
  then `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`
  and the Task 8 gate. Verify `godot_protocol_tests failed=0`, Web assets and
  version check, no skipped required browser cases, and that docs match
  shipped behavior. `git diff --check` for implementation changes.
- No new runtime logging here. Existing logs and verification records use
  safe timing/count/status metadata; unexecuted gates remain explicit.

## Phase Risks and Mitigations

- Fixture-only coverage can miss Web export/input issues: require actual
  Chromium/WebGL and a real durable run produced by the trusted helper.
- A speed assertion can accidentally measure network waits: gate first
  render separately from camera settle and optional evidence completion.

## Phase Completion Checklist

- Headless, compatibility, and real Web lanes pass with the repository pin.
- Docs describe measured limits and availability semantics; update Tasks 7–9
  in `index.md` only.
