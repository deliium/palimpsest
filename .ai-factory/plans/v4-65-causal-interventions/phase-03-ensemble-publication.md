# Phase 3: Matched ensembles and publication

Plan: [index.md](index.md)  
Tasks: 6–8  
Depends on: Phase 2

## Objective

Provide a production research CLI that runs matched forks, verifies lineage and retained evidence, and reports paired outcomes with explicit exclusions.

## Current-Code Evidence and Files

| Path | Existing symbol or new responsibility |
|---|---|
| `src/research_runner/statistical_experiment_store.py` | Existing POSIX lock and immutable canonical file publication pattern; reuse compatible primitives without importing scientific policy into storage. |
| `src/experiments/path_dependence_resume.py`, `src/research_runner/path_dependence_cli.py` | Existing distinction between completed, absent and partial children; BN CLI resume is an inventory, so implement V4-65 launch recovery explicitly. |
| `src/analysis/seed_block_statistics.py` | `student_t_interval` over independent seed differences. |
| `src/research_runner/causal_intervention_store.py`, `causal_intervention_composition.py`, `causal_intervention_cli.py` (new) | Immutable files, verified execution/resume, CLI. |
| `src/experiments/causal_intervention_presets.py`, `causal_intervention_report.py` (new) | Fixture registry, native endpoint mapping, comparison composition. |
| `src/research_runner/cli.py` | Register sibling argparse command beside `path-dependence` and `statistical`. |
| `tests/unit/test_causal_intervention_store.py`, `test_causal_intervention_report.py`, `tests/integration/test_causal_interventions.py` (new) | Store, statistical and production entry point checks. |

## Task 6: Seal lineage and make interrupted runs recoverable

### Implementation Steps and Contracts

1. Use a single study-root POSIX lock: existing-lock shared readers for `inspect` and `verify`; exclusive writer for `run`, `resume`, and `compare` spanning its full read/verify/fold/publish transaction. Reuse the V4-64 lock and staging pattern, with no-clobber promotion and file/directory sync. Reject symlinks, traversal, mismatched or conflicting terminal files and oversized artifacts before decoding. Store under `<root>/<ensemble-id>/`: `ensemble.json`, `prefixes/<parent-id>/{objective,prefix}.json`, `branches/<child-id>/{preparation,started,boundary,objective,completion|failure}.json`, `reports/<report-digest>.json`. Cap objective envelopes at 16 MiB each and all retained bytes at 256 MiB. Reserve bounded disposition space for every planned parent and child before accepting objective data; quota rejection can still seal the affected dispositions. An over-budget report publication fails without changing readiness or assignment state.
2. Publish the manifest before launch. Write parent objective evidence first and publish `prefix.json` last as its seal, including the exact digest and lengths of the bootstrap, prefix batches, finalized `F` snapshot and prior observation window. Bind target alias results or per-alias eligibility failures to their exact prefix occurrences. The parent may still be eligible if only one treatment target is unavailable; keep valid siblings and control. Seal `preparation` for each eligible slot, then `started` immediately before materialization. For successful children, publish `boundary`, `objective`, and finally `completion`, which binds the exact prefix, preparation, boundary, objective and primary endpoint value/method. Complete the endpoint check by replay before sealing. Immutable retries may adopt exact bytes; no overwrite. Prefix/branch stages without a seal are not evidence of success.
3. `resume` dispositions: no sealed prefix → rerun deterministic setup under the same ID, adopt exact staged bytes only; sealed prefix plus unstarted child → reconstruct the full checkpoint and verify the digest before executing that slot; started child with neither terminal file → seal `failed_partial` without rerunning; either valid terminal file → verify/adopt; corrupt, mismatched, or dual terminal files → fail verification and preserve evidence. Signed-off failures are not reclassified. Resolve ineligibility and budget/proof failures from the manifest roster even if no child launches. Reject source or derivation drift before scientific work. Read-only inspection does not create a lock or publish recovery state.
4. Keep storage ignorant of endpoint policy: define the completion input as verified objective evidence plus a typed endpoint result (`endpoint_id`, method version, value or null, coverage code). Exercise publication with a test fold that counts complete suffix batches; Task 7 supplies the registered scientific endpoint folds before Task 8 exposes the CLI.

### Error Handling and Logging

