# Phase 4: Durable and real-browser qualification

Plan: [index.md](index.md)  
Tasks: 10–11  
Depends on: Tasks 3, 6, and 9 (Task 3 includes Task 12)

## Objective

Exercise actual native evidence, durable publication and the exported Godot client together. Record the supported modes and limits with executable verification evidence.

## Current-Code Evidence

| Path | Symbol / guidance | Reuse |
|---|---|---|
| `tests/compose/conftest.py`, `tests/compose/test_observer_institutions_browser.py` | `_generational_stack`, `_seed_institutions`, real canvas control helpers | Test-only detached mount, durable seeding and restricted lane. |
| `tests/compose/test_observer_civilization_browser.py` | `test_history_map_browser_real_replay`, `test_v460_browser_research_modes_agent_isolation` | Existing history interaction, delayed response, and positive V3 overlays. |
| `tests/unit/test_ideology_like_systems_runner.py`, `tests/unit/test_religion_like_runner.py` | `_uptake_codebook`, `_uptake_config`, `_profile_study`, native convention tests | Native builder inputs, not prewritten culture pages. |
| `docs/development.md` | V4-60/V4-61 verification protocols | Pinned editor, Compose test opt-in, coverage and lane status. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `tests/compose/conftest.py`, `tests/compose/seed_observer_culture_knowledge.py`, `tests/compose/test_observer_culture_knowledge_browser.py` | Modify / create | Production-image stack, real publisher, browser and wire qualification. |
| `.github/workflows/observer-image.yml` | Modify | Register new Compose file beside the existing civilization browser list for published-image qualification. |
| `docs/observer.md`, `docs/godot-observer.md`, `docs/development.md` | Modify via `aif-docs` | Wire/config/auth, visual interaction, executable acceptance and known limits. |

## Task 10: Qualify real native evidence and perspective switching

1. Add an opt-in `published_culture_knowledge_stack` fixture using `_generational_stack`: mount a temp observer-culture root read-only in the API and pass the new root plus cursor key with distinct inspection, agent-visible and debug credentials. Run the seeder with the published image on the stack's existing database network and a separate writeable mount; use the existing test fixture method of injecting credentials without exposing them. Capture-off fixture does not attach the service. Assert `GET /version` toggles as expected. Add the new file to `.github/workflows/observer-image.yml`'s explicit Compose acceptance selection.
2. Use `tests/compose/start_civilization.py::civilization_config(seed=23, max_ticks=96)` as the representative AY/BL baseline. It enables cultural provenance, carriers and civic channels, but is not itself a seven-family seed. Layer explicit founder modes for practical knowledge/genealogy, narratives and terminology, and enable `science` with `predictive_world_model` and `bounded_experimentation` plus formal rules. Use `tests/unit/test_scientific_models_compatibility.py::_science_config` for activation and compare the fixture's config round-trip before running. Reuse existing scenario initialization and test-only intervention patterns for native prerequisites, while keeping the V3 projector and the real writer path. Verify an ordinary control run of the same scenario remains byte/science comparable with capture off.
3. In the seeder and native integration fixture require these positive inputs and assertions before counting API/browser results:

   | Family | Native fixture input → proof to assert |
   |---|---|
   | Technology | Existing practical knowledge teaching/record provenance plus one admitted experiment → qualified uptake distinct from the objective execution receipt. |
   | Scientific models | Native forecast issued before target outcome and native model revision → model selector and categorized revision; matching forecasts across owners do not count as transfer. |
   | Narratives | Addressed origin then retelling/branch on the same native chain → one selectable trait before terminal and a later qualified edge. |
   | Vocabulary | Active terminology/symbolic entry, followed by retained sense revision → nonempty selector and native revision; distinct equal-spelling senses stay separate. |
   | Ideology-like | At least two owner portfolios with the same unambiguous atoms covering at least two themes, maintained across contiguous B0…B32 → an actual cluster, not merely a report window. Reuse typed semantic claim/codebook patterns from `test_ideology_like_systems_runner.py`. |
   | Religion-like | A `ReligionLikeStudy` whose required selectors match native evidence for the same two owners, with a profile requiring the exact selected lanes, and sufficient recurrence ticks if a ritual lane is chosen → a `qualified` variant, not `below_owner_threshold`. Adapt native convention setup in `test_religion_like_runner.py` and exact symbol/institution selectors; assert all required owner/selector pairs before calling the report. |
   | Institutional norms | Owner norm/convention evidence and a formal-rule version transition → retained stage or native revision, never world enforcement. |

   For the two macro families require at least 33 finalized boundaries for the first complete window, assert native qualification before checking projection, and retain at least one placed aggregate when physical support exists. Keep owners A and B living/present across the necessary windows; provide a native unqualified control for missing or conflicting evidence. For a browser-observable gap use an actually scheduled unavailable sample, e.g. a terminal incomplete macro window in a second bounded run with a qualified earlier window. Do not manufacture a gap in successful wire pages. No hand-written culture DTO may satisfy the positive lane. Record only safe scenario/test selectors.
