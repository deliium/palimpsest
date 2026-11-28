# Phase 1: Freeze population workloads and supervision

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Construct a reproducible live-population sweep through existing V3 and V4 entry points and give every attempt an isolated, bounded, inspectable lifecycle.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/generational_runner_scenario.py` | `generational_runner_scenario`, `bl-generational-unassisted` | Real V3 v55 generational and regional baseline template. |
| `tests/benchmarks/v3_workloads.py` | `_tune_generational`, `_evidence_config`, `build_workload` | Existing contracts and fingerprinting patterns; its small roster and tick-horizon tuning do not establish population scale. |
| `src/simulation/runner_models.py`, `src/world/_state.py` | `SimulationRunnerConfig`, `AgentRunnerSpec`, `PopulationLifecycleSpec.__post_init__`, initial state validation | Roster, topology and physical capacity checks apply to fixtures; the last stage must cover age `lifespan_ticks - 1`. |
| `tests/simulation_helpers.py` | `alive_body`, `make_location`, `make_weather` | Construct valid benchmark founders without private world mutations. |
| `src/api/durable_runner.py`, `src/persistence/__init__.py` | `make_durable_runner_factory`, `create_memory_service` | API default durability covers run, journal and pending state; the SQL memory adapter is a separate composition. |
| `src/api/simulation_manager.py`, `src/api/observer_replay_context.py` | Configured `RunControlRecord` creation, `PersistenceObserverReplayContextSource.read_context` | Durable journal writes alone do not provide the lifecycle or initialization spec needed for generational history. |
| `tests/benchmarks/v3_supervisor.py`, `tests/benchmarks/test_v3_long_horizon.py` | `run_scale_worker`, `write_heartbeat`, `_create_repetition_database` | Reuse supervision conventions; don't emit V3 schemas or reuse successful DBs. |
| `tests/unit/test_civilization_analytics_positive_run.py` | Existing native positive 32-tick test | Published V4-47 route and candidate anchor; also guards against timing an empty substitute in the support test. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/benchmarks/v4_population_workloads.py` | Create | Closed lane definitions, per-tier fixture builder, fingerprints, and manifest metadata. |
| `tests/benchmarks/v4_population_worker.py` | Create | Benchmark child entry point and ordinary runner/backend composition. |
| `tests/benchmarks/test_v4_population_scale.py` | Create | Opt-in driver, attempt supervisor and isolation. |
| `tests/unit/test_v4_population_scale.py` | Create | Fixture validation and attempt/manifest contract tests. |

## Task 1: Define a closed live-population workload matrix

### Intent

Vary the number of live owners, preserving the actual work and default decision paths in each named scenario.

### Implementation Steps

