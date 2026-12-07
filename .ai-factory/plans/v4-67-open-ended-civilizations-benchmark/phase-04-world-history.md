# Phase 4: Disease, ecology, shocks, and integrated history

Plan: [index.md](index.md)  
Tasks: 9–11  
Depends on: Task 2; Task 11 also depends on Tasks 3–10

## Objective

Exercise opt-in objective mechanics, owner learning and detached histories, and execute a long-running multi-region research composition without scripted macro outcomes.

## Current-Code Evidence

| Existing implementation | Reuse |
|---|---|
| `src/experiments/{disease_scenario,medical_beliefs_scenario,medical_beliefs_capture}.py` | Abstract objective events; separate owner beliefs and eligible cues |
| `src/experiments/{commons_governance_scenario,commons_governance_capture,overexploitation_history,disaster_scenario}.py` | World stock channels and voluntary governance; native shock composition |
| `src/experiments/{resilience_capture,collapse_recovery_capture,civilization_analytics_capture}.py` | Finalized evidence and detached classifiers |
| `src/experiments/causal_intervention_presets.py` (`prepare_causal_design`) and `src/research_runner/causal_intervention_composition.py` | Typed retained fork and endpoint proofs |
| `docs/{disease-mechanics,medical-beliefs,ecological-resources,overexploitation,commons-governance,disasters,societal-resilience,collapse-recovery,civilization-analytics}.md` | Authority, coverage, channels, and reporting semantics |

## Task 9: Implement abstract epidemic and medical-learning cases

Create `src/experiments/open_ended_benchmark_health.py`. Use the phase 2 execution contract; all data is limited to native simulator abstractions. Register controlled and autonomous cases:

| Case ID | Opportunities | Required evidence |
|---|---|---|
| `epidemic-visibility` | Status changes in the abstract native disease scenario, including one asymptomatic owner and one visible symptom | Replay verifies objective net transitions; owner projection has only valid native cues for that owner. Evaluate same-visible-input / different-hidden-state pairs for perception, prompts, owner ledgers and agent-perspective observer projection. Unknown does not mean uninfected. |
| `medical-learning` | Contrast native effective/ineffective intervention arms in matched seed blocks plus an initially inaccurate owner hypothesis grounded in available observations | Verify actual admitted actions and native outcomes separately from attributed hypothesis and revision; check actual evidence-linked learning in the controlled lane without requiring agreement or guaranteed correctness. Report native effect and uncertainty conditional on declared arms and coverage. |

Do not enable a scientific model against private infection labels; reuse owner-scoped medical learning/testimony and report scientific practice only where observed. Reread objective transitions only through authorized researcher replay/capture; report researcher-only discrepancy without exporting hidden labels to the client agent perspective or any subject.

**Tests and verification:** Add `tests/unit/test_open_ended_benchmark_health.py`; run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_health.py`. Acceptance includes hidden-state noninterference and retained wrong beliefs, successful and unsuccessful native interventions, and provenance-qualified revision evidence.

## Task 10: Implement ecology, disruption, and continuity cases

Create `src/experiments/open_ended_benchmark_environment.py` with `cases()` and extractors. Inherit phase 2's lanes/horizons unless a registered fork fixture pins its own horizon.

| Case ID | Opportunities | Required evidence |
|---|---|---|
| `renewal-overdraw` | Managed renewable stock, seasonal renewal, light-withdrawal and repeated heavy-withdrawal native arms | Replay stock/damage/drop/recovery traces with exact stock IDs; measure continued degradation and recovery by prespecified native windows. A belief alone never changes stock. |
| `commons-response` | Shared stock under competing demands, voluntary communicated governance attempt, matched no-proposal or no-rest control | Verify native pressure and actual declarations/actions; emit attempt/uptake/recovery separately. Rules neither force rest nor physically restrict access. |
| `disaster-infrastructure` | Native scheduled shock plus separate `infrastructure-removal@1` declared treatment and its native control; autonomous variant has no authored responses or fork mutation | Replay physical loss and route/service change from actual native mechanics or fingerprinted boundary receipt, not from an analytical failure flag. |
| `shock-knowledge-loss` | `archive-loss@1` or `technology-source@1` declared treatment with matched native control, plus native durable-knowledge/role capture and an unassisted variant | Replay actual object loss; distinguish records from knowledge availability and qualified institutional discontinuity; weak sampling yields an explicit coverage gap. Attribute downstream outcomes to treatment only from the same verified branch. |
| `fragmentation-recovery` | Two sites after a configured shock with continued/successor opportunities, plus no-shock retention control | Emit resilience panels and separately measured fragmentation, recovery and successor evidence. Controlled lane proves classifiers on native witnessed changes; autonomous non-collapse/non-recovery is legal. No collapse event, magic transition or scalar winner. |

**Tests and verification:** Add `tests/unit/test_open_ended_benchmark_environment.py`; run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_environment.py`. Verify no-op/control versus typed fork, objective replay, recovery vs degradation, and weak/partial histories cannot create successor evidence.

