# Development

[← Previous Page](configuration.md) · [Back to README](../README.md) · [Next → Long-horizon scalability](long-horizon-scalability.md)

## Locked environment

```bash
uv sync --frozen --python 3.12.14
```

Do not omit `--frozen` in development or containers. The reference interpreter is **3.12.14**.

## WorldEngine

`simulation.WorldEngine` is the sole public mutation authority. Construct it from `SimulationRunConfig` (required seed) and immutable `WorldBootstrap`, then:

1. `observe()` → `ObservationBatch` with an engine-issued `TickToken` (projections from tick-start state + prior committed window)
2. Route one observation per agent via `observation_for(AgentId)` / `AgentRuntime` (or `build_perspective` + `CognitiveLoop`)
3. Submit an ordered sequence of `ActionSubmission(token, AgentId, AgentCommand)`
4. `resolve_tick(...)` → `TickResult` and atomic commit to tick N+1

`AgentRuntime` owns per-agent start/active/terminal lifecycle, cognition invocation, memory-update hooks, and submission construction from the engine token. See [Cognition and agent runtime](cognition-runtime.md).

Equivalent bootstrap + seed + ordered submissions must produce identical ticks, revisions, resolutions, objective events, observations, and replay fingerprints. Physical rules and autonomous physiology participate in every committed tick. Perception never invents facts or forms memories. See [Architecture](architecture.md) and [Physical simulation](physical-simulation.md).

## Tests

Default pytest excludes live infrastructure:

```bash
uv run --frozen --python 3.12.14 pytest
# equivalent addopts: -m "not integration and not compose"
```

| Command | What it covers |
| --- | --- |
| `uv run --frozen --python 3.12.14 pytest` | Unit + architecture (no Docker, no PostgreSQL) |
| `uv run --frozen --python 3.12.14 pytest tests/unit/physical -q` | Physical conservation, physiology, scale, seed proofs |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_openai_compatible*.py tests/unit/test_llm_*.py tests/unit/test_fake_llm_provider.py -q` | Provider codec/transport, prompts, factory, fake |
| `uv run --frozen --python 3.12.14 pytest tests/architecture/test_llm_provider_isolation.py -q` | LLM import/signature/logging isolation |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_world_perception*.py tests/unit/test_perception_event_isolation.py -q` | Visibility, noninterference, event audience, routing isolation |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_cognition_*.py tests/unit/test_agent_runtime.py tests/unit/test_imagination_engine.py tests/unit/test_motivation_appraisal.py tests/unit/test_fear_of_death.py tests/unit/test_intention_selection.py tests/unit/test_action_planner.py tests/unit/test_subjective_risk_*.py tests/unit/test_v1_*memory*.py tests/unit/test_memory_reconstruction*.py tests/unit/test_memory_llm_reconstruction.py tests/unit/test_memory_drift_analysis.py tests/unit/test_reconstruction_analysis_service.py tests/unit/test_semantic_belief_*.py tests/unit/test_subjective_*.py tests/unit/test_self_model_development.py tests/architecture/test_cognitive_loop_isolation.py tests/architecture/test_memory_isolation.py tests/architecture/test_social_isolation.py tests/architecture/test_analysis_isolation.py -q` | Cognition + subjective deliberation + beliefs/relationships + reconstructive memory + drift analysis isolation |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_compatibility_matrix.py tests/unit/test_v2_*.py tests/unit/test_v1_regression_gate.py tests/unit/test_alembic_head_pin.py -q` | Compatibility matrix, golden configs, flags-off gate, Alembic `0018` pin |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_runner_config_v4_flags.py tests/unit/test_runner_config_v56.py tests/unit/test_v4_scaffolding_gate.py tests/unit/test_v4_versioning_reservations.py tests/unit/test_v4_migration_plan.py tests/unit/test_v4_scale_contracts.py tests/unit/test_observer_capability_manifest.py tests/unit/test_observer_scale_mirror.py -q` | V4-01 scaffolding: closed unowned flags, accepted-but-unemitted v56, fail-closed gate, reservations, migration order, scale contract, observer capabilities |
| `uv run --frozen --python 3.12.14 pytest tests/architecture/test_v4_architecture_invariants.py tests/architecture/test_v4_context_registry.py -q` | V4 architecture invariants: pins, authority, magic-actor scan, read-only clients |
| `PALIMPSEST_V4_SCALE_IDS=10000 uv run --frozen --python 3.12.14 pytest tests/benchmarks/test_v4_scale_contract.py -q` | Opt-in V4 partition measurement lane (unset skips; no capacity claim) |
| `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_agent_runtime_world_engine.py -q` | In-memory AgentRuntime ↔ WorldEngine (no Postgres) |
| `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_episodic_memory_pgvector.py tests/integration/test_memory_concurrency.py tests/integration/test_migrations.py tests/integration/test_subjective_state_persistence.py tests/integration/test_experiment_repository.py -q` | Opt-in Postgres episodic + subjective + experiment records + migration head `0018` |
| `uv run --frozen --python 3.12.14 pytest -m integration` | Disposable Postgres via `PALIMPSEST_TEST_DATABASE_URL` |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_comparison_contract.py tests/unit/test_observer_comparison_publication.py tests/unit/test_observer_comparison_filesystem.py tests/unit/test_observer_comparison_api.py tests/architecture/test_observer_comparison_boundaries.py -q` | V4-63 comparison contract, fixed-window fold, immutable store, authenticated reads, and boundary guards |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_statistical_experiment_*.py tests/architecture/test_statistical_experiment_boundaries.py -q` | V4-64 frozen matched design, V4 presets, assignment evidence, exclusion ledger, paired statistics/report, CLI, and authority guards |
| `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_statistical_experiments.py -q` | V4-64 production CLI qualification: ecological sweep, science/market true zeros, commons coverage, protocol exclusion, single-seed suppression, resume, deterministic twin |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_causal_intervention_*.py tests/architecture/test_causal_intervention_boundaries.py -q` | V4-65 frozen intervention identity, verified shared prefix/no-op parity, typed boundary treatments, matched endpoints/report, immutable store, CLI, and authority guards |
| `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_causal_interventions.py -q` | V4-65 production CLI qualification: two-seed matched run, inspect/verify/compare, deterministic twin, rehashed-scalar rejection, resume |
| `PALIMPSEST_API_IMAGE=palimpsest-api:v463 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --with playwright --python 3.12.14 pytest -m compose -q tests/compose/test_observer_comparison_browser.py` | V4-63 real-image comparison browser lane (seeded finalized runs, API values, open workspace, no seek) |
| `xvfb-run -a -s "-screen 0 1280x800x24" env PALIMPSEST_API_IMAGE=palimpsest-api:v463 PALIMPSEST_V463_DENSE_WORKLOAD=1 PALIMPSEST_V463_BASELINE_WEB=/path/to/parent-web PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --with playwright --python 3.12.14 pytest -m compose -q tests/compose/test_observer_render_performance_browser.py` | V4-63 dense exported-Web workload (5,000 bodies, 2,000 icons, 10,000 receipts; adoption, 50 ms RAF gate, Compare open/closed, far-view draw-call ratio). The hardware renderer needs a display; `PALIMPSEST_V463_RENDERER=swiftshader` records the software floor and skips the responsiveness gate. `PALIMPSEST_V463_BASELINE_WEB` is an export of the parent revision; when unset, the draw-call gate is reported unqualified. |
| `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m "integration and scale" tests/benchmarks/ -q` | Long-run scale harness (deterministic fake cognition; default 1k/10k ticks; `PALIMPSEST_SCALE_BENCH_EXTENDED=1` adds 50k; optional `PALIMPSEST_SCALE_BENCH_TICKS`). Also covers observer catch-up / seek / multi-observer isolation scenarios in `tests/benchmarks/test_observer_scale_scenarios.py`. |
| `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m "integration and scale" tests/integration/test_generational_scale.py -q` | Opt-in 100000-tick generational durability gate: cohorts, gaps, snapshot/history cadence, exact hashes, historical seek parity, deterministic twin, indexed receipt membership. A skipped database gate is not a passing durability check. |
| `PALIMPSEST_TEST_DATABASE_URL=... PALIMPSEST_RETIREMENT_TICKS=10000 uv run --frozen --python 3.12.14 pytest -m "integration and scale" tests/benchmarks/test_retirement_composition.py -q` | Opt-in retirement off/on composition pair: identical scientific counters, resident vs retired owner counts, capped frozen-state estimate; writes `task5-retirement/composition/`. |
| `PALIMPSEST_SCALE_BENCH_OUTPUT=... uv run --frozen --python 3.12.14 pytest -m "integration and scale" tests/integration/test_long_run_checkpoints.py::test_checkpoint_cadences_measure_identical_histories -q` | Checkpoint cadence sweep at 600 ticks; writes `task9-cadence/checkpoint-cadence.json`. |
| `uv run --frozen --python 3.12.14 pytest -m compose` | Compose file checks and optional stack smoke |
| `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd` | Pinned Godot 4.7.2 protocol suite (83 suites, expects `godot_protocol_tests failed=0`) |
| `cd clients/research-ui && pnpm test && pnpm check && pnpm build` | Research UI tests, type/Svelte checks, production build |
| `uv run --frozen --python 3.12.14 ruff check src tests` | Lint |
| `uv run --frozen --python 3.12.14 mypy src tests` | Strict typing |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_packaging.py` | Wheel install / package discovery |

Integration tests **fail** in CI if `PALIMPSEST_TEST_DATABASE_URL` is missing; locally they **skip** with a warning. The URL must name a disposable `palimpsest_test` database. Unsafe names (`postgres`, `template0`, `template1`) are rejected before migration. `CREATE EXTENSION vector` requires privilege; limitation skips locally with WARNING.

Compose tests never run in the default suite. The smoke test uses a unique Compose project name and `PALIMPSEST_API_PUBLISH_PORT`, captures **redacted** logs on failure, and always `down --volumes --remove-orphans` for that project only.

Set `PALIMPSEST_TEST_DEBUG=1` for concise test-harness DEBUG on stderr.

## Migrations

Alembic does **not** store a database URL in `alembic.ini`. `alembic/env.py` loads validated settings (`PALIMPSEST_DATABASE_URL`, or the test URL for integration).

```bash
./scripts/migrate.sh
# or:
export PALIMPSEST_DATABASE_URL='postgresql+asyncpg://palimpsest:palimpsest@127.0.0.1:5432/palimpsest'
uv run --frozen --python 3.12.14 alembic upgrade head
```

Revision `0001` enables `pgvector`. Revision `0002` creates the append-only simulation event store. Revisions `0003`/`0004` add physical state and occurrence context. Revision `0005` adds owner-scoped episodic memory tables. Revision `0006` adds reconstruction/derivation provenance (append-only reconstruction tables; selective content immutability on traces). Revision `0007` adds semantic beliefs and directed relationship profiles (append-only revisions; outside `AUTHORITATIVE_TABLES`). Revision `0008` adds social transmission provenance columns on memory traces and belief evidence. Revision `0009` adds runner pending-finalization/outbox tables. Revision `0010` adds append-only experiment definition/assignment/result records. Current head is **`0018`**; see [Persistence](persistence.md) for the later event-index, branch-lineage, and memory-embedding revisions. Downgrade of `0001` is a documented no-op for the extension. Never use `metadata.create_all()`.

## Local run scripts

Convenience wrappers live under `scripts/` (repo root as cwd):

| Script | Equivalent |
| --- | --- |
| `./scripts/up.sh` | Same pull path as `./run.sh` |
| `./scripts/down.sh` | `docker compose down` |
| `./scripts/api.sh` | Compose `db` → `alembic upgrade head` → host Uvicorn `--reload` |
| `./scripts/migrate.sh` | `uv run --frozen --python 3.12.14 alembic upgrade head` |

`api.sh` and `migrate.sh` create `.env` from `.env.example` when missing and ensure a development `PALIMPSEST_DATABASE_URL` is set. They still honor an already-exported URL or an existing `.env`.

## Local API

Runtime requires `PALIMPSEST_DATABASE_URL`. Preferred:

```bash
./scripts/api.sh
```

Factory entrypoint without the wrapper:

```bash
uv run --frozen --python 3.12.14 uvicorn api.app:create_app --factory --host 127.0.0.1 --port 8080
```

`GET /health` returns exactly `{"status":"ok"}` without querying PostgreSQL. Unsupported methods return 405. `X-Request-ID` is accepted when safe, otherwise generated.

## Docker Compose

The normal start pulls a published image. It does not install Godot, open the editor, install export templates, export the client, or copy web files.

```bash
./run.sh
# or: ./scripts/up.sh
# or: docker compose up -d
```

When the stack is ready the script prints `INFO startup_ready url=http://127.0.0.1:8080/`. Open that page. `PALIMPSEST_API_PUBLISH_PORT` changes the host port. `./run.sh --open` launches a browser when `xdg-open` or `open` exists.

