# Phase 5: Population scale, cost, and distortion

Plan: [index.md](index.md)  
Tasks: 12–13  
Depends on: Tasks 2–3; Task 13 also depends on Task 12

## Objective

Separate capacity, work reduction, scientific distortion, objective replay and owner identity. Establish a measured envelope for hundreds of live agents and attempt higher tiers only when supported.

## Current-Code Evidence

`tests/benchmarks/{v4_population_workloads,v4_population_worker,v4_population_supervisor,v4_population_envelope}.py` supply `build_population_config`, isolated execution and measured gates; `tests/benchmarks/test_v4_population_scale.py` runs the native matrix. `docs/v4-population-scale.md` documents prior failures and budget methodology. Native config entrypoints are `CognitiveLodSpec`, `EventDrivenCognitionSpec`, `RoutinePolicySpec`, `HierarchicalSchedulerSpec` in `src/simulation/` and model-routing composition in `src/research_runner/model_routing_composition.py`. Replay verifies scheduler receipts through `ReplayService.scheduler_decisions`.

## Task 12: Build the frozen fidelity-treatment matrix

Create `tests/benchmarks/v4_open_ended_fidelity.py` and `tests/unit/test_open_ended_benchmark_fidelity_design.py`. Reuse the scale supervisor and production provider composition; benchmark modules remain test-only. `build_population_config` derives a generational workload, and its research branch activates V3/V4 flags on v56. Reuse its sizing, roster and measurement patterns only for the reviewed v4 fixture; start that one from a flags-off reference config with audited defaults and size its own site roster. Preserve the existing generational durable/research workload as a separate, untreated capacity baseline. Freeze two fidelity fixture families:

| Fixture | Arms | Required treatment proof |
|---|---|---|
| Reviewed base v4, adapted from `build_population_config` with recurring visible work and native urgency, all capability flags off, audited strategies | high reference; LOD v64; event-driven v65; routine v66; scheduler v67 with required event-driven alongside; v67 with legal LOD + event-driven + routine combination | In order: active reductions, suppressions with wake/backstop, executed shortcuts and escalations, valid periodic receipts, all combined treatments reachable. Compare routine on both always-dispatch (where accepted) and matched event-driven parent if included. Compare scheduler to event-driven to isolate the scheduler contribution. |
| Provider-capable audited base from V4-53 fixtures, exact default model and registered options frozen | single-model reference vs routing v68; separate routing+v67 comparison only with an exact validated mixed envelope and identical non-routing choices | Nonzero eligible effective-model selections and emitted provider requests; verify exact recorded replay where configured. Use deterministic fake or local scripted transport to measure dispatch/work, and label any non-live latency/cost. Reuse V4-53 token/usage coverage; no invented billing or performance from replay. |

Test and report compatibility through `decode_runner_config` and runner validation. Before expensive repetitions, exercise the three seed-23/47/89 128-owner preflights through at least two fully finalized ticks to catch the documented candidate-limit failure; bisect an exact failing cell and retain its diagnostics before fixing behavior or changing a fixture. Run the v68 provider-capable preflight separately with a verified selected request and nonzero usage coverage; fake transport requests prove routing, recorded replays prove replay, and neither certifies live provider latency or billing. Reject dead treatments: flags-on routine can fall through, no provider calls means routing is unqualified, idle with unvisited branches is not evidence of correct wake. Never bypass supported stack configs to layer accelerators into the feature-rich capacity baseline. Require executed/report coverage for each native treatment; capture-mode unavailable and unsupported combinations are separate rows.

**Verification:** `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_fidelity_design.py tests/unit/test_model_routing_runner_e2e.py tests/unit/test_hierarchical_scheduler_replay.py`. Acceptance: exact arm configs frozen, contrasts identify changed options, five treatments have meaningful exercised mechanisms and invalid/no-effect-config rows cannot pass.

## Task 13: Measure the scale envelope and report distortion

1. Add `tests/benchmarks/test_v4_open_ended_population.py` with the existing supervised worker protocol. Fix seeds 23/47/89, 256 physical ticks, reference populations 32/64 and paired 128/256 targets. Run same-size high vs treatment with matched layout, horizon and opportunity ratio, using the same numeric and stochastic-identity seed; also show rate-normalized differences against the small high-fidelity references as descriptive, not causal. Rotate arm order by seed. Attempt 512, 1,024 and 2,048 sequentially only after a lower tier passes; retain first failure, last qualified tier, and reasons for all unexecuted higher tiers. Keep a high-fidelity same-size timeout as a censored comparison, not a win by imputation.
2. Use V4-48 scope and budget conventions: ≤1,000 ms nearest-rank finalized tick p95, ≤3 GiB measured worker process-tree RSS, ≤250 ms warm p95 on the same required research service reads. Maintain existing supervisor limits (900 s, 4 GiB process-tree hard cap where measurable, 2 GiB files). The 256-founder durable gate requires each preregistered seed to finalize boundary 256 with at least 200 live registered bodies at **every** sampled committed boundary 1–256, and prove the count from replay-backed registration/terminal state. Report actual active dispatch separately so live population cannot be mistaken for simultaneous cognition. Apply budgets and complete evidence to each mandatory seed, not the best seed; keep core/durable/research capacity separate and report query budgets only on applicable research reads. If it fails, diagnose and rerun permissible fixes before certifying; never lower the hundreds gate or hide the failed attempt.
3. Capture wall/CPU time, RSS, finalized tick p50/p95 and count, cognition dispatch/stage counts, pending/replay work, provider calls/usage/latency coverage, journal bytes, and query cost. Compare per-seed differences in survival/identity retention, movement and exchange rates per eligible agent-tick, stock pressure where native, and qualified evidence/learning endpoints where exposed. Pin units, cohorts, windows and exclusions before running; do not claim noninferiority or pool repeated ticks. Distortion is a report, not an automatic pass; flag nonzero divergences and withheld estimates.
4. Verify objective replay against each run's own hashes. Separately check surviving/recovered owner IDs, unchanged pre-treatment event/history prefix on matched starts, valid event references, native checkpoint compatibility, no duplicated/lost owner at treatment transitions, and exact deterministic self-twins. Do not expect the treated and reference trajectories to match. Disclose live/restored observation parity issues independently of objective replay.
5. Retain full attempt/evidence ledgers and metadata logs for timeouts, RSS quota, dead treatment, parity or identity failures. Record OS/CPU/cgroup, runtime, database, build and provider environment. Eligibility excludes budget-stopped prefixes even if their reported performance is attractive.

**Verification:** `PALIMPSEST_POP_SCALE=1 uv run --frozen --python 3.12.14 pytest -m 'integration and scale' -q tests/benchmarks/test_v4_open_ended_population.py` with a disposable PostgreSQL target and caller-chosen output root. Run the existing V4 population harness alongside on that host. Acceptance: comparable matched rows for each treatment, explicit distortion/coverage, replay and identity proofs, and measured evidence for all published capacity tiers.

## Phase Risks and Mitigations

- The prior envelope did not qualify 256 founders. Preserve failures and keep scale capacity an open completion gate until measured.
- Cost and distortion are different results; rate normalization at a different population does not establish a fidelity effect.

## Phase Completion Checklist

- Named focal tests and the supervised artifact-producing gate pass; update `index.md`.
