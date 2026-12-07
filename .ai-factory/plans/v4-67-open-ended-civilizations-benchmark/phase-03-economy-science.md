# Phase 3: Economy and scientific practice

Plan: [index.md](index.md)  
Tasks: 7–8  
Depends on: Task 2

## Objective

Exercise commerce and scientific practice using native action receipts, fallible owner claims and detached reports.

## Current-Code Evidence

`src/experiments/{trade_network,supply_chain,market_institution,emergent_prices,credit_relationship,accounting_ledger,economic_inequality,economic_cascades}_scenario.py` supplies native feature fixtures. `src/experiments/{trade_networks,supply_chain,market_institutions,emergent_prices,accounting_ledgers,economic_cascades}_completed_run.py` supplies capture seams. `docs/{scientific-hypotheses,scientific-replication,scientific-models,competing-theories,measurement-instruments,science-diffusion,scientific-institutions,statistical-experiments}.md` defines science evidence, and `src/experiments/science_diffusion_{scenario,capture}.py` implements transmission fixtures/capture. See the native scenarios referenced by `src/experiments/statistical_presets.py` for accepted configs.

## Shared execution contract

Use phase 2's capture, preregistration, logging, horizon and positive/negative receipt rules. Case = independent native config unless the exact compatible combination is validated by the normal config codec; preserve independent evidence if a grouped case needs multiple subcells. Use fixed 32-boundary windows for persistence and cascade traces, closed metric definitions and eligible exposure denominators. Counts only use committed, de-duplicated events or owner evidence with the specified qualification.

## Task 7: Implement economic cases and residual controls

Create `src/experiments/open_ended_benchmark_economy.py`, with `cases()` and extractors.

| Case ID | Reproducible opportunities | Required evidence |
|---|---|---|
| `trade-supply` | Producer → intermediary → consumer at three connected sites with repeat exchanges over three windows | Verify both exact transfer legs and persistence in at least two adjacent windows, inventory changes and supply dependence. One isolated exchange is not a route, stored stock alone is not supply. |
| `market-price` | Repeated patterned meetings with diverse offer terms, plus an equivalent non-market barter path | Report market-like gatherings and separately attributed differing reservations/price expectations; actual transfer counts are separate. A single gathering qualifies neither a market nor a universal price; allow valid exchange absent money or a market designation. |
| `credit-accounting` | Staggered commitments, ordinary repayment and one missed due window, with balancing and inaccurate marked entries | Preserve distinctions among promises, executed transfer, reported default and accounting record; no engine collection, minted balance or truth inferred from a written entry. |
| `distribution-mobility` | Heterogeneous access across two generational cohorts with fixed opportunity schedule | Verify distribution from the declared objective/owner channels separately and mobility from eligible qualified cohort links; record cohort sizes, missing pairs and ties; no automatic inheritance or spurious mobility from changed rank denominators. |
| `economic-cascade` | Controlled witnessed supply interruption; preregistered `route-closure@1` declared treatment with its native matched control, and a separate autonomous open-route variant | Verify the native route endpoint and actual transport/supply evidence separately. Report a downstream cascade only when the same verified suffix provides eligible dependency evidence; otherwise retain route closure as the causal endpoint and test cascades with the existing `economic_cascades_scenario.py` native evidence. Preserve observed-vs-hypothetical coverage; never join separate runs to attribute effects. |

**Tests and verification:** Create `tests/unit/test_open_ended_benchmark_economy.py`; pin receipts, two-window qualification, market-off parity of physical admission, paired link eligibility, and invalid missing-evidence zero. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_economy.py`.

## Task 8: Implement science cases and independent evidence checks

Create `src/experiments/open_ended_benchmark_science.py`, with `cases()` and extractors.

| Case ID | Reproducible opportunities | Required evidence |
|---|---|---|
| `hypothesis-experiment` | Repeated controlled resource/season contexts plus free observed variations; a founder proposes and selects an ordinary local trial | Hypothesis/source, committed trial and eligible observed outcome with timing/provenance; trial availability is not proof of a correct result. |
| `replication-measurement` | Two independent local trials using known valid comparison conditions and calibrated vs damaged instruments; a shared-source retelling control | Distinct design roots, conditions, observations and conflicting result retention; quantify measurement error against detached physical reference without providing ground truth to owners. |
| `theory-prediction` | Alternating environmental contexts with competing explanations and preregistered same-case forecasts | Freeze original predictions before targets, compare on their shared eligible denominator, retain wrong and unresolved predictions; support popularity is not predictive accuracy. |
| `knowledge-institution` | Teach and preserve evidence via repeated routines across 2 sites and cohort turnover (use adjacent supported generations, not seeded institution labels) | Independent transmission and recurrence evidence of practice and qualifying analytical patterns; missed uptake remains visible and no intentional institutional actor exists. |

**Tests and verification:** Create `tests/unit/test_open_ended_benchmark_science.py`; assert independent vs shared roots, error extent, prior forecast, actual misses, and routine provenance coverage. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_science.py`.

## Phase Risks and Mitigations

- Comparing denominators with missing trials or unplaced evidence can invent effects. Publish eligibility and excluded counts with every dependent value.
- Authored incorrect testimony, a damaged instrument, or a wrong forecast is an experimental control; capture first and classify after finalization.

## Phase Completion Checklist

- Nine case groups pass controlled receipt and negative checks; both test modules pass and `index.md` reflects verification.
