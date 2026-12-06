# Phase 3: Paired statistics and reports

Plan: [index.md](index.md)
Tasks: 5–6
Depends on: none for Task 5; Tasks 4 and 5 for Task 6

## Objective
Publish a reproducible report for every predeclared treatment level, including non-inferential and incomplete reports.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/analysis/seed_block_statistics.py` | `student_t_interval`, `StudentTInterval` | Owns the existing two-sided pointwise Student-t policy |
| `src/analysis/cultural_metric_comparison.py` | seed-block comparisons | Prior work distinguishes independent seeds from replicated cells |
| `src/experiments/matrix_metric_summary.py` | `load_matrix_metric_summary_from_store` | Existing aggregate is a separate contract; do not reinterpret its percentiles |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/statistical_experiments.py` | Create | Pure numeric comparison with no run/store dependencies |
| `src/experiments/statistical_report.py` | Create | Verified input-to-report mapping and canonical report document |
| `src/research_runner/statistical_experiment_store.py` | Modify | Verified ledger snapshot and immutable report publication |
| `tests/unit/test_statistical_experiment_statistics.py`, `tests/unit/test_statistical_experiment_report.py` | Create | Numeric and report reconciliation regressions |

## Task 5: Compute seed-level comparisons

### Intent
Expose interpretable uncertainty and distribution comparisons without pseudoreplication.

### Implementation Steps
1. In `analysis.statistical_experiments`, export `compare_paired_samples(pairs, *, confidence, standardized_effect, is_final)` over an ordered sequence of finite `(control, treatment)` scalars, exactly one per matched seed. Validate confidence against 0.90, 0.95 or 0.99. Reject boolean inputs, non-finite data and arithmetic overflow rather than serialize non-finite results.
2. Compute seed differences `treatment - control` and report the mean in native units. At `n=0`, all numeric estimates are null. At `n=1`, report raw arms and difference as `descriptive_only`; interval bounds are null with `insufficient_independent_seeds`. At `n>=2`, report sample SD descriptively, but suppress interval bounds with `study_provisional` until the full planned roster is terminal. For final `n>=2`, reuse `student_t_interval` for positive sample SD and include bounds, SE and degrees of freedom. For zero sample SD retain the mean and SD but suppress the interval as `zero_sample_variance` instead of treating a degenerate interval as evidence of certainty.
3. Report paired-support marginal ECDFs as sorted unique values with integer cumulative counts and a common denominator; retain ties. For `n>=2`, report the descriptive first Wasserstein distance using `scipy.stats.wasserstein_distance`, in native units, without a p-value. These marginals can agree even when individual pairs change. No pooling of sweep levels or across endpoints.
4. For endpoints explicitly marked `paired_dz`, publish `mean(difference)/sample_sd(difference)` only for final `n>=2` and positive SD; otherwise use `insufficient_independent_seeds`, `study_provisional`, or `zero_difference_variance` in that precedence. Count endpoints use the native mean difference alone (`not_applicable` standardized effect). Store numeric results as finite JSON numbers, canonicalizing negative zero; do not round before calculations.

### Required Interfaces and Contracts
Describe Student-t intervals as model-based, conditional on matched retained coverage and approximately normal independent seed differences (particularly important at small `n`). Researcher-selected or outcome-selected seeds do not, by themselves, justify generalization beyond the study. Sweep intervals are pointwise and correlated through the common control; no p-values, multiple-testing claims, or causal claim outside the matched configured treatment. Reporting does not implement an emergence decision even with many seeds.

### Error Handling and Logging
Pure numeric code returns typed statuses for insufficient data or variance; invalid inputs raise a stable validation error. No per-sample logging.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_statistics.py`: final `[1,2,3] → [2,4,6]` gives mean difference 2, SD 1, `df=2`, 95% bounds approximately `[-0.4841, 4.4841]`, paired `d_z=2`, and Wasserstein 2. Provisional input with those same values shows the same descriptive distributions and difference, with no interval or standardized effect. A swapped pair with identical marginals has zero distance and nonzero individual changes. Cover zero, one, constant effects, ties, invalid numeric inputs, and confidence levels.

## Task 6: Publish the verified study report

### Intent
Make every estimate auditable against its frozen roster and retained cells.

### Implementation Steps
1. In `experiments.statistical_report`, export `build_statistical_report(study, ledger_snapshot)` over the detached Task 4 DTO, without importing the CLI/store. Iterate ordered levels and sorted numeric seeds. For each contrast, join control and that level by seed; include a seed only if both dispositions are `included`. A run excluded for one level does not discard a seed from another level. List each dropped seed with both run IDs, statuses and side-specific reason codes; the present partner remains `included` in the global ledger.
2. Emit canonical `statistical-study-report-v1` with study digest, exact ledger digest, source versions, coverage and provisional/final flag, factor/level metadata, endpoint ID/unit/direction, confidence/method tags, global ordered dispositions, and ordered contrasts. For each contrast retain planned/retained/dropped seed counts, exact usable seed IDs, paired scalars and differences, ECDFs, distance, interval, effect size and their statuses; do not publish payloads. Record fixed limitations: not adjusted for multiplicity; missingness may bias retained-seed estimates; seed list and simulation configuration bound the interpretation; no emergence inference.
3. Let composition call the store's verified lock-held snapshot read, then the pure report builder, then lock-held report publication without reentering the lock. Hash a canonical document containing the study digest and ordered rows of `(run_id, effective disposition, retained cell digest or null)`. Protocol exclusions and pending rows have no persisted cell digest, but remain distinct in this input. Use this same snapshot to publish `reports/<ledger-sha256>.json` atomically with no clobber. Same bytes are idempotent; differing bytes for the same frozen design/ledger are integrity errors. Pending/interrupted rows anywhere make the report provisional and suppress inferential fields for every contrast even if one level has completed. Terminal exclusions alone do not make a report provisional. Only report artifacts may be written by reporting.

### Error Handling and Logging
Log study digest prefix, terminal/pending/excluded counts, per-contrast seed counts and report digest prefix. Fail closed on invalid ledgers or arithmetic instead of silently losing rows. No sample values or arbitrary human text in logs.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_report.py`: two treatment levels sharing a control, one level-only missing endpoint, one predeclared exclusion and one pending cell. Assert exact retained/dropped seeds and reason accounting, genuine zero, suppression for a completed contrast in a provisional study, final report after resolution (including terminal exclusions), immutable old report, stable repeated bytes, one lock acquisition and rejection of tampered inputs. A verified roster with one usable seed produces null inference.

## Phase Risks and Mitigations
- Informative attrition: publish denominators, reason codes, paired support and conditional interpretation rather than imputing or pairing unmatched seeds.
- Multiple comparisons: intervals remain pointwise and the sweep is reported in full; there is no selected “winner.”

## Phase Completion Checklist
Both tasks meet acceptance criteria, focused tests pass with coverage enabled, and only `index.md` tracks progress.
