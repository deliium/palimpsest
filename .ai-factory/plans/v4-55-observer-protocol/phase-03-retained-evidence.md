# Phase 3: Retained subjective and analytical representations

Plan: [index.md](index.md)  
Tasks: 5  
Depends on: Tasks 1 and 3

## Objective

Provide eight typed research-only representations from verified publications while preserving each source's clock, missing data and epistemic authority.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/{organization,delegation_representation,diplomacy,dispute}_models.py` | `OrganizationCandidateRecord`, `DelegationRepresentationMandateRow`, `DiplomacySnapshotTreatyRow`, `DisputeClaimRecord` | Candidates are derived; owner-attributed mandates, agreements and claim positions do not have world authority. |
| `src/simulation/{trade_networks,supply_chain,scientific_models,macro_society}_models.py` | `TradeCorridorRecord`, `SupplyDependencyRecord`, `ScientificModelRow`, `MacroSocietySnapshot` | Typed, bounded, canonical artifact rows already exist. |
| `src/analysis/trade_networks_analysis.py`, `src/analysis/supply_chain_analysis.py` | `harvest_trade_networks_analysis`, `harvest_supply_chain_analysis` | `summary.window_tick` is a label/default, not a verified upper bound on all analyzed inputs. API must not recompute these analyses. |
| `src/simulation/run_control.py`, `src/simulation/replay.py`, `src/experiments/scientific_models_completed_run.py` | `RunControlRecord`, `ReplayService.head`, `_iter_verified_batches`, `build_completed_run_scientific_models_analysis` | Head alone does not prove completion or event authenticity; science uses finalized owner ledgers, not journal-derived knowledge. |
| `src/api/routes/{organization,delegation_representation,diplomacy,dispute,trade_networks,supply_chains,scientific_models,macro_society}.py` | Existing reader dependencies and bounded snapshot selection | Reuse configured readers and existing artifact-specific error conventions. |
| `src/persistence/{organization,delegation_representation,diplomacy,dispute,macro_society,scientific_models}_filesystem.py` | Existing verified loads, including `_load`, `_snapshot`, `read_snapshot` | Some narrow readers page only; a verified one-read projection needs a public read-only snapshot method. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/api/observer_v4_retained.py`, `src/api/observer_v4_schemas.py` | Create/modify | One explicit adapter per pair, with per-source completeness, exact terminal rules and strict allowlists. |
| `src/simulation/{organization,delegation_representation,diplomacy,dispute,macro_society}_ports.py`, matching `src/persistence/*_filesystem.py` | Modify | Add a narrow `read_snapshot` operation to the existing filesystem read implementations and observer-facing read protocols, delegating to their verified loads. Keep existing callers and injected legacy port implementations compatible (use separate protocols for the extended operation). |
| `src/simulation/{trade_networks,supply_chain,scientific_models}_ports.py`, `src/persistence/{trade_networks,supply_chain,scientific_models}_filesystem.py` | Modify | Expose optional verified evidence-anchor metadata on each already-selected immutable publication. |
| `src/simulation/observer_evidence_anchor.py`, `src/simulation/replay.py`, `src/experiments/{trade_networks,supply_chain,scientific_models}_publication.py` | Create/modify | Define the optional publication anchor and verify committed input ranges for trusted completed-run publication. |
| `tests/unit/test_observer_v4_retained.py` | Create | Use existing canonical encoders, stores and completed-run builders for every family. |

## Task 5: Project the eight research families at proved boundaries

### Row and source contracts

All pairs below require debug authorization. Fields listed are exact apart from `key`.

| Family and channel | Source and scope | Row key and fields |
|---|---|---|
| `organizations` — `ANALYTICAL` | `OrganizationSnapshot.candidates`; at the retained `generated_tick` boundary. | `organization_id` key; `organization_id`, `status`, `first_tick`, `last_tick`. No analyzed roster or organization authority. |
| `representatives` — `SUBJECTIVE` | `DelegationRepresentationSnapshot.mandates`; at retained `generated_tick`. | `mandate_id` key; `mandate_id`, `owner_token`, `principal_kind`, nullable `principal_token`, `representative_token`, `scope_kind`, `status`, `recognition_basis`. No inferred permission. |
| `agreements` — `SUBJECTIVE` | `DiplomacySnapshot.instruments` filtered to `instrument_kind="agreement"`, and all retained `treaties` including the ceasefire treaty subject; only at its retained `window_end` boundary, normalized using the producer convention. V1 documents without `treaties` still expose instruments. | Discriminated `record_kind` (`instrument`, `treaty`); key qualifies source ID with kind; common `record_id`, `owner_token`, `party_tokens`; instrument adds `instrument_kind`, `term_kind`; treaty adds `subject_kind`, `status`, `current_version_id`. Nothing binds an agent. |
| `disputes` — `SUBJECTIVE` | `DisputeSnapshot.claims`; at retained `ref.generated_tick`. Only attributed claim rows, no coalesced case status, detached alignment or verdict. | `claim_id` key; `claim_id`, `case_ref`, `claimant_id`, `respondent_id`, `role`, `claim_kind`, `polarity`, `evidence_count`. |
| `trade` — `ANALYTICAL` | `TradeNetworksSnapshot.corridors`; only at the publication's verified terminal boundary. | Source `corridor_id` key qualified by `window_index`; `corridor_id`, `window_index`, `origin_id` from `from_location_id`, `destination_id` from `to_location_id`, and source `transfer_count`. The IDs are evidence anchors in this channel, not proof of objective routes or location membership. |
| `supply-networks` — `ANALYTICAL` | `SupplyChainSnapshot.edges`; only at the publication's verified terminal boundary. | `edge_token` qualified by `window_index`; `edge_token`, `window_index`, `from_kind`, `from_token`, `to_kind`, `to_token`, `edge_kind`, `observed_count`, `completed_count`. |
| `scientific-models` — `SUBJECTIVE` | `ScientificModelsSnapshot.models`; only at the owner inventory's digest-bound finalized cursor. No calibration or observed outcomes. | Qualified owner/model token key; `owner_token`, `model_token`, `hypothesis_token`, `target_kind`, `horizon_ticks`, `predictor_variant`, `lifecycle`. No prose, private observation, or objective correctness. |
| `macro-society-analytics` — `ANALYTICAL` | `MacroSocietySnapshot.windows`; only at its verified `generated_tick` boundary. | `window_index` key, zero-padded decimal for stable lexical order; `window_index`, `tick_start`, `tick_end`, `candidate_count` derived from the count of retained window candidate IDs, `overlap_person_count`, `known_person_count`. No membership IDs or identity join. |

### Implementation Steps

1. Extend filesystem readers to expose one verified snapshot read, no unbounded page reassembly or file access from API. Apply limits before decoding or allocating the whole file: on the V4 path read at most limit plus one byte on the open file handle (selection metadata 256 KiB, snapshot the smaller of 8 MiB and any existing source limit, anchor 1 KiB); keep existing row caps. Validate canonical bytes, run, schema and published digest. Reuse each store's default selection when no publication is provided; that default is not a nearest historical match. An explicit publication reads that exact ID only. Without a revision, a missing selection returns `not_captured/source_missing`; with a pinned revision use Task 1’s conflict behavior. Limit work to one metadata selection, one snapshot, and at most one anchor. Task 6 runs the synchronous read in an admission-bounded worker and accounts for it until completion.
2. Use verified full-boundary cursor `B` or last-event alias normalized to full `B`. An unfinished event prefix is `outside_coverage/boundary_not_retained`. Use `generated_tick` (organizations, representatives, macro-society), `ref.generated_tick` (disputes) and `window_end` (agreements) directly as boundary counts: the served producer convention is `runner_result.ticks_committed` (`research_runner.cli` and `experiments.delegation_representation_harvest`). A macro row with a nominal `tick_end >= B` describes an open source window: omit that row and set coverage to partial; never move the end earlier. For scientific models use only a publication tied to a completed owner inventory at `B`; `finalized_through_tick` is a caller-supplied label in the old builder and is not proof on its own. Provide the same digest-bound anchor from step 3 at the trusted scientific-model completed-run publisher, with `boundary_tick = runner_result.ticks_committed` and verify that no source observation or revision uses an event at or after `B`. Do not serialize or expose those source facts. Test every convention with an actual completed execution and last committed event at `B-1`. Reject rows from publications beyond the certified input horizon; never use row creation/effective time or `last_tick` to recover mutable older status. If a format cannot prove a boundary, return `outside_coverage/unprovable_as_of`. Never choose earlier evidence as current, or select earlier rows out of a later status-bearing snapshot.
3. For trade, supply and science, define canonical `observer-evidence-anchor-v1` metadata `{schema_version,run_id,publication_id,publication_digest,boundary_tick,predecessor_commit_hash}`. Give each existing publication module an explicit programmatic completed-run entry point, called with the native `SimulationRunnerResult`, `RunControlRepository` and read-only `ReplayService`; derive run ID only from the result. Require a `COMPLETED` run-control record for that ID, no active lease, matching terminal `ticks_committed` in control, result and pinned journal head, and a non-null final commit at `B > 0`. A zero-tick bootstrap remains seekable but cannot supply this publication anchor. Verify inputs before publication, with no caller-supplied ledger/event/analysis overrides. For trade/supply, factor a read-only verified committed-range reader from the existing commit/span verifier; read `[0, B)` in bounded pages and verify against the pinned final commit before executing the native completed-run harvest. Any family inputs required for the selected rows must come from the same native result and validated stored config. For science, use `build_completed_run_scientific_models_analysis` on the native finalized result's `scientific_model_ledgers`; validate the inventory/evidence horizon independently of objective event verification. No new CLI or automatic capture.
4. Write an immutable `observer-evidence-anchor-v1/<publication_digest>.json` under the existing run store directory only after the publication is committed. Reuse the store's single-writer lock or an atomic no-replace operation; a retry may accept byte-identical content but must never overwrite a different anchor. An interrupted or legacy publication with no anchor is `unprovable_as_of`; exposed legacy endpoints remain unchanged. At read time validate anchor run, publication and digest and compare its boundary/hash with Task 3's cursor-only proof. A legitimate different boundary is `boundary_not_retained`; a conflicting hash at the same boundary is `observer_v4_source_invalid`. Do not serialize the anchor or alter published snapshot encodings.
5. Use normalized capture coverage: map source complete or observed=expected with reliable presence to `complete`; preserve partial/thinned/truncated evidence as `partial` and map source-missing evidence to `not_captured`. A publication that marks absence of a relevant evidence lane cannot attest zero rows. Exact coverage means an exact retained publication boundary, not continuous coverage of all ticks or objective truth; macro, trade and supply rows can describe several marked source windows within that publication. Do not construct a window from an index or infer missing history from neighboring points.
6. Build typed fields by explicit projection, never a source document dump. Keep participants and opaque source tokens in the restricted channel at every output boundary; do not join to ordinary body/agent IDs or combine different authority rows. Validate all IDs and array bounds; when partial or missing, do not synthesize filler. Apply Task 1 revision and paging.

### Error Handling and Logging

Closed outcomes only: unconfigured, missing, boundary mismatch, unprovable, source corruption or work budget. Source exceptions must not log source paths, tokens, content, personal claims, values or payload fragments. Return 503 for digest/shape/corruption instead of watering it down to `not_captured`.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_retained.py -q`. For each family publish through its real encoder/store and request at the producer boundary, `B-1`, `B+1` and an unfinished prefix. Include v1/v2 diplomacy, old organization snapshots, explicit nondefault publications, partial vs known empty, disappearing/replaced pinned publication, and oversized bytes rejected before decoding. For trade/supply/science exercise actual finalized inputs, same-tick different-run and nonterminal rejection, misleading labels, missing and conflicting anchors, and crash/retry/restart. Change later evidence and verify earlier covered projections cannot change or expose it. Check exact allowlists and never expose raw source records.

## Phase Risks and Mitigations

- Evidence labels are easily mistaken for observed-at clocks. Tie reads to explicit finalized proof; leave gaps visible.
- Some stores replace the active snapshot or have historical limits. Pin one verified source per response, fail on revision drift, and document what the backing store actually retains.

## Phase Completion Checklist

- Every pair projects through its existing verified store with correct boundary and coverage.
- Record verified completion only in `index.md`.
