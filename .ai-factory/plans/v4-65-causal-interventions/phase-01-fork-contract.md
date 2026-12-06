# Phase 1: Research fork contract

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Freeze a closed intervention protocol and prove that a control continuation can be reconstructed from a verified, fully finalized parent prefix.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/branching.py` | `ResearchIntervention`, `BranchLineage` | Existing API/control-plane contract; its meaning and wire format stay stable. |
| `src/simulation/runner.py` | `capture_fork_checkpoint`, `from_fork_checkpoint`, `_detached_boundary_inputs`, `_engine_snapshot` | Fork capture excludes terminal boundaries; finalized detached inspection can cover `H`. A restored child also inherits the parent's bootstrap internally. |
| `src/simulation/fork_checkpoint.py` | `RunnerForkCheckpoint`, `fork_state_digest` | Full-state matching; objective replay alone cannot reconstruct owner cognition. |
| `src/experiments/path_dependence_runner.py` | `PathDependenceBatchRunner` | Shared prefix and independent child construction; its arbiter is specifically for ordinary agent commands. |
| `src/experiments/statistical_design.py` | `freeze_study`, strict spec/manifest codecs | Pattern for exact bounded input, provenance and immutable assignments. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/causal_interventions.py` | Create | Closed payloads, stable rejection codes, canonical fingerprint, branch boundary receipt. |
| `src/experiments/causal_intervention_design.py` | Create | Versioned strict design, manifest, deterministic assignments and trusted presets. |
| `src/experiments/causal_intervention_runner.py` | Create | Common prefix and child composition; use Phase 2 for counterfactual boundary preparation. |
| `tests/unit/test_causal_intervention_design.py`, `tests/unit/test_causal_intervention_fork.py`, `tests/architecture/test_causal_intervention_boundaries.py` | Create | Contract, equivalence and isolation checks. |

## Task 1: Freeze study and intervention identities

### Implementation Steps

1. Define frozen/slotted payload types for `control`, `destroy_archive(repository_id)`, `remove_mediator(agent_id)`, `close_route(origin_id,destination_id)`, `introduce_disease(agent_id)`, `replace_record_marks(artifact_id,expected_marks_sha256,replacement_marks)`, `remove_infrastructure(asset_id)`, `alter_institution_membership(repository_id,agent_id,operation)`, and `technology_source(artifact_id,mode)`. `operation` is `add|remove`; `mode` is `preserve|destroy`. Membership is physical eligibility for a founder-restricted repository used as an institutional fixture; see Phase 2 for the authority distinction. IDs are typed at the simulation seam and strings in canonical JSON. `control` has no target or payload.
2. Make `causal-intervention-spec-v1` exact-key: schema, registered preset ID, distinct numeric seeds, and ordered named treatment arms with one payload each. User-facing target IDs are closed aliases from the selected preset; aliases for run-created objects resolve only from the preset's named committed setup occurrence, never a best-match search. Freeze the alias resolver/version and original payload fingerprint in the manifest; bind the resolved physical IDs and resolved operation fingerprint in the sealed prefix/receipt. Resolve one common fixture configuration, `0 < F < H` on absolute finalized ticks, and one registered primary endpoint from the preset. No arbitrary runner JSON or runtime overrides. Cap at 64 seeds, eight treatments, one fork per parent, 512 ticks, and 256 KiB spec; reject strict JSON violations (including duplicate keys and bool-as-int), duplicate treatment fingerprints, invalid labels, and control-as-treatment. Bound marks by the native durable-record validation and a 4 KiB UTF-8 ceiling.
3. Freeze `causal-intervention-ensemble-v1` before execution: include normalized fixture configuration/fingerprint, code/source identity, seed roster, `F`, `H`, endpoint identity/method, canonical payload fingerprints and assignment IDs. Derive identities from a manifest body that excludes its own digest and derived IDs: compute the ensemble digest first, then domain-separated parent IDs per seed and child IDs per `(seed, arm)`. Derive the scientific stochastic identity from preset/version and numeric seed, independently of study/arm or run IDs. Decode by recomputing these fields; verify derived path components before I/O.
4. Define `causal-intervention-boundary-v1`: parent and child run IDs, arm, numeric seed, `F`, revision, source prefix/objective digest, complete checkpoint digest, intervention fingerprint, child pre-/post-boundary scientific digests, parent/child config binding, application status and stable reason. Keep payloads in the trusted study artifact; receipts and logs contain metadata only. Unknown/ambiguous targets are decided against sealed state, not by parsing strings or consulting analytics.

