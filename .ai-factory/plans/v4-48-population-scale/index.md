<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: v4-48-population-scale

Mode: ultra
Branch: main
Created: 2026-11-28

## Original Request

v4-48 population scale architecture

Naming requirement:

Use `v4-48-population-scale`.

Profile completed V3/V4 systems for hundreds and potentially thousands of agents.

Establish scale targets using measured performance.

Identify cost centers:

- cognition
    
- memory retrieval
    
- LLM
    
- persistence
    
- social graphs
    
- Observer projection
    
- analytics
    

Do not weaken scientific semantics merely to claim a larger agent count.

Create baseline benchmarks before optimization.

## Settings

- Testing: yes
- Logging: verbose (aggregate, metadata-only; no per-owner hot-path logging)
- Docs: yes (mandatory `$aif-docs` checkpoint)

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"
Rationale: Establish live-population evidence for the landed V3/V4 architecture while preserving M8's authority and read-model boundaries; the plan does not close M8.

## Requirements Reconciliation

Authority: The Original Request sets the objective; `AGENTS.md`, `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` set scope and boundaries; current executable schemas and native fixtures determine legal compositions. The roadmap sets milestone direction. Benchmark tiers, work floors and evaluation budgets below are predeclared experiment settings, not runtime policy or capacity claims.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| `v3-core` and `v3-durable` use the same V3 workload with in-memory and API-equivalent durable stores. Lifespan and stage bounds must agree; live bodies and completed cognition are counted separately from submissions. | Original Request; `src/simulation/runner_models.py` — `PopulationLifecycleSpec`; `.ai-factory/ARCHITECTURE.md` — Objective authority and runtime | Stage-edge tests, per-tick live and decision floors, same-seed/cross-backend smoke parity, finalized receipt checks. |
| `v4-research` uses native V4-47 capture and real read paths. Require complete native evidence, digest-pinned probes and persisted generational replay context. An empty candidate list can be valid. | `.ai-factory/ARCHITECTURE.md` — V4-47 seam; `src/api/observer_replay_context.py`; `src/experiments/civilization_analytics_capture.py` | Existing native positive store/API fixture; restore before and after entry; missing-context failure; exact coverage, pagination and capture-on/off parity. |
| Detached pgvector and fake/replay are diagnostic-only. Under a non-binding policy the runner records `runner_provider_unbound`; a benchmark-local selector probe supplies the nonzero record/replay call set while runner config and reconstruction stay fixed. Live-vs-restart observations are classified separately from objective parity. Worker RSS does not include the database server. | `.ai-factory/ARCHITECTURE.md` — LLM and outer composition; `src/simulation/runner.py` — `_reconstructor_for`; `src/api/durable_runner.py` | Objective receipt and head parity, boundary-tagged observation divergences, nonzero transport-probe call set with zero misses/upstream attempts, SQL candidate ordering and explicit unavailability. |
| Seal an unoptimized baseline first. Apply performance thresholds to complete reference readings and require profiled parity; retain incomplete, extinct, partial and untested attempts. | Original Request; `docs/v4-scale.md` — Budgets and Measurement lane; `docs/long-horizon-scalability.md` — Provenance | Matched same-seed windows, immutable attempt/pair digests, explicit mixed-result status and consecutive tier selection. |
| No change to scientific code, schemas, observer authority, or production execution policy. | Original Request; `.ai-factory/RULES.md`; `.ai-factory/ARCHITECTURE.md` — Dependency Rules and Versioned Extension Contract | Production-tree diff scope, import gates, V1/V2 regression gates and parity across objective, owner and detached output. |

## Architecture and Decisions

