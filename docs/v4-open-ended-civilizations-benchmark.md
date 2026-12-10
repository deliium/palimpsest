# V4-67 Open-Ended Civilizations Benchmark

Status: implementation and focused qualification are in progress. **M8 remains
open** until the scale, browser, full legacy-regression and full V4 qualification
gates are executed against one attested source.

## Purpose

V4-67 is the integrated acceptance and research benchmark for M8. It composes
ordinary runner execution, finalized evidence, verified replay, immutable
research sidecars and read-only clients. It does not add a civilization actor,
a global organization/market/state registry, or a new objective authority.

- Suite ID: `v4-67-open-ended-civilizations-benchmark`
- Controlled case groups: 27 across eight requested domains
- Integrated autonomous case: `open-ended-history` at 1,024 physical ticks
- Predeclared checks: 84 (`case_id` + endpoint/negative suffix)
- Mechanism seed: `23`
- Research seeds: `11, 23, 37, 53, 71`
- Default horizons: controlled `192`, autonomous `384`, history `1,024`

## Authority legend

| Layer | Meaning |
|---|---|
| `objective_world` | `WorldEngine`-owned physical facts and committed events |
| `owner_scoped` | One owner's beliefs, testimony, procedures or claims |
| `detached_analysis` | Researcher-only classifications over retained evidence |
| `presentation_only` | Godot/Research UI rendering; never advances or mutates a run |

Analytical `org-`, `msoc-`, `civ-`, `trd-net-` and similar IDs never enter
`WorldEngine`, admission, cognition, prompts, memory or stop selectors.

## Case matrix

| Domain | Case IDs |
|---|---|
| Organizations and coordination | `organization-growth`, `organization-decision`, `organization-representation`, `organization-continuity` |
| Rules and legal systems | `formalized-norm`, `contract-dispute`, `fallible-evidence` |
| Inter-society dynamics | `diplomacy-treaty`, `contested-border`, `conflict-ceasefire`, `migration-contact` |
| Economy | `trade-supply`, `market-price`, `credit-accounting`, `distribution-mobility`, `economic-cascade` |
| Science | `hypothesis-experiment`, `replication-measurement`, `theory-prediction`, `knowledge-institution` |
| Disease | `epidemic-visibility`, `medical-learning` |
| Ecology | `renewal-overdraw`, `commons-response` |
| Shock and collapse | `disaster-infrastructure`, `shock-knowledge-loss`, `fragmentation-recovery` |
| Integrated history | `open-ended-history` |

Each controlled case has a mechanism variant and a research variant. Declared
treatment variants are separate research-profile arms (for example
`route-closure@1`, `infrastructure-removal@1`, `archive-loss@1`). The integrated
history case is autonomous-only.

## CLI

```bash
palimpsest-matrix open-ended-benchmark list
palimpsest-matrix open-ended-benchmark run \
  --root "$OUT/v4/mechanism" --profile mechanism \
  --source-revision "$REVISION" --source-clean
palimpsest-matrix open-ended-benchmark run \
  --root "$OUT/v4/research" --profile research \
  --source-revision "$REVISION" --source-clean --seed 23
palimpsest-matrix open-ended-benchmark resume --root "$OUT/v4/research"
palimpsest-matrix open-ended-benchmark inspect --root "$OUT/v4/research"
palimpsest-matrix open-ended-benchmark verify --root "$OUT/v4/research" --require-complete
palimpsest-matrix open-ended-benchmark compare --root "$OUT/v4/research"
```

`run` refuses an ambiguous source assertion and freezes the selection in
`manifest.json`. A strict subset is marked `selective` and `diagnostic`. The
store uses one POSIX root lock, canonical no-clobber cells, append-only attempts
and immutable report revisions. `--require-complete` refuses missing or
incomplete required rows while retaining a legal research null.

For CLI plumbing only, `PALIMPSEST_OPEN_ENDED_BENCHMARK_SMOKE=1` shortens the
diagnostic horizon. Smoke cells are never release evidence.

## Evidence model

A cell records execution (`pending`, `interrupted`, `failed`, `completed`)
separately from evidence (`complete`, `partial`, `unavailable`) and each check
(`pass`, `fail`, `observed`, `not_observed`, `unavailable`). An unqualified
endpoint is never encoded as zero. A replay-verified objective hash is not an
owner reproduction or a provider-exact reproduction.

## Implemented seams

- `src/experiments/open_ended_benchmark_models.py`: closed registry, assignments,
  canonical manifest/cell/report/qualification documents, false-zero guard.
- `src/experiments/open_ended_benchmark_suite.py`: 27 controlled cases plus the
  integrated history case, variants, lanes and check authorities.
- `src/experiments/open_ended_benchmark_execution.py`: codec/runner preflight,
  stepped ordinary execution, boundary sampling and cell folding.
