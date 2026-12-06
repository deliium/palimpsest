# Phase 2: Typed boundary treatments

Plan: [index.md](index.md)  
Tasks: 3–5  
Depends on: Phase 1

## Objective

Apply one researcher intervention at the child fork boundary before observation and ordinary action admission. Verify its effects without inventing an actor, event, or owner belief.

## Current-Code Evidence and Files

| Path | Existing symbol or new responsibility |
|---|---|
| `src/simulation/engine.py` | `restore_from_snapshot`, `restore_from_verified_batches`, `mark_repository_inaccessible`; add child-only treatment preparation/validation; the legacy experiment helper is unaudited and is not the new entry point. |
| `src/simulation/replay.py`, `src/simulation/bootstrap.py`, `src/simulation/journal.py` | Verified replay, bootstrap binding, and `encode_persistence` / `decode_persistence` / `hash_snapshot`; reuse the resolved config and active feature channels in the research verifier. |
| `src/world/_causal_boundary.py` (new), `src/world/_state.py` | Pure typed physical transformations and invariant-checked rebuild. `world` does not import simulation. |
| `src/world/_rules.py`, `src/world/repositories.py` | `_repository_access_check`, `KnowledgeRepositoriesRuleContext`; bind one treatment-specific physical access roster override. |
| `src/world/_travel_network.py`, `src/world/travel_network.py` | `advance_route_conditions`, `RouteCondition`; closure is a scoped pulse, with normal recomputation afterward. |
| `src/world/_infrastructure.py`, `src/world/_replay.py`, `src/world/artifacts.py`, `src/world/_disease.py` | Existing invariant/form rules and native checkpoint/projector semantics. |
| `src/experiments/causal_intervention_runner.py` | Wire verification to sealed prefixes, independently built children and exact endpoints. |
| `tests/unit/test_causal_intervention_boundary.py`, `tests/unit/test_causal_intervention_targets.py` (new) | Candidate invariant, per-treatment and replay tests. |

## Task 3: Prove the counterfactual boundary and suffix

### Implementation Steps

1. Add `WorldEngine.prepare_causal_fork_boundary` as a trusted fork-construction helper called on a freshly restored child awaiting observation, before `from_fork_checkpoint`, with matching `(child, F, revision, prefix digest)` and no open token or suffix. Restore from a rematerialized verified `F` snapshot and supply any required skill/teaching state from the verified prefix fold, since the suffix does not contain that history. Populate observation context from the engine-selected verified parent prior window, preserving parent event references for carried memories. Keep those events separate from the child event history; never feed pre-`F` events through a projector starting at `F`. Map payloads to private world helpers inside the engine. No public `replace_state`, arbitrary callback, DTO acceptance through the API, or `AgentCommand` conversion.
2. Prepare and validate an immutable candidate before accepting it: use the private world rebuild and native restore/invariant checks; preserve roster, revision, config and owner state. Encode and hash native base snapshots through `journal.encode_persistence` and `hash_snapshot`, with existing channel sections. For verification, derive the post-treatment base from the verified parent state and resolved payload, then compare with retained canonical bytes. Bind the physical access override to the receipt and verifier; it is part of the comparison fingerprint even though it does not change snapshot bytes. Classify `no_effect` against the treatment's intended state or rule delta, not against snapshot inequality alone. Control proves no scientific delta.
3. Record exactly one complete batch per tick `[F,H)`, including explicitly recorded empty batches, plus boundary and terminal tick/revision, native payload digest and resulting state digest. The research reader verifies bounds, event identity, order, coverage and bytes before yielding `simulation.persistence.VerifiedReplayBatch` to `restore_from_verified_batches` with `committed_through_tick=H-1` and resolved channel settings. Cross-check the replayed terminal state against the independent live finalized export. At zero replayed suffix ticks, use the separately verified parent prior window for first observation; after any committed suffix tick, use the native replay window. Never use list omission as proof of an empty tick or use a legacy replay/export as proof of the researcher transition.

### Error Handling and Logging