`./run.sh` does not build. If the release image is not published yet, the pull fails and the message points at `./run-dev.sh`. That contributor command builds `compose.dev.yaml` with the pinned editor inside the image export stage. It exports `PALIMPSEST_REVISION` from `git rev-parse HEAD`, or `unknown` when git cannot provide a revision. The image stores that value, and `GET /version` reports it as `revision`.

```bash
./run-dev.sh
docker build --target observer-export --output type=local,dest=clients/godot-observer/build/web .
```

The second command extracts the web files without opening the editor. A URL `/?run_id=<id>` starts that session. The query never carries a token. A missing or mismatched observer protocol is `[observer.protocol] parse_failed reason_code=unsupported_observer_protocol`. When the page supplies a run id, the client logs `[observer.session] web_run_id_applied run_id=%s`.

Order: database health → one-shot `alembic upgrade head` → API. The API image runs Uvicorn as uid **1001** on port 8080. Healthcheck uses Python `urllib`, not `curl`. Host `./scripts/api.sh` leaves `PALIMPSEST_PRESENTATION_WEB_ROOT` unset, so it does not mount the export.

Optional Research UI: `pnpm --dir clients/research-ui build` then set `PALIMPSEST_RESEARCH_WEB_ROOT` to `clients/research-ui/dist`. `compose.dev.yaml` passes through `PALIMPSEST_RESEARCH_WEB_ROOT` / `PALIMPSEST_RESEARCH_MATRIX_ROOT`. Opt-in compose checks: `pytest -m compose tests/compose/test_research_ui_wiring.py`. Smoke against a running stack: set `PALIMPSEST_COMPOSE_RESEARCH_SMOKE_URL=http://127.0.0.1:8080` when dist is mounted. See [Research UI](research-ui.md). V2 benchmark matrix artifacts and scientific/zero-install gates: [V2 benchmark suite](v2-benchmark-suite.md).

The database image stays digest-pinned. The API image is `PALIMPSEST_API_IMAGE` or `ghcr.io/deliium/palimpsest:0.1.0`. Application install uses `uv sync --frozen --no-dev --no-editable`. Contributor builds set `network: host` so `uv` can resolve PyPI when the Docker bridge DNS is unavailable. Manual image builds on the same hosts may need `docker build --network=host`.

Release builds carry source attestations. `docker build` accepts `PALIMPSEST_REVISION` plus at most one of `PALIMPSEST_SOURCE_CLEAN=true` or `PALIMPSEST_SOURCE_ARTIFACT_DIGEST=<sha256>`. The build fails when both are supplied, when an attestation has no non-`unknown` revision, or when the digest is not 64 lowercase hex characters; omitting both still builds, but the image is explicitly unattested (`source-clean=false`, empty digest). The values become the `org.opencontainers.image.revision`, `io.palimpsest.source-clean` and `io.palimpsest.source-artifact-digest` labels, which the benchmark producer forwards as `--code-revision` and `--source-artifact-digest`. A revision string alone is never proof of clean source.

Development passwords in `compose.yaml` are **non-production**. Expanded `docker compose config` output is **not secret-safe**. Production extension-privilege design is deferred.

```bash
docker compose config --quiet
uv run --frozen --python 3.12.14 pytest -m compose
./scripts/down.sh
```

## Generational runner verification

Routine feature gates (no PostgreSQL):

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_runner_config_v55.py \
  tests/unit/test_generational_models.py \
  tests/unit/test_generational_population_runner.py \
  tests/unit/test_generational_stopping.py \
  tests/unit/test_generational_criteria.py \
  tests/unit/test_generational_artifacts.py \
  tests/unit/test_generational_sampling.py \
  tests/unit/test_experiment_bl.py \
  tests/unit/test_generational_execution.py \
  tests/unit/test_generational_cli.py -q