- `src/experiments/open_ended_benchmark_evidence.py`: detached boundary facts,
  typed receipts and explicit unavailable evidence.
- Domain extractors: `open_ended_benchmark_{organizations,law,inter_society,
  economy,science,health,environment,long_history}.py`.
- Integrated history fixture (`open-ended-history`): BL generational + AY
  three-region template on `runner-config-v60` with organization, formal-rule,
  diplomacy, market, science, ecology and epidemic channels. Exact
  disasters+regions on `runner-config-v63` is rejected as
  `disasters_regions_checkpoint_incompatible` (disasters write-pair codec
  `v24` cannot retain regional journey rows without a codec rewrite). A named
  v63 shock diagnostic keeps the same founder/location template without the
  regions channel. Autonomous runs attach a read-only `HistoryFactCollector`.
- `src/research_runner/open_ended_benchmark_{store,composition,cli}.py`:
  resumable publication, verification and `palimpsest-matrix` dispatch.
- Production case wiring: every controlled case module exports
  `resolve_case_fixture(assignment)` and `case_driver(assignment)`; the
  composition root dispatches to them after the explicit organization/history
  seams. A wiring guard fails the build if any controlled case falls back to the
  generic regional-migration fixture or lacks a driver.
- `tests/unit/test_open_ended_benchmark_case_wiring.py`: regression guard for
  the sealed `case_fact_unavailable` outcome.
- `tests/unit/test_open_ended_benchmark_coverage_manifest.py`: one parameterized
  Task 16 row per overlay/linked view, bound to the real Godot control, client
  source and API endpoint.
- `tests/benchmarks/v4_open_ended_fidelity.py`: frozen reviewed-v4 and
  provider-capable arm matrix (`v4`, `v64`, `v65`, `v66`, `v67`, `v68`).
- `src/api/routes/inspection.py` and `src/api/persistence_services.py`: selected
  owner `symptom-cue` read under `AGENT_VISIBLE`, with exact tick/identity checks.
- `src/experiments/open_ended_benchmark_collapse_view.py`: native
  `CollapseRecoveryReport` to analytical report-view mapping.
- `tests/architecture/test_open_ended_benchmark_invariants.py`: 18 separately
  selectable invariant rows.

## Current qualification status

