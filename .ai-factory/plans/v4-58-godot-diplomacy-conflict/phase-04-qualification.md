# Phase 4: Real Web acceptance and documentation

Plan: [index.md](index.md)  
Tasks: 9–10  
Depends on: Phase 3

## Objective

Exercise the normal Godot Web and authenticated API entry points on authored simulation evidence, then document the evidence and coverage limits users will encounter.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `tests/compose/conftest.py` | `seed_civilization` | Trusted container-backed fixture and publication pattern. |
| `tests/compose/test_observer_civilization_browser.py` | `test_multiscale_browser_real_history`, `test_multiscale_browser_capture_off` | Existing non-skippable V4 browser lane, console/control discovery, and network assertions. |
| `tests/unit/test_diplomacy_treaty_e2e.py` | `test_renewal_creates_version_two_and_linear_lineage`, `test_publication_and_all_eight_routes_expose_v2_without_changing_science` | Native committed address delivery and real V2 treaty publication reference scenario. |
| `tests/unit/test_organized_conflict_detection.py` | Exact candidate detection cases | Reference for choosing a retained simulated candidate with known member receipts; acceptance does not require new conflict behavior. |
| `.github/workflows/observer-image.yml` | Required published-image browser gate | Adding the tests to the existing browser file runs the normal CI gate. |
| `docs/development.md` | Multi-scale observer verification (V4-56) | Pinned Godot `4.7.2-stable`, image provenance, exact commands, and honest `UNEXECUTED` reporting. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/compose/conftest.py` | Modify | Add opt-in stack roots, keys, and scenario fixtures alongside `seed_civilization`; return expected row/event coordinates independent of Godot. |
| `tests/compose/test_observer_civilization_browser.py` | Modify | Append two cases without overwriting existing history or multiscale cases. |
| `docs/godot-observer.md`, `docs/observer.md`, `docs/development.md` | Modify through `$aif-docs` | Describe controls, data contracts, and verification gates. |
| `.ai-factory/ROADMAP.md` | Completion entry through project workflow | Record delivery under M8 after verification; do not close M8. |

## Task 9: Verify real replay, capture-off, and Web behavior

1. Extend `_generational_stack`'s existing override/volume arrangement in `tests/compose/conftest.py` with opt-in temp roots for native borders, diplomacy, organized conflict and the observer evidence sidecar. Keep existing test instances unchanged. Configure their `PALIMPSEST_BORDERS_*`, `PALIMPSEST_DIPLOMACY_*`, `PALIMPSEST_ORGANIZED_CONFLICT_*` roots and cursor keys and the new observer cursor key, with one disposable DB and the existing fixture credential injection. At one full boundary publish genuine native borders, treaty, and organized-conflict sources plus the sidecar. Preflight the four category lanes for real rows (including an exact `BordersPatternRow` witness), read stable selection IDs and prove one ordinary event per treaty and conflict selection using the fixture's committed journal, independently of the browser projection. For treaty use a parent edge plus a committed, explicitly version-referencing response from the native scenario, not the version's effective tick. Do not seed the browser with response JSON or depend on spontaneous behavior.
2. In `test_v458_browser_diplomacy_conflict_history`, open the built Web observer with inspect and debug capabilities and seek to the fixture's full boundary via the normal replay controls. Enable all four categories; assert each has visible evidence and disabling one leaves the other three unchanged. Select an agreement and a conflict from real data; check a visible version/provenance row and actual committed occurrence against the fixture oracle. Assert selecting or paging does not request a frame. Click **Go to event** and assert the existing state-cursor GET has the exact `tick` and `through_sequence`; subsequent sidecar GETs use only the newly accepted scope. Compare world layout/base frame before and after toggling analytical evidence at the same boundary.
3. In `test_v458_browser_diplomacy_conflict_capture_off`, configure the observer cursor key but omit the provenance root and native retained roots. Seed a replayable travel-network fixture with a verified closed route and require that positive route result, rather than allowing a test pass if the lane is empty. Use inspection only; assert debug lanes show restricted and send no debug request. Verify no credential in URL, console or browser storage. Closing the panel or entering history mode stops feature GETs; normal historical map and live observer controls still work.
4. Assert the feature's reads are GET-only, low bounded fan-out, and absent by default; use the existing browser route recording. Retain asset manifest, Godot version, and image attestation checks. Report missing/error versus unavailable evidence distinctly; no automatic retry and no payload logs. Do not introduce a throughput claim.

### Verification and acceptance

- `${GODOT_BIN} --headless --editor --path clients/godot-observer --quit`
- `${GODOT_BIN} --headless --path clients/godot-observer --script res://tests/run_protocol.gd` → `godot_protocol_tests failed=0`.
- `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/architecture tests/unit/test_observer_scale_mirror.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py` → accepted scope, world and legacy gates pass; report pre-existing skips separately.
- `docker build --target observer-export --output type=local,dest=clients/godot-observer/build/web .` → pinned Web export. Use the matching current implementation image built via the existing observer-image workflow; a prior release image is not qualification.
- `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 PALIMPSEST_API_IMAGE="$IMAGE" PALIMPSEST_API_PUBLISH_PORT=8080 uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q tests/compose/test_observer_civilization_browser.py` → both new and existing required browser cases pass with zero skips. Environment-gated lanes not run are `UNEXECUTED`; that is not certification.

## Task 10: Document evidence and coverage

1. In `docs/godot-observer.md`, describe panel entry, filters, four category shapes/copy, verified closure versus a conflict/ceasefire claim, unplaced evidence, keyboard selection, provenance, and explicit Go to event. Explain default-off, the capability split, exact retained publication versus physical replay boundary, final-event normalization and prefix clipping, legacy border agreement lineage limits, offline behavior, and historical-map suspension.
2. In `docs/observer.md`, document the bounded reads, authority mapping, revision/boundary and event projection safety. Document the optional provenance root, independent cursor key and `publish_observer_diplomacy_conflict_evidence` entry point with its native inputs and capture-off behavior; no implied automatic data backfill. In `docs/development.md`, give exact targeted Python, Godot, and Compose commands and record what passed. Run the `$aif-docs` checkpoint and add the M8 delivery entry only after completion.
3. Check `git diff --check`; compare documented strings, feature path, gate expectations and cap values against the actual implementation and fixtures. Document only closed failure states and payload-free diagnostics. The existing compatibility gate remains canonical.

### Acceptance

A Godot user can distinguish absent input from negative evidence, tell why an event is not navigable, and find the exact runnable verification steps. No unfinished environmental verification is reported as passed.

## Phase Risks and Mitigations

- A browser test can accidentally exercise mocks or stale Web assets: require real producer-backed input and image attestation.
- Live timings can be flaky: gate on request semantics, visible outcomes, and existing shared limits rather than introducing a new speed threshold.

## Phase Completion Checklist

- Required headless and real Web results are recorded, with any unexecuted lanes separated.
- Documentation matches the final evidence contract; mark Tasks 9–10 complete individually in `index.md`.