- Keep the implementation in `tests/benchmarks/`, focused tests and docs. Use the existing normal runner, persistence, Observer and experiment composition; benchmark-specific timers and wall/RSS/output budgets live outside domain execution. No new command, event schema, runner mode, migration or API.
- Proposed test points are 128, 256, 512, 1,024 and 2,048 live-founder workloads, with a 32-owner smoke. Use actual live/active counts, fixed topology and measurement horizon, declared backend and capture state, three seeds, and exact reference/profiled parity. Higher tiers are exploratory until the evidence qualifies them.
- The V3 tick-horizon envelope and the V4 partition ID test answer different questions and do not imply live population capacity. Capture coverage and objective/subjective preservation outrank any requested population count.
- Baseline reports partition costs into cognition, memory retrieval, LLM, persistence, social graphs, Observer projection and analytics while distinguishing nested spans, offline work and read-side latency. Targets are the largest consecutively qualified tier per workload and environment, or no qualified target.
- Deliver the baseline evidence and a ranked architecture decision. Implementation of optimizations, scheduling changes, LOD or partition activation requires a subsequent scope and comparison against this baseline.

## Phase Index

1. [Phase 1: Freeze population workloads and supervision](phase-01-workload-contract.md) — Tasks 1–2
2. [Phase 2: Attribute costs and prove scientific parity](phase-02-profile-and-parity.md) — Tasks 3–4
3. [Phase 3: Measure and qualify the baseline](phase-03-qualify-baseline.md) — Tasks 5–6
4. [Phase 4: Publish the scale architecture decision](phase-04-architecture-decision.md) — Tasks 7–8

## Cross-Phase Dependencies

- Task 3 instruments the fixed Phase 1 worker and workloads; Task 4 uses its exact probe scopes and Task 2's persisted run-control config for generational replay.
- Task 5 implements tier qualification. After the refined Phase 2 gate passes for reference/profiled parity and classifies each durable outcome, Task 6 uses that function for escalation and produces the final envelope from the sealed baseline manifest.
- Task 7 uses the sealed envelope and profiling evidence. Task 8 verifies and documents the final qualification and architecture decision.

## Tasks

### Phase 1: Freeze population workloads and supervision

