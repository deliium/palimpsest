# Statistical Experiments (V4-64)

V4-64 adds a detached ensemble-research workflow over existing V4 mechanisms. A
study freezes one trusted control and one or more ordered levels of a single
registered treatment factor, runs the same numeric seeds in every arm, and
publishes a digest-bound report. It does **not** infer emergence, capacity, or a
universal V4 qualification from one run or from a significant-looking interval.

## Trust boundary

`experiments` owns the frozen design, presets, native fixture adapters, and
report mapping. `analysis.statistical_experiments` owns pure paired statistics
and imports no runner, store, registry, API, persistence, or client. The
`research_runner` sibling CLI composes filesystem storage and execution but never
starts HTTP. Simulation, cognition, API, observer, and persistence do not import
the statistical modules.

The workflow adds no simulation capability flag, command, event, replay/runner/
result schema, metric-catalog entry, API route, observer pane, external
dependency, or SQL migration.

## Reusable presets

`palimpsest-matrix statistical presets` prints the fixed registry. Each preset
declares one factor, a control value, registered levels, a fixed horizon, and one
scalar primary endpoint.

| Preset | Fixture | Factor | Control → levels | Horizon | Endpoint (unit) | Effect size |
|---|---|---|---|---|---|---|
| `science-trial-budget@1` | `scientific_models_scenario:models-production` | `bounded_experimentation.max_trials_per_tick` | `1` → `2`, `3`, `4` | 96 | `resolved_trial_count` (`events`) | native only |
| `market-exchange@1` | `market_institution_scenario:ay-physics-only` | `v4_capability_flags.markets_credit` | `off` → `on` | 96 | `completed_exchange_count` (`events`) | native only |
| `commons-stock@1` | `commons_governance_scenario:shared-pool` | `commons_governance` | `off` → `on` | 64 | `mean_end_stock_over_baseline` (`ratio`) | paired `d_z` |
| `ecology-withdrawal-allowance@1` | `commons_governance_scenario:shared-pool-off` | `ecological_resources.nodes.withdrawal_allowance_tenths` for `res-water` | `0` → `10`, `20` | 64 | `mean_end_stock_over_baseline` (`ratio`) | paired `d_z` |

The science preset measures realized intentional trial events, not forecast
accuracy. The market preset measures observed completed exchanges, not market or
institution emergence. The commons and ecology presets retain only complete
objective stock coverage and make no governance-consensus claim. Real arms with
zero activity or a constant effect are valid observations.

## Study specification

`statistical-study-spec-v1` is strict JSON with exactly these keys:

```json
{
  "schema": "statistical-study-spec-v1",
  "preset_id": "ecology-withdrawal-allowance@1",
  "seeds": [23, 47, 89, 101, 113, 131, 149, 167, 181, 193, 211, 229],
  "levels": ["10", "20"],
  "confidence": 0.95,
  "exclusions": []
}
```

- `seeds`: 1–64 unique integers in `[0, 2**32-1]`; stored and hashed in sorted
  numeric order.
- `levels`: 1–4 unique registered level IDs in the requested report order.
- `confidence`: one of `0.90`, `0.95`, `0.99`.
- `exclusions`: at most one predeclared row per `(arm_id, seed)`.

The single-seed mode is diagnostic. Examples use at least twelve seeds for a
meaningful repeated-seed example, but this workflow makes no power guarantee.

### Protocol exclusions

Predeclare a planned omission instead of silently dropping a cell:

```json
{
  "arm_id": "treatment-20",
  "seed": 47,
  "reason_code": "protocol_exclusion",
  "reason_detail": "Seed 47 predeclared out of scope for this protocol."
}
```

`reason_detail` is required, 1–240 plain-text characters, and appears only in the
report. A changed protocol must start a new study; terminal cells and manifests
are immutable. A missing, partial, or corrupted study is an operational failure,
not a scientific exclusion.

## CLI

```bash
# Discover reusable definitions
uv run palimpsest-matrix statistical presets

# Freeze and run a new study
uv run palimpsest-matrix statistical run \
  --spec ecology.json --root ./research/ecology --code-revision "$PALIMPSEST_CODE_REVISION"

# Verify the retained ledger without constructing a world
uv run palimpsest-matrix statistical status --root ./research/ecology

# Re-freeze provenance against live code and continue pending/interrupted work
uv run palimpsest-matrix statistical resume \
  --root ./research/ecology --code-revision "$PALIMPSEST_CODE_REVISION"

# Validate retained evidence and publish the canonical report
uv run palimpsest-matrix statistical report \
  --root ./research/ecology --code-revision "$PALIMPSEST_CODE_REVISION"
```

