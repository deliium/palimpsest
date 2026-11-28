# Phase 4: Publish the scale architecture decision

Plan: [index.md](index.md)  
Tasks: 7–8  
Depends on: Phase 3

## Objective

Explain which costs constrain actual workloads, document measured targets and their limits, and specify what evidence a later optimization must preserve.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/simulation/scale.py` | `stable_partition`, `ScaleBudget`, `validate_scale_budget` | Declarative partition and budget contracts; leave them unused by execution in this baseline. |
| `docs/v4-scale.md` | Partition contract, Budgets, Measurement lane | Distinguishes deterministic ID mapping from measured runtime capacity. |
| `docs/long-horizon-scalability.md` | Verified Envelope, Provenance | Pattern for reproducible claims and explicit environment/coverage limits. |
| `.ai-factory/ARCHITECTURE.md` | Objective authority and runtime; Versioned Extension Contract | Validates invariants and protects approved boundaries. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `docs/v4-population-scale.md` | Create | Record matrix, commands, measured targets and bottleneck decisions, artifact identities and limits. |
| `docs/v4-scale.md` | Modify narrowly | Link measured population baseline beside the partition-only contract, leaving historical claims intact. |
| `docs/development.md` | Modify narrowly | Link the opt-in procedure and exact reproduction command. |

## Task 7: Ground architecture decisions in measured costs

### Intent

Identify recurring cost centers and produce a prioritized follow-up backlog without changing simulation behavior.

### Implementation Steps

1. Compare per-seed work counts, service times, and phase latency at the largest qualified tier and first measured nonqualifying tier. For each of the seven cost centers, report the boundary measured, denominator, nested/concurrent interpretation, a normalized estimate where applicable, and evidence or explicit unavailability. Distinguish cognition coordination from nested memory/social/provider work, SQL retrieval from enclosing memory work, and inline capture from offline analysis, serialization, publication and reads. Show same-window profiler overhead and coverage; if an attempt is incomplete, isolate its bounded diagnostic prefix and never compare it as a full tier.
2. Rank at most three follow-up candidates. Use repeated evidence from at least two seeds which identifies the same dominant measured span or the same breached budget. Tie-break by earliest failing tier, then highest median normalized cost; within that cell do not compare unlike metrics numerically. When evidence is insufficient, propose a narrower measurement instead. For each candidate specify observed cause and source, supported workload, affected package/seam, risk, decision to retain/probe/defer, and an experiment with a measurable outcome. Examples to evaluate only if indicated: exact-result memory/SQL access and existing indexes; semantics-preserving durability batching; detached read-model indexing, exact pagination, or scheduling; documented provider replay/concurrency costs. Partitioning changes require a separate design with stable command and commit ordering and no visibility changes.
3. Define future candidate acceptance: freeze baseline workload and budgets, change one boundary, measure paired seeds against the same environment, and pass Phase 2 parity at every compared tier. Require ≥10% median improvement in the targeted metric across paired seeds and no >5% regression on other qualified monitored metrics without an explicit decision; inconclusive measurements do not justify the change. Do not treat an analytically valid change in model semantics as a performance optimization.

### Required Interfaces and Contracts

- All budget enforcement remains external to scientific execution. No new runtime scheduler, partition activation, LOD defaults, trace/evidence truncation, reduced tick work, approximation, sampling of eligible agent actions or optimizer is part of this plan. Keep every objective, owner, history and read-model contract intact.

### Requirement Evidence

Original Request — identify cost centers without weakening science; `.ai-factory/ARCHITECTURE.md` — ordered admission, isolation and reproducibility; `docs/v4-scale.md` — current budget and presentation-only rules.

### Error Handling and Logging

An incomplete attribution becomes a named evidence gap. Use INFO for aggregate report generation; WARN for unavailable or confounded cells. Do not include profiler locals or provider/SQL payloads.

### Tests, Acceptance Criteria, and Verification

- Manually audit the seven cost rows and each candidate against the sealed envelope and referenced profiles, checking that all numbers have scope, counts and units. Each candidate cites repeated evidence, or is labelled a narrower measurement. No result from a diagnostic-only lane appears in a runtime capacity claim.

## Task 8: Document and verify the baseline delivery

### Intent

Make the claimed envelope repeatable and prevent accidental widening of scientific or public contracts.

### Implementation Steps

1. At the mandatory `$aif-docs` checkpoint, add the reference environment, exact opt-in commands, fixtures, attempt/sealing procedure, digest and artifact retention location, target and failure table, and test evidence to `docs/v4-population-scale.md`. Link it from `docs/v4-scale.md` and `docs/development.md`. Distinguish fixture founder count, required floor and measured live/active minima; direct-run setup and production API-create eligibility; backend Observer latency and browser FPS; and controlled provider diagnostics and live provider capacity. Include working-tree provenance and limits not enforced or measured.
2. Verify the whole bundle: benchmark-only Python changes plus documentation; architecture import gates; V1/V2 scientific regression suites; population-specific fixture, report and parity tests; opt-in real SQL and canonical Observer/analytics query evidence. Confirm that production config versions, migrations, command closure, replay selection and Observer protocol did not change.
3. Document the highest measured qualified tier per lane or `none qualified`. Cite the first limiting stage or state what measurement is missing. Close the plan on a truthful measured envelope and documented follow-ups, independently of whether a 1,024- or 2,048-agent target qualified.

### Required Interfaces and Contracts

- Reports and documentation are the deliverables. Keep large generated artifacts in the caller's output root (or its durable CI archive) and retain the manifest digest in the documentation. Do not mark the parent roadmap milestone complete.

### Requirement Evidence

Original Request — baseline before optimization and targets measured; `.ai-factory/RULES.md` — architecture, tests and safe logging; `.ai-factory/ROADMAP.md` — M8 benchmark/presentation scope.

### Error Handling and Logging

Report absent env-gated measurements explicitly. A failed semantic parity or architecture check blocks delivery of a qualified claim. Documentation adds no runtime logs.

### Tests, Acceptance Criteria, and Verification

- `uv run pytest tests/architecture tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_v4_population_scale.py -q --cov --cov-report=term`
- `uv run lint-imports` and `uv run ruff check tests/benchmarks tests/unit/test_v4_population_scale.py`.
- Inspect the scoped diff: no `src/`, `alembic/`, `clients/` or runner config changes. Confirm dates, hashes, units, environment limits and cited lanes against the sealed reports.

## Phase Risks and Mitigations

- A perceived throughput gain can come from missing evidence or lower work density. Future optimization gates compare identical workloads and exact scientific outputs before any speed comparison.

## Phase Completion Checklist

- Reproducible measured targets, cost attribution, and constrained candidate decisions are documented.
- Required verification passes and the index is updated after verified completion.
