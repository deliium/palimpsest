# Phase 3: Report integration and verification

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phases 1–2

## Objective

Deliver a programmatic report from ordinary scientific runs, prove the archive-to-maintenance case, and document how to distinguish evidence from projected failure.

## Current-Code Evidence

| Path | Symbols / seam | Why it matters |
|---|---|---|
| `src/experiments/collapse_recovery_capture.py` | `run_with_collapse_recovery_capture`, `_sample_boundary` | Default-off, bounded, after-finalization capture with run preservation on analysis failure. |
| `src/simulation/runner.py` | `initialize_finalized_boundary`, `run_tick`, `export_resilience_boundary`, `finish_run` | Existing supported boundary lifecycle; no new engine callback. |
| `src/analysis/collapse_recovery_report_codec.py` | `encode_collapse_recovery_report`, `decode_collapse_recovery_report` | Strict canonical, bounded detached report pattern. |
| `src/experiments/scientific_institutions_scenario.py`, `tests/unit/test_scientific_institutions_scenario.py` | `scientific_institutions_scenario`, `test_capture_orders_boundaries_and_disabled_capture_skips_exports` | The existing `institutions-combined-v56` fixture runs exactly 96 ticks. |
| `src/simulation/runner.py`, `src/simulation/engine.py` | `_assert_finalized_boundary_ready`, `set_intervention_arbiter`, action-resolution reason mapping | Terminal inspection can require `finish_run` first; generic resolution codes need exact source-state corroboration. |
| `tests/unit/test_collapse_recovery_runner.py`, `tests/architecture/test_collapse_recovery_boundaries.py` | Capture parity and import isolation | Templates for parity, injected failures, and historical pin assertions. |
| `tests/unit/test_experiment_ax.py` | Maintained public-good path | Reuse the existing completed-project maintenance setup and exact `MaintainPublicGood` material action; enable linked infrastructure for the chain fixture. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/institution_networks_capture.py` | Create | Opt-in lifecycle wrapper, bounded capture and observed comparison. |
| `src/simulation/institution_networks_evidence.py`, `src/simulation/runner.py` | Create / modify | Neutral DTO and narrow inspect-only owner evidence export; no analysis import or runner state change. |
| `src/analysis/institution_networks_report.py` | Create | Frozen report and canonical codec. |
| `tests/unit/test_institution_networks_report.py` | Create | Round trip, strict input, digest, bounded output and leakage. |
| `tests/unit/test_institution_networks_runner.py` | Create | Production-path parity and known existing run. |
| `tests/unit/institution_networks_fixture.py` | Create | Test-only controlled supply schedules using ordinary operations. |
| `tests/unit/test_institution_networks_chain.py` | Create | Chain, controls, distinct five-lane check and qualifications. |
| `tests/architecture/test_institution_networks_boundaries.py` | Create | Import, authority, compatibility and logging contracts. |
| `docs/institution-networks.md`, `README.md`, `docs/development.md` | Create / modify | Mandatory docs checkpoint via `$aif-docs`. |
| `.ai-factory/ARCHITECTURE.md`, `.ai-factory/DESCRIPTION.md`, `.ai-factory/ROADMAP.md` | Modify at completion | Record actual seam, verified scope and M8 progress; preserve M8 status. |

## Task 5: Integrate opt in institutional reports

### Intent

Make the feature callable and reproducible without touching experiment science or creating a global data store.

### Implementation Steps

1. Add `async run_with_institution_network_capture(runner, *, capture=False, baseline_end=None, seed_ids=(), study=None) -> InstitutionNetworkCaptureResult`. Default-off delegates to `runner.run()` without evidence reads. Add `SimulationRunner.export_institution_network_boundary()` returning frozen neutral `InstitutionNetworkBoundaryFacts` from `src/simulation/institution_networks_evidence.py`: call `_assert_finalized_boundary_ready(allow_terminal=True)`; project current registrations, detached organization and representation evidence and the runtime-checkpoint knowledge entry ID, teaching provenance, capability and status needed by Task 2. Exclude memories, raw checkpoints and event history. Bound rows before retaining them. Use the finalized hash/receipt check from `export_resilience_boundary`: match the preceding `FinalizedTickReceipt` at `ticks_committed` and its objective projection hash, and expose its count/revision to composition. Read only `runner.engine.last_tick_result` for commands and committed events; cross-check `RunnerAttemptStatus.FINALIZED`, attempt and batch occurrence tick, resulting tick/revision, event count, run and occurrence IDs. Only for controlled trial checkpoints, project exact custody and repository membership from `final_objective_projection().bodies` and `WorldEngine.detached_objective_facts().repositories`; retain only the needed matched facts. No full-history event export and no unrelated disaster or resilience caps.
2. For fresh supported runners initialize boundary zero and mirror `SimulationRunner.run` stop selection. Boundary `t` provides standing before occurrence tick `t`; admit that occurrence only after successful finalization to `t+1`. On ordinary terminal stop save the immutable batch reference before `finish_run` and supplement it after finish when terminal export is allowed. Use post-finish facts only for outcomes, never pre-action standing. Stale or aborted batches do not enter the prefix.
3. Enumerate whole two-window candidates after successful completion. Choose the latest usable baseline by default; a seal or newer rejected candidate marks the report `partial` with a reason. An explicit baseline must itself be usable; never substitute another. Fingerprint only evidence before its cutoff. Without seeds, do not synthesize a hypothetical. Empty supported coverage yields an empty graph; no usable baseline yields `unavailable`. For observed follow-up group losses by tick and first choose their most recent eligible baseline; include cases only if that baseline equals the selected one.
4. Return `InstitutionNetworkCaptureResult(result, status, report, reason_code)` with `disabled`, `unsupported`, `captured`, `partial` or `unavailable`. Validate exact `capture` bool before execution. Unsupported scope still executes normally. Invalid selectors, scientific abort, or irrecoverable analysis/encoding failure yield no report and preserve the runner result. Capture faults seal the last valid prefix; return `partial` only if a graph remains usable.
5. Add frozen `InstitutionNetworkReport` and strict `encode_institution_network_report` / `decode_institution_network_report` in `src/analysis/institution_networks_report.py`. Use canonical UTF-8 JSON and exact keys for `institution-network-report-v1`, closed enums, integer counts and ordered lists. Include run/config identity, policy `institution-networks.v1`, baseline descriptors with rejection reasons, selected graph/time/coverage, both systemic summaries and separate scenarios. Share the baseline/scenario digest functions between builders and codec checks. Baseline identity binds canonical graph and coverage plus run/config/policy/window; scenario identity binds baseline digest, mode, canonical seed IDs and observed tick (null for hypothetical). Preflight the essential report including any explicit hypothetical against the 2 MiB cap, returning `unavailable` / `report_budget` if it cannot fit. Append at most the earliest 16 complete observed scenarios in canonical order, stopping before an addition exceeds the cap; include eligible/emitted counts and a truncation flag with their size reserved in preflight. Return `partial` for optional truncation. Never clip individual witnesses or drop the hypothetical to fit observed cases. Decoder validates canonical bytes, digests, counts and reference integrity under the same caps. No raw actor/payload IDs or automatic persistence.

### Required Interfaces and Contracts

- Pure report/analysis imports no experiments, persistence, or API. The trusted composition is the sole live runner caller; neither `SimulationRunnerResult` nor any runner schema or replay codec changes. Report only; no new API, client, SQL migration, metric catalog entry or context-registry addition.
- Keep existing default `prepare_parallel=False` and on/off event, objective/final result, and logical tick parity. Report `partial` if a sealed prefix yields results or selected graph coverage is partial. Ordinary `channel_off` is explicit coverage and cannot turn into observed zero.

### Requirement Evidence

Architecture → V4-41 seam and versioned extension contract; Roadmap M8 → remaining composition stays detached. Verify off/on/injected failure against the same pre-existing fixture and encode/decode the result.

### Error Handling and Logging

Use INFO for start/outcome counts and DEBUG for sampled boundary counts/reason codes; WARN on seal or report failure. No per-actor details, raw exception messages, or payload-bearing errors. Preserve cancellation and ordinary simulation errors; catch defects at capture/encode boundaries, not around `run_tick`.

### Tests

`tests/unit/test_institution_networks_runner.py`: reuse the existing 96-tick `institutions-combined-v56` setup and same config/seed for off/on. Assert baseline ends 64/96, selected end 96, equal scientific projections/event hashes and no fabricated cross-org edge from same-candidate science receipts. Cover terminal batch inclusion, caps/faults before and after the first usable baseline, unusable newest vs explicit selection, scientific abort, disabled capture skipping narrow export and opt-in excluding full-history export (patch the slotted engine class, not its instance). `tests/unit/test_institution_networks_report.py`: strict round trip, altered digests/order, size, optional scenario fitting, essential oversize, forged references/counts, injected encoding failure, raw-input exclusion, and no change to baseline bytes from follow-up.

### Acceptance Criteria

Feature is callable through one opt-in wrapper; capture faults and scenario selection do not change the underlying run. A standalone valid report deterministically reconstructs the network and cascade evidence.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_{runner,report}.py -q` passes.

