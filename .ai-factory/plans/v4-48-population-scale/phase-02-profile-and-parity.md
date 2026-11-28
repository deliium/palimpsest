# Phase 2: Attribute costs and prove scientific parity

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1

## Objective

Profile real paths at seven cost centers with minimal reference timing, and reject any capacity claim when measurements change what the simulation or a detached reader produces.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner.py`, `src/simulation/agent_runtime.py`, `src/agents/cognition/loop.py` | `SimulationRunner.run_tick`, `AgentRuntime.prepare_observation`, `finalize_pending`, `CognitiveLoop.prepare`, `complete` | Time the ordinary ordered pipeline and count actual cognitive entries, not only accepted commands. |
| `src/memory/service.py`, `src/persistence/memory_sqlalchemy.py`, `src/llm/recording/provider.py` | `InMemoryMemoryService.retrieve/recall`, `SqlAlchemyMemoryService.retrieve/recall`, `RecordingLLMProvider.generate` | Existing retrieval, ranking, reconstruction and provider boundaries. |
| `src/simulation/service.py`, `tests/benchmarks/v3_profiling.py` | `PersistentSimulationService.resolve_tick`, `StageTimers`, `RssSampler`, `SqlCounter` | Existing persistence and measurements; profile logical persistence spans and nested SQL separately. |
| `src/social/service.py`, `src/analysis/network_metrics.py` | `InMemoryRelationshipService`, `build_signed_trust_digraph`, `compute_trust_network_structure` | Live owner relationships and exact detached graph metrics are separate work. |
| `src/observer/project.py`, `src/api/observer_service.py`, `src/api/observer_replay_context.py` | `project_frame`, `ObserverReadService.state`, `PersistenceObserverReplayContextSource.read_context` | Projection and restored-frame service have different cost boundaries. The real generational path reads the durable runner configuration. |
| `src/experiments/civilization_analytics_capture.py`, `src/experiments/civilization_analytics_publication.py`, `src/persistence/civilization_analytics_filesystem.py` | `run_with_civilization_analytics_capture`, `build_civilization_analytics_snapshot`, `publish_civilization_analytics`, `FilesystemCivilizationAnalyticsReader.load` | Native capture, compute, serialization, filesystem and digest-pinned read costs. |
| `tests/unit/test_v3_scale_equivalence.py`, `tests/integration/test_scaled_world_persistence.py` | existing pairing and replay oracles | Exact same-case parity and recorded-history restoration precede any performance interpretation. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `tests/benchmarks/v4_population_profiling.py` | Create | Benchmark-local wrappers, bounded distributions and read-side probes. |
| `tests/benchmarks/v4_population_parity.py` | Create | Canonical scientific projections, digest evidence and parity checks. |
| `tests/benchmarks/v4_population_worker.py` | Extend | Install and remove probes, collect phase timing, construct parity and probe evidence. |
| `tests/unit/test_v4_population_scale.py` | Extend | Test instrumentation transparency, measurement accounting and parity comparison. |

## Task 3: Instrument all seven cost centers

### Intent

Show what is paid during execution and what is paid during detached research or presentation, without altering execution.

### Implementation Steps

1. Define closed span names and `PopulationProbe` in `v4_population_profiling.py`. Both modes use the same outer wall timers and the same lightweight census/cognition oracle from step 2. Profiled mode adds scoped benchmark-only class/method wrappers and port delegates; invoke the original exactly once, preserve result/exception and await order, and restore wrappers on exit. Do not enable production tracing to measure elapsed time. Track count, total and max for all calls; retain at most the first 64 samples per high-cardinality span and omit distribution statistics if incomplete. Keep full tick and fixed query sequences. Separately time census, verification, heartbeat and artifact I/O outside the service spans, and record end-to-end worker wall time so overhead is visible.
2. **Cognition:** in both modes use one shared wrapper around `AgentRuntime.prepare_observation`: count eligible invocations, and count a completed owner decision only for a returned `PreparedObservation` (deduplicate by owner/tick and reject duplicates). Record the source runtime status at entry and flag terminal cognition; a terminal skip is not an invocation. Use `RunnerAttemptReceipt` and finalized action resolutions for distinct submitted, finalized and resolved counts, never as a surrogate for cognition. Take the initial and every ending census from registered live bodies via `WorldEngine.detached_bodies()` and registration IDs, outside the service-span timer after successful finalization and before the next tick; reconcile admissions and deaths with canonical events. Keep these collection costs the same for both modes. In the profiled wrapper collect elapsed time for the same prepare call and time `bind_effective_command`, `finalize_pending`, `CognitiveLoop.prepare/complete`, observation and engine resolve as named nested stages. Keep failed or recovery-required receipts out of the qualified sample set and heartbeat high-water.
3. **Memory retrieval:** time `retrieve` and `recall` independently on the real memory service; capture query count, candidate/hit counts where exposed, and separate provider-assisted reconstruction nested within recall. Add a detached SQL pgvector diagnostic at 128 and 512 using `persistence.create_memory_service`, `tests/integration/test_episodic_memory_pgvector.py` fixtures/ordering cases, and a trusted native write of owner-local traces prior to timing. Measure 1 cold and 32 warm retrieval calls over matched in-memory and SQL stores with the same fixed queries, verify the expected ordered IDs and scores for their supported scoring policy, and disclose candidate/trace count and retained coverage. This diagnostic is outside capacity qualification and never seeds the simulation. **LLM:** wrap `LLMProvider.generate` at the provider seam around the real deterministic or recording adapter. Separate end-to-end logical time, provider attempt count, recording hits/misses, usage, retries and errors; `null` plus reason for missing metadata. Never log prompts, completions, tokens' content, fingerprints of payloads or credential values.
4. **Persistence:** time `PersistentSimulationService.resolve_tick` and existing journal append, checkpoint-related work, pending-finalization write/ack, and replay/read phases. Per attempt tally journal events, checkpoint count, serialized bytes when observable, SQL statements and available driver row counts via `SqlCounter`. Label a checkpoint-tick journal span inclusive where it is not isolated snapshot I/O; SQL bytes and unavailable row counts must remain missing with a reason. Close listeners in `finally`.
5. **Social graphs:** time live `InMemoryRelationshipService` snapshot/commit/update boundaries; record revisions and returned directed-edge counts. In the research lane export `SimulationRunner.export_finalized_research_boundary` after execution and map native owner revisions using the pattern in `experiments.path_dependence_evidence`. Separately time detached edge extraction, exact NetworkX graph build and `compute_trust_network_structure` on those rows, with vertex/edge sizes and a digest of the metric result. These spans are outside the tick clock; no synthetic graph contributes to qualification.
6. **Observer projection:** measure detached facts → scene and `observer.project.project_frame` separately (counts of bodies, locations, rows and semantic types). Exercise the real ASGI `GET /v1/simulations/{run_id}/observer/state` using `ObserverReadService`, SQL-backed replay and `PersistenceObserverReplayContextSource` from Task 2's database. Load the detached app with its persistence lifespan (HTTPX ASGI transport alone does not start it). Set `tick` explicitly to boundary 31 or `H`; omit `through_sequence` for these full-boundary requests because it selects an intra-tick event prefix. At the pinned journal high-water verify the returned tick and semantic frame digest. Take one first read at boundary 31, prime `H` once, then collect 32 serial warm samples alternating the two targets; retain per-target sample counts. Measure end-to-end ASGI wall, plus restoration/serialization/response bytes where exposed, and test denied access outside the timed sequence. Report backend latency only.
7. **Analytics:** use the normal V4-47 capture wrapper in both research modes. Attribute separate spans to inline capture, stepped `_notify` (including institution export/event narrowing), detached `align_civilization_evidence`, `detect_window`, `build_civilization_history`, canonical encoding and first filesystem publication. Record tick wall and the paired callback duration in both modes and sum them for tick percentiles. Exclude initial notification and `finish_run`, even for the terminal callback after it. Capture-off is a correctness twin, not an overhead subtraction. Check the actual native coverage: harvest must be complete, physical boundaries must cover `0..H`, institution/cultural cutoffs must cover `0, 32, …, H`, and aligned windows must have complete required lanes plus Phase 1's native evidence minimums. Count retained rows and bytes by lane. `_PhysicalSink.limit` counts boundaries; the native cultural recorder has its own enforced limits. Do not treat the exported `MAX_CIVILIZATION_ANALYTICS_ROWS` constant as an enforced combined quota; report observed exhaustion, enforced limits and unavailable counts without trimming or increasing them. For `GET /v1/simulations/{run_id}/civilization-analytics` and `/windows`, use the same revision via `snapshot`, one first read and 32 warm reads per route. Prime the second window page before the warm sequence and alternate first/next page at `limit=1`. Validate revision, page identity, cursor traversal and authorization; compare decoded semantic content rather than opaque signed cursor bytes. Keep endpoint wall time inclusive of storage load and digest verification.

### Required Interfaces and Contracts

- Return a versioned benchmark record with span name, scope, inclusive flag, count, total, maximum, sample count and optional distribution; counts are integers and times are finite, nonnegative milliseconds. Do not sum nested costs or convert concurrent provider elapsed time into tick utilization. Record threshold breaches against separate reference readings.
- Startup, terminal finalization, cold/warm queries, detached publication, and execution are different windows. Never change native capture quotas to hit the target; capture truncation, gaps, and unavailable data must be surfaced.

### Requirement Evidence

Original Request — seven cost centers; `.ai-factory/ARCHITECTURE.md` — Objective authority and runtime, LLM and outer composition, V4-47 seam; `docs/v4-scale.md` — presentation levels.

### Error Handling and Logging

Counters and timers never swallow original exceptions. Unknown span, failed probe coverage, numerical overflow, evidence gaps and unavailable platform counters receive safe statuses. Aggregate DEBUG timing/coverage summaries and WARN errors; exclude payloads and raw owner/provenance data.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/unit/test_v4_population_scale.py tests/unit/test_network_metrics.py tests/unit/test_observer_projection.py -q --cov --cov-report=term`: assert nested wall accounting, bounded sampling, exactly-once wrapper invocation, exception preservation, zero-vs-unavailable distinction, and counter identity across wrapper modes. Include a terminal skip and a completed cognition whose command is later rejected; neither may be inferred from submission counts. Use injected fake clocks only in unit tests.
- Phase 3 smoke proves all seven categories have a measured span or named unavailability; actual pgvector/query/capture probes must run before claiming results for those categories. A worker's finished tick count alone is insufficient.