| Gate | Status |
|---|---|
| Benchmark contracts, assignment identity, canonical documents | Focused unit tests pass |
| Ordinary execution, boundary evidence, deterministic twins | Focused unit/architecture tests pass |
| Resumable CLI, source assertion, tamper rejection, selection diagnostics | Integration CLI test passes (smoke profile) |
| Durable ordinary-run replay | Integration probe passes against disposable PostgreSQL |
| Social, legal, economic, science, health and environment extractors | Focused unit tests pass |
| Production case wiring (27 controlled cases) | Every controlled case resolves a case-specific native fixture and controlled driver; the wiring guard passes. The sealed mechanism profile at `/tmp/opencode/v467-mechanism-sealed` (manifest SHA-256 `81bca709a9333e8fce996a580f120720e083596fcf06f7f1827bfb67a507f2bd`) completed **27/27 cells / 27/27 assignments**, with **79 passing checks** and **2 explicit unavailable** rows. |
| Native evidence availability | 26 of 27 cases report complete passing controlled evidence. `distribution-mobility` keeps `mobility` and `no-spurious-mobility` explicitly `unavailable`: no legal public config emits `KinshipEdgeRecorded` with a positive generation lag (bootstrap edges are graph-only and admitted cohorts have no parent assignment), and manufacturing links would require a forbidden private mutation. |
| Current-source focused and native gates | Focused V4-67 unit/architecture/native suites plus the V1/V2/V3 invariant gates pass **325 tests (1 skipped)**. `ruff check src tests`, `mypy src tests` (3,588 files), `lint-imports` (25 contracts) and `git diff --check` are clean. |
| Long-history 64-tick native smoke and short-horizon rejection | Integration smoke passes on the frozen v60 ecology family; short-horizon extractor fails closed; twin replay verified; v63 regions rejection retained |
| Fidelity design matrix and exact config round-trips | Focused unit tests pass |
| Lower-tier fidelity execution (32 founders × 16 ticks, nine arms) | Diagnostic passes in 56.5 s; **not** a capacity claim |
| 256-founder durable capacity, 200+ live-owner gate, 512/1,024/2,048 tiers | **Unqualified (measured).** Current-source smoke at `/tmp/palimpsest/v4-67-scale-smoke` (manifest SHA-256 `71eb8eb45694db137392617aba52fa1f07451ee88a99d5d4fb4c3478b9960830`, report SHA-256 `edd73809a1728194b36105cf5c0235a4e4bb4dc30e37b982fd135eb2e8af2084`) completed **17/17** cells with verified self-twin and sealed treatment comparisons for LOD/event/routine/scheduler/routing. Seed-23 `reviewed-high` 256-founder / 32-tick retained **256 live owners** but failed `tick_p95_budget` (~21.7 s vs 1,000 ms). Report status `tested_incomplete`; capacity status `unqualified`. Earlier durable pilot (`/tmp/opencode/v467-pilot2`) still shows seeds 23/47/89 timing out before boundary 256. 512/1,024/2,048 remain unexecuted because the lower tier is unqualified. |
| Published-image Godot browser controls, zero-install container+browser | Source-matched `palimpsest-api:v467final5` (revision `e76a8cd0`, clean). The final Compose receipt selected 45 nodes and recorded 44 passed, 1 documented dense-render diagnostic skip, 0 failed. It includes V4-67 live/replay/zoom and perspective isolation, all five multiscale lenses (`test_multiscale_browser_real_history`), diplomacy/conflict selection, comparison, science/epidemic/ecology, culture/knowledge, institutions, economy, generational history and the open-ended benchmark browser. Overlay coverage maps to the passing nodes: institutions/lineage, diplomacy/conflict, economy/trade, science/epidemic/ecology, culture/knowledge, forked generations and Research UI deep links. Only the separately gated dense hardware lane was skipped. |
| Selected-agent Godot symptom source, collapse history read source | Pinned Godot 4.7.2 headless protocol suite passes (`failed=0`) including both source tests. |
| 18 invariant rows | Architecture rows pass; native integration witness rows pass. |
| Full V1/V2/V3 default, integration, Compose and pinned client suites | Final source-bound receipts on `e76a8cd0`: full default **14,858 selected / 14,854 passed / 4 allowed diagnostics / 0 failed**; integration **175/175**; V1 **11/11**; V2 **34/34**; V2 16-case matrix **passed**; V3 **18/18**; V3 30-case/150-research benchmark **4/4**; V3 100k scale **7/7** (generational 100k in 1,278 s, evidence-rich 100k in 4,022 s, v1-control failed at tick 10,001 with retained `worker_error_V3ScaleRequirementError`); Compose **44 passed / 1 documented diagnostic / 0 failed**; pinned Godot **failed=0**; Research UI **passed**; Ruff, mypy, import-linter and `git diff --check` **passed**. Receipts: `/tmp/opencode/v4-67-receipts-final3/`. |
| Final V4 qualification matrix and M8 closure | **Blocked (final audit).** The sealed matrix at `/tmp/opencode/v4-67-qualroot-final/qualification/qualification.json` (SHA-256 `cfc7236b177d02036f0def2d7432c5a404c223b242da1e2887ccf52764826270`) binds 21 source-bound rows to `e76a8cd0` / digest `e7f72c57…`. All regression, static, browser and invariant rows pass or are allowlisted diagnostics. Required rows `capacity:256` and `case:release-profile` remain blocked/unexecuted: the 256-founder durable cost gate is unqualified and the same-source release case profile has not been run. The organization reference fix postdates the audited source; all 27 controlled cases are now production-wired, and the resealed mechanism profile completes 27/27 cells with 79 passing checks and two explicit `distribution-mobility` unavailable rows. The audit itself still predates the current source, so a fresh source-bound reseal remains required. M8 stays open. |

## Reproduction commands used for the focused gates

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_open_ended_benchmark_contracts.py \
  tests/unit/test_open_ended_benchmark_execution.py \
  tests/unit/test_open_ended_benchmark_organizations.py \
  tests/unit/test_open_ended_benchmark_law.py \
  tests/unit/test_open_ended_benchmark_inter_society.py \
  tests/unit/test_open_ended_benchmark_economy.py \
  tests/unit/test_open_ended_benchmark_science.py \
  tests/unit/test_open_ended_benchmark_health.py \
  tests/unit/test_open_ended_benchmark_environment.py \
  tests/unit/test_open_ended_benchmark_fidelity_design.py \
  tests/unit/test_open_ended_benchmark_collapse_view.py \
  tests/unit/test_open_ended_observer_symptom_cue.py \
  tests/unit/test_open_ended_benchmark_regression.py \
  tests/unit/test_open_ended_benchmark_qualification.py \
  tests/unit/test_open_ended_benchmark_case_wiring.py \
  tests/unit/test_open_ended_benchmark_coverage_manifest.py \
  tests/architecture/test_open_ended_benchmark_boundaries.py \
  tests/architecture/test_open_ended_benchmark_invariants.py
```

```bash
uv run --frozen --python 3.12.14 pytest -q -m integration \
  tests/integration/test_open_ended_benchmark_cli.py \
  tests/integration/test_open_ended_benchmark_long_history.py \
  tests/integration/test_open_ended_benchmark_invariants.py