### Error Handling and Logging

Reject malformed inputs before writing a manifest. Use stable reason codes plus safe field paths; DEBUG schema/identity checks and INFO sealed assignment counts. Never log record marks, owner data, model inputs, or raw objects. Reordering seeds canonicalizes; treatment order is deliberate and affects manifest identity.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_design.py tests/architecture/test_causal_intervention_boundaries.py -q` must prove canonical round-trip, changed payload/source/arm order changes identities, strict validation and limits, no command/route/agent-facing import of the new types, and unchanged legacy branch codecs. Expect every planned assignment, including controls, to be identifiable before a parent runs.

## Task 2: Create the shared-prefix and no-op child lane

### Implementation Steps

1. In `causal_intervention_runner.py`, build one deterministic-fake parent per numeric seed through ordinary construction and finalize exactly through `[0,F)`. Use exact fixed stop at `H`, disable early-terminal and opt-in execution schedules/model routing for V1, and refuse a pending finalization, unsupported provider, mutable correction, or fork of a V4-65 child. Trusted preset fixture setup may use shared ordinary commands before `F`; no arm gets different setup and no post-fork command arbiter is installed.
2. At `F`, capture `RunnerForkCheckpoint` and `fork_state_digest`; verify the objective prefix by replay. Prepare a fresh, child-scoped engine from the verified state at `F`, bind the prior-event window as specified in Task 3, and validate the no-op/treatment before invoking `SimulationRunner.from_fork_checkpoint`. This ordering matters: that constructor rebuilds active ordinals and can publish the first boundary. Do not install unrelated capture sinks. Preserve tick, revision, roster and copied owner history; use distinct owner bundles and memory scopes. Compare actual seed and stochastic identity using `simulation.generational_seeds.build_generational_seed_manifest`; reject effective draws keyed by unequal run IDs, while ignoring reserved/disabled entries and identity-only metadata.
3. Use non-durable runner/owner factories; the ensemble files are the V4-65 durability boundary. Derive the standalone research base at `F` and export only `[F,H)` from the child, never the inherited bootstrap snapshot as the child base. At `H`, require exactly the configured completed tick extent and a finalized detached export (`_detached_boundary_inputs(allow_terminal=True)` through a trusted runner export); `capture_fork_checkpoint` is for the nonterminal parent at `F` and is not a terminal success check. Compare first-observation and terminal scientific projections with an uninterrupted twin for the no-op, stripping only documented storage identity fields and correlating rederived IDs through exact occurrences. Keep identity-sensitive provenance checks separate; reject real state or observation divergence.
4. Export no owner checkpoint bytes; retain only its digest. After each child, independently verify parent checkpoint and objective digests remain unchanged. For the uninterrupted twin run a separate same-identity parent with independent factories so the sealed production prefix remains unchanged. This task wires the no-op only; Task 3 adds the typed treatment helper at the same pre-construction point. Task 6 owns process-loss re-execution.

### Error Handling and Logging

Use `prefix_unfinalized`, `fork_provider_unsupported`, `prefix_replay_mismatch`, `fork_state_mismatch`, and `unmatched_random_channel` rather than automatic fallback or reseeding. Log seed, fork tick, channel and reason with bounded identifiers; close parent/child factories on every path.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_fork.py tests/unit/test_path_dependence_end_to_end.py tests/unit/test_path_dependence_replay_parity.py -q` must pass. Reuse `historical_contingency_scenario(..., profile="smoke")` configuration for a no-op parity fixture; preserve V3 commands and BN artifact behavior. Cover adjacent fork/endpoint ticks, a terminal-at-`H` result, clone isolation in reversed arm order, changed prior-event window, and objective commit followed by failed finalization. Task 6 tests process-loss reconstruction through publication.

## Phase Risks and Completion

Run-ID noise can look like treatment. Normalization is per named known correlation field, with positive uninterrupted/control parity; digest mismatch is exclusion, not a covariate. Check the commands above before marking Tasks 1–2 in the index.