Reject changed source, second application, wrong stage, channel/codec mismatch, coverage gaps, and unknown target without swapping any candidate state. Log scope, safe code, tick and IDs; omit raw target contents and disease state. A terminal envelope is publishable only after reapplication and native suffix replay both agree.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_boundary.py tests/unit/test_causal_intervention_fork.py -q`: corrupt base, receipt, prior window, suffix event ordering, empty tick metadata and terminal hash independently; prove parent and sibling immutability after both successful and rejected transitions. Check that first live/restored observations agree and no fake research speech/actions/deaths are inserted into ordinary history.

## Task 4: Implement physical record and institutional-fixture treatments

### Required Interfaces and Contracts

1. **Destroy archive:** target one non-destroyed `KnowledgeRepository`. Factor the existing `_apply_maintain_repository` destroy transition: tombstone the container, clear its member list and release its records at the same location without changing marks. Retain founding facts and the native historical index representation. No cascade into other stores or already learned material. Validate native retrieval/deposit rejection and ensure neglect does not revive it. Requires the repositories channel and an exact live container.
2. **Change one record:** target one live durable `InformationArtifact`. Compare canonical marks SHA-256 to the supplied expected digest, then replace only `ArtifactContent.marks` via native validation; preserve authored metadata, relations, custody, source IDs and integrity. Reject unchanged marks and tombstones. Existing owners may only encounter the content through ordinary visibility/access/interpretation.
3. **Preserve/destroy technology source:** restrict this preset to one prequalified technology-bearing physical record, declared by the trusted fixture and proven present at `F`. Preserve stabilizes one `DAMAGED` source to `INTACT` with the same remaining marks and no reconstruction, copying or future immunity. Destroy uses the native durable-record tombstone field and custody/index cleanup semantics, factored from the existing rule/projector where needed without invoking an action. Never erase known techniques, skills or downstream copies. Matched preservation/destruction use the same damaged baseline and default observational endpoint.
4. **Alter institution membership:** V1 uses eligibility of one living agent for a founder-list repository as a narrow, operational institutional-membership fixture. Add a frozen `(repository_id, entity_id, grant_or_revoke)` override to the trusted rule context and seal it for `[F,H)`. In `_repository_access_check`, evaluate it only at the founder-list membership check and only for the exact pair; existing physical availability, colocation, item constraints and access rejection still apply. Require a real eligibility change from the sealed base; never rewrite `founder_ids`, organization or institution ledgers, or historical provenance. Document and label the endpoint as repository access membership, not a global institutional roster. The override is absent in ordinary runners, and is re-bound from verified treatment metadata when recreating the fork branch.

### Error Handling and Logging

Return `channel_inactive`, `target_missing`, `target_destroyed`, `record_precondition_mismatch`, `technology_anchor_unverified`, `invalid_membership_fixture` or `no_effect`. Bad input cannot make an existing artifact accessible, resurrect it, or change peer state. Use metadata-only DEBUG decisions and INFO verified application codes.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_targets.py -q`: verify custody and native denies after archive loss, exact one-record modification, preserved marks and intact other copies in both technology arms, and grant/revoke through real repository admission (colocation and non-target denials unchanged). Verify owner checkpoints at `F` have the same scientific content across arms and pre-`F` founders/records remain byte-equivalent.

## Task 5: Implement mediator, route, disease and infrastructure treatments

### Required Interfaces and Contracts

1. **Remove mediator:** the trusted fixture names a registered living, settled mediator. Verify at least one matching pre-`F` finalized mediation witness in the fixture before sealing eligibility; the witness qualifies the target and does not confer a world role. Model permanent removal here as terminal body state through the standard life invariants (`Health(0)`, `LifeStatus.DEAD`), with the original agent/entity mapping and owner history retained. Qualify a narrow fixture: no target job, journey, carrying relation, open teaching/offer relation, or dependent lifecycle record; exclude overlap with population lifecycle or disease for this treatment. Existing corpse custody stays intact and normal runtime stops submitting for that body. No attacker or synthetic ordinary `Died` event.
2. **Close route:** one pulse at `F` for one normalized existing undirected, open edge under the travel-network channel. Preserve topology and other edge rows; reject V1 targets already in use by an in-flight journey. Install a native `RouteStatus.CLOSED` row on the child base, retaining all other row fields so native route-closure rejection applies to both directions. `_resolve_ordered` admits submissions before its post-physical `advance_route_conditions` block, so no extra refresh override is needed: the first observation and admission see the closed row, then ordinary end-of-`F` recomputation can emit a native reopening event. Verify that event against the treated base and check the resulting condition at `F+1`. Do not guarantee reopening if the world naturally keeps the route closed.
3. **Introduce disease:** within the simulation's existing abstract epidemic channel, seed the configured latent condition for exactly one living, eligible, settled registered agent with no condition row. Use the configured latent timing at `F` and native checkpoint invariants; keep the model configuration fixed across arms. The rest is ordinary disease progression. The intervention does not add any real pathogen parameter, observed symptom, or agent-facing diagnosis.
4. **Remove infrastructure:** exact asset ID, live and under the active infrastructure channel; factor the by-ID zero-integrity/`DESTROYED` transformation shared with `destroy_infrastructure_for_disaster` while preserving the disaster selector's zero/multiple-match behavior. Retain identity and linked structure/project rows as the native destruction seam does; route conditions subsequently derive normally. Gate the fixture to an asset whose removal survives snapshot restore and native relinking; verify this rather than treating a transient status as removal.

### Error Handling and Logging

Use stable codes for inactive channel, inaccessible/inapplicable target, existing condition, non-open route, or unsafe dependent state. Do not relocate, select alternatives, reseed, or retry against a different target. Bind reason codes to the planned assignment and log only safe metadata.

### Tests, Acceptance and Verification

`uv run pytest tests/unit/test_causal_intervention_targets.py tests/unit/test_causal_intervention_boundary.py -q`: test controlled removal versus alive sibling, same-role aliases rejected, physical route admission in both directions at `F` and re-derivation at `F+1`, infection eligibility/no premature symptoms, and by-ID removal among distractor assets with live/restored parity. Verify that flags-off states do not acquire a channel and re-applying any treatment to the same materialized child fails.

## Phase Risks and Completion

Do not bypass native custody, topology, eligibility, or life invariants for broader combinations. Scope them out with a reasoned disposition. Run the phase tests before updating Tasks 3–5 in the index.