```

```bash
uv run --frozen --python 3.12.14 pytest -q \
  --junitxml=/tmp/palimpsest/v4-67-default.xml
```

```bash
PALIMPSEST_TEST_DATABASE_URL=<disposable-palimpsest-test-dsn> \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and not scale'
```

```bash
GODOT_BIN=/path/to/Godot_v4.7.2-stable_linux.x86_64
"$GODOT_BIN" --headless --path clients/godot-observer \
  --script res://tests/run_protocol.gd
```

```bash
cd clients/research-ui
./node_modules/.bin/vitest run
./node_modules/.bin/svelte-check --tsconfig ./tsconfig.app.json
./node_modules/.bin/tsc -p tsconfig.node.json
./node_modules/.bin/vite build
```

```bash
docker compose -f compose.yaml -f compose.dev.yaml config
```

```bash
PALIMPSEST_API_IMAGE=palimpsest-api:v467src \
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 \
uv run --frozen --with playwright --python 3.12.14 pytest -q -m compose \
  tests/compose/test_open_ended_benchmark_browser.py \
  tests/compose/test_v4_research_ui_browser.py \
  tests/compose/test_observer_civilization_browser.py -k 'v460'
```

```bash
PALIMPSEST_OPEN_ENDED_SCALE=1 \
PALIMPSEST_OPEN_ENDED_SCALE_ROOT=/tmp/palimpsest/v4-67-scale \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and scale' \
  tests/benchmarks/test_v4_open_ended_population.py
```

```bash
PALIMPSEST_POP_SCALE=1 \
PALIMPSEST_OPEN_ENDED_POP_MODE=pilot \
PALIMPSEST_POP_SCALE_OUTPUT=/tmp/palimpsest/v4-67-pilot \
PALIMPSEST_TEST_DATABASE_URL=<disposable-palimpsest-test-dsn> \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and scale' \
  tests/benchmarks/test_v4_open_ended_population.py::test_open_ended_population_measurement
```

```bash
PALIMPSEST_OPEN_ENDED_SCALE_256=1 \
PALIMPSEST_OPEN_ENDED_SCALE_ROOT=/tmp/palimpsest/v4-67-scale \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and scale' \
  tests/benchmarks/test_v4_open_ended_population.py::test_256_founder_live_owner_diagnostic
```

```bash
PALIMPSEST_V4_BENCHMARK_ROOT=/tmp/palimpsest/v4-67-qualification \
PALIMPSEST_V4_BENCHMARK_RECEIPTS=/tmp/palimpsest/v4-67-roster.json \
uv run --frozen --python 3.12.14 pytest -q -m integration \
  tests/benchmarks/test_v4_open_ended_civilizations.py::test_release_roster_is_read_from_the_caller_root
```

```bash
palimpsest-matrix run \
  --matrix tests/fixtures/matrices/v2-benchmark-suite.json \
  --manifest-root /tmp/palimpsest/v2-matrix
```

```bash
PALIMPSEST_V3_BENCHMARK_ROOT=/tmp/palimpsest/v3-bench \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and scale' \
  tests/benchmarks/test_v3_civilization_benchmark.py
```

```bash
PALIMPSEST_TEST_DATABASE_URL=<disposable-palimpsest-test-dsn> \
uv run --frozen --python 3.12.14 pytest -q -m 'integration and scale' \
  tests/benchmarks/test_v3_historical_queries.py
```

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_v3_generational_scientific_invariants.py \
  tests/unit/test_v3_v2_replay_compat.py
```

## Limits

- Legacy fixture repairs: the measurement-journal `v26` channel rows and the
  recorded-replay provider identity now match the accepted V4-29/V4-53
  composition. Remaining failures are environment- or stateful-DB artifacts,
  not intentionally masked.
- Qualification receipt-roster loading and no-clobber `qualification.json`
  publication are implemented. A current roster evaluates to **blocked**
  because the 256-founder capacity and full browser gates are open; controlled
  case wiring is no longer a blocker.
- The bench is a research sidecar. It changes no default writer, runner schema,
  event/codec pair, observer protocol, command count or metric catalog.
- Missing native support is an explicit `unavailable` row, not a negative result.
- The smoke profile is diagnostic only.
- Godot and browser rows are presentation acceptance; a structural/API test is
  not a substitute for a real-canvas interaction.
- Exact external LLM reproduction requires recorded outputs or stubs.

## See also

- [Development](development.md)
- [V3 benchmark suite](v3-benchmark-suite.md)
- [Statistical experiments](statistical-experiments.md)
- [Causal interventions](causal-interventions.md)
- [Research reproducibility](research-reproducibility.md)
- [Observer](observer.md)
- [Disease mechanics](disease-mechanics.md)
