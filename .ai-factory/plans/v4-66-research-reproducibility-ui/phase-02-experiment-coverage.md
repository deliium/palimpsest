# Phase 2: Experiment coverage and verification

Plan: [index.md](index.md)  
Tasks: 4–6  
Depends on: Phase 1

## Objective

Capture provenance through each real V4 research workflow, including controls and rollback/resume cases. Verify bundles from native evidence and report where exact reproduction is possible.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/catalog.py`, `src/experiments/coordinator.py` | `experiment_infrastructure_networks` and other V4 builders; `materialize_assignments`, `ExperimentCoordinator.run_all` | Catalog conditions, seeds and replicates are expanded before the actual runs |
| `src/experiments/{matrix_expand,matrix_runner,matrix_manifest}.py`, `src/research_runner/cli.py` | `expand_matrix`, `MatrixBatchRunner.run`, `run_one_assignment`, `FilesystemMatrixManifestStore`, `_cmd_run`, `_cmd_resume` | Ordinary and generational dispatch, retry and adoption paths share a workflow, while completion sidecars retain only selected outcomes |
| `src/simulation/{runner_models,runner_serialization,randomness,generational_seeds,evidence}.py` | `wire_schema_version`, `encode_runner_config`, `decode_runner_config`, `derive_stream_seed`, `GenerationalSeedManifest`, `EvidenceManifest` | Actual wire envelope can differ from the base schema in native matrix version metadata |
| `src/research_runner/{statistical_experiment_composition,causal_intervention_composition}.py` | `read_ledger`, `publish_study_report`, `verify_causal_study`, `compare_causal_study` | Reuse existing verification and immutable study publication |
| `src/experiments/{statistical_execution,statistical_ledger}.py` | `StatisticalRunOutcome`, `_count_event_endpoint`, `_stock_scalar`, `StatisticalLedgerSnapshot.to_document` | The native outcome keeps a scalar and coverage, not its input evidence; a historical ledger needs a separate frozen copy |
| `src/experiments/model_routing_experiment.py`, `src/experiments/composition.py` | `run_model_routing_experiment`, `publish_report`, `EvidenceCompositionService` | Distinct grouped and detached evidence paths |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/experiments/research_audit_registry.py`, `src/experiments/coordinator.py`, `src/experiments/matrix_runner.py` | Create / modify | Trusted coverage and integration before native execution |
| `src/research_runner/cli.py`, `src/research_runner/research_audit_composition.py`, `src/research_runner/research_audit_cli.py` | Modify / create | Shared wiring and offline inspection/verification |
| `src/research_runner/{statistical_experiment_composition,causal_intervention_composition,civilization_benchmark_composition}.py`, `src/experiments/{statistical_execution,causal_intervention_runner,model_routing_experiment,generational_execution,path_dependence_runner}.py` | Modify | Grouped launch, publication, and V4-selectable native wrappers |
| `src/research_runner/{observer_culture_knowledge_composition,observer_comparison_composition,observer_institutions_composition,civilization_composition}.py` | Modify | Preserve provenance for V4 producers and finalized dataset revisions |
| `src/experiments/{research_audit_verification,statistical_endpoint_evidence}.py` | Create | Native artifact verification adapters and a restricted V4-64 endpoint witness |

## Task 4: Cover ordinary V4 experiment runs and matrices

### Implementation Steps

