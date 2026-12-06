# Phase 1: Study design and V4 presets

Plan: [index.md](index.md)
Tasks: 1–2
Depends on: none

## Objective
Freeze an auditable assignment roster and declare precisely which V4 mechanism each study varies.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/models.py` | `ExperimentDefinition`, `ExperimentCondition`, `ExperimentSeedMatrix` | Shared layout fallback permits resource variation, and seed uniqueness needs an additional gate |
| `src/experiments/coordinator.py` | `materialize_assignments`, `ExperimentAssignment` | Existing seed expansion and run contract |
| `src/experiments/matrix_expand.py` | `expand_matrix`, `_resolve_base` | Existing matrix compiles one base; it does not materialize this trusted V4 registry |
| `src/simulation/runner_serialization.py` | `runner_config_fingerprint`, `scenario_fingerprint` | Existing config provenance |
| `src/experiments/scientific_models_scenario.py`, `src/experiments/market_institution_scenario.py`, `src/experiments/commons_governance_scenario.py` | Public scenario builders | Existing scoped mechanism fixtures |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/statistical_design.py` | Create | Frozen study, roster, design codec, exact matching checks |
| `src/experiments/statistical_presets.py` | Create | Trusted registry with native builders, level transforms and endpoint descriptors |
| `tests/unit/test_statistical_experiment_design.py`, `tests/unit/test_statistical_experiment_presets.py` | Create | Validation, config parity, real-fixture expansion and fingerprint checks |

## Task 1: Freeze the matched study design

### Intent
Predeclare comparisons and exclusions, and prevent nominally paired but materially different run setups.

### Implementation Steps
1. Define `StatisticalStudySpec`, `EndpointSpec`, `FrozenStudy` (retained manifest only), `PreparedStudy` (manifest and in-process assignments), and `freeze_study(spec, provenance, resolved_design)` in `experiments.statistical_design`, with explicit exports. `resolved_design` carries a trusted descriptor and already built configs; Task 2 owns live preset lookup and sends validated levels/configs to this function. Task 1 must work with synthetic resolved designs and imports no live registry or runner. The input JSON `statistical-study-spec-v1` requires `schema`, `preset_id`, `seeds`, `levels`, `confidence`, `exclusions`. There are no imported callables or raw configs in input. `seeds` contains 1–64 unique integers in `[0, 2**32-1]`, sorted numerically before hashing. `levels` contains 1–4 unique string treatment level IDs, retained in listed order. Arm IDs are `control` and `treatment-<level>`; `exclusions` contains at most one row per `(arm_id, seed)` in the expanded roster with closed `reason_code=protocol_exclusion` and required 1–240-character plain-text `reason_detail` (no control characters); order by roster. Confidence is one of 0.90/0.95/0.99. The single-seed mode is diagnostic; docs use at least twelve seeds for an example and make no power claim.
2. Validate all supplied arms against the control using native `SimulationRunnerConfig` fields before materializing assignments. Require full `scenario` equality (including stock, assets and placement), identical agents/owner initialization, seed, stochastic identity, provider, stop policy, and all other fields after restoring exactly the named treatment field and allowed schema retag with the trusted descriptor's normalization; require the declared factor value to match and differ from control. For governance the only allowed override is `commons_governance` and v61→v62; for market, science and ecology restore only the nested field named in Task 2. Require fixed `RunnerStopPolicy` with runtime-terminal and injected stops disabled, derivation-v3 with a stable preset-specific stochastic identity, fake provider, no durable persistence, no injected arbiter, and no generational recipe. Keep bootstrap scenario fingerprint and full per-seed config fingerprints; do not use run IDs as stochastic salt.
3. Materialize ordered conditions × seeds using `materialize_assignments` with exactly one replicate. Compute study digest from canonical normalized spec, preset/endpoint revision and descriptors, declared factor values, fixed horizon, stochastic identity, scenario fingerprints and every expected `(arm ID, seed, config fingerprint)` plus execution provenance. Then replace assignment run IDs with `stat-` plus the first 48 hex digits of SHA-256 over canonical `(study digest, arm ID, seed)` and assert uniqueness. Freeze `statistical-study-manifest-v1` with that input, study digest and complete roster. The report path can reconstruct roster identity from manifest bytes without invoking the live preset; execution re-freezes against live code and compares byte-for-byte.
4. Serialize UTF-8 canonical JSON with sorted object keys, compact separators, `allow_nan=False` and one final LF. Reject duplicate/unknown keys, wrong types/states, non-finite values, files over 512 KiB at the spec boundary, and manifest/hash/roster inconsistency. On retained reads validate the closed manifest schema and recompute study digest, expected arm × seed roster, masks, and run IDs. Store no arbitrary provider configuration or private evidence.

### Required Interfaces and Contracts
Each roster row identifies level/role, seed, run ID, expected config digest and optional frozen exclusion. `EndpointSpec` freezes endpoint ID, unit, endpoint revision, effect direction `treatment_minus_control`, and `native_only` or `paired_dz`. Package/revision and interpreter/library identity come from Task 4. One run is not one positive finding; repeated runs of the same numeric seed cannot inflate `n`.