## Task 11: Run a long-horizon multi-society composition

1. Add `src/experiments/open_ended_benchmark_long_history.py`; register autonomous-only `open-ended-history` at 1,024 finalized physical ticks, seeds 11/23/37/53/71, ≥3 regions, ≥2 initially separated communities (rosters/site opportunities only), native cohort admission and cross-region routes. Require multiple admitted cohort boundaries and visible cross-region opportunity for qualification; extinction/early terminal gets an explicit coverage result, never a passing horizon. Register a diagnostic 64-tick smoke within the integration test, outside the qualified manifest.
2. Start from the generational/regions v56 fixture pattern exercised by the V4 population research workload, with actual lifecycle admissions, content-empty owner initialization, `stop_on_all_agents_terminal=false`, and pinned checkpoint cadence. Use native organization, formal rules, diplomacy, markets/exchange and science modes in addition to their owned flags; an enabled flag alone is insufficient. Probe the exact v63 combined variant with its mandatory disaster spec, ecology, environment and infrastructure prerequisites copied from the matching native donor; where an exact pairing fails, use a v60 ecological variant as the integrated environment baseline and a named v63 shock variant with the same region/founder template. `generational_run` is accepted on v55–v63, but that does not prove active capture or replay behavior. Before freezing the full roster, require the 64-tick smoke to produce cohort/route opportunity, qualifying observation sources and an independently verified active write pair. Do not present cross-run snapshots as a jointly realized trajectory; verify at least one world couples societal, economic, knowledge and physical-environment opportunities.
3. Use one stepping loop and fan out committed-boundary observers to neutral adapters for circulation, organization/rule/cooperation, science/knowledge, and stock history. `run_with_civilization_analytics_capture` and `run_with_resilience_capture` each own stepping/finalization; do not chain those whole-run wrappers. Reuse their native boundary projections or extract narrow sampler/collector seams in their owning modules, preserving default wrappers and checking old/new evidence parity; sample intermediate finalized boundaries wherever the native evidence requires, then fold to 32-boundary windows. Record provenance, separate authority lanes and replay anchor; do not feed reports to policy or stop. Require complete mechanism opportunity and observability, not detection of a named macro actor or a particular trajectory. Publish the full window ledger including no emergence, transformations, disappearances and explicit gaps. Separately attempt a 4,096-tick extension after the 1,024-tick baseline; label it diagnostic and retain terminal attribution even when truncated by time or resource bounds.
4. Log config-family IDs, capture and finalized boundary counts and safe rejection reasons. If no exact integrated config can couple the required opportunities or no seed completes a sufficiently observed horizon, hold M8 certification and record the specific missing prerequisite; do not rewrite the config codec to manufacture compatibility.

**Tests and verification:** Add `tests/integration/test_open_ended_benchmark_long_history.py`; run `uv run --frozen --python 3.12.14 pytest -m integration -q tests/integration/test_open_ended_benchmark_long_history.py` for native smoke including replay, no preseeded macro outcome, and terminal/coverage rejection. The exact full run belongs to Phase 8 qualification.

## Phase Risks and Mitigations

- Recovery and continuity require actual compatible historical evidence, even when some native report features have different window sizes. Pin cutoffs and never bridge unknown windows.
- Administering authorized benchmark fixture changes does not bypass normal physics; only an existing verified native researcher boundary operation may introduce controlled fork changes.

## Phase Completion Checklist

- Seven controlled/environment case groups and one integrated research case are registered and their planned coverage is verified.
- Named test modules pass; update `index.md`.
