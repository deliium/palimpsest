# Phase 3: Opt-in report

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phase 1 / Task 2 and Phase 2 / Tasks 3–4

## Objective

Expose a trusted opt-in programmatic report with verified ordinary-run parity, exact provenance, and documented interpretation.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/experiments/organization_politics_capture.py` | `_run_and_collect`, `run_with_organization_politics_capture` | Closest collect/seal/report composition pattern. |
| `src/simulation/runner.py` | `run`, `run_tick`, `finish_run`, `initialize_finalized_boundary` | Authority and stop behavior remain in the ordinary runner. |
| `src/simulation/runner_models.py` | `is_failure_stop_reason`, `RunnerStopReasonCode.CANCELLED` | Allowed boundary cancellation returns a native stop result and is not classified as fatal by the runner. |
| `src/experiments/reference_scenario.py` | `build_reference_scenario` | Representative shipped input for replay/off-path parity. |
| `src/memory/belief_formation.py` | `DEFAULT_BELIEF_FORMATION_POLICY`, `evaluate_communicated_testimony`, `merge_revision` | Default activation needs confidence at least 0.4 and at least two support observations; exact support credit can be small under default trust. |
| `tests/unit/test_organization_politics_end_to_end.py` | Runner construction and scheduled arbiter fixtures | Controlled mechanism tests can submit normally admitted commands without changing production cognition. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/ideology_like_systems_capture.py` | Create | Opt-in collection, bounded immutable evidence, completed-run report assembly. |
| `tests/unit/test_ideology_like_systems_capture.py` | Create | Lifecycle, parity, caps, cancellation and failure isolation. |
| `tests/unit/test_ideology_like_systems_runner.py` | Create | Real runner reference and positive native-evidence mechanism tests. |
| `tests/architecture/test_ideology_like_systems_boundaries.py` | Create | Code/report dependencies and no behavior feedback. |
| `docs/ideology-like-systems.md`, `docs/development.md`, `README.md` | Create / modify | Usage, methods and verification links via docs checkpoint. |

## Task 5: Compose bounded analysis after ordinary execution

### Intent

Make the analysis usable through an actual research entry point, with no default capture and no effect on run success or state.

### Implementation Steps

1. Add `async run_with_ideology_like_systems_capture(runner: SimulationRunner, *, capture: bool = False, codebook: BeliefThemeCodebook | None = None) -> IdeologyLikeSystemsCaptureResult` to the public `experiments.ideology_like_systems_capture` submodule. Use a frozen result with native `SimulationRunnerResult`, status, optional safe reason code and optional typed report (no sealed input exposed). Validate `capture` as an exact bool. `capture=False` delegates once to `runner.run()` without validating the unused codebook. For `True`, require a valid codebook before science starts; capture supports horizon 32–512, `runner.ticks_committed == runner.engine.tick.value == 0` and `runner.engine.history_length == 0`. Unsupported horizons or nonfresh runners delegate to the ordinary path and return `unsupported`; existing runner precondition errors propagate.
2. For supported runs, initialize at boundary zero, then use the same attempt/stop mapping and `finish_run()` sequence as `SimulationRunner.run()`. Inspect boundary zero, each successful nonterminal boundary, and the successful terminal boundary after `finish_run()`. Keep initialization, ticks, and finish outside capture error handling; initialize using the existing runner helper and verify its zero-boundary publication remains idempotent when another capture sink is enabled. Never run an additional tick to create an uptake witness or read full event, fork or memory history.
3. Atomically admit each boundary after identity, consecutive tick, and quota checks. Retain at most 32,768 delivery rows, 131,072 total atomic rows (one per roster/portfolio/delivery/activation/support row, including one per matched delivery atom) and 16 MiB of canonical UTF-8 evidence across the run. Apply the byte bound by charging a streaming canonical JSON encoding of each candidate boundary using the closed DTO fields, including refs and counts; do not retain serialization bytes. Exceeding the first cap or an exporter error freezes the prefix before that boundary. Continue science to completion with no more export calls. Owner/history coverage failures tracked inside a retained boundary do not break the contiguous prefix.
4. After finish, return `unavailable` without a report when the attempt aborted, the native stop is fatal (`is_failure_stop_reason`), or the native stop is `CANCELLED` (`run_cancelled`). This last case preserves the native result; an actual raised `CancelledError` propagates. Otherwise build from sealed inputs in `experiments` only. Return `unavailable` if zero 32-tick windows can be analyzed (e.g. no baseline, short run, cap before first window, or all ending portfolios unobservable in every retained window); preserve the cause with a safe reason. A known-empty complete window is usable and yields `available` under complete coverage. If at least one window is usable, return `partial` when a cap or unavailable source data removes evidence; preserve coverage of the analyzed prefix, distinct from the captured prefix. Ordinary zero denominators, uncoded claims and run-end censoring in an otherwise complete run are not capture failures. Builder validation or construction failure yields `report_error`. Uncaught scientific exceptions propagate.
5. Add sparse metadata-only DEBUG records at capture start, seal and completion (run ID, phase, counts, boundaries, reason code), a safe warning for unexpected report failure, no per-belief logs. Use no exception text or tracebacks for capture/report errors. Keep analysis imports in `experiments`; don't add API, persistence, CLI, dashboard, metrics-catalog registration, or release changes.

### Required Interfaces and Contracts

- `status in {"available", "partial"}` exactly when `report` is present. The report identifies captured prefix and actual run length separately; distinguish unavailable owners, uncoded claims, unresolved uptake, and run-end censoring.
- Use native `RunnerAttemptStatus`, `RunnerStopReasonCode`, `is_failure_stop_reason`. No changes to `runner.run()`, factory selection, admission, hashes, pending finalization, schema versions or capability flags.

### Requirement Evidence