uv run --frozen --python 3.12.14 palimpsest-matrix generational --help
uv run --frozen --python 3.12.14 palimpsest-matrix model-routing --help
```

Model routing (V4-53) focused checks:

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_runner_model_routing.py \
  tests/unit/test_llm_model_routing.py \
  tests/unit/test_model_routing_cognitive_dispatch.py \
  tests/unit/test_model_routing_cognition_trace.py \
  tests/unit/test_model_routing_experiment.py \
  tests/unit/test_model_routing_cli.py \
  tests/unit/test_model_routing_runner_e2e.py -q
uv run --frozen --python 3.12.14 pytest -m integration \
  tests/integration/test_llm_recording_replay.py -q
```

Durability and history require a validated disposable `palimpsest_test`
database:

```bash
PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest \
  -m integration tests/integration/test_generational_history.py -q
PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest \
  -m 'integration and scale' tests/integration/test_generational_scale.py -q
```

Historical replay is objective inspection, not subjective restart. Exact
external-LLM reproduction needs deterministic fakes or validated recordings;
source revision plus a clean assertion/digest and the registered execution
recipe are archive inputs. See [Generational runner](generational-runner.md).

## Hierarchical scheduler verification

Focused live, contract, replay, analytics, and architecture gates (no
PostgreSQL):

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_hierarchical_scheduler_*.py \
  tests/architecture/test_hierarchical_scheduler_boundaries.py -q
uv run --frozen --python 3.12.14 lint-imports
```

Durable decision persistence and the `0017` → `0018` migration require a
validated disposable `palimpsest_test` database:

```bash
PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest \
  -m integration tests/integration/test_hierarchical_scheduler_journal.py \
  tests/integration/test_tick_journal.py tests/integration/test_migrations.py -q
```

A skipped database lane is unexecuted, not a durability pass. See
[Hierarchical scheduler](hierarchical-scheduler.md).

## Generational observer verification

Focused Python gates for the demographic/lineage projections:

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term \
  tests/unit/test_observer_demographics.py \
  tests/unit/test_observer_population_replay.py \
  tests/unit/test_observer_demographic_api.py \
  tests/unit/test_lineage_participants.py \
  tests/unit/test_lineage_participant_api.py \
  tests/unit/test_lineage_filesystem.py \
  tests/unit/test_lineage_api.py \
  tests/unit/test_lineage_pagination.py \
  tests/unit/test_godot_observer_fixtures.py \
  tests/unit/test_godot_protocol_mirror.py \
  tests/unit/test_observer_export_pins.py \
  tests/architecture/test_godot_generational_boundaries.py \
  tests/architecture/test_observer_isolation.py \
  tests/architecture/test_lineage_explorer_boundaries.py -q
```

The pinned Godot suite is the same two-pass sequence used above; registered
suites now include `test_generational_http`, `test_demographic_models`,
`test_lineage_models`, `test_generational_session`, `test_lineage_session`,
`test_generational_view`, and `test_generational_navigation`.

Published-image acceptance requires Docker and Playwright:
`tests/compose/test_observer_browser.py` remains the V2 smoke, and the
generational suite is expected to run against the same built image with
separate inspection/debug credentials and a test-owned lineage volume. `start_bl_generational`
starts the unmodified real Experiment BL condition (seed 23, horizon 16) and
asserts two nonfounder generations and committed stage changes through the API;
BL uses regional locations, so it is an API/scientific proof rather than a
Godot-layout browser run. `start_generational` starts a layout-compatible
reference-location generational run for the exported-browser assertions. The
producer creates a separate controlled durable v55 run with a trusted ordinary
Feed command, projects its objective genealogy, and publishes explicitly
constructed mentorship/knowledge fixtures for the same run/boundary; those
fixtures are labeled as presentation evidence, not emergent-learning proof. A skipped image,
browser, or editor prerequisite is an unexecuted gate and must be reported as
such.

## Regional migration verification

Focused reproduction and contract checks:

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_experiment_ay.py tests/unit/test_regional_migration_observer.py tests/unit/test_regional_demographics.py tests/unit/test_runner_config_v44.py -q
uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_regional_travel_persistence.py tests/integration/test_episodic_memory_pgvector.py -q
```

The integration command requires `PALIMPSEST_TEST_DATABASE_URL` targeting a
validated disposable `palimpsest_test` database; a skipped database gate is not
a passing durability check. Use the checksum-pinned **Godot 4.7.2** editor from
`clients/godot-observer/export/pins.env`, as in the observer-image workflow:

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

Set `GODOT_BIN` to that executable. The editor pass registers global classes on
a fresh checkout. The registered regional suite checks parsing, reduction,
origin-anchored rendering, capacity wait, arrival/end, and backward frame seek.
Full Ruff, mypy, import-linter, architecture, V1/V2 compatibility, and pytest
gates are still required before declaring the feature verified. Run status and
unresolved failures belong to the active implementation plan.

## Long-horizon scale gates

Long-horizon runs are opt-in and budgeted; see
[Long-horizon scalability](long-horizon-scalability.md) for the verified envelope
and exact artifacts.

```bash
PALIMPSEST_SCALE_BENCH_TICKS=10000 \
PALIMPSEST_SCALE_BENCH_LANES='v1-control,generational,evidence-rich,historical-query' \
PALIMPSEST_SCALE_BENCH_TIMEOUT_SECONDS=300 \
uv run pytest -m 'integration and scale' tests/benchmarks/test_v3_long_horizon.py
uv run pytest -m 'integration and scale' tests/benchmarks/test_v3_historical_queries.py
uv run pytest -m integration tests/integration/test_v3_historical_query_safety.py
uv run pytest tests/unit/test_v3_scale_support.py
```

A `timed_out` or `failed` worker is a recorded result, not a pass. Dense
evidence-rich 100k completion is not claimed; the generational 100k lane can
complete ticks with an extinct final population, which is a throughput result
only.

## Large-scale persistence (V4-54)

The [large-scale persistence qualification](large-scale-persistence.md)
documents the eight measured surfaces, matched baseline/candidate gates,
snapshot cadence evidence, backpressure/retry semantics, rollback and the
explicit one-seed limits.

```bash
PALIMPSEST_TEST_DATABASE_URL=postgresql+asyncpg://…/palimpsest_test \
PALIMPSEST_V4_PERSISTENCE_BENCH=1 \
PALIMPSEST_V4_PERSISTENCE_VARIANT=baseline \
PALIMPSEST_V4_PERSISTENCE_SEEDS=23 \
PALIMPSEST_V4_PERSISTENCE_REPETITIONS=3 \
PALIMPSEST_SCALE_BENCH_OUTPUT=/tmp/opencode/v4-54-baseline \
uv run pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_large_scale_persistence.py -q
```

Run the same command with `VARIANT=candidate` in a second worktree, then:

```bash
uv run python -m tests.benchmarks.v4_large_scale_persistence compare \
  /tmp/opencode/v4-54-baseline/baseline.json \
  /tmp/opencode/v4-54-candidate/candidate.json
```

## Live-population scale (V4-48)

The [live-population baseline](v4-population-scale.md) documents the opt-in
matrix, artifact verification, and SQL prerequisites. To run a covered smoke
with a fresh output root outside the checkout:

```bash
PALIMPSEST_POP_SCALE=1 PALIMPSEST_POP_SCALE_MODE=smoke \
  PALIMPSEST_POP_SCALE_OUTPUT=/tmp/opencode/v4-48-smoke \
  uv run pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_population_scale.py -q --cov --cov-report=term
```

## Civilization analytics (V4-47)

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_civilization_analytics_capture.py \
  tests/unit/test_civilization_analytics_sources.py \
  tests/unit/test_civilization_analytics_positive_run.py \
  tests/unit/test_civilization_analytics_snapshot.py \
  tests/unit/test_civilization_analytics_store.py \
  tests/unit/test_civilization_analytics_api.py \
  tests/unit/test_civilization_candidates.py \
  tests/unit/test_civilization_transitions.py \
  tests/architecture/test_civilization_analytics_boundaries.py -q
```

## V3 generational civilization benchmark

The thirty-case suite and its qualification harness are documented in
[V3 benchmark suite](v3-benchmark-suite.md).