## Task 6: Verify chain and document research semantics

### Intent

Demonstrate the requested chain and alternate-provider behavior without assuming that transfer receipts alone prove dependence.

### Implementation Steps

1. In `tests/unit/institution_networks_fixture.py`, attach a fixture-local `maybe_replace(tick, agent_id, proposed_command)` adapter through `SimulationRunner.set_intervention_arbiter`. Return scheduled existing commands and fixed `Wait` outside the schedule so cognition drift cannot change effective commands. Run four contemporaneously evidenced candidates through normal admission with archive deposit/retrieval, exact new learner acquisition and later recipe use, and exact material transfer followed by accepted `MaintainPublicGood` and linked `InfrastructureRepaired`. Pair each necessary slot with a run replacing one supply act with `Wait`; verify actual resolutions and exact Phase 1 state checks. Verify each bundle output depends on its input or label a declared study workflow assumption explicitly. In particular, a teaching action that succeeds in both record arms does not prove the record gated delivery; it may propagate only in an explicit workflow scenario. Prove the grounded chain through capture and the three conditional waves under disclosed bundle assumptions. Never assert an objective failure for an operation the engine completed.
2. Exercise role and service lanes with exact committed use and two independently qualified endpoints in evidence tests. At the graph level include a synthetic all-lanes test that does not rely on every lane having an objective denial type. Prove that archiving without retrieval, teaching without acquisition/use, a role claim without implementation, and a benefit without a uniquely attributable provider cannot act as cascade edges. Verify one study without alternatives, an explicit viable alternative preventing the same first wave, and an open inventory returning unresolved exposure. Assert `archive → teaching → skilled production → maintenance` wave witnesses as conditional lost capability, not as historical institutional death.
3. Add architecture tests mirroring `tests/architecture/test_collapse_recovery_boundaries.py`: forbid feature `analysis`/`experiments` imports from `world`, `agents`, `memory`, `simulation`, `observer`, and `api`. Permit the neutral DTO in `simulation` only behind the opt-in export. Preserve runner/result writes, closed commands, metric/context counts, replay pins, API/protocol, and DB schema. Include V1/V2 regression and current scientific institution, supply-chain/economic cascade, and collapse focused tests.
4. At the docs checkpoint, add exact programmatic example using the report wrapper and codec, clarify edge direction and all five lanes, distinguish used/required/unresolved/observed versus projected outcomes, document study eligibility, limits, timing, and what happens after provider interruption. Update the README docs index and `docs/development.md` with focused commands. Record V4-42 as delivered under M8 only after verification, with no new registry entry and no assertion of historical causality or capacity.