1. Introduce `V4ResearchAuditRegistry` as an explicit map from registered catalog definition/profile IDs and trusted launch families to audit adapters. Enumerate the public V4 catalog builders, including infrastructure, travel, trade, supply, market/prices/credit/accounting, inequality/mobility/cascades, science/measurement, disease/medical, ecological/commons and disasters. Bind membership at definition/roster selection, then mark every arm including flags-off controls. For explicit first-party matrix/generational specs, include the entire experiment when a normalized cell uses an owned V4 capability, V4 per-agent or run-level mode, or V4 cognition envelope; derive these selectors from the same compatibility/config registry, not from schema number or a string prefix. An explicit registered grouped protocol always wins over inference from config.
2. In `ExperimentCoordinator.run_all`, freeze the materialized roster once, then bind an attempt around both the ordinary `SimulationRunner.from_config` path and the `execute_generational_assignment` branch. Use the audit writer as the retained arm evidence when the coordinator otherwise returns only in-memory results; bind SQL artifacts if the caller already uses the experiment repository. In `MatrixBatchRunner.run`, cover the common pre-dispatch point and the adoption paths before the ordinary/generational dispatch split, not only `run_one_assignment`. Give the outermost trusted launch one attempt writer; pass its identity into nested helpers and disallow nested writers from second-sealing that attempt. Seal actual attempt evidence around the existing native transition; record retryable exceptions separately from terminal failures. An audit IO error after a native terminal transition must stay outside the native retry classifier.
3. Wire `research_runner/research_audit_composition.py` into `_cmd_run` (also used by `_cmd_resume`): write a restricted `audit/` sibling inside each native output root, without requiring API settings. For a recognized V4 programmatic run, require a caller-supplied audit provider if there is no native output root; offer a filesystem constructor and an in-memory test port. Keep legacy V1–V3 execution defaults/signatures compatible. Refuse pending dispatch on known build/config/treatment drift. When a provenance dimension was unknown, retain the gap and enforce native resume rules; do not claim unchanged executable identity from two nulls.
4. Persist exact `encode_runner_config` bytes and the marker extracted from those bytes; retain native `RunVersionIdentity` alongside them and test v68 vs the base `schema_version`. Record the expanded factor tuple, seed, replicate, runtime clock identity, and actual dependency factories/defaults fingerprint or explicit unknown. Store native `runner-result` bytes when they are available only in memory; a completion fingerprint/stop reason is not the result bytes or an objective event journal. Without durable objective history, keep replay status unavailable. Persist the design and roster digest once with per-cell references. After a native terminal write, crash recovery may bind verified retained evidence, never regenerate results or receipts by repeating the simulation. Keep artifact references relative to configured roots so a moved bundle can still be inspected.
5. Before `_cmd_run` opens or resets an audited matrix manifest, acquire an exclusive launcher lock keyed by its resolved native root and keep it through `MatrixBatchRunner.run`; programmatic filesystem launchers take the same lock through the composition port. The filesystem matrix store's atomic writes do not serialize separate read/modify/write process sequences. Contention returns a safe `matrix_in_use` outcome before any work; the existing worker fan-out still operates within the one admitted launcher. This lock precedes audit publication locks. No V1–V3 matrix behavior changes.

### Error Handling and Logging