## Task 4: Gate qualification on exact parity

### Intent

Prove instrumentation, persistence and detached capture do not silently reduce workload, distort history or change outputs.

### Implementation Steps

1. Outside the measured tick/read-side windows, build `fingerprint_population_outcome` using production export/codecs and the paired V3 oracle pattern. Compare same-seed reference and profiled runs on ordered commands/occurrences and exact canonical events, per-tick outcomes and finalized boundary coverage, end run result, lifecycle/admission/death/owner-decision counts, final objective state, owner-scoped checkpoint/export data, and selected frames/probe responses. Use `SimulationRunner.export_runtime_checkpoint` plus `export_finalized_research_boundary` for owner-state verification and hash the supported canonical exports in the worker. Store only digests and counts. Strip only explicitly catalogued operational fields (for example elapsed wall time in result metadata); preserve order, schema, IDs, scientific content and provenance. Verify timed read repeats address the intended immutable revision and endpoint/selection parameters before comparing.
2. For `v3-durable` and `v4-research`, use the normal durable replay path with the validated run-control context. Compare objective state and canonical agent-visible observations at boundaries `31`, `32`, `63` and `H`, plus immediately before and after the first admitted entry (deduplicate and keep only valid targets). Use existing finalized objective receipt hashes as the historical oracle where applicable; an owner observation oracle must come from the live path or a separately verified live smoke, not from comparing replay to itself. Classify results through `compare_population_replay`: objective mismatches are hard failures; observation divergences are boundary-tagged durable-lane disqualifiers. Compare `next_tick`, final event cursor, journal/outbox linkage and no outstanding pending finalizations through `H`; `RunnerAttemptReceipt.tick` is the resolved tick, while a scene at boundary `H` follows tick `H - 1`. Use identical target lists for both twins. Also compare core versus durable at 32 owners on seed 23, excluding only catalogued backend-specific references; all same-backend comparisons stay exact. Never infer subjective restart from objective replay. A recorded observation divergence completes the gate's job even though the SQL lane stays nonqualifying.
3. Run a same-case capture-off research smoke and compare canonical science/events/final state/owner digests; omit only the expected detached output. Reference/profiled research must also agree on capture coverage, snapshot bytes/digest and semantic read payloads for the same request; normalize generated cursor token bytes only after proving the corresponding pagination continuation. For fake/replay diagnostics, keep the runner config and reconstruction fixed. Under `DETERMINISTIC_FAKE`, the runner does not bind a provider (`_LLM_ASSISTED_POLICIES` excludes it), so record `runner_provider_unbound` and do not switch `RecordingPolicy` to force a call. Separately drive the injected `PopulationProvider` with the production `LLMReflectionSelector` and a fixed native-shaped `ReflectionSelectionOutput` request in `RECORD`, then `REPLAY`: require a nonzero identical call set, equal outputs, zero replay misses, zero upstream attempts, and intact request identity. Corrupt and remove a recording in tests; a stage fallback cannot pass the probe. Declare external latency and billing unmeasured; the probe is diagnostic-only and never vetoes or qualifies a capacity cell.
4. Tie parity output to exact attempt IDs and digests. Any mismatch (including owner work drift with identical final world state) closes the claim. Reuse regression cases for durable failure fencing, rollback and pending recovery; the tests must show that a failed/incomplete tick is never reported as finalized capacity. Task 4 completes when the comparator and both outcome paths are exercised: exact same-backend reference/profiled and capture-on/off parity, plus an objective/observation report for live-vs-restart that either verifies restoration or records named divergences. Observation divergence closes the durable claim; it does not block completing this task.