4. Add `test_v462_durable_culture_knowledge_evidence`: exercise all seven researcher families over HTTP after a fresh API-reader start; test objective observed executions separate from qualified spread and compare real V3 overlay rows on the same baseline. Test graph window/anchor limits, the credential matrix, unknown versus known owner without a sample, wrong owner and forged revision/cursor, capture-off behavior, and no private fields in network payloads. In the disposable integration lane, vary a noisy owner input enough to hit its cap and compare the unaffected selected owner's real serialized pages/cursors before and after; do not test this only with handmade API partitions.
5. Add `test_v462_browser_culture_knowledge_diffusion` and `test_v462_browser_culture_knowledge_isolation`. In the real Godot canvas, select a trait at the latest sample, see anchored plus unplaced geography and social rows, Play from its first observed sample, Pause and inspect exact lineage. Exercise both macro badges and the absence of interpolation on a gap. Hold a real researcher response, apply owner A, reopen Culture, then hold an A response while selecting B; release both delayed responses and assert neither stale payload renders. Assert no researcher-scope requests in agent mode. Restricted launch uses the session's actual inspection-only credential path (no debug token); exercise `AGENT_VISIBLE` denial at the HTTP layer because Godot's credential UI only accepts inspection and debug. Confirm normal history and V3 overlays remain usable after closing.

**Errors/logging:** Compose uses existing prerequisite policy; fixture fails on missing positive rows, version mismatch or stale paint. Do not expose request headers, response text, or private identifiers in browser debug logs.  
**Verification / acceptance:**

```bash
PALIMPSEST_API_IMAGE=palimpsest-api:v462 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 \
  uv run --frozen --python 3.12.14 pytest -m compose -q \
  tests/compose/test_observer_culture_knowledge_browser.py
```

Run against an image built from the tested revision; all new required lanes must execute and pass for certification.

## Task 11: Document and prove compatibility

1. Run the mandatory `aif-docs` checkpoint. In `docs/observer.md`, document config, exact route contract, rows, scoped cursor restart behavior, objective/agent-visible/debug credentials matrix, and revision/anchor validation. In `docs/godot-observer.md`, document selection, geographic/social tabs, playback, lineage, analytical text, selected-agent basemap distinction, and all unsupported family/view combinations. In `docs/development.md`, record exact acceptance commands and results with versions.
2. Run and record the following separate lanes, plus the durable and Compose lanes in Tasks 3 and 10. Compare feature-off behavior, writer bytes and executable pins with the baseline; confirm no new domain flags, SQL columns, API/observer version, event types or result schema. Treat skipped lanes as unexecuted, and identify failures in existing tests separately from feature regressions.

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/unit/test_observer_culture_knowledge_publication.py \
  tests/unit/test_observer_culture_knowledge_store.py \
  tests/unit/test_observer_culture_api.py tests/unit/test_observer_api.py \
  tests/unit/test_presentation_static.py tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_ideology_like_systems_runner.py \
  tests/unit/test_religion_like_runner.py tests/architecture
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src
uv run --frozen --python 3.12.14 lint-imports
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-62-observer-web .
```

**Errors/logging:** Pinned Godot must be `4.7.2-stable`; expect `godot_protocol_tests failed=0`. Do not silently swap editor/binary, lower coverage, or certify when prerequisite lanes were not run. Use only a disposable `palimpsest_test` database.  
**Acceptance:** Docs match implementation and observed constraints; a real exported browser session demonstrates positive evidence and isolation; unchanged V3 and V4 observer probes pass.

## Phase Risks and Mitigations

- Browser-only synthetic mocks can hide real publication gaps. Require the production composer and a representative existing scenario baseline in the positive lane.
- Missing tooling can produce misleading green skips. Use the required env gate and record lane status individually.

## Phase Completion Checklist

- Evidence receipts and docs are current, including any unexecuted or blocked lanes.
- Mark Tasks 10–11 complete in `index.md` only after their documented checks.