- Reject missing required V4 audit composition at launch with a safe actionable reason. Log run/arm, roster and receipt counts, and status; do not log native input bodies or raw record locations. Failure after a native commit never rolls back or mislabels the native outcome.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_launch.py tests/unit/test_experiment_coordinator.py tests/unit/test_experiment_matrix_resume.py -q`
- Materialize real catalog and expanded V4 matrix runs; include V4-off controls, multi-factor seed/replicate pairs, v68 wire marker, V1 unaffected, unregistered API run, custom policy with unknown implementation, retryable then successful attempt, interruption and resumed drift rejection. Fault after transition and before the audit seal and assert resume adopts without executing. Start a second audited launcher against the same native root (including a path alias) and assert it cannot rewrite a cell or dispatch a second attempt. Assert an audit-required launcher cannot bypass the start.

### Acceptance Criteria

- Catalog and matrix paths share the immutable contract with stable identities and preserve their native results and controls across resume.

## Task 5: Cover grouped experiments and detached publications

### Implementation Steps

1. Statistical: in `statistical_experiment_composition.py` freeze the roster from `freeze_study`/`prepare_statistical_study`; in `_execute_locked` retain protocol exclusions without calling `execute_statistical_assignment`, and use the existing `attempt_count` for dispatched units. Bind exact config at dispatch. In `execute_statistical_assignment`, stage a bounded `statistical-endpoint-evidence-v1` witness before its in-memory inputs are discarded: for event endpoints retain the native export and finalized horizon receipts used by `_count_event_endpoint`; for the stock endpoint retain the restricted objective sustainability input, including the stock, baseline, covered tick observations and coverage used for the existing fold. Bind attempt, endpoint/revision, run/config and exact horizon. Failed or short attempts retain available input and a reason. Stage the witness before `write_terminal_unlocked`; after native sealing, publish the digest-linked disposition. An interrupted/failed sidecar write creates an audit gap, never a different scalar, exclusion or native retry. On resume reconcile existing terminals before the native skip path; never regenerate missing witness inputs.
   
   From `publish_study_report`, under the same native lock, retain the exact canonical `StatisticalLedgerSnapshot.to_document()` for each report, plus references to the terminal cells or explicit pending/excluded rows at that publication. Bind frozen manifest, ledger digest, native report bytes and method/version. Later resume may advance the ledger; older provisional reports remain verifiable against their originally retained snapshot, never the new latest ledger. Preserve native inference suppression and existing V4-64 file formats.
2. Causal: add callbacks inside `CausalInterventionBatchRunner.run` at the existing prefix/child start and retained prefix/branch publication paths. Preserve `[0,F)` / `[F,H)`, verified prefix anchor, full native fork and boundary receipt refs, parent/child identities, inherited seed, treatment fingerprint, and exact replay endpoints. In `compare_causal_study` bind the native report and all input branches. Do not recompute subjective state, introduce events, add new treatment types, or claim a checkpoint can resume arbitrary cognition.
3. Model routing: bind baseline and routed-profile arm starts and dispositions inside `run_model_routing_experiment`; bind `publish_report` to its native structural, acceptance, rubric and cost/latency coverage. Fake/replay cannot acquire fresh performance data.
4. Route V4-enabled `execute_generational_assignment`, `PathDependenceBatchRunner` and benchmark `execute_selection` through the same audit assembly when their trusted native definitions/composition accept V4 inputs; preserve generational seed/usage and benchmark/grouped IDs. In the registry inventory, classify the current fixed V3-only fixtures as out of V4 scope, and fail the coverage gate when those command constraints widen without a corresponding V4 adapter. For feature-specific post-run publications, take the source run audit digest and a native `EvidenceManifest` or exact native input snapshot/anchor. Retain independent publication identity including model/analysis method version and coverage, never rerun merely to invent absent evidence. Task 7 uses this same reporting contract for newly published report views.
5. For producer entry points that run a V4 experiment directly (`run_and_publish_observer_culture_knowledge`, `run_and_publish_observer_comparison`), bind the same start/disposition interface immediately around the native run and bind each published snapshot to that run. For post-run entry points (`publish_observer_institutions`, `finalize_civilization_capture`, and the corresponding feature-specific publication functions), attach only a report record pinned to the verified source audit and native anchor. If the source predates audit capture, mark the run reference legacy/unavailable and retain the native dataset proof. Extend the coverage test beyond CLI subcommands to these public producer paths, so a direct programmatic publisher cannot quietly bypass audit.

### Error Handling and Logging

- Reject orphan/mismatched native parents, mismatched seed pairing, wrong native report/dataset digest, and rebinding of terminal child artifacts. Log run/study IDs, revision, valid/failed/excluded counts and closed reasons, without report body or treatment payload.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_grouped.py tests/unit/test_statistical_experiment_*.py tests/unit/test_causal_intervention_*.py -q`
- Test native statistical ledger provisional/terminal coverage and verification of an older pinned provisional report after resume, event and stock witness identity, a dropped evidence row with a rehashed witness, causal prefix/control/treatment and bad branch receipt, resumed completed child, routed vs fake timing coverage, generational usage references, and detached snapshot digest binding.

### Acceptance Criteria

- A report points to the exact native inputs used, including independent seed blocks or explicit exclusions. Grouped commands remain separate and maintain their original formats.

## Task 6: Verify audit bundles and replay eligibility

### Implementation Steps

