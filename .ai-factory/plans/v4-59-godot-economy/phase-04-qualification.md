# Phase 4: End-to-end qualification and documentation

Plan: [index.md](index.md)
Tasks: 9–10
Depends on: Phases 1–3

## Objective

Qualify the actual publish → authorize → read → render path on a source-matched Godot Web build and document what the overlays mean and require.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `tests/compose/seed_generational_evidence.py` | `_controlled_config`, `_create_controlled_run` | Existing controlled program creates a real durable run using ordinary engine-admitted actions. |
| `tests/compose/conftest.py` | `GenerationalStack`, `_generational_stack`, `seed_lineage` | Test-only DB, mounted artifact root and same-image seeding/attestation pattern. |
| `tests/compose/test_observer_civilization_browser.py` | `_authenticate`, `_set_history_tick`, `_set_network_latency`, `test_history_map_browser_real_replay`, `test_multiscale_browser_capture_off` | Pinned Web, actual browser GETs and historical/credential checks. |
| `src/experiments/trade_network_scenario.py`, `src/experiments/supply_chain_scenario.py`, `src/experiments/infrastructure_networks_scenario.py`, `src/experiments/travel_network_scenario.py` | Scenario builders | Real production recipes, durable trade evidence and physical route/infrastructure scenario setup. |
| `src/experiments/market_institution_scenario.py`, `src/experiments/credit_relationship_scenario.py`, `src/analysis/market_institutions_policy.py` | Market and credit configuration; native thresholds | The third active window matters for a positive persistent-market case. |
| `src/api/simulation_manager.py`, `src/simulation/runner.py` | `SimulationManager.tick`, `SimulationRunner.finish_run` | The manager exposes terminal status, but the producer needs the retained runner's in-process result. |
| `scripts/export-observer-web.sh`, `clients/godot-observer/export/pins.env`, `docs/development.md` | Pinned export and acceptance invocations | Same Godot build and existing mandatory CI browser lane. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `tests/compose/seed_observer_economy.py` | Create | Run a deterministic durable scenario and publish through the production entry point. |
| `tests/compose/conftest.py`, `tests/compose/test_observer_civilization_browser.py` | Modify | Optional test root, production-image fixture, browser assertions. |
| `docs/observer.md`, `docs/godot-observer.md`, `docs/development.md`, `.ai-factory/DESCRIPTION.md`, `.ai-factory/ARCHITECTURE.md` | Modify | Required `$aif-docs` checkpoint covering new feature and authority/certification contract. |

## Task 9: Prove real artifact and browser behavior

### Implementation Steps

1. Build a stable-seed terminal durable fixture with four observable owners, locations A/B and wood, stone and tool recipes. Use the native scenario builders for regional trade, production and infrastructure/travel setup; use the test-only scheduler pattern from `_create_controlled_run`, with ordinary admitted commands and enough per-tick opportunities for completions. Put wood and stone (same broad kind) on different directed paths in `[0,32)` and `[32,64)`; include both products in at least one shared window to prove filtering independently of time. For each path, establish the first observed item location (creation or prior custody receipt), carry it and commit a transfer at the second; moving an agent without that transfer is not enough. Complete connected recipes in a common window to produce a native chain (`tests/unit/test_supply_chain_end_to_end.py` is the reference); assert a site, dependency, chain and at least one exact placeable edge/site relation.
2. At one venue commit at least two completed exchanges with at least two distinct parties in **each** of `[0,32)`, `[32,64)`, and `[64,70)`. Under the default market policy the third window must produce `market_like_persistent`; no single trade post substitutes for that. Use `credit_relationship_scenario` configuration to admit genuine bounded testimony and let the receiving owner finalize it; assert a relationship in `build_completed_run_credit_relationships_analysis` and its owner-direction semantics. Assert a sufficient inequality case has at least four observed owners for the same window/measure; use a sparser dimension or a second controlled fixture for insufficient samples. Assert these native outputs first so browser failures can be diagnosed without mocking sidecar data.
3. Mount an optional writable root for the seeder and the same root read-only for API. Follow `SimulationManager.tick` until terminal, retain the runner in the fixture factory, call `finish_run` with the terminal stop reason, confirm the `COMPLETED` record is unleased and publish using Task 3 with the same journal and still-open DB resources. Return run ID, verified boundary and expected safe aggregates only. The browser uses this real fixture against a source-matched published image, with no direct JSON seeding or request stubs.
4. Add `test_v459_browser_economy_windows_and_product` and `test_v459_browser_economy_inspection_only` to the existing required browser file. Compare native objective data and proof to rendered metadata. Exercise all lanes, exact filter plus unchanged physical route, placeable and unplaced evidence, market persistence, visible credit claims, and inequality null versus observed. Verify windows at 32/64/70, manually select the short final window, and verify a pinned historical seek and delayed stale reply. Separately check inspection-only captures and no credit/catalog GET, then debug authorization on a capture-off run returning `disabled` or `not_captured`. Test a client under server page sizes smaller than 25 in the transport/unit lane. Assert credentials only in request headers, with no unexpected mutating observer request or playback change.
5. Use deterministic render/call assertions and acknowledgement markers rather than wall sleeps. Record each executed lane and explicitly unexecuted qualification; headless success does not certify the browser.