1. Define `PopulationLane`, immutable `PopulationCell`, and `build_population_config(cell) -> SimulationRunnerConfig`. Closed capacity lanes are `v3-core`, `v3-durable`, and `v4-research`. `llm-fake` and `llm-replay` are diagnostic-only provider cells at 128/512, plus the explicit 32-owner smoke. Include seed, requested founders, ticks, shape/version, lane, provider composition, and config/scenario fingerprints from `simulation.runner_serialization`. Refuse unsupported combinations and configs failing the ordinary round trip.
2. Take the `bl-generational-unassisted` specs as a template. Construct the four-location, two-region topology from the V4-47 positive fixture: two bidirectionally linked locations per region, the gateways adjacent and joined by the ordinary regional route. Use stable namespaced IDs and assign founders round-robin, re-keying every owner-specific seed component; construct exactly one matching `AgentRunnerSpec` per body. Four fixed locations deliberately increase local fan-out with N. Per-location body capacity is `N + max(4, N // 32)`; actual movement, occupancy and corpses remain subject to normal rules. At each location add one stock of food and one stock of water in the AY resource units, each initially at its maximum of `16 × founders assigned there`, with AY's zero regeneration. Record stocks, route parameters and capacities in fixture identity. Do not replenish or teleport owners after start.
3. Set the normal finite horizon `H`, with no runtime-terminal or extinction stop so extinction is observable as a failed window. Set `lifespan_ticks = 4 * H` and use `infant`, `juvenile` and `adult` with inclusive maximum ages `2`, `5` and `4 * H - 1`. Keep normal age progression and lifespan enforcement; report actual age/stage mix. Use `generational_interval_entry` with `interval_ticks` and `generation_length_ticks` both `H // 4`, one entrant per interval, and `spawn_location_ids` set to the two new gateways in lexical order. Keep normal blank-slate initialization, set the live cap to `N + max(4, N // 32)`, preserve mortality and ordinary stop/resolve, and select `prepare_parallel=False`. For each measured tick independently require at least `ceil(0.90 * N)` live owners at its ending finalized boundary and that many distinct owners completing ordinary cognition inside that tick. Record initial/terminal counts and per-tick minima; require at least one admitted entry across the full horizon. If a cap or mortality prevents qualification, record the failure without changing that tier's scenario.
4. Keep the same scenario and cognition between `v3-core` (in-memory) and `v3-durable` (API-equivalent SQL run control, journal and pending finalization with 32-tick checkpoints, ordinary in-memory owner stores). For `v4-research`, derive v56 from the durable fixture with `organizations`, `science` and `markets_credit`. Use `predictive_world_model=True` and the known-valid, provider-off `BoundedExperimentationSpec` from `src/experiments/scientific_hypotheses_scenario.py` (copy its spec values, not its whole treatment). Keep V3 regional/lifecycle mechanics and add `cultural_historical_memory=True`; use the skill, teaching, genealogy, provenance, exchange and valuation spec construction in `tests/unit/test_civilization_analytics_positive_run.py::_config`, without its private seeds, patched policy or command overrides. Initialize one ordinary portable trade good per founder in this lane and declare that density. Use normal V4-47 capture and native social, regional, institution, exchange and cultural evidence paths. Research coverage requires every requested window and nonempty native relationship, organization and cultural inputs during the measured horizon; known-empty factual lanes and missing lanes are distinct. No civilization candidate, institution classification, aggregate trend or empirical effect must emerge.
5. For provider diagnostics, start from `v3-core` with `ReflectionMode.LLM_ASSISTED` and a fixed `RecordingPolicy.DETERMINISTIC_FAKE` in **both** cells. Use the structured-output fake pattern in `tests/unit/test_reflection_llm.py`. Change only `RunnerDependencyFactories.provider_factory`: bare deterministic fake for `llm-fake`; for `llm-replay`, use `llm.recording.wrap_recording_provider` in strict replay with a fail-on-call inner provider. Populate its private filesystem store in untimed setup with native `RECORD` wrapping the same fake; match run identity, invocation/request identity, namespace, model, and structured-output mode. Do not switch the runner's `RecordingPolicy`: `simulation.runner._reconstructor_for` would switch memory reconstruction along with the provider. Keep replay inputs outside published evidence; `no_calls` is unverified, and a replay miss or upstream call fails the diagnostic even if the reflection stage falls back. Report external latency/billing unmeasured. For additional feature attribution, run the first existing active treatment by condition declaration order at seed 23 for `supply_chain_scenario`, `infrastructure_networks_scenario`, `scientific_institutions_scenario` and `disasters_scenario`, retaining each experiment's native horizon and declared arbiter. Include the existing V3 benchmark suite smoke. Record measured and omitted mechanics by lane; these diagnostics inherit no capacity target.

### Required Interfaces and Contracts

- Fixture identity is deterministic across subprocesses. Scientific identity does not include worker mode, output location, database name, PID or repetition metadata. `reference` and `profiled` attempts use the exact same config and seeds.
- Shape is fixed and disclosed; no target applies to arbitrary topologies. The smoke is 32 owners/64 ticks; capacity cells and budgets are fixed by Phase 3. Historical V1 and existing v3/v4 decisions remain unchanged.

### Requirement Evidence

Original Request — size, V3/V4, science preservation; `.ai-factory/ARCHITECTURE.md` — blank-slate admission, deterministic seeds, accepted-set versions and opt-in channels; positive V4-47 native capture fixture shows composed input compatibility and a real authorized read.

### Error Handling and Logging