```bash
uv run --frozen --python 3.12.14 pytest -q   tests/unit/test_v3_benchmark_comparison.py

PALIMPSEST_V3_SOURCE_REVISION=<revision> \
PALIMPSEST_V3_SOURCE_ARTIFACT_DIGEST=<sha256> \
PALIMPSEST_V3_BENCHMARK_ROOT=/tmp/palimpsest/benchmark \
uv run --frozen --python 3.12.14 pytest -m 'integration and scale' \
  tests/benchmarks/test_v3_civilization_benchmark.py -q
```

Synthetic test identities are labeled; a real run requires exactly one explicit
source assertion. Mechanism suites can be verified with `--require-complete`;
research suites verify integrity while retaining legal nulls.

Published-image acceptance has two modes. Optional local runs skip a missing
Docker CLI, Playwright or `PALIMPSEST_API_IMAGE` with an explicit reason. Set
`PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1` to make those prerequisites failures
instead, which is how the release gate is run:

```bash
PALIMPSEST_API_IMAGE=<source-matched-image> \
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 \
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q
```

Two bounded stress probes are opt-in and are skipped by the default collection
(`PALIMPSEST_V3_PUBLICATION_SCALE_FRAMES`, `PALIMPSEST_V3_INCREMENTAL_SCALE_BOUNDARIES`):

```bash
PALIMPSEST_V3_PUBLICATION_SCALE_FRAMES=20000 \
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term \
  tests/benchmarks/test_cultural_publication_rss.py -q

PALIMPSEST_V3_INCREMENTAL_SCALE_BOUNDARIES=5000 \
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term \
  tests/benchmarks/test_incremental_trait_analysis.py -q
```

Both are synthetic measurement lanes. They are reported separately and are
never counted as required-gate passes or as 10k/100k scientific-scale
certification.

## V4-67 open-ended benchmark

The integrated M8 benchmark is documented in
[V4-67 open-ended civilizations benchmark](v4-open-ended-civilizations-benchmark.md).

```bash
palimpsest-matrix open-ended-benchmark list
palimpsest-matrix open-ended-benchmark run \
  --root /tmp/palimpsest/v4-67/mechanism --profile mechanism \
  --source-revision <revision> --source-clean
palimpsest-matrix open-ended-benchmark verify \
  --root /tmp/palimpsest/v4-67/mechanism --require-complete
```

```bash
# Closed legacy-regression lanes (Task 18); receipts stay outside Git.
uv run --frozen --python 3.12.14 python -m tests.benchmarks.v4_open_ended_regression_runner \
  --all \
  --output /tmp/palimpsest/v4-67-regression \
  --database-url "$PALIMPSEST_TEST_DATABASE_URL" \
  --image "$PALIMPSEST_API_IMAGE"
```

```bash
# Qualification matrix over a caller-owned receipt roster (Task 19).
PALIMPSEST_V4_BENCHMARK_ROOT=/tmp/palimpsest/v4-67-qualification \
PALIMPSEST_V4_BENCHMARK_RECEIPTS=/tmp/palimpsest/v4-67-qualification/receipt-roster.json \
uv run --frozen --python 3.12.14 pytest -m 'integration and scale' -q \
  tests/benchmarks/test_v4_open_ended_civilizations.py::test_release_roster_is_read_from_the_caller_root
```

The focused contract, extractor, fidelity-design, symptom-cue, collapse-view and
invariant gates are listed in that document. Current-source Task 18 receipts and
the Task 19 resealed qualification matrix are sealed under
`/tmp/palimpsest/v4-67-task18/`; required `capacity:256` remains blocked and the
unfiltered five-seed release research profile is unexecuted, so M8 stays open.

## Macro-society verification

| Command | Coverage |
| --- | --- |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_macro_society_*.py -q` | Contract, evidence, detection, identity, lineage, layers, metrics, codec, publication, filesystem, API, CLI |
| `uv run --frozen --python 3.12.14 pytest tests/architecture/test_macro_society_boundaries.py -q` | Analysis-only authority, import boundaries, magic-actor scan, pins |
| `uv run --frozen --python 3.12.14 pytest tests/architecture/test_v4_context_registry.py tests/architecture/test_v4_architecture_invariants.py -q` | Fourteen-context registry at `v4-context-map-v2` |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_metric_specifications.py -q` | Catalog at 140 families |
| `pnpm --dir clients/research-ui build` / `pnpm --dir clients/research-ui test` | Read-only Macro-societies panel |

Publication is opt-in: `palimpsest-matrix generational ... --macro-society-root
<dir>` reports `macro_society_publication_status`. A missing completed-run
harvest producer reports `status=unavailable` with
`reason_code=macro_society_harvest_unavailable`; a storage failure changes only
the receipt. No capacity claim is made.

## See also

- [Long-horizon scalability](long-horizon-scalability.md)
- [Large-scale persistence](large-scale-persistence.md)

- [Architecture](architecture.md)
- [V2 benchmark suite](v2-benchmark-suite.md)
- [V3 benchmark suite](v3-benchmark-suite.md)
- [Cognition and agent runtime](cognition-runtime.md)
- [Memory reconstruction](memory-reconstruction.md)
- [LLM providers](llm-providers.md)
- [Configuration](configuration.md)
- [Persistence](persistence.md)


## Cultural-contact verification

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_contact_contracts.py \
  tests/unit/test_runner_config_v45.py \
  tests/unit/test_contact_arrivals.py \
  tests/unit/test_contact_relocations.py \
  tests/unit/test_contact_events.py \
  tests/unit/test_contact_checkpoint.py \
  tests/unit/test_contact_perception.py \
  tests/unit/test_contact_observer.py \
  tests/unit/test_contact_memory.py \
  tests/unit/test_society_contact.py \
  tests/unit/test_contact_cultural_change.py \
  tests/unit/test_contact_hybrid_practice.py \
  tests/unit/test_contact_knowledge_transfer.py \
  tests/unit/test_contact_lexical_borrowing.py \
  tests/unit/test_contact_reputation_transfer.py \
  tests/unit/test_experiment_ba.py -q
```

## Symbolic-language verification

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_symbolic_language.py \
  tests/unit/test_symbolic_language_learning.py \
  tests/unit/test_symbolic_language_transmission.py \
  tests/unit/test_symbolic_language_runtime.py \
  tests/unit/test_symbolic_language_checkpoint.py \
  tests/unit/test_symbolic_language_rows.py \
  tests/unit/test_symbolic_composition_metrics.py \
  tests/unit/test_symbolic_distribution_metrics.py \
  tests/unit/test_symbolic_message_flow_metrics.py \
  tests/unit/test_runner_config_v46.py \
  tests/unit/test_symbolic_language_observer.py \
  tests/unit/test_experiment_bb.py -q
```

## Semantic-drift verification

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_semantic_sense_history.py \
  tests/unit/test_symbolic_sense_history.py \
  tests/unit/test_runner_ledger_export.py \
  tests/unit/test_runner_lifecycle_export.py \
  tests/unit/test_semantic_drift_rows.py \
  tests/unit/test_semantic_stability_metrics.py \
  tests/unit/test_semantic_drift_metrics.py \
  tests/unit/test_semantic_divergence_metrics.py \
  tests/unit/test_metric_specifications.py \
  tests/unit/test_metric_service.py \
  tests/unit/test_experiment_bc.py -q
```

Expected selectors: 45 commands, 73 observer semantic types, 124 metric families,
`runner-config-v47` as the latest accepted schema (v46 remains valid for
symbolic-only runs), `replay-v22`/codec `v20`, and Alembic `0018`.

Translation verification:

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_translation_contracts.py \
  tests/unit/test_runner_config_v47.py \
  tests/unit/test_translation_learning.py \
  tests/unit/test_translation_rows.py \
  tests/unit/test_experiment_bd.py \
  tests/unit/test_translation_overlay.py -q
```

## Generational narrative verification