1. Add `palimpsest-matrix research-audit inspect ROOT` and `verify ROOT` with exactly one of `--run-id ID` or `--workflow-kind KIND --experiment-id ID --execution-id ID`, plus optional `--report-digest SHA256` for a selected execution. Read only from supplied trusted roots, default to safe summary JSON, verify all referenced pages for the selected identity, and dispatch by closed native schema (coordinator arm, matrix manifest/cell, statistical ledger/report, causal objective replay, or report/snapshot evidence anchor). Preserve native validators. Decode before checking cross-links; bound traversal to referenced objects and reject loops, duplicate roles and unexpected kinds. Execute no LLM calls, arbitrary study code or payload-driven imports.
2. Report `integrity` (`verified`, `incomplete`, `invalid`), `endpoint_verification` (`verified`, `unavailable`, `invalid`, `not_applicable`), `objective_replay` (`verified`, `unavailable`, `invalid`), and `exact_reproduction` (`eligible`, `ineligible`, `unproven`) separately. For V4-64, recompute the native report from its frozen ledger, and re-evaluate each included scalar with the same native reducer and retained endpoint witness. A verified ledger proves report inputs, not independently correct scalar values. Recompute V4-65 endpoints through its existing read-only suffix verifier and compare to the pinned report's actual input roster/digests, never simply compare to the latest report. Verify immutable recorder bytes and consuming request binding using the existing recorder; supply recording roots only with explicit `--recording-artifact ID=ROOT` overrides.
   
   An exact-reproduction claim requires complete executable inputs, observed call coverage, a matching retained target build/platform identity, and native eligibility under `RunnerProviderSettings.exact_reproducibility`: deterministic fake or lossless required replay. `LIVE`, `RECORD` and `CACHE` runs may have auditable or replayable exchange evidence, but are not exact-required launches; do not imply an eligible counterfactual replay configuration. Code/build metadata is declared, not attested. An invalid retained proof returns exit 1; missing required evidence returns 2 without turning a valid byte seal into an invalid one; a valid and complete selected audit returns 0 without asserting a rerun occurred. Inapplicable endpoint/replay proofs do not cause a failure.
3. Add read-only legacy discovery through native loaders. Display known fields and `legacy_missing` for the rest; never synthesize an audit chain or rewrite native bytes. Add explicit `publish-summary ROOT --destination ROOT` with the same identity selection to promote only allowlisted immutable audit summaries, bounded run/experiment index entries and native statistical/causal report projections. Reuse `verify`; refuse invalid sources, allow honest partial/legacy summaries without a verified badge, and store verifier/method version plus the verified source digest/revision. Promotion never copies prompts, raw configs or recording objects and never registers an artifact-only run with `SimulationManager`.

### Error Handling and Logging

- Distinguish mismatched references from absent referenced artifacts. Refuse untrusted oversized data before decoding; omit physical paths and payloads in output and logs. Preserve native failure reason codes where allowlisted.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_verify.py tests/unit/test_reproducibility_contracts.py tests/unit/test_generational_recording.py tests/unit/test_evidence_manifest.py -q`
- Include a valid report/ledger with missing raw endpoint inputs, a report rehashed against a wrong scalar with complete input witness, unrecorded/record/cache and required replay, missing recording root, mismatched platform/build, interrupted and protocol-excluded units, truncated receipt stream, untrusted codec, historical frozen report selection, and representative native legacy artifacts. Verify that re-promotion is idempotent, invalid evidence cannot advance an index, and a standalone destination can serve redacted summaries without mounting the restricted source.

### Acceptance Criteria

- Investigators can verify retained scientific identity and see completeness, exact-reproduction eligibility and objective replay independently. Verification makes no external model/network request.

## Phase Risks and Mitigations

- A shared capture helper alone cannot prove full coverage: qualify each real registry/dispatch path and require an explicit coverage disposition for every trusted launcher.
- Resume can encounter a native success with no audit terminal record: recover only from verified retained native receipts, never silently rerun.

## Phase Completion Checklist

- Tasks 4–6 meet their acceptance criteria and listed tests pass.
- Mark the corresponding tasks in `index.md` after verification.