Refuse unknown lane, invalid numeric range, duplicate IDs, invalid geometry and unsupported spec combinations before timing. Emit DEBUG only for safe lane/shape/count identities, and WARN with safe code for invalid configuration or unexercised coverage. No scientific or private data in logs.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/unit/test_v4_population_scale.py tests/unit/test_civilization_analytics_positive_run.py -q --cov --cov-report=term`: verify deterministic serialization of each lane, exact roster/ownership/location count, different seeds and stable same-seed twins, real regional/lifecycle config acceptance, closed provider combinations, and a smoke with real admissions and active cognition.
- Unit-test construction at 32 through 2,048 founders without executing the full matrix. Assert age 5 is juvenile, age 6 is adult, and age `4 * H - 1` is covered for both 64- and 128-tick horizons. The existing positive fixture must reach the native store and HTTP API.

## Task 2: Isolate workers and durable storage

### Intent

Each run has one authoritative terminal record and a bounded blast radius.

### Implementation Steps

1. Add a `python -m tests.benchmarks.v4_population_worker` entry point that rebuilds the selected cell from a strict closed JSON request. Run measured child processes under per-attempt coverage. Use the existing process-group, bounded stdout/stderr and `/proc` RSS patterns from `v3_supervisor`; do not couple new records to `V3ScaleWorkload`/`V3ScaleMeasurement`. Parent issues unique output names by lane/shape/N/seed/mode, rejects pre-existing paths, and communicates only safe identifiers plus separately passed secret env credentials. Use the existing `write_heartbeat`/`read_heartbeat_boundary` helpers after finalized boundaries. On wall/RSS/artifact quota breach terminate the worker group, retain its last valid finalized boundary, and record the enforced limit.
2. Use `api.durable_runner.make_durable_runner_factory` to construct the worker runner from an available, configured `RunControlRecord` containing canonical `encode_runner_config` bytes, their SHA-256, and the matching schema version. After the runner creates the referenced run row, persist the control record via `create_run_control_repository(...).upsert_configured(record)`, matching the sequence in `SimulationManager`; do this before the timed loop. Verify SQL run/journal/pending-finalization/scientific-evidence adapters and the ordinary in-memory owner stores. Compose the worker directly so the V4 capture harness can drive the exact runner; report configuration byte length and whether it fits the production manager's 1 MiB create-payload limit. An oversized config can qualify as a directly constructed worker, never as an API-created run. Create a fresh migrated `palimpsest_test_*` DB per SQL worker using the existing settings validator and an identifier that preserves the unique suffix within PostgreSQL's limit. Close runner, app and DB peers before the supervisor drops only that attempt's DB in `finally`. Keep setup and cleanup outside timed ticks.
3. Parent seals one authoritative `v4-population-scale-attempt-v1` record (including supervisor counters and worker status) using canonical JSON, atomic write and no clobber. Statuses: completed, timeout, RSS limit, artifact limit, setup failure, worker failure, invalid result, and not run. Completed means the worker finished; Task 5 defines qualification. Write a bounded file set and exclude raw profiler dumps/logs from publication. Reference sanitized phase distributions and each attempt's scientific hashes by digest; comparison outcomes are separate immutable pair records. Exclude credentials, raw owner state, prompt, message and database values from published evidence.

### Required Interfaces and Contracts

- Unit exercises remain Docker/PostgreSQL/network free; real attempts are `integration and scale`, opt-in under Phase 3 controls. Core cells do not need a database and never inherit a silent SQL fallback; missing SQL prerequisites produce named unverified cells. Per-attempt persistence and research filesystem roots are distinct.

### Requirement Evidence

`.ai-factory/RULES.md` — disposable database and secret-safe logging; `docs/long-horizon-scalability.md` — budget and provenance reporting; Original Request — unoptimized baseline.

### Error Handling and Logging

Bound result parsing and fail closed on invalid fields, duplicate attempts, incorrect identity or unsafe paths. INFO lifecycle, DEBUG sanitized progress, WARN terminal failure with safe codes; capture child output under fixed limits. Report a cleanup failure separately; do not overwrite scientific or supervisor evidence.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/unit/test_v4_population_scale.py -q --cov --cov-report=term`: simulate timeout, stale heartbeat, child success with invalid response, quota breach, output collision, unsafe DB names, and process cleanup using temporary paths and fakes.
- The opt-in Phase 3 smoke verifies a real durable attempt records migrated PostgreSQL/pgvector, durable store kinds, a configuration that reloads with the correct fingerprint, successful cleanup and nonzero database activity.

## Phase Risks and Mitigations

- Thousands of configured IDs are not thousands of working owners. Record actual finalized live/active/body/admission counts and enforce floors.
- Broad feature combinations can be invalid or scientifically unlike the native protocols. Reuse exact feature versions and disclose measured and omitted feature coverage by lane.

## Phase Completion Checklist

- Closed configurations and safe attempt lifecycle are verifiable without obtaining performance results.
- Required tests pass and the index is updated after verified completion.