Separate user input/config errors, scientific ineligibility and technical failure; include safe IDs, stage and counts at INFO/DEBUG and bounded terminal codes at WARN. Crash between writes leaves durable staging files, not a successful child. Corrupt terminal evidence fails verification; it is never silently replaced.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_store.py -q`: concurrent writer and compare snapshot, duplicate writer, corrupted prefix/boundary/completion, traversal, byte caps and terminal reserve. Inject interruption after each publication point (including objective bytes before prefix and completion seals); verify deterministic pre-start reconstruction, terminal partial classification, changed-source refusal, and verified adoption with no re-execution. Test one target failure with other siblings still usable. A directory walk is not accepted as the list of planned assignments.

## Task 7: Build native endpoints and matched comparisons

### Implementation Steps and Contracts

1. Register the target-specific presets below. Freeze one channel-enabled configuration per preset for **all** arms, including its control; do not use the shipped experiment's channel-off or different-parameter comparator. Start from native fixture/catalog builders, adapt only the common baseline and include any trusted ordinary setup in the frozen design. Use `F=4, H=36` for simple bootstrap fixtures; use `F=16, H=48` when committed setup is needed. At a fixed qualification seed, prove through production setup that each shipped preset yields an eligible target and the expected treatment receipt. Validate aliases, applicable treatment kinds, and endpoint parameters at freeze. In actual studies an absent target is an exclusion fixed before branch outcomes; ordinary downstream activity can validly be zero.

   | Preset family | Reuse | Primary endpoint in `[F,H)` or at `H` |
   |---|---|---|
   | Archive | `experiments.catalog.experiment_ao_knowledge_repositories`; `experiments.composition` native rows | Distinct baseline member records retrieved from the named repository after `F` (`RepositoryMemberRetrieved`). |
   | Record | `experiments.catalog.experiment_an_durable_records` | Whether the targeted record carries the preset's fixed reference mark digest at `H` (0/1). Validate replacement against that one pinned reference so every arm, including control, has the same endpoint. Return no marks. |
   | Mediator | `experiments.mediation_scenario.mediation_opportunities_scenario` plus shared, declared pre-`F` ordinary addressed fixture speech | Count distinct committed `Talked`/`Asked`/`Told` occurrences from the cohort in `[F,H)` with a recipient and a valid mediation act (`parse_mediation_relation`); count each event once. Use the same detector to qualify the named mediator before `F`. Speech evidence verifies delivery, not role recognition, attempt success, or owner uptake. |
   | Route | `experiments.travel_network_scenario.travel_network_scenario` | Count `JourneyStarted` over the selected physical edge at tick `F`. |
   | Disease | `experiments.disease_scenario.disease_mechanics_scenario` with identical disease-free bootstrap and no background exposure in all arms | Count distinct agents that enter the abstract active phase during `[F,H)`, from `DiseaseStateChanged` details. The shipped fixture seeds a latent founder and ongoing exposure; remove those in the shared baseline so the requested boundary treatment can take effect. Measure within the suffix so a transient condition is not lost by sampling only at `H`. |
   | Infrastructure | Enabled `experiments.travel_network_scenario.travel_network_scenario` arm (composes the infrastructure fixture), with shared setup proving a live edge asset | Count `JourneyArrived` on the named asset's edge in `[F,H)`, resolving endpoints from the verified journey state and native suffix events. Reject a preset lacking regional travel support. |
   | Membership | Native founder-list repository admission and actions | Count of successful ordinary repository operations by the named agent against that repository. |
   | Technology source | Durable records and `analysis.technique_lifecycle` | Target record intact at `H` (0/1). Report any retained knowledge/performability separately, never infer it from this endpoint. |

2. Make each primary endpoint a pure fold over the decoded verified prefix/boundary/suffix with terminal replay state. Use the same fold at completion, `verify`, and `compare`; require exact equality of endpoint ID, version, value and coverage with the stored completion. Optional owner uptake or performability interpretation is not an input to matching or detached objective verification. A complete known-empty event window can be zero; missing source/coverage cannot. Retain manipulation checks separately.
3. `causal-intervention-report-v1` retains verified design/artifact digests, planned and terminal assignments, endpoint/method/coverage, and pair exclusions. Exact common parent, `F`, `H`, comparison identity and config bind every pair. Include signed treatment-minus-control deltas and pointwise 95% intervals via `student_t_interval`, with one independent block per numeric seed per contrast. Retain descriptive results for settled `n=1` and no estimate at `n=0`; provisional reports show assignment counts only. Interpret results within the protocol, endpoint and retained matched coverage.

### Error Handling, Acceptance and Verification

Reject malformed/nonfinite measurements and changed endpoint or coverage witness. A failure on one arm does not invalidate other correctly paired arms, but appears in each relevant denominator. Log aggregate counts/codes only. `uv run pytest tests/unit/test_causal_intervention_report.py tests/unit/test_statistical_experiment_report.py tests/unit/test_path_dependence_comparison.py -q`: known sign, known zero, exclusion vs zero, shared control, mismatched hashes/horizon, sparse coverage, one-seed and provisional suppression, tamper-evident deterministic output.

## Task 8: Expose the production CLI

### Implementation Steps and Contracts

1. Register `palimpsest-matrix causal-interventions list|run|resume|inspect|verify|compare`. `list` enumerates versioned presets, valid alias/payload shapes and a minimal spec example. `run --spec PATH --artifact-root PATH` freezes and executes sequentially; `resume|inspect|verify|compare --artifact-root PATH --ensemble-id ID` operate on a digest-pinned frozen study. `inspect` emits stored lineage and statuses, and never labels unverified stored values as verified outcomes. `verify` rechecks prefix, exact boundary derivation, suffix replay and primary endpoint without running cognition; `compare` uses that same verifier before reporting. Resolve current code/source provenance as V4-64 does: execution must match frozen provenance; read-side verification checks the exact supported protocol/preset/endpoint versions and refuses unsupported ones.
2. Exit 0 for a valid operation, including scientific exclusions; 2 for invalid inputs/IDs; 1 for failed technical execution, failed verification or storage conflict. Emit machine-readable JSON summaries on stdout and safe diagnostic codes on stderr. No new web routes or dependencies.

### Tests, Acceptance and Verification

Mark the CLI cases `integration`; `uv run pytest -m integration tests/integration/test_causal_interventions.py -q` must launch the real CLI on a two-seed native preset, see exact parent/F/treatment/child rows, verify independent branch replay and endpoint, rerun a deterministic twin in a new root, exercise file corruption and resumable unstarted slots, and show siblings/parent unaffected. Prove `verify` and `compare` reject a stored scalar changed while objective evidence is intact, even if the terminal document is rehashed. Exercise a multi-arm preserve/destroy preset and a prefix with ineligible target evidence. `uv run palimpsest-matrix causal-interventions --help` and existing `statistical`/`path-dependence` help must all succeed.

## Phase Risks and Completion

Treat fixture qualifications as inputs frozen before treatment; never discard a pair because a measured result is small or zero. Run the phase commands before marking Tasks 6–8.