Focused suites:

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_generational_narrative_contracts.py \
  tests/unit/test_runner_config_v48.py \
  tests/unit/test_narrative_witnesses.py \
  tests/unit/test_narrative_source_loss.py \
  tests/unit/test_narrative_retellings.py \
  tests/unit/test_narrative_records.py \
  tests/unit/test_narrative_transitions.py \
  tests/unit/test_narrative_themes.py \
  tests/unit/test_generational_narrative_persistence.py \
  tests/unit/test_generational_narrative_rows.py \
  tests/unit/test_generational_narrative_harvest.py \
  tests/unit/test_generational_narrative_continuity_metrics.py \
  tests/unit/test_narrative_source_loss_metrics.py \
  tests/unit/test_narrative_historical_alignment_metrics.py \
  tests/unit/test_experiment_be.py \
  tests/unit/test_generational_narrative_overlay.py \
  tests/architecture/test_v3_generational_narratives_analysis_only.py
```

Also run the full pytest, Ruff, mypy, import-linter/architecture isolation, the
compatibility matrix, V1 regression and V2 scientific invariant gates, and the
BB/BC/BD experiment regressions. Confirm 45 commands, 73 observer semantic
types, 124 metric families, runner schema v49 only with the deterministic mode, replay v22 /
codec v20, and Alembic `0018`.


Institution verification:

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_concepts_contracts.py \
  tests/unit/test_institution_concepts_loop.py tests/unit/test_institution_rows.py \
  tests/unit/test_institution_composition.py tests/unit/test_institution_emergence.py \
  tests/unit/test_runner_config_v49.py tests/unit/test_experiment_bf.py \
  tests/architecture/test_v3_institution_emergence_analysis_only.py -q
```

Expected: 45 commands, 73 observer semantic types, 124 metric families,
`runner-config-v49` only when a deterministic institution mode is present,
replay `EVENT_SCHEMA_REPLAY_V22`, codec `v20`, Alembic `0018`.


## Institutional decay focused checks

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_institutional_decay_contracts.py tests/unit/test_runner_config_v54.py tests/unit/test_institutional_decay_updates.py tests/unit/test_institutional_decay_runtime.py tests/unit/test_institutional_decay_checkpoints.py tests/unit/test_institutional_decay_analysis.py tests/unit/test_institution_lineage.py tests/unit/test_institutional_decay_composition.py tests/unit/test_institutional_decay_metrics.py tests/unit/test_experiment_bk.py tests/unit/test_institutional_decay_invariants.py -q
uv run --frozen --python 3.12.14 pytest tests/architecture/test_v3_institutional_decay_isolation.py -q
```

Pins remain commands 43, observer semantic types 73, metric families 130,
replay/codec V22/v20, Alembic `0018`, `/v1`, `observer-protocol-v1`,
`prepare_parallel=False`, default runner write `runner-config-v4`, and the
legacy result default `runner-result-v2`. New `runner-config-v55` /
`runner-result-v3` are feature-selected only. Older sections of this document
retain earlier metric counts as historical context.

## Generational experiment focused checks

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_experiment_bm.py tests/unit/test_experiment_bm_execution.py tests/unit/test_generational_matrix_factors.py tests/unit/test_generational_cohort_metrics.py tests/unit/test_generational_cohort_collectors.py -q
uv run --frozen --python 3.12.14 pytest tests/unit/test_generational_matrix_execution.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py -q
```

Expected: 130 metric families, BM's ten paired arms and matrix factors execute
on `runner-config-v55`, the comparison metric is present for generational arms
and absent for legacy arms, and default write/result, command, observer, replay,
and migration pins are unchanged.

## Historical contingency checks

`uv run pytest tests/unit/test_path_dependence_end_to_end.py -q` runs the fake-only smoke workflow. PostgreSQL path-dependence integration and the tick-100 scale profile are opt-in and reported as separate verification gaps when infrastructure is unavailable. See [Historical contingency](historical-contingency.md).

## Lineage explorer checks

```sh
uv run --frozen --python 3.12.14 pytest tests/unit/test_lineage_* tests/architecture/test_lineage_explorer_boundaries.py
```

Capture and catalog tests use temporary filesystem roots; no PostgreSQL is required.

## Civilization overlay verification

Focused Python/API/architecture and producer gate:

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term \
  tests/unit/test_observer_civilization.py \
  tests/unit/test_observer_civilization_api.py \
  tests/unit/test_civilization_capture.py \
  tests/unit/test_civilization_publication.py \
  tests/unit/test_civilization_filesystem.py \
  tests/unit/test_civilization_cli.py \
  tests/unit/test_civilization_overlay_api.py \
  tests/unit/test_civilization_markers_api.py \
  tests/unit/test_civilization_fixtures.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/architecture -q
```

Dense render/read load fixture (no PostgreSQL required):

```bash
uv run --frozen --python 3.12.14 pytest -m "integration and scale" \
  tests/benchmarks/test_civilization_playback.py -q
```

Published-image browser acceptance uses the same built image and a disposable
database. The civilization fixture mounts the Task 6 `compose.civilization.yaml`
override, a read-only host root, capability credentials, and the real 256-tick
`civ-real-` producer:

```bash
PALIMPSEST_API_IMAGE=<built-image> \
  uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose \
  tests/compose/test_observer_browser.py \
  tests/compose/test_observer_generational_browser.py \
  tests/compose/test_observer_civilization_browser.py -q
```

Pinned Godot 4.7.2 checks (the editor pass registers global classes on a fresh
checkout):

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

The civilization acceptance covers real/full versus aggregate LOD semantic
digests, warmed control-to-visible p95, a 50-seek request/cache bound,
capture-off objective playback, GET-only traffic, and inspection/debug
separation. Missing Docker, image, Playwright, or the pinned editor is an
unexecuted gate, not a pass. See
[Godot civilization overlays](godot-civilization-overlays.md#verification-handoff)
for the measured handoff and real-versus-constructed provenance.

## Generational Research UI verification (V3-42)

Run from the repository root:

```bash
pnpm --dir clients/research-ui check
pnpm --dir clients/research-ui test
pnpm --dir clients/research-ui build
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term \
  tests/architecture \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_research_ui_state.py \
  tests/unit/test_research_matrix_fs.py \
  tests/unit/test_research_cultural_api.py \
  tests/unit/test_semantic_history_api.py \
  tests/unit/test_semantic_history_projection.py \
  tests/unit/test_observer_population_replay.py \
  tests/unit/test_observer_demographic_api.py \
  tests/unit/test_lineage_api.py \
  tests/unit/test_civilization_overlay_api.py \
  tests/unit/test_benchmark_research_ui_artifacts.py -q
```

Optional pinned gates:

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
uv run --frozen --python 3.12.14 pytest -m compose \
  tests/compose/test_generational_research_ui_browser.py -q
```

The browser file skips unless `PALIMPSEST_COMPOSE_RESEARCH_SMOKE_URL` and
`PALIMPSEST_COMPOSE_RESEARCH_RUN_ID` point at a running prebuilt SPA. Godot
commands require the pinned 4.7.2 binary. Report unavailable prerequisites as
UNEXECUTED; do not treat them as passing.

Cultural browser proofs should use the trusted helpers for
`tests/fixtures/matrices/v3-cultural-metrics.json` and
`tests/fixtures/cultural_metrics/known-lineage-v1.json`. Constructed lineage,
civilization, teaching or institution presentation fixtures prove rendering
only, not emergent learning or institutions. Unit/mounted tests never write to
artifact roots; API reads keep filesystem bytes unchanged.

## Organization gates

- `uv run pytest tests/unit/test_organization_*.py -q`
- `uv run pytest tests/architecture/test_organization_boundaries.py tests/architecture/test_organization_operations_boundaries.py -q`
- `uv run pytest tests/unit/test_organization_end_to_end.py tests/unit/test_organization_operations_end_to_end.py -q`
- `uv run pytest tests/unit/test_organization_cli.py tests/unit/test_organization_operations_publication.py -q`
- `uv run pytest tests/unit/test_organization_operations_{determinism,isolation,metrics,catalog}.py -q`
- `uv run pytest tests/unit/test_organization_operations_api.py tests/unit/test_organization_api.py -q`
- `cd clients/research-ui && ./node_modules/.bin/vitest run src/views/OrganizationsPanel.test.ts`
- `cd clients/research-ui && ./node_modules/.bin/svelte-check --tsconfig ./tsconfig.app.json`

## Dispute-resolution gates (V4-07)