### Required Interfaces and Contracts

- Add `compare_population_replay(live, replay)` in `v4_population_parity.py`; it returns `objective_mismatches` and `observation_divergences` with boundary and surface names only. Qualification treats objective mismatches as hard failures and observation divergences as durable-lane disqualifiers. Keep `compare_population_twins(reference, profiled)` unchanged for same-backend reference/profiled and capture-on/off comparisons. No approximate equality, digest bypass or type coercion. Full checks occur outside measured service windows but within the worker budget.

### Requirement Evidence

Original Request — don't weaken science to enlarge N; `.ai-factory/RULES.md` — objective authority and agent scoping; `.ai-factory/ARCHITECTURE.md` — versioned replay and observation parity.

### Error Handling and Logging

Fail closed on mismatched identity, missing high-water, partial owner exports, duplicate probe samples or replay/capture divergence. WARN only mismatching field name, safe code and scope. Never dump divergent before/after data.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/unit/test_v4_population_scale.py tests/unit/test_v3_scale_equivalence.py tests/unit/test_runner_finalization.py tests/unit/test_persistent_simulation_service.py tests/unit/test_civilization_analytics_capture.py tests/unit/test_civilization_analytics_positive_run.py -q --cov --cov-report=term`: cover changed event order, truncated owner state, unverified coverage, one diverging control/fixture, replay miss, an objective mismatch versus an observation divergence, `runner_provider_unbound` versus a replay miss, transport-probe hit/miss accounting, and a durable lane that stays `tested_incomplete` after a recorded divergence.
- Use the Phase 3 SQL smoke command for live-vs-replay classification. Add a negative case with missing or mismatched run-control context at a generational boundary that requires it and verify no qualification/alternate-boundary fallback; assert the positive case restores objective receipts across an admitted owner and that any observation divergence is recorded by boundary and surface. Capture production endpoint and native snapshot proof in the attempt records.

## Phase Risks and Mitigations

- Inclusive wrappers, duplicate SQL/LLM timings and native capture outside the engine clock can produce false attribution. Record parent scope and measured sequence separately.
- Large owner exports can be expensive. Hash them outside timed windows and report their cost and failures; never trim away scientific evidence to get a match.

## Phase Completion Checklist

- All seven cost centers have bounded and interpretable measurements or explicit unavailable states.
- The real runner/replay/read-side comparator and both classified outcome paths are verified, and required tests pass before any capacity claim.