Use a declared clean revision of 7–64 lowercase hex characters, either through
`--code-revision` or `PALIMPSEST_CODE_REVISION`. The revision is operator-declared.
`report` re-resolves live Python/NumPy/SciPy and declared-revision provenance and
refuses to publish when they differ from the frozen manifest. Stdout is bounded
machine-readable JSON. Exit codes are `0` for success (including reasoned exclusions
and provisional reports), `2` for invalid input, a busy root, provenance, or
integrity failure, `1` for operational failures that leave work resumable, and
`130` for interruption.

A reduced smoke study is the same spec with `"seeds": [23, 47]`.

### Storage layout

```text
<root>/
  manifest.json                 # statistical-study-manifest-v1, immutable
  cells/<stat-run-id>.json      # statistical-study-cell-v1, one disposition
  reports/<ledger-sha256>.json  # statistical-study-report-v1, immutable
  .lock                         # POSIX flock; never unlinked
```

One non-blocking lock covers a whole public operation. Publication uses a
same-directory scratch file, `fsync`, atomic rename, and directory `fsync`.
Manifest, terminal cells, and reports are never overwritten. A stale scratch file
is ignored by readers and cleared by the next writer. A `running` row left by a
lost process is reported as `interrupted`; `resume` retries it from tick zero under
the same stable run identity and increments its attempt count.

## Methods

The analysis unit is one independent numeric seed. Each cell is one
`(arm, seed)` assignment; retries are attempts of the same cell, not additional
samples. A contrast joins the shared control and one treatment level by seed and
retains only seeds where both cells are `included`.

- **Estimand:** paired `treatment - control` mean in native endpoint units.
- **Interval:** two-sided pointwise Student-t interval over independent seed
  differences when the report is final, `n >= 2`, and the difference sample SD is
  positive. The method is model-based and conditional on matched retained
  coverage and approximately normal independent differences.
- **Provisional suppression:** any `pending` or `interrupted` row anywhere in the
  study suppresses intervals and standardized effects for every contrast, even a
  contrast whose own cells are complete. Terminal exclusions alone do not make a
  report provisional.
- **Descriptive-only:** `n = 1` reports raw arms and their difference with no
  interval or standardized effect. `n = 0` reports null numeric estimates.
- **Distributions:** each contrast publishes paired-support marginal ECDFs as
  sorted unique values with cumulative counts and a common denominator, plus the
  descriptive first Wasserstein distance in native units. Marginals can agree even
  when individual pairs change. No p-value is attached to the distance.
- **Standardized effect:** endpoints marked `paired_dz` publish
  `mean(difference) / sample_sd(difference)` only for a final `n >= 2` with
  positive SD. Count endpoints use `not_applicable`. Zero difference variance
  reports `zero_difference_variance`; it never masquerades as certainty.
- **Coverage:** every report retains planned, retained, and dropped seed counts,
  exact usable seed IDs, and each dropped seed with both run IDs, states, and
  side-specific reason codes. Missing assignments are not imputed or paired
  across seeds.
- **Multiplicity:** sweep intervals are pointwise and correlated through the
  common control. There is no selected winner, p-value search, or
  multiple-testing adjustment.
- **Emergence:** no report contains an emergence classifier or decision. A valid
  observation, an interval excluding zero, or many seeds do not establish
  emergence.

Fixed limitations are embedded in every report: pointwise multiplicity, possible
bias from missing assignments, interpretation bounded by the declared seed list
and matched configuration, and no emergence/capacity/universal-qualification claim.

## Reports

`statistical-study-report-v1` contains the study digest, exact ledger digest,
source package/revision/interpreter/NumPy/SciPy versions, preset and factor
metadata, endpoint identity/unit/direction, confidence and method tags, global
ordered dispositions, ordered contrasts, coverage denominators, and fixed
limitations. Report paths are keyed by the ledger digest, so a new terminal state
produces a new immutable report while older reports remain readable.

## Verification

```bash
uv run pytest -q tests/unit/test_statistical_experiment_*.py \
  tests/architecture/test_statistical_experiment_boundaries.py
uv run pytest -m integration -q tests/integration/test_statistical_experiments.py
uv run pytest -q tests/unit/test_experiment_matrix_runner.py \
  tests/unit/test_experiment_matrix_resume.py \
  tests/unit/test_matrix_metric_summary.py \
  tests/unit/test_compatibility_matrix.py \
  tests/unit/test_v1_regression_gate.py
uv run lint-imports
uv run ruff check src/experiments/statistical_*.py \
  src/analysis/statistical_experiments.py \
  src/research_runner/statistical_experiment_*.py
uv run mypy src
```

The integration qualification exercises the ecological two-level sweep with
three seeds, science and market true-zero outcomes, commons stock coverage,
protocol exclusion, single-seed descriptive suppression, resume with zero
dispatches, and a deterministic twin with byte-identical manifest, cells, and
report.

## See also

- [Experiments framework](experiments.md)
- [Analysis metrics](analysis-metrics.md)
- [Cultural evolution metrics](cultural-evolution-metrics.md)
- [Historical contingency](historical-contingency.md)
- [Development and verification](development.md)
