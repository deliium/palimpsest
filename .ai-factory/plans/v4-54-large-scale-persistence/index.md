<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-54 Large-Scale Persistence

Mode: ultra  
Branch: main  
Created: 2026-11-29  
Plan ID: `v4-54-large-scale-persistence`

## Original Request
v4-54 large scale persistence

Naming requirement:

Use `v4-54-large-scale-persistence`.

Optimize:

- event persistence
    
- snapshots
    
- memories
    
- dead-agent cold history
    
- social graphs
    
- institutional history
    
- experiment batches
    
- Observer events
    

Use measured evidence before introducing distributed infrastructure.

Avoid Kafka/Kubernetes/microservices unless profiling demonstrates necessity.

Implement backpressure and bounded concurrency.

Preserve immutable history.

## Settings
- Testing: yes
- Logging: verbose (bounded, metadata-only diagnostics)
- Docs: yes

## Roadmap Linkage
Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: V4-54 extends the local data and research infrastructure from V3-43/V4-48 without changing M8’s simulation authority or closing the milestone.

## Requirements Reconciliation
Authority: Original Request defines scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` constrain required behavior. Existing executable contracts govern compatibility; the roadmap supplies scope and the benchmark docs supply evidence, not guarantees or new requirements. No AI Factory research artifact was found for this topic.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Stay on the modular monolith, PostgreSQL/pgvector and existing filesystem stores. Measure local contention and qualify one change at a time. Escalate demonstrated unmet capacity only through a separate architecture decision. | Original Request; `.ai-factory/RULES.md` — Axioms; `docs/v4-population-scale.md` — Cost centers | Tasks 1–2 and 10: matched comparisons and local envelope |
| In-memory and durable runs retain exact behavior; durable checkpoint-on/off, eventless ticks, legacy/scheduler receipts, retries, cancellation and lost acknowledgments preserve immutable history and per-tick order. | `.ai-factory/ARCHITECTURE.md` — Objective authority and Versioned Extension Contract; `docs/hierarchical-scheduler.md` — Durable decisions and replay | Tasks 2–4: real journal/anchor parity, lost-ack/cancellation fencing, and pending-owner recovery |
| Owner-scoped embedded/unembedded memory and pinned/unpinned inspection; returned traces, scores and directed relationship semantics remain exact. Pinned queries retain high-water rules; selected SQL order and cursor comparisons retain prior collation behavior. | `.ai-factory/RULES.md` — Axioms; `.ai-factory/ARCHITECTURE.md` — Memory and testimony; `src/persistence/inspection_sqlalchemy.py` — Page selection | Tasks 5, 7: mixed-source and collation-sensitive SQL/reference results, high-water and isolation tests |
| Hot journal and explicit cold copies; retirement off/on for supported finalized dead owners; live, frozen and archived evidence keep coverage and access boundaries. Indexed search requires verified descriptor ranges. | Original Request; `docs/long-horizon-scalability.md` — Retirement and archival; `src/simulation/history_archive.py` — Manifest descriptor validation | Task 6: existing archive export, restart and fork fixtures, dead actor/target, fallback and tamper checks |
| Preserve signed directed graphs and as-of institutional results; organization and analytical lineage remain distinct, immutable and read-only. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract; `docs/organization-lineage.md` and `docs/lineage-explorer.md` | Task 7: stable-sort graph parity including ties, cursor/coverage and authorization cases on existing fixtures |
| Bounded in-memory matrix workers, serial durable cells, verified completion resume; bounded Observer consumers, no lost visible events on resume. | Original Request; `docs/experiments.md` and `docs/observer.md`; `src/experiments/matrix_runner.py`, `src/api/routes/observer_stream.py` | Tasks 8–9: fail-fast, cancellation and completion order; actual ASGI overload and shutdown while a writer and healthy subscriber continue |

## Architecture and Decisions

- **Scope:** Optimize eight local surfaces, with no new world mechanic, capability flag, event schema, result/config codec, API protocol version, external service, or SQL migration planned. Use existing authority ports, canonical bytes, journal/idempotency invariants and default write behavior. The optional Observer HTTP continuation extends an existing route only when requested.
- **Safety under load:** Existing per-run durable ownership stays serial. Evidence collection remains detached. Bound commit read batches, matrix tasks, archive queries, decoded cache and Observer admission; return overload or allow cursor-based retry instead of growing waiters or silently dropping history.
- **Promotion:** Use the same frozen harness and explicit matched revision pairs. Qualify latency/throughput/storage trials individually by exact parity, at least 10% median paired improvement on the chosen primary measure, and at most 5% regression on each other required measure. The final combined comparison also requires parity and the no-regression gate. Verified correctness and deterministic resource-bound changes can land independently; retain the legacy path for failed performance trials.
- **Primary measures:** Choose per trial before running the candidate: journal hash CPU/commit, event replay SQL calls/verified tick, snapshot write p95, memory hydration p95, metadata page p95, retirement peak transient allocated bytes, cold lookup p95, social validation and graph construction time as separate trials, institutional historical read p95, peak live matrix tasks, and Observer catch-up/state-head DB reads per delivered block or poll respectively. Record elapsed time, peak RSS and contention as companion measures.
- **Known evidence gaps:** V4-48 demonstrated a 128-founder cognition failure before a timed window and live/replay divergence in its durable/research smoke; V3-43 did not qualify the dense evidence-rich 100k lane. These block those qualification claims, not work on independent passing fixtures. Baseline reproduction in Phase 1 records independent failures rather than expanding this feature into cognition or replay semantics changes.
- **Integration baseline:** Start from the verified implementation base, including V4-53 only once its in-flight changes settle. The current working tree contains V4-53 work; refresh the source stamp and run scheduler/routing compatibility gates where those paths are present before claiming parity.

## Phase Index
1. [Phase 1: Baseline and correctness oracles](phase-01-measurement.md) — Tasks 1–2
2. [Phase 2: Durable journal and snapshots](phase-02-journal-snapshots.md) — Tasks 3–4
3. [Phase 3: Owner-scoped memory storage](phase-03-memories.md) — Task 5
4. [Phase 4: Cold history and historical read models](phase-04-historical-reads.md) — Tasks 6–7
5. [Phase 5: Experiment and Observer backpressure](phase-05-consumers.md) — Tasks 8–9
6. [Phase 6: Qualification and operating envelope](phase-06-qualification.md) — Task 10

## Cross-Phase Dependencies
- Tasks 3–9 require the sealed baseline and parity contract from Tasks 1–2. Compare one trial at a time even where dependencies permit development in parallel.
- Task 4 follows Task 3 so snapshot trials use the verified atomic write path; pin journal implementation on both sides of the snapshot comparison.
- Task 7 follows Task 5 for changes in the shared inspection adapter; preserve the same SQL cursor and collation discipline.
- Task 10 depends on Tasks 1–9 and evaluates all retained paths together.

## Tasks

### Phase 1: Baseline and correctness oracles
- [x] Task 1: Seal baseline evidence ([details](phase-01-measurement.md#task-1-seal-baseline-evidence))
- [x] Task 2: Gate promotion on exact parity and matched comparison ([details](phase-01-measurement.md#task-2-gate-promotion-on-exact-parity-and-matched-comparison)) (depends on 1)

### Phase 2: Durable journal and snapshots
- [x] Task 3: Optimize the atomic journal path ([details](phase-02-journal-snapshots.md#task-3-optimize-the-atomic-journal-path)) (depends on 1, 2)
- [x] Task 4: Qualify snapshot cadence and projection writes ([details](phase-02-journal-snapshots.md#task-4-qualify-snapshot-cadence-and-projection-writes)) (depends on 2, 3)

### Phase 3: Owner-scoped memory storage
- [x] Task 5: Optimize exact memory hydration and inspection ([details](phase-03-memories.md#task-5-optimize-exact-memory-hydration-and-inspection)) (depends on 1, 2)

### Phase 4: Cold history and historical read models
- [x] Task 6: Optimize dead-owner retirement and cold reads ([details](phase-04-historical-reads.md#task-6-optimize-dead-owner-retirement-and-cold-reads)) (depends on 1, 2)
- [x] Task 7: Optimize social graphs and institutional history ([details](phase-04-historical-reads.md#task-7-optimize-social-graphs-and-institutional-history)) (depends on 1, 2, 5)

### Phase 5: Experiment and Observer backpressure
- [x] Task 8: Bound experiment batch dispatch ([details](phase-05-consumers.md#task-8-bound-experiment-batch-dispatch)) (depends on 1, 2)
- [x] Task 9: Bound Observer event demand and preserve cursor semantics ([details](phase-05-consumers.md#task-9-bound-observer-event-demand-and-preserve-cursor-semantics)) (depends on 1, 2)

### Phase 6: Qualification and operating envelope
- [x] Task 10: Qualify the local implementation ([details](phase-06-qualification.md#task-10-qualify-the-local-implementation)) (depends on 1–9)

## Commit Plan
- **Commit 1** (after Tasks 1–4): `perf(persistence): qualify journal and checkpoint work against exact replay`
- **Commit 2** (after Tasks 5–7): `perf(history): bound owner and institutional history reads`
- **Commit 3** (after Tasks 8–10): `perf(research): bound matrix and Observer load and document the measured envelope`

## Definition of Done
- Record an independently reproducible baseline and qualified, rejected, incomplete or unexecuted result for each requested surface. Every retained performance trial meets the parity and comparison gate, and the combined workload is measured.
- Durable rollback, ambiguous commits, checkpoint and eventless replay, owner isolation, archive integrity, matrix restart and Observer resume pass representative real-path tests. No original event, snapshot, revision or published artifact is deleted or rewritten.
- Publish tested limits and prerequisites, default behavior, overload/retry semantics and the evidence for keeping the local architecture. Keep skipped, incomplete and divergent runs visible.