| Command | Covers |
| --- | --- |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_dispute_*.py tests/architecture/test_dispute_boundaries.py -q` | Focused contracts, records, speech, analysis, snapshot, publication, API, CLI, runtime, determinism, and boundary selection |
| `uv run --frozen --python 3.12.14 pytest tests/unit/test_dispute_docs.py -q` | Documentation parity for this feature |
| `uv run --frozen --python 3.12.14 pytest --cov --cov-report=term tests/unit tests/architecture -q` | Full unit + architecture suite with coverage |
| `uv run --frozen --python 3.12.14 pytest -k "organization or v4 or formal_rule or dispute or metric_specification or runner_config_v56" -q` | V4/organization/formal-rule/dispute regression selection |
| `PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 pytest -m "integration and not scale" -q` | Integration lane; a disposable `palimpsest_test*` database is required |
| `pnpm --dir clients/research-ui test` | Research UI tests, including the Disputes panel |
| `pnpm --dir clients/research-ui check` | Research UI type/Svelte checks |
| `pnpm --dir clients/research-ui build` | Research UI production build |

A missing disposable database, Node/pnpm toolchain, or Docker prerequisite
leaves the lane unexecuted with its blocker; it is never reported as a pass.
See [Disputes](disputes.md) and
[Research UI](research-ui.md).

Current catalog: 275 metric families; 17 V4 contexts / `v4-context-map-v6`; 45 commands; 73 observer semantic types; 11 owned / 1 unowned V4 flags; replay-v27/codec `v25`, 28/`v26`, disease 24/`v22`, ecology 25/`v23`, and overexploitation 29/`v27`; Alembic `0018`.

V4-27 scientific hypotheses: verify with `uv run pytest tests/unit/test_scientific_hypotheses_*.py tests/architecture/test_scientific_hypotheses_*.py -q`. The science seam keeps 17 V4 contexts / `v4-context-map-v6`, 250 families, replay-v27/codec `v25`, and Alembic `0018`.

## Scientific replication verification

Run `tests/unit/test_replication_*.py`, `tests/architecture/test_replication_*.py`, and the Research UI replication tests. Filesystem store/API integration remains opt-in; missing prerequisites are unexecuted, not passed.

Measurement instruments add focused suites:

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_measurement_*.py -q
```

## Disease mechanics verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_disease_*.py \
  tests/unit/test_observer_stream.py tests/unit/test_observer_authority.py \
  tests/unit/test_v1_regression_gate.py tests/architecture/test_v4_architecture_invariants.py -q
PALIMPSEST_TEST_DATABASE_URL=... uv run --frozen --python 3.12.14 \
  pytest -m integration tests/integration/test_disease_durable_replay.py -q
```

The disposable-DB lane is unexecuted when `PALIMPSEST_TEST_DATABASE_URL` is
unset; that is not a pass. See [Disease mechanics](disease-mechanics.md).

## Overexploitation verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_overexploitation_*.py \
  tests/unit/test_ecological_resources_*.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_v4_scaffolding_gate.py \
  tests/unit/test_compatibility_matrix.py \
  tests/unit/test_v4_versioning_reservations.py \
  tests/unit/test_v4_migration_plan.py \
  tests/architecture/test_v4_architecture_invariants.py -q
```

See [Overexploitation](overexploitation.md). Disposable-DB durability for the
ecology/overexploitation family is unexecuted when
`PALIMPSEST_TEST_DATABASE_URL` is unset; that is not a pass.

## Disasters verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_disaster_*.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_v4_scaffolding_gate.py \
  tests/unit/test_compatibility_matrix.py \
  tests/unit/test_v4_versioning_reservations.py \
  tests/architecture/test_v4_architecture_invariants.py -q
```

See [Disasters](disasters.md). No Alembic migration; head stays `0018`.

## Societal resilience verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_resilience*.py \
  tests/architecture/test_resilience_boundaries.py \
  tests/unit/test_disaster_experiments.py \
  tests/unit/test_disaster_replay.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
```

See [Societal resilience](societal-resilience.md). Analysis-only; no new route,
metric-catalog append, or Alembic migration.

## Collapse and recovery verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_collapse_recovery*.py \
  tests/architecture/test_collapse_recovery_boundaries.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
```

See [Collapse and recovery](collapse-recovery.md). Analysis-only; disasters are
not required; no new route, metric-catalog append, or Alembic migration.

## Institution-network verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_*.py \
  tests/architecture/test_institution_networks_boundaries.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
```

See [Institution networks](institution-networks.md). Analysis-only; no new
route, metric-catalog append, or Alembic migration.

## Organization-politics verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_*.py \
  tests/architecture/test_organization_politics_isolation.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
```

See [Organization politics](organization-politics.md). Analysis-only; no new
route, metric-catalog append, or Alembic migration.

## Organization-lineage verification

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_lineage_*.py \
  tests/architecture/test_organization_lineage_boundaries.py \
  tests/architecture/test_v4_architecture_invariants.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
```

See [Organization lineage](organization-lineage.md). Detached history with
explicit capture/publication and GET-only `/organizations/historical-lineage`
routes; no metric-catalog append or Alembic migration. Legacy
`/organizations/lineage` remains unchanged.

## Ideology-like systems verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_ideology_belief_evidence.py \
  tests/unit/test_ideology_belief_boundary.py \
  tests/unit/test_ideology_like_clusters.py \
  tests/unit/test_ideology_like_systems.py \
  tests/unit/test_ideology_like_systems_capture.py \
  tests/unit/test_ideology_like_systems_runner.py \
  tests/architecture/test_ideology_like_systems_boundaries.py
```

See [Ideology-like systems](ideology-like-systems.md). Detached exact
belief-theme coding and programmatic report; no `Ideology` domain type, route,
metric-catalog append, or Alembic migration.

## Religion-like systems verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_religion_like_evidence.py \
  tests/unit/test_religion_like_systems.py \
  tests/unit/test_religion_like_lineage.py \
  tests/unit/test_religion_like_boundary.py \
  tests/unit/test_religion_like_capture.py \
  tests/unit/test_religion_like_runner.py \
  tests/architecture/test_religion_like_boundaries.py
```

See [Religion-like systems](religion-like-systems.md). Detached eight-lane
researcher profiles and evidence-qualified lineage; no `Religion` domain type,
capability flag, route, metric-catalog append, or Alembic migration.

## Scientific-model verification

```bash
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_scientific_models_*.py
uv run --frozen --python 3.12.14 pytest -q -m integration tests/integration/test_scientific_models_runner.py
```

The focused suites cover contracts, derivation, forecasts, scoring, lifecycle,
runtime, codecs, storage, routes, client composition, compatibility, properties
and adversarial chronology. The integration lane runs a real 40-tick
season/resource science arm and proves subsequent observed outcomes, paired
comparison, two issuance windows, snapshot publication/read and six metric
documents. See [Scientific models](scientific-models.md). PostgreSQL, Compose/browser, Godot and scale lanes remain conditional
and must be reported as unexecuted when their prerequisites are absent.

## Scientific-institution verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_scientific_institutions_*.py \
  tests/architecture/test_scientific_institutions_boundaries.py
uv run --frozen --python 3.12.14 pytest -q -m integration \
  tests/integration/test_scientific_institutions_runner.py
```

The unit suites cover the detached contract, exact completed-run projection,
owner-context joins, detection thresholds, lineage, metrics, canonical snapshot,
atomic store and capability-gated reads. The integration lane drives a
controlled admitted experiment/record/contribution schedule and asserts the
real runner → analysis → digest → filesystem → authorized read path, then runs
the four `scientific_institutions@1` arms unassisted. An autonomous zero is
valid; unavailable evidence is reported separately. See
[Scientific diffusion](science-diffusion.md) and [Scientific institutions](scientific-institutions.md).

## Competing-theory verification

```bash
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_competing_theories_*.py
uv run --frozen --python 3.12.14 pytest -q tests/architecture/test_competing_theories_boundaries.py
uv run --frozen --python 3.12.14 pytest -q -m integration tests/integration/test_competing_theories_runner.py
```

The focused suites cover claim identity, citations, stances, bounded speech,
addressed support/teaching, frozen same-case forecasts and failures, finalization
recovery, detached analysis, six metric families, canonical snapshots, atomic
storage, routes and the off-gate scenario. The controlled and autonomous
outcomes remain empirical; null runs are legal. See
[Competing theories](competing-theories.md).
## Science diffusion verification

Focused V4-33 checks:

```
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_science_diffusion_contract.py \
  tests/unit/test_science_diffusion_capture.py \
  tests/unit/test_science_diffusion_carriers.py \
  tests/unit/test_science_diffusion_genealogy.py \
  tests/unit/test_science_diffusion_lineage.py \
  tests/unit/test_science_diffusion_snapshot.py \
  tests/unit/test_science_diffusion_store.py \
  tests/unit/test_science_diffusion_metrics.py \
  tests/unit/test_science_diffusion_routes.py \
  tests/unit/test_science_diffusion_scenario.py -q