### Required Interfaces and Contracts

Existing Compose fixture DB must be disposable and named `palimpsest_test`. Existing acceptance image attestation/current source identity applies. Keep count and ordering comparisons against the actual artifact/public interface; acceptance instrumentation is metadata-only.

### Error Handling and Logging

Fail fixture setup with a closed code when required run evidence is missing. Skip only under standard optional environment rules; with `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1`, missing inputs fail that lane. Record exact revision, lane result, and reason without secrets.

### Tests, Acceptance, Verification

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/unit/test_observer_economy_evidence.py \
  tests/unit/test_observer_economy_flows.py \
  tests/unit/test_observer_economy_publication.py \
  tests/unit/test_observer_economy_api.py \
  tests/unit/test_observer_diplomacy_conflict_api.py \
  tests/architecture tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py
uv run --frozen ruff check src tests
uv run --frozen mypy src
uv run --frozen lint-imports
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
PALIMPSEST_REVISION="$(git rev-parse HEAD)" \
  bash scripts/export-observer-web.sh /tmp/opencode/palimpsest-v459-web
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 PALIMPSEST_API_IMAGE="$IMAGE" \
PALIMPSEST_API_PUBLISH_PORT=8080 \
  uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q \
  tests/compose/test_observer_civilization_browser.py
```

Acceptance: all focused regressions run with coverage, import boundaries remain green, pinned headless reports `failed=0`, Web export succeeds, and the browser exercises the actual new paths against a source-matched image. If environment-dependent lanes cannot be run, record `UNEXECUTED` and withhold browser qualification.

## Task 10: Document the controls, exact evidence contract, and rollout

### Implementation Steps

1. Invoke `$aif-docs` for the mandatory checkpoint. In `docs/godot-observer.md`, document opening Economy, toggles, selector, Previous/Next/Latest, terminal-short windows, live/history interaction and optional credentials. Show an example where one named product travels between two verified receipts; distinguish same-site creation, transfer counts, and native stock units.
2. In `docs/observer.md`, document both GET shapes, distinct gates, optional root and cursor key, terminal proof, no-store, and availability. Show the trusted producer path with `finish_run`/`SimulationRunner.run()` result, a `COMPLETED` unleased record, `ReplayService`, and `create_observer_economy_publisher`; the normal HTTP lifecycle does not automatically capture or backfill. Document the tick-zero verified-prefix requirement, 16,384-tick/100,000-event and display limits, product/placement limits, and publication boundary versus selected window. In `docs/development.md`, record the verification commands and actual execution. Add a concise V4-59 entry to project description and architecture.
3. Verify examples against tested API and Web behavior. Roadmap linkage is M8; this feature does not imply the entire milestone is complete.

### Error Handling and Logging

Examples use placeholder credentials only. Document user-visible availability and safe reason codes as implemented; do not report missing output as zero or label unexecuted qualification as passed.

### Tests, Acceptance, Verification

Run `git diff --check` and the focused architecture/docs parity selection from Task 9. Manually run the docs example against the source-matched fixture and verify every path, header, label and stated limit; acceptance is that a researcher can enable and interpret the feature using the docs without knowing Godot internals.

## Phase Risks and Mitigations

- Browser claims on a stale image can pass regressions without testing V4-59; require source identity and assert actual economy endpoint calls.
- A test-only direct JSON publication bypasses attribution/proof; qualify a real durable scenario and producer path.

## Phase Completion Checklist

- Tasks 9–10 satisfy the documented verification gates; record execution status and update the corresponding checkboxes in `index.md`.
