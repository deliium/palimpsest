<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-64 Statistical Experiments

Mode: ultra
Branch: main
Created: 2026-12-06

## Original Request
v4-64 statistical experiments

Naming requirement:

Use `v4-64-statistical-experiments`.

Upgrade experimentation from interesting single worlds to ensemble research.

Support:

- treatment/control groups
    
- repeated seeds
    
- matched initial conditions
    
- parameter sweeps
    
- confidence intervals
    
- distribution comparison
    
- effect sizes where appropriate
    
- run exclusions with explicit reasons
    

Provide reusable experiment definitions for V4 mechanisms.

Do not infer emergence from a single run.

## Settings
- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage
Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"
Rationale: Adds detached ensemble research over existing V4 mechanics without changing their authority or closing M8.

## Requirements Reconciliation
Authority: Original Request defines scope; `AGENTS.md`, `.ai-factory/RULES.md`, `.ai-factory/rules/base.md` and `.ai-factory/ARCHITECTURE.md` constrain implementation. `.ai-factory/ROADMAP.md` (M8) supplies direction. Existing executable schemas govern compatibility; historical catalog counts in planning artifacts are outside this change.

| Decision / supported combination | Source and relation | Verification evidence |
|---|---|---|
| One trusted control and one treatment, or control plus ordered levels of one registered factor; same numeric seeds in every arm | Original Request; refines `src/experiments/models.py` pairing to require full initial scenario equality | Reject resource drift, undeclared changes, duplicate seeds/levels and oversized grids; qualify the ecological allowance sweep with covered, distinguishable measurements |
| Matched initialization and deterministic stochastic identity; native config gates still apply | Original Request; architecture, “Objective authority and runtime” / “Versioned Extension Contract” | Compare normalized config and prove common tick-zero fixture facts; same-seed twin |
| Planned exclusion, proven runner stop or missing evidence produces a reasoned ledger row; unexpected exceptions leave resumable work | Original Request; extends rather than changes matrix completion and aggregate contracts | Complete-export checks, paired omission, interrupted writes, resume and tampering tests |
| Provisional reports and zero/one usable seed are descriptive; final matched samples with at least two seeds and positive difference variance support pointwise paired intervals | Original Request; reuses `src/analysis/seed_block_statistics.py` with explicit availability gates | Known-answer intervals plus provisional, single-seed and constant-effect tests; no emergence claim |
| Scalar endpoint distributions and appropriate effect sizes over one common matched cohort per contrast | Original Request; detached analysis boundary | Identical marginals/different pairing, known Wasserstein distance, zero-variance standardized effect |
| Existing experiment/matrix/observer outputs stay compatible | Architecture, “Dependency Rules” / “Versioned Extension Contract” | Existing matrix/coordinator tests, import-linter and CLI smoke |

## Architecture and Decisions
- Add an explicit `palimpsest-matrix statistical` command family. Reuse experiment assignment materialization, normal runner execution, native V4 evidence, and seed-block intervals. Existing matrix v1 starts from a single base with closed V2/V3 factor applicators and weaker completion identity; keep its schemas and readers intact. This sibling workflow freezes trusted preset arms before running.
- Analysis unit is one independent numeric seed. Run one assignment per `(arm, seed)`; attempts are retries of the same assignment. Use matched treatment-minus-control differences, with common random inputs where the mechanisms share draws. Different trajectories may consume randomness differently after treatment.
- The first release supports one declared primary endpoint per preset, one control and one or more levels of a single registered treatment factor, fixed observation horizons, and the deterministic fake provider. Reports compare each level with the shared control, preserve full exclusion/coverage denominators, and are conditional on matched coverage. Provisional reports withhold intervals and standardized effects. No arbitrary config patches, external providers, factorial interactions, p-value search, emergence classifier, or universal V4 qualification claim.
- Freeze the design and expected roster before execution. Use versioned sibling JSON documents in a local research directory, with strict reads and digest-bound reports. Put orchestration/filesystem composition in `research_runner`, preset and evidence mapping in `experiments`, and pure statistics in `analysis`.
- No new simulation capability, command, event, replay/runner/result schema, metric catalog entry, API route, observer pane, external dependency, or migration.

## Phase Index
1. [Phase 1: Study design and V4 presets](phase-01-study-design.md) — Tasks 1–2
2. [Phase 2: Execution and exclusion ledger](phase-02-execution-ledger.md) — Tasks 3–4
3. [Phase 3: Paired statistics and reports](phase-03-statistics-reports.md) — Tasks 5–6
4. [Phase 4: CLI and qualification](phase-04-cli-qualification.md) — Tasks 7–8

## Cross-Phase Dependencies
- Task 2 uses the registry-independent design API from Task 1; it owns live preset resolution for preparation. Retained reads do not depend on Task 2's registry.
- Tasks 3–4 need the frozen roster and exact endpoint adapters from Tasks 1–2.
- Task 5 has no code dependency on Task 1 and can use synthetic numeric inputs. Task 6 joins Task 5 results to Task 4's verified, detached ledger snapshot.
- Task 7 composes Tasks 1–6; Task 8 qualifies that entry point and records the limits.

## Tasks

### Phase 1: Study design and V4 presets
- [x] Task 1: Freeze the matched study design ([details](phase-01-study-design.md#task-1-freeze-the-matched-study-design))
- [x] Task 2: Register reusable V4 mechanism presets ([details](phase-01-study-design.md#task-2-register-reusable-v4-mechanism-presets)) (depends on 1)

### Phase 2: Execution and exclusion ledger
- [x] Task 3: Execute one finalized assignment ([details](phase-02-execution-ledger.md#task-3-execute-one-finalized-assignment)) (depends on 2)
- [x] Task 4: Persist the roster and run dispositions ([details](phase-02-execution-ledger.md#task-4-persist-the-roster-and-run-dispositions)) (depends on 3)

### Phase 3: Paired statistics and reports
- [x] Task 5: Compute seed-level comparisons ([details](phase-03-statistics-reports.md#task-5-compute-seed-level-comparisons))
- [x] Task 6: Publish the verified study report ([details](phase-03-statistics-reports.md#task-6-publish-the-verified-study-report)) (depends on 4, 5)

### Phase 4: CLI and qualification
- [x] Task 7: Expose the statistical workflow in the CLI ([details](phase-04-cli-qualification.md#task-7-expose-the-statistical-workflow-in-the-cli)) (depends on 6)
- [x] Task 8: Qualify and document the ensemble workflow ([details](phase-04-cli-qualification.md#task-8-qualify-and-document-the-ensemble-workflow)) (depends on 7)

## Commit Plan
- **Commit 1** (Tasks 1–2): `feat(experiments): define matched V4 statistical studies`
- **Commit 2** (Tasks 3–4): `feat(research): retain ensemble runs and exclusion reasons`
- **Commit 3** (Tasks 5–6): `feat(analysis): publish seed-block statistical comparisons`
- **Commit 4** (Tasks 7–8): `feat(research): expose and qualify the statistical experiment CLI`

## Definition of Done
- Operators can select a reusable V4 definition, freeze control and treatment levels, run distinct matched seeds, resume a batch, and reproduce its report from verified retained scalar evidence.
- Each report identifies the estimand, units, matched and lost pairs, confidence level, empirical distributions, selected effect size or reason for absence, and explicit exclusions.
- A real ecological two-level sweep and at least one matched multi-seed batch per other preset pass through the production entry point. Provisional and one-seed reports produce no inferential result or emergence claim.
- Existing simulation, experiment, matrix and observer contracts pass relevant regression gates. Documentation checkpoint complete; no M8 closure inferred.
