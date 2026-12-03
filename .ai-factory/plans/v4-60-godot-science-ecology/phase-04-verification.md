# Phase 4: Release verification and documentation

Plan: [index.md](index.md)  
Tasks: 8–9  
Depends on: Phase 1 / Task 2, Phase 2 / Tasks 3–4, Phase 3 / Task 7

## Objective

Exercise the shipped Web observer against real retained/replayed runs and document which evidence a researcher can see at a historical boundary.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `tests/compose/test_observer_civilization_browser.py` | `test_v458_browser_diplomacy_conflict_selection`, `test_v458_browser_diplomacy_conflict_capture_off` | Working model for canvas controls, real HTTP evidence, and checking network requests during exclusions |
| `tests/compose/conftest.py` | `docker_cli`, `playwright_api`, `GenerationalStack` | Built image, temporary mounts, capability credentials, and Compose/browser prerequisites |
| `src/api/app.py`, `src/infrastructure/settings.py` | `_attach_scientific_hypotheses_reader`, `_attach_scientific_models_reader`, `_attach_science_diffusion_reader`, `_attach_competing_theories_reader` | Each native reader requires its configured root and cursor key |
| `docs/godot-observer.md` | Historical map mode; Diplomacy and conflict overlays | User controls, evidence classes, and pinned accepted-frame behavior |
| `docs/observer.md`, `docs/development.md` | V4 representations; pinned Godot checks | API contract and verification commands |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/compose/test_observer_civilization_browser.py` | Modify | Add real browser cases alongside existing canvas test helpers |
| `tests/compose/conftest.py` | Modify | Add an opt-in research-mode stack fixture with read-only science mounts and existing cursor-key settings |
| `docs/godot-observer.md`, `docs/observer.md`, `docs/development.md` | Modify | Document controls, trust boundaries, response semantics, and exact qualification commands |
| `.ai-factory/ROADMAP.md` | Modify at implementation closeout | Record work under M8 without closing M8 |

## Task 8: Qualify the real Web observer

### Intent
Prove that Godot Web renders actual committed evidence and that changing perspective cannot leave or request privileged data.

### Implementation Steps
1. Add `published_research_modes_stack` in `tests/compose/conftest.py` using `_generational_stack` and separate inspection, debug, and agent-visible credentials. Map four test-owned fixture roots from `tmp_path` read-only into the app; for each of `SCIENTIFIC_HYPOTHESES`, `SCIENTIFIC_MODELS`, `SCIENCE_DIFFUSION`, and `COMPETING_THEORIES`, set both `PALIMPSEST_<SOURCE>_ROOT` and `PALIMPSEST_<SOURCE>_CURSOR_KEY` through the test override, with separate ephemeral keys. Expose host paths to the harness for native publication; no production Compose changes. Seed existing `scientific_hypotheses@1` trials (the authored setup in `tests/unit/test_scientific_hypotheses_end_to_end.py` produces `ExperimentResolved`), `scientific_models@1`, `science_diffusion@1`, `competing_theories@1`, `disease_mechanics@1`, managed stocks, and `disasters@1` scheduled shock. Use relevant mechanism/coverage arms and real publishers from Tasks 2–4. Before browser assertions, require each advertised positive test source to return the expected authenticated lane and evidence; fail a disabled or empty fixture. Give tests known accepted boundaries on both sides of a transition, including an earlier unanchored science boundary; use separate runs where configurations do not coexist.
2. Launch Chromium against the same-origin baked Web export. Exercise all three mode selections, click the history controls, and assert the displayed boundary, coverage labels, and representative map/detail evidence before/after a change. Use canvas control rectangles and bounded, data-free render summaries as in the existing browser tests. Compare the displayed evidence with authenticated GET results obtained independently by the harness. Confirm that a denied or unavailable lane leaves other permitted lanes intact.
3. In the same browser session, confirm a real `EPIDEMIC` marker/detail panel was drawn, then start a second privileged request (for example More) while those rows remain visible. Hold that response at browser transport, apply an agent perspective without removing debug credentials, then release or observe cancellation of the held request. Validate the fixture contains another infected body unknown to the selected owner; no new owner cue surface is required. Assert immediate clearing before releasing the response, no queued privileged dispatch afterward and no reappearance, then switch owners. Exercise an ordinary observer read after the switch to prove that canceling research did not break shared transport. Verify the inspection and agent-visible credentials cannot call privileged endpoints directly; the headless suite supplies the forced late-callback case even if Chromium cancels the original request. Separately verify older discovery emits no workspace traffic; capture-off with supported discovery shows correct lane availability without disabling unrelated ordinary reads.
4. Exercise reverse seeks and resume/live exit. Verify selection remains read-only, explicit jumps preserve receipt/boundary semantics, no controls send commands, and no client payload/credential persistence is introduced.

### Required Interfaces and Contracts
- Run ID and authorization come from the existing session flow; published data lives in temporary writable fixture directories mounted read-only into the app. No production deployment config change is required.
- Browser debug summaries contain fixed categories and boundary numbers. Prove the restricted paint-to-clear transition with canvas assertions in memory and ordinary control state; do not save screenshots, private counts, payloads, IDs or credentials to test artifacts or logs.

### Requirement Evidence
- Original Request: all modes and historical playback, with perspective isolation. `docs/godot-observer.md` historical map section refines playback; `docs/disease-mechanics.md` refines what the chosen agent can see.

### Error Handling and Logging
- Use explicit bounded waits and existing prerequisite helpers. A skipped browser, export, database, or fixture qualification is recorded as skipped with reason. Do not promote it to a passing acceptance lane.

### Tests
- Add `test_v460_browser_research_modes_history` and `test_v460_browser_research_modes_agent_isolation` in `tests/compose/test_observer_civilization_browser.py`. Exercise same-session restriction transitions and delayed responses even if a headless unit test already checks the case.

### Acceptance Criteria
- All three modes draw an evidence-backed historical transition through the real browser/API/retained-storage path; agent perspective cannot observe privileged epidemic data through the request or rendering pipeline.

### Verification
- `docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-60-observer-web .` produces the Web bundle using the pinned engine.
- With `PALIMPSEST_API_IMAGE` set to this revision's runtime image, Docker and Playwright ready: `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --python 3.12.14 pytest -m compose tests/compose/test_observer_civilization_browser.py -k v460 -q` runs both tests and passes.

## Task 9: Document modes and close the verification gates

### Intent
Allow researchers and maintainers to interpret the same data, version and limitations as the client and tests.

### Implementation Steps
1. Route the mandatory docs checkpoint through `$aif-docs`. In `docs/godot-observer.md`, document mode entry, agent/research distinction, history actions and reset behavior, map legend, unplaced evidence, and availability labels. In `docs/observer.md`, document capability discovery, the narrowly allowed bounded experiment selector, sidecar route/selectors/fields, auth, exact publication vs replay, caps and budget errors, cursor conflicts, and the receipt `T` / accepted boundary `T+1` convention. Document the four existing root/key pairs and the explicit native publication and anchor flow; add the source-matched qualification commands in `docs/development.md`.
2. Record verification by lane and add a short M8 delivery note linking this bundle and docs when verified. Roll back through the previous compatible API/client release; there is no new feature switch. Verify pre-feature clients still consume existing routes/frames.

### Required Interfaces and Contracts
- Document release pins from `simulation.compatibility` and the pinned export; unchanged authoritative writers, schema migrations, events, metrics, and simulation config. Document the opt-in detached science anchors and their publication requirements.
- Explain the distinction between data absent, enabled with zero evidence, partial collection, and unavailable boundary.

### Requirement Evidence
- Original Request and `## Requirements Reconciliation` in the manifest; `.ai-factory/ARCHITECTURE.md` versioned extension and trust boundaries.

### Error Handling and Logging
- Operational documentation uses example credential placeholders only. Track external prerequisite blockers and failed checks in the plan ledger with exact command and reason.

### Tests
- Use existing protocol, architecture, pin and full regression suites for docs/config claims. Check all new links and examples against the implemented controls and contract tests.

### Acceptance Criteria
- The docs describe all supported modes and limitations; source tests, full gates and release qualification results are recorded; M8 remains open.

### Verification
- `uv run --frozen --python 3.12.14 ruff check src tests`, `uv run --frozen --python 3.12.14 mypy src tests`, `uv run --frozen --python 3.12.14 lint-imports`, `uv run --frozen --python 3.12.14 pytest`; expect clean results.
- `"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit` then `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; expect `godot_protocol_tests failed=0`. Run Task 8 lanes with the pinned export, and the targeted integration cases against a disposable `palimpsest_test` database.

## Phase Risks and Mitigations
- Browser prerequisites may be missing. Track unavailable lanes explicitly; local fake transports do not qualify the container path.

## Phase Completion Checklist
- Both tasks meet acceptance criteria and results are recorded.
- Mark Tasks 8–9 in [index.md](index.md) after verification.