- M8 requires detached composition. The original request requires measurement without behavior authority; the wrapper only inspects finalized state and assembles results outside execution.

### Error Handling and Logging

- Invalid caller arguments raise before execution. Only bounded capture/analysis failures are isolated; preserve the original scientific stop reason/result. On cap failure preserve a stable reason code and do not log the rejected boundary.

### Tests and Acceptance Criteria

- Assert disabled and unsupported never inspect, partial prefix seals once after an injected second-window gap, and terminal sampling is after finish. Cover unsupported horizons, non-bool capture, invalid codebook, known-empty vs all-unobserved windows, cap before any usable output vs cap after one usable window, aborted attempt and builder error. Verify a raised `CancelledError` in inspection propagates; a native allowed cancellation yields its original result with no report. With one existing baseline sink installed, check capture on/off has identical baseline publication count and native result.
- For the same run ID/config/schedule on separate runners, compare objective/event hash, native result document and owner-belief revision inventories for capture off/on and injected capture failure. Guard against full-history export by raising if invoked by the collector.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_ideology_like_systems_capture.py tests/unit/test_runner_finalization.py -q` — supported and failure cases preserve science.

## Task 6: Qualify both the mechanism and its limits

### Intent

Prove the feature consumes existing belief objects and marks limited evidence honestly, then document how a researcher can apply the report.

### Implementation Steps

1. Run the unchanged shipped `experiments.reference_scenario.build_reference_scenario()` (configured horizon 48) and its ordinary arbiter in an off/on twin using a valid codebook with exact positions absent in that scenario. Compare accepted command/event history and terminal result/hash, and assert at least the first complete window is observed with zero qualifying clusters. The tail after the last whole window is disclosed separately.
2. Add a controlled 32-tick runner test with two co-located owners, quiet physical rules, and production cognition (follow the scenario and scheduled-arbiter setup in `test_organization_politics_end_to_end.py`). Retain default `InMemorySemanticBeliefService` and `InMemoryMemoryService` instances keyed by `MemoryScope` via `RunnerDependencyFactories(belief_factory=…, memory_factory=…)`, then seed through scoped `memory.apply` and `belief.revise` before boundary zero. Use actual direct support traces with independent roots. For each pre-activated belief, use two positive support links of 0.25 each; seed both owners with one claim in the second theme and the sender with the target claim. For the receiver target claim, seed one link of 0.397 at tick zero: it is a candidate under the default 0.4/two-observation rule, with a small enough deficit for a high-confidence first delivery. Use `origin_utterance` at action tick zero with one relation, unique communication ID, correct entity sender, and confidence 1.0; submit `Tell` through the ordinary arbiter, leaving subsequent actions `Wait`. Keep translation/reflection/consolidation off, and verify native revision at logical tick 1, observation/finalization at boundary 2, receiver support matched to the exact event, and a positive within-cluster witness at the 32-tick endpoint. The otherwise identical no-delivery twin must retain candidate-only or no qualifying target uptake. Inspect native history for the exact proof; do not adjust state during capture to make the test pass. Cover legacy compatibility separately with actual `Belief` snapshot rows, without treating them as revision evidence.
3. Add architecture checks for the one-way dependencies and call sites: `simulation` must not import the report or its wrapper; cognition/LLM/API/observer/persistence cannot import V4-45 analysis or use its outputs; no production caller is added to actions/finalization. Retain V1 A–E and V2 scientific gates, V4 pins and migration `0017`.
4. Run the mandatory `$aif-docs` checkpoint for `docs/ideology-like-systems.md` and links from `README.md` and `docs/development.md`. Include the wrapper signature and a small codebook/run example, all five formulas/denominators, the window and capture caps, activation versus delivery, representative empty/partial results, and why opaque references and uncoded themes remain outside the modality. Document research-only IDs, researcher-defined coding and controlled-mechanism vs autonomous-evidence limits. Do not claim that ideologies emerge in autonomous runs or infer real-world categories.

### Required Interfaces and Contracts

- Verification uses only ordinary commands and native belief owners; no test writes a fabricated `BeliefRevision` to make the positive end-to-end assertion pass.
- Dates, pins and completion receipts are reviewed through the normal implementation/verification workflow; completing this item does not close M8.

### Requirement Evidence

- Original Request’s five themes, five measures, Belief source and absence of an ideology controller are covered by the evidence, detector, report, and architecture tests. The committed reference scenario provides actual existing input.

### Error Handling and Logging

- Assertions identify failing phases/codes without printing proposition, memory or speech bodies. In verification, distinguish a test that did not run from a passing gate.

### Tests and Acceptance Criteria

- A native exact support-linked positive is distinguishable from delivery-only, shared-only, uncoded, and unavailable results. Capture’s on/off twins produce the same scientific artifacts. Unit and architecture suite stays network-/Docker-/database-free.

### Verification

```bash
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_ideology_*.py tests/architecture/test_ideology_like_systems_boundaries.py
uv run --frozen --python 3.12.14 pytest -q tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_alembic_head_pin.py tests/architecture/test_v4_architecture_invariants.py
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src tests
uv run --frozen --python 3.12.14 lint-imports
uv run --frozen --python 3.12.14 pytest
```

Expected: focused and compatibility cases pass, no architectural edge violations, and the default suite runs with project coverage settings intact.

## Phase Risks and Mitigations

- Controlled schedules demonstrate observability of mechanisms; success must not be generalized to autonomous emergence.
- Capture can add memory and latency even with identical scientific output. Explicit quotas constrain retained inputs; sparse logs keep the diagnostic overhead bounded.

## Phase Completion Checklist

- Verify the opt-in entry point and successful, partial and unavailable outcomes.
- Run the docs checkpoint and record completed gates.
- Update only the progress ledger in [index.md](index.md).