### Required Interfaces and Contracts

- Controlled schedules and inventories remain test/trusted research composition data; they do not become a new scenario/config field, autonomous policy, or automatic experiment catalog entry.
- Verification receipts label env-gated checks `unexecuted` if not run; do not turn tests of a modeled cascade into a general certification claim.

### Requirement Evidence

Original Request → archive-to-maintenance example, five dependency channels, and systemic failure; architecture → Feature off-path compatibility; `docs/scientific-institutions.md` → grounded carrier/participant joins for representative fixture regression.

### Error Handling and Logging

Fixtures fail with the missing lane, stage, or mismatched receipt code; no fixture fallbacks that inject prequalified edges into the production-path assertion. Retain Task 5 logging policy.

### Tests

Use `tests/unit/test_institution_networks_chain.py` and the architecture file above. Keep no-op parity and assert each unsupported alternative remains explicitly unresolved. Check canonical bytes in a second same-seed run.

### Acceptance Criteria

The four-node chain has qualified cross-organization evidence, three conditional waves under closed requirements, and a reproducible surviving-backup control. Regression gates stay green and the report can be interpreted from the docs.

### Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_*.py tests/architecture/test_institution_networks_boundaries.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_alembic_head_pin.py tests/unit/test_scientific_institutions_{scenario,completed_run}.py tests/unit/test_economic_cascades_determinism.py tests/unit/test_collapse_recovery_runner.py -q`
- `uv run --frozen --python 3.12.14 ruff check src tests`
- `uv run --frozen --python 3.12.14 mypy src tests`
- `uv run --frozen --python 3.12.14 lint-imports`
- `uv run --frozen --python 3.12.14 pytest` (full default unit/architecture lane; keep coverage enabled when using the project's coverage invocation).

## Phase Risks and Mitigations

- Capture orchestration can drift from normal execution: assert result and event parity with forced capture/encode faults and terminal stops.
- A workshop fixture can accidentally script analytical output: script ordinary candidate acts and supply changes only; normalize their committed evidence through the production projection.

## Phase Completion Checklist

- Both task acceptance criteria and verification commands pass.
- Complete the documentation checkpoint and record gate outcomes.
- Record completion only in `index.md`.