uv run --frozen --python 3.12.14 pytest -m integration \
  tests/integration/test_science_diffusion_runner.py -q

npm --prefix clients/research-ui run test
npm --prefix clients/research-ui run check
npm --prefix clients/research-ui run build
```

The default suite, V1/V2 gates, V4 architecture invariants, import-linter,
Ruff and mypy are recorded in the plan bundle.

## Observer V4 representations (V4-55)

Focused checks:

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_observer_v4_contract.py \
  tests/unit/test_observer_v4_replay.py \
  tests/unit/test_observer_v4_api.py \
  tests/architecture/test_observer_v4_isolation.py -q
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src tests
uv run --frozen --python 3.12.14 lint-imports
```

Durable replay, browser acceptance, and the pinned Godot protocol suite remain
environment-gated. Record them as UNEXECUTED when PostgreSQL, attested Compose
fixtures, Playwright, or the pinned Godot 4.7.2 binary are unavailable.

### V4-55 verification receipt (2026-11-30)

Executed locally:

- V4 unit/architecture selection: `62 passed`.
- Disposable PostgreSQL lane: `PALIMPSEST_TEST_DATABASE_URL` pointed at a
  disposable `palimpsest_test` pgvector container; `2 passed`
  (`test_observer_v4_replay.py`, `test_observer_stream_backpressure.py`).
- Selected durable replay lane: `4 passed`, `3 failed` on a pre-existing
  `infrastructure is not None` codec-v22 assertion in disease/ecology/
  overexploitation durable restore. Those failures are outside V4-55 and do not
  touch the V4 projection path.
- Pinned Godot 4.7.2: editor pass clean; protocol suite `failed=0`, including
  `test_v4_objective_source.gd`.
- `ruff`, `mypy` and `lint-imports` green on changed files.

Unexecuted: Compose browser acceptance for the V4 panel. Docker bridge
networking is unavailable in this environment; the gate remains open rather
than passed.

## Multi-scale observer verification (V4-56)

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

Expect `godot_protocol_tests failed=0`. The suite includes
`test_multiscale_navigation.gd`, `test_multiscale_source.gd` and
`test_multiscale_rendering.gd`: accepted-frame/reducer parity, five-lens round
trips, camera interruption, cursor windows and prefix clipping, scan/legacy
coverage, option gating, V4 and claims parsing, render budgets and fine/coarse
layer visibility.

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/architecture tests/unit/test_observer_scale_mirror.py \
  tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py
```

The published-image browser gate is:

```bash
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 \
PALIMPSEST_API_IMAGE="$IMAGE" PALIMPSEST_API_PUBLISH_PORT=8080 \
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q \
  tests/compose/test_observer_civilization_browser.py
```

It adds `test_multiscale_browser_real_history` (trusted produced history,
independent receipt prerequisite, five real lens transitions, 20 warmed
control-to-render samples with p95 ≤ 250 ms, camera settle marker, GET-only
traffic and no lens-driven frame/seek request) and
`test_multiscale_browser_capture_off` (inspection-only lenses, truthful
unavailable lanes, no debug token in URLs or browser storage). Unexecuted
Docker/browser lanes are recorded as `UNEXECUTED`, never as a pass.

**V4-56 verification record (2026-12-01):** the attested release-candidate
image `palimpsest-api:v456-attested` was built from clean revision
`64ce9ba6` with `PALIMPSEST_SOURCE_CLEAN=true`; it serves export engine
`4.7.2-stable` and its runtime stage contains no editor. The pinned Godot 4.7.2
editor registration and `run_protocol.gd` passed (`failed=0`); the
architecture, scale-mirror, V1 regression and V2 scientific-invariant selection
passed (`866 passed, 1 pre-existing skip`); Ruff is green on the changed
compose tests.

The required browser file passed against that image:
`tests/compose/test_observer_civilization_browser.py` -> **4 passed, 0 skipped**
(`286.73 s`). That includes `test_capture_off_browser_remains_objective_only`,
`test_multiscale_browser_capture_off`, the existing civilization browser cases,
and `test_multiscale_browser_real_history`.

Measured with the client acceptance timestamps, not test-side wall clock:

- camera tween: `175 ms` in the full run (`213 ms` in the isolated
  real-history run), below the `500 ms` ceiling;
- 20 warmed lens transitions: `p95 32 ms`, `max 38 ms` (`p95 26 ms` isolated),
  below the `250 ms` ceiling;
- the real-history case selected a genuine event receipt, activated its row,
  verified the prefix clip, cleared retained optional evidence, exercised
  lens switches, a real coarse location glyph when one was on-screen (keyboard
  `g` fallback otherwise), optical zoom, and the no-new-frame assertion.

The interrupted-tween probe is covered by the pinned Godot
`test_multiscale_rendering.gd` / `test_multiscale_navigation.gd` suite; the
real-history browser run verifies the uninterrupted settle path. Publication of
the attested revision through the CI observer-image workflow remains an
operational release step; the local image is the certified release candidate.

Verification follow-up (same day) also tightened the Agent body filter
(`entity_id`), coarse input ownership, recent-tail-first event paging,
synchronous request cancellation, V4 `revision`/`after_key` continuation, the
256 KiB analytical body cap, institution place anchors, and the claims
post-page publication recheck. The credential shortcut guard, credential field
typing, panel stacking, and the bounded details expansion were corrected;
headless fixtures cover latest-wins supersession, capture-off lane gating and
explicit later-same-tick prefix exclusion.

**Scope-safety follow-up (2026-12-01):** the remaining review findings were
closed. A newer non-immediate scope now cancels the live request and replaces
the old lane queue; request/serial/epoch/credential generation are all checked
before a response is accepted, and credential replacement or debug revocation
purges retained rows. Published claims are excluded from partial prefixes and
the claims toggle resets after a cursor change. Institutions keep their exact
typed place anchors, and an explicit owner field switches the institution lane
to `SUBJECTIVE` with that owner only. Settlement activity reports its unique
visible count; macro-society aggregates moved after the requested Region/World
priorities; same-bucket or unplaced flows no longer draw invented links;
fixture playback feeds its bounded local rows into the offline event lane;
Region/World masks uncapped legacy location paint; source replacement cancels
the camera tween and pending gestures; and the panel exposes manual Retry.
`layout_id` now travels with event reads, and the shared `ObserverUrls` /
`HttpClient` builders are used with the additional closed query selectors.

The follow-up was verified with a local, unattested working-tree image
`palimpsest-api:v456-fixed`:

- pinned Godot 4.7.2 editor registration plus `run_protocol.gd`:
  `godot_protocol_tests failed=0`, including new pending-scope supersession,
  credential-generation isolation, layout/owner query, claims-prefix,
  fixture-row, placement and paint-mask cases;
- focused observer/V4/civilization selection: `66 passed` (one concurrent
  capacity test flaked under parallel load and passed on isolated rerun);
- architecture/scale/V1/V2 selection: `866 passed, 1 pre-existing skip`;
- Ruff green on the changed compose tests;
- published-image browser file: **4 passed, 0 skipped** (`235.45 s`) against
  `palimpsest-api:v456-fixed`.

The image is intentionally unattested because these follow-up edits were not
committed when it was built; the earlier `v456-attested` record remains the
clean revision attestation.

## V4-57 historical map acceptance

Headless parity and compatibility lanes:

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer \
  --script res://tests/run_protocol.gd

uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/architecture tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py
```

Historical-map browser cases belong to the existing required civilization
browser file:

```bash
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 PALIMPSEST_API_IMAGE="$IMAGE" \
PALIMPSEST_API_PUBLISH_PORT=8080 \
  uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -m compose -q \
  tests/compose/test_observer_civilization_browser.py
```

Execution record for V4-57: the headless editor load and the full pinned
protocol suite (`godot_protocol_tests failed=0`, including the seven history
suites) were executed and passed against the follow-up change set that adds
marker scan continuations, fragmentation window proof, and history-mode sidecar
isolation. The architecture/V1/V2 selection remains green separately.

