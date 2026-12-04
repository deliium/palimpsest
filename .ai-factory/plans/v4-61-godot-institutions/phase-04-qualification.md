# Phase 4: Qualify the complete observer path

Plan: [index.md](index.md)
Tasks: 9–10
Depends on: Phase 3 / Task 8

## Objective

Prove a real durable run and retained publications can drive every explorer surface, document use and limits, and verify feature-off compatibility.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `tests/compose/test_observer_civilization_browser.py` | `_publish_v458_sources`, `test_v458_retained_diplomacy_conflict_evidence`, `test_v458_browser_diplomacy_conflict_selection`, `test_v458_browser_diplomacy_conflict_capture_off` | Canvas and negative-lane templates; the older fixture's authored predecessor hash is not a valid V4-61 proof. |
| `tests/compose/conftest.py` | published civilization Compose fixtures | Bind mounts, cursor secret and separate credentials; capture-off does not turn off every V4 store. |
| `tests/conftest.py`, `tests/unit/test_organization_lineage_api.py` | played organization lifecycle fixture, native lineage publication/read | Existing runner-derived source to include alongside richer authored coverage. |
| `.github/workflows/observer-image.yml` | published observer image acceptance | The existing Compose test file runs in the release lane. |
| `docs/development.md` | V4-58 / V4-60 verification | Pinned editor, Web export and required-mode browser commands. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/compose/conftest.py`, `tests/compose/test_observer_civilization_browser.py` | Modify | Isolated institution mount and authored/native publication → API → browser qualification. |
| `tests/compose/seed_observer_institutions_evidence.py` | Create | Reusable authored fixture publisher driven by the actual run ID, finalized anchor and committed occurrence. |
| `docs/observer.md`, `docs/godot-observer.md`, `docs/development.md` | Modify | Document route and publisher, researcher controls, evidence semantics, failure states and commands through the required `aif-docs` checkpoint. |

## Task 9: Add positive and negative end-to-end qualification

**Intent.** A passing browser lane must demonstrate actual rendering and interaction, not merely an HTTP request.

**Steps and contracts.**
1. Use a one-off Compose seeder process on the test database network (mount only the fixture/support code and the new store, use the stack's migrated disposable DB). Play a durable runner with authored owner inputs and ordinary structured dispute/rule `Talk`/`Tell`, then publish its actual terminal `SimulationRunnerResult`/capture result through Task 3. The API and browser use the seeded run ID returned as fixture metadata. Do not graft post-run owner rows onto an unrelated API-created run or use V4-58's placeholder commit hash. Seed positive records for all tabs, including two competing owner case statuses, two role holders, split then merge, and one real inspectable occurrence. Include a similar unrelated candidate and a report with no matched witness; the hidden-witness pair can stay at the service test seam if no existing legal event kind is private. Verify journal proof and source capture before browser interaction. Reuse the runner-derived publication behavior qualified in Task 3.
2. `test_v461_retained_institutions_evidence` asserts positive rows for each tab, exact transition identity, exclusion of unrelated rows, competing attributed status, exact B/revision, pagination, redaction, no-jump for unwitnessed reports, and source-hash mismatch rejection. Assert a well-shaped different detail revision returns 409, while the store unit test exercises actual directory revision drift after an additional boundary append. Distinguish 401/403, authorized 503 disabled, and configured-but-unpublished empty directory; explicitly assert `no-store`.
3. `test_v461_browser_institutions_selection` opens the actual Godot canvas after normal map/version readiness. Require no institutions traffic before open and a nonempty selected detail (closed family/kind and row counts in sanitized hooks or visible control assertions), both junctions, succession markers, and two attributed case states. Selecting a legal row may only request its target; only Jump requests state at the exact `(tick, through_sequence)` in ordinary mode or full `T+1` in history mode. Assert acknowledgment and unchanged evidence pin. Assert rapid candidate switch and same-run credential changes never render stale rows or navigate from stale targets.
4. `test_v461_browser_institutions_restricted` opens an inspection-only client; prove zero privileged institution requests, no credential-bearing URL, and normal observer playback and inspection. Separate configured-unpublished and disabled API assertions from the restricted test. Avoid browser debug outputs containing claims, credentials, or response bodies. Tests should fail with clear stage/reason and before user-facing success assertions if a fixture has no retained rows.

**Evidence, tests and verification.** Original request; V4-58 Compose pattern and the existing played lineage fixture. Run the required-mode Compose command below against a source-matched image and the focused unit/integration commands from Phases 1–2. Accept only if the positive browser verifies actual selection/render/navigation, negative lane preserves ordinary playback, and the runner-derived API path reaches the same explorer with actual lineage. When tooling is missing, record exact cause and lane as unexecuted.

## Task 10: Document operation and prove regression parity

**Intent.** Publish the delivered behavior and keep reproducibility, permissions and UI compatibility auditable.

**Steps and contracts.**
1. Run the mandatory `aif-docs` checkpoint; update the three docs above. Include a runnable programmatic publish/serve example with a terminal durable runner result and optional organization-lineage capture. Document explicit root setup, terminal-only owner proof, unchanged legacy readers, separate debug-read and inspection-navigation gates, publication pinning vs world playback, report dates vs verified jump coordinates, graph/role coverage, paging, limits and non-adjudicative labels. State why authored qualification does not prove autonomous emergence. Keep example credentials placeholders.
2. Run the required focused lanes, the project static/architecture checks and V1/V2/observer regressions below. Compare absent feature/unsupported `/version` behavior, old `/version` keys after the additive field, exact original v1 frame/stream behavior and the pinned Godot export. No schema migration, protocol upgrade, or legacy API/reader gate change is needed. Record measured results, exact source revision/image tag, and skipped blockers in a verification handoff. Do not close M8 in this task.

**Evidence, tests and verification.** `.ai-factory/ARCHITECTURE.md` versioned extension contract and repo rules; `docs/development.md`. Commands below plus Phases 1–3. Accept when feature-off parity and docs agree with executable behavior and the handoff separates passed, failed, and unexecuted lanes.

## Phase Verification

```sh
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src
uv run --frozen --python 3.12.14 lint-imports
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/architecture tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_observer_api.py tests/unit/test_presentation_static.py
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-61-observer-web .
PALIMPSEST_API_IMAGE="$IMAGE" PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q tests/compose/test_observer_civilization_browser.py -k 'v461 or v458 or v460'
```

Use installed Playwright Chromium and an attested/source-matched image with the pinned Godot `4.7.2-stable` Web export. The positive browser test must not treat empty, restricted, disabled, or unproved-boundary responses as success.

## Phase Risks and Mitigations

- Handcrafted rows can accidentally skip the production join or persistence. Use the production composer in the browser fixture and a separate runner-derived publication case.
- Missing browser/build resources can make successful headless tests look like complete certification. Keep the Web build, API and interaction outcomes separately reported.

## Phase Completion Checklist

- Positive and negative qualification lanes executed or explicitly classified with reason; no skipped lane counted as a pass.
- Documentation checkpoint and compatibility checks complete.
- Update Tasks 9–10 in `index.md` after verification.