### Error Handling and Logging
Fail before running or writing if the spec, preset level, normalized match or roster is invalid. Return closed error codes; log only preset ID, counts, study hash prefix and failed field identifier.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_design.py`: check canonical round trip; seed permutation stability; rejected duplicate seed, unknown keys, invalid exclusion, repeated levels, unregistered level, empty and oversized input; reject altered resource, agent initialization, horizon or stochastic identity even when legacy `ExperimentDefinition` accepts the pair. Verify disjoint run IDs across studies and roster stability within a study.

## Task 2: Register reusable V4 mechanism presets

### Intent
Ship bounded definitions across science, economy and ecology that can report genuine null observations.

### Implementation Steps
1. Export a fixed ordered `get_statistical_preset` / `list_statistical_presets` registry and `prepare_statistical_study(spec, provenance)` to resolve the preset, validate its requested levels, build the selected configs, and call Task 1's `freeze_study`. Every entry names the native fixture, control value, allowed treatment levels, horizon, scalar source and scope of interpretation. Build every arm from the same fixture under the fixed template seed `0` before expanding the actual seed list; use the same explicit preset-specific stochastic identity and fixed stop policy in every arm. Use these exact definitions:

   | Preset and fixture | Control and treatment | Endpoint |
   |---|---|---|
   | `science-trial-budget@1`: `scientific_models_scenario` `models-production` from `build_reference_scenario(max_ticks=96).config`; set each shared agent's `cognition.production_catalog=example_production_catalog()` as in `tests/integration/test_scientific_models_runner.py`; use no reference arbiter | 96 ticks; `bounded_experimentation.max_trials_per_tick=1` vs levels `2`, `3`, `4` (native range `[1,4]`); no other change | `resolved_trial_count`, committed `ExperimentResolved` events in the window; `events`, `native_only`. Measures realized trials under a configured budget, not forecast accuracy or science emergence. |
   | `market-exchange@1`: `market_institution_scenario` on the four-agent `ay-physics-only` config from `regional_migration_scenario(max_ticks=96)`; sort the common base's `agents` by `agent_id.value` before building both arms; use no migration arbiter | 96 ticks; `v4_capability_flags.markets_credit=False` vs `on=True`; exchange/valuation settings stay on in both arms | `completed_exchange_count`, committed `ExchangeCompleted` events; `events`, `native_only`. Observed volume is not institution emergence. |
   | `commons-stock@1`: `commons_governance_scenario` on `build_reference_scenario().config`, selecting native shared-pool off/on | 64 ticks; `commons_governance=None` vs level `on` using the native spec for the shared stock; v61/v62 only; no two-pool layout or scripted behavior | `mean_end_stock_over_baseline` for `SHARED_POOL_STOCK_ID` (`res-water`), fixed horizon mean, `ratio`, `paired_dz`. Retain only complete objective stock coverage; no governance consensus claim. |
   | `ecology-withdrawal-allowance@1`: reuse only the commons native `shared-pool-off` v61 fixture; set stochastic identity to `ecology-withdrawal-allowance-v1` | 64 ticks; the one `ecological_resources.nodes` entry for `res-water` has `withdrawal_allowance_tenths=0` vs levels `"10"`, `"20"`; governance stays off and initial stock, capacity and regen stay identical | Reuse the same `mean_end_stock_over_baseline` endpoint and capture adapter. Measures realized stock under different pressure allowances, not governance effectiveness. |

2. Preserve native control/treatment config creation; provide narrow deterministic projections to restore the factor for Task 1 validation. Bind named endpoint selectors in Task 3 by endpoint ID; do not use registry names as evidence of availability. UI-facing labels and docs explain that real arms with no activity or realized effect are valid.

### Required Interfaces and Contracts
No fixtures from `tests/` in production code. Each level is accepted only for its own preset. ABI and experiment catalog do not change; reuse the native config, not its unrelated sibling arms or its scripted research protocol.

Planning preflight at seed 23: the science control and level 4 and the sorted market pair reached 96 ticks with zero qualifying events; both commons arms reached 64 ticks with complete stock evidence. The unsorted regional roster caused `market_institution_ledgers: invalid_order` in the market treatment, which is why both preset arms use the same sorted base. The science cap may never bind for a given fixture; it does not change ordinary one-command admission. A separate native preflight of ecological allowance levels 0/10/20 for seeds 23/47/89 reached 64 covered stock ticks in every cell and returned nonconstant stock measurements; use it as the primary sweep qualification. These preflights establish fixture and endpoint behavior, not a scientific finding.

### Error Handling and Logging
Unknown preset/level or invalid fixture fails design before executions; log only preset ID, level ID and safe reason code.

### Tests, Acceptance and Verification
`uv run pytest -q tests/unit/test_statistical_experiment_presets.py`: materialize all native presets with two seeds, verify exact normalized matching, enabled channels and resource equality. Ecological levels `10` and `20` and science levels `2` and `4` each produce six assignments ordered by arm then seed; market and commons each produce four. Assert the same arm/seed retains its config fingerprint when unrelated seeds or treatment levels are added. Test unsupported levels and verify the source V4 fixture definitions remain unchanged. Real execution is qualified in Task 8.

## Phase Risks and Mitigations
- Legacy comparison admits resource drift; normalized full config comparison rejects it before a run starts.
- A registered knob may be inactive on some seeds; measure realized native observations and retain true zeros.

## Phase Completion Checklist
Both tasks meet acceptance criteria, focused tests pass with coverage enabled, and only `index.md` tracks progress.