- [x] Task 1: Define a closed live-population workload matrix ([details](phase-01-workload-contract.md#task-1-define-a-closed-live-population-workload-matrix))
- [x] Task 2: Isolate workers and durable storage ([details](phase-01-workload-contract.md#task-2-isolate-workers-and-durable-storage)) (depends on 1)

### Phase 2: Attribute costs and prove scientific parity

- [x] Task 3: Instrument all seven cost centers ([details](phase-02-profile-and-parity.md#task-3-instrument-all-seven-cost-centers)) (depends on 1, 2)
- [x] Task 4: Gate qualification on exact parity ([details](phase-02-profile-and-parity.md#task-4-gate-qualification-on-exact-parity)) (depends on 2, 3)

### Phase 3: Measure and qualify the baseline

- [x] Task 5: Implement measured target qualification ([details](phase-03-qualify-baseline.md#task-5-implement-measured-target-qualification)) (depends on 4)
- [x] Task 6: Run and seal the pre-optimization matrix ([details](phase-03-qualify-baseline.md#task-6-run-and-seal-the-pre-optimization-matrix)) (depends on 4, 5)

### Phase 4: Publish the scale architecture decision

- [x] Task 7: Ground architecture decisions in measured costs ([details](phase-04-architecture-decision.md#task-7-ground-architecture-decisions-in-measured-costs)) (depends on 5, 6)
- [x] Task 8: Document and verify the baseline delivery ([details](phase-04-architecture-decision.md#task-8-document-and-verify-the-baseline-delivery)) (depends on 7)

## Commit Plan

- **Commit 1** (after Tasks 1–4): `test(scale): add live-population workloads and scientific parity probes`
- **Commit 2** (after Tasks 5–8): `test(scale): qualify and document the measured population baseline`

## Implementation Evidence

- Workload, supervisor, profiling, replay, read probes, diagnostics, and
  envelope code live under `tests/benchmarks/`. All production trees are unchanged.
- The covered 32-founder core development twins completed 64 ticks and
  matched exactly. Their measured-window live and active minima were both 2
  (floor 29). The smoke does not qualify any tier.
- Real PostgreSQL development probes restored the objective receipt projections,
  including across an admission. Agent-visible observation parity failed in
  both SQL lanes; the research probe still exercised native publication and
  all three authorized warm query sequences. The observation gate remains
  closed. The reflection workload exposed a native relationship finalization
  conflict; strict transport hit and corruption/miss tests passed independently.
- The architecture and scientific regression run passed 915 tests with one
  skip; all 25 import contracts and Ruff checks passed.
- The covered baseline finished and sealed under
  `/tmp/opencode/v4-48-baseline/`. All six 128-founder core attempts finalized
  one tick. The tick-1 cognition failure was reproduced on all three seeds
  (`extract_evidence_candidates: exceeds_max_length`). SQL tiers were held
  behind the smoke parity gate. No tier qualified; two derived envelopes were
  byte-identical. Digests, cost measurements, and the architecture decision are
  in `docs/v4-population-scale.md`.
- The separate diagnostic follow-up verified ordered 512-trace pgvector
  retrieval and completed the 30-case V3 mechanism smoke. It does not alter
  the sealed baseline.
- Task 8 re-ran the delivery gate on 2026-11-28: `tests/architecture`, the V1
  regression gate, the V2 scientific invariants, and the population contracts
  passed 883 tests with one skip; all 25 import contracts and Ruff passed. The
  population contract file now has 34 tests, adding truncated-owner-export,
  unverified-coverage, diverging-fixture and query-under-sampling cases.
- Task 4 was completed on 2026-11-28 without production behavior changes.
  `compare_population_replay` separates objective mismatches (hard failures)
  from boundary-tagged observation divergences (durable-lane disqualifiers);
  envelope qualification classifies both and retains `durable_evidence_incomplete`
  for missing or unverified evidence. The selector transport probe records
  `runner_provider_unbound` and produced a nonzero identical RECORD/REPLAY call
  set with equal outputs, one replay hit, zero misses and zero upstream
  attempts. A fresh 32-founder SQL smoke (`/tmp/opencode/v4-48-task4-smoke2`,
  manifest SHA-256
  `2bf956fd4f2a6f37b90cbce2ad74935f616e66e3cf996c376bce3f842999bdc8`,
  1 passed in 850.40 s) matched core/durable scientific output and capture-on/off
  parity, restored every objective receipt including across an admitted entry,
  and recorded observation divergences at 32/64 (`v3-durable`) and
  16/17/31/32/63/64 (`v4-research`); missing replay context failed closed with
  `stream_discontinuity`. The sealed baseline predates this comparator and is
  retained unchanged. The observation gate stays closed, so these lanes remain
  nonqualifying; no failed or unverified lane is promoted.
- Verification follow-up (2026-11-28) added the missing Task 2/3 contract cases:
  stale heartbeat and invalid worker records, process-group cleanup,
  profiling-wrapper exactly-once/exception transparency, and cognition-oracle
  counter identity across modes. A missing live-observation oracle is now
  classified as `incomplete` / `durable_evidence_incomplete` rather than a
  divergence. The population contract file has 44 tests; the delivery gate
  passed 893 tests with one skip, all 25 import contracts and Ruff. The sealed
  baseline envelope remains byte-identical.

## Definition of Done

- Sealed baseline results identify the measured case, workload, source, hardware, backend, coverage and threshold policy. Results show failures and skipped tiers as well as successes.
- Claimed population targets are independently reproducible from completed parity-checked evidence, or the envelope explicitly shows that no tier qualified.
- Each of the seven requested cost centers has attributed measurements or a stated reason it could not be measured, with the largest qualified and first limiting attempted tiers explained.
- Required regression and isolation checks pass. No optimization landed before the baseline, and no scientific semantics were weakened.