The required browser file was previously executed against the local attested
release-candidate image `palimpsest-api:v457-cert-attested`, built from a clean
`git archive` of revision `85034f46` with `PALIMPSEST_SOURCE_CLEAN=true`; that
run passed **6 passed, 0 skipped** (`406.63 s`). The follow-up client and
observer changes have not yet been rebuilt into an attested image, so the Web
lane is **unexecuted for this follow-up** and must be rerun before claiming
certification. Publication of the attested revision through the CI
observer-image workflow remains an operational release step.

## Diplomacy and conflict verification (V4-58)

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/unit/test_observer_diplomacy_conflict_projection.py \
  tests/unit/test_observer_diplomacy_conflict_evidence.py \
  tests/unit/test_observer_diplomacy_conflict_api.py tests/architecture
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

The headless suite registers `test_diplomacy_conflict_models.gd`,
`test_diplomacy_conflict_source.gd`, `test_diplomacy_conflict_view.gd`, and
`test_diplomacy_conflict_panel.gd`. The pinned Godot `4.7.2-stable` editor import
and the full headless suite passed with `godot_protocol_tests failed=0`. The
pinned Web export also completed (`observer_export_finished`, 10 files,
39,514,754 wasm bytes). The published-image Compose lanes passed against the
V4-58 image: `test_v458_retained_diplomacy_conflict_evidence`,
`test_v458_browser_diplomacy_conflict_selection`, and
`test_v458_browser_diplomacy_conflict_capture_off`.


V4-60 research-mode checks:

```bash
uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_research_modes.py tests/unit/test_observer_api.py tests/unit/test_presentation_static.py -q
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-60-observer-web .
PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --python 3.12.14 pytest -m compose tests/compose/test_observer_civilization_browser.py -k v460 -q
```

The Godot and browser lanes require a pinned `4.7.2-stable` binary, Docker and
Playwright. Record a missing prerequisite as skipped rather than passed.

The four v460 Compose lanes run against a published image built from this
revision (`PALIMPSEST_API_IMAGE=palimpsest-api:v460-task8`): the two API/browser
open lanes plus `test_v460_browser_research_modes_history` (all four retained
science families, a reference-layout ecology/disaster run, reverse/forward
history) and `test_v460_browser_research_modes_agent_isolation` (32-tick
reference-layout disease run, held privileged response, perspective clearing
and owner switching). The four retained science roots are mounted read-only;
the harness seeds and anchors each native publication on the host. Qualifying
this lane also covers durable run creation for active V4 write pairs,
disaster-pair environment decoding, per-family latest-wins research requests,
and the research-panel focus/playback layout.

## Institution-explorer verification (V4-61)

```bash
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q \
  tests/unit/test_observer_institutions_projection.py \
  tests/unit/test_observer_institutions_composition.py \
  tests/unit/test_observer_institutions_store.py \
  tests/unit/test_observer_institutions_api.py \
  tests/unit/test_observer_api.py tests/unit/test_presentation_static.py \
  tests/architecture
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
PALIMPSEST_TEST_DATABASE_URL=postgresql+asyncpg://.../palimpsest_test \
  uv run --frozen --python 3.12.14 pytest -m integration -q \
  tests/integration/test_observer_institutions_publication.py
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-61-observer-web .
PALIMPSEST_API_IMAGE=palimpsest-api:v461 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 \
  uv run --frozen --python 3.12.14 pytest -m compose -q \
  tests/compose/test_observer_institutions_browser.py
```

The headless suite registers `test_institutions_models.gd`,
`test_institutions_source.gd`, `test_institutions_view.gd`, and
`test_institutions_panel.gd`. Executed 2026-12-05: the pinned `4.7.2-stable`
editor import was clean, the full headless suite reported
`godot_protocol_tests failed=0`, the Web export produced 10 files (39,514,754
WASM bytes), and the durable PostgreSQL lane passed 6 tests against a disposable
`palimpsest_test` database. Compose/Playwright executed against
`palimpsest-api:v461-fix` on 2026-12-05: all three v461 lanes passed
(`test_v461_retained_institutions_evidence`,
`test_v461_browser_institutions_selection`,
`test_v461_browser_institutions_restricted`). The browser lane opens the real
Godot canvas, presses `I`, requires all stored family requests and populated
detail lanes, and confirms opening/browsing issues no seek; headless panel tests
also exercise selected-row details, tab rendering, the lineage/role graph model
and exact Jump signaling. The restricted lane proves zero privileged
institution requests and unchanged ordinary inspection. The retained-evidence lane covers resources,
procedures, decisions, two role holders, split and merge lineage, competing
attributed case statuses, missing-revision rejection and `no-store` on errors.

### V4-62 culture and knowledge verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_observer_culture_knowledge_publication.py \
  tests/unit/test_observer_culture_knowledge_capture.py \
  tests/unit/test_observer_culture_knowledge_compilation.py \
  tests/unit/test_observer_culture_knowledge_store.py \
  tests/unit/test_observer_culture_knowledge_native.py \
  tests/unit/test_observer_culture_api.py \
  tests/unit/test_observer_culture_route.py \
  tests/architecture/test_observer_culture_boundaries.py
PALIMPSEST_TEST_DATABASE_URL=postgresql+asyncpg://.../palimpsest_test \
  uv run --frozen --python 3.12.14 pytest -m integration -q \
  tests/integration/test_observer_culture_knowledge_publication.py
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src
uv run --frozen --python 3.12.14 lint-imports
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
docker build --target observer-export --output type=local,dest=/tmp/opencode/v4-62-observer-web .
```

Status at the 2026-12-05 revision: the acceptance seeder runs one real native
capture and seeds native practical-knowledge, scientific-model and religion
study prerequisites through their public constructors; no hand-written wire DTO
satisfies the positive lane. On a disposable `palimpsest_test` database it
published boundary `96` with positive researcher rows for all seven families
and 28 scopes (seven researcher, seven objective, fourteen selected agent). The
focused Python unit/architecture lanes, `mypy`, `ruff`, `import-linter`, and the
durable publication integration test pass. The pinned `4.7.2-stable` headless
suite reported `godot_protocol_tests failed=0`; the Web export produced 10 files
(`wasm_bytes=39514754`). The published-image Compose lane passed both culture
tests against `palimpsest-api:v462`: the authenticated canvas opened the
workspace, selected a trait, rendered geographic/social distribution, played a
historical sample, inspected lineage, and returned to live mode; the restricted
inspection-only lane sent no culture request. Real-canvas perspective entry
with in-flight responses is still exercised by the headless source/panel tests
rather than the browser lane.

## Research audit and report verification (V4-66)

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_research_audit_contract.py \
  tests/unit/test_research_audit_llm.py \
  tests/unit/test_research_audit_filesystem.py \
  tests/unit/test_research_audit_launch.py \
  tests/unit/test_research_audit_grouped.py \
  tests/unit/test_research_audit_verify.py \
  tests/unit/test_research_report_publication.py \
  tests/unit/test_research_reports_api.py \
  tests/architecture/test_research_audit_boundaries.py -q
uv run palimpsest-matrix research-audit inspect ROOT --run-id RUN_ID
uv run palimpsest-matrix research-audit verify ROOT --run-id RUN_ID
cd clients/research-ui && npm test && npm run check && npm run build
```

`research-audit verify` exits `0` for a verified complete selection, `1` for
invalid retained evidence, and `2` for missing or incomplete evidence. It makes
no network or model call. The pinned Godot headless suite and exported-browser
lanes remain separate qualification checks; record an unexecuted lane as
unexecuted rather than passed.

Local V4-66 qualification on 2026-12-07: the focused Python unit/architecture
selection passed (`299 passed`), the V4-66 and statistical/causal integration
lanes passed (`2 passed`, `7 passed`), Ruff/mypy/import-linter were green on the
changed files, the Research UI suite passed (`373 passed`), and `svelte-check`
plus the production build passed. The pinned Godot `4.7.2-stable` editor pass
and protocol suite passed with `godot_protocol_tests failed=0`. The published
image browser/Compose lane passed `8 passed` against the retained
`palimpsest-api:v466` image. The image predates the final local source edits, so
a fresh image build remains the release prerequisite.
