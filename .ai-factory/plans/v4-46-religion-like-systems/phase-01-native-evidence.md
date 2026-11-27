# Phase 1: Study contract and native evidence

Plan: [index.md](index.md)
Tasks: 1–3
Depends on: none

## Objective
Project eight independently inspectable analytical lanes from guarded, finalized native owner state, with exact researcher coding and no simulation writes.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner.py` | `_assert_finalized_boundary_ready`, `export_ideology_belief_boundary`, `export_organization_lineage_boundary` | Existing terminal-compatible guard, receipt validation, living roster and narrow read surfaces. |
| `src/simulation/agent_runtime.py`, `src/simulation/run_control.py` | `AgentRuntime.export_runtime_checkpoint`, `AgentRuntimeCheckpoint` | Relevant ledger fields already exist; a full checkpoint must stay inside trusted simulation code. |
| `src/agents/cognition/cultural_narratives.py`, `social_conventions.py`, `symbolic_language.py`, `social_norms.py`, `institution_concepts.py`, `group_formation.py`, `offices.py` (all under `src/agents/cognition/`) | Seven native ledgers listed below | Preserve their epistemic scope and use committed retained content. Narrative feeds two separately coded lanes. |
| `src/analysis/social_convention_metrics.py` | Convention proxy calculation | Descriptive baseline only: an ordinary repeated habit may satisfy a proxy, so V4-46 requires an explicit selector and retained observed recurrence. |
| `src/agents/cognition/social_conventions.py`, `src/world/_perception.py` | `_lineage`, `_apply_meeting_evidence`, `_copy_prior_events` | Convention evidence uses the observation tick; a source event ref is not an event-time clock. Fallback refs are owner-local. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/religion_like_evidence.py` | Create | Immutable study, source-reference, coverage, boundary and series contracts; exact selector normalization and typed native adapters. |
| `src/simulation/runner.py` | Modify | One inspect-only finalized boundary export; no writer, configuration, or callback changes. |
| `tests/unit/test_religion_like_evidence.py`, `tests/unit/test_religion_like_boundary.py` | Create | Study contract, all source adapters and boundary integration. |

## Task 1: Define versioned study inputs and detached evidence contracts

### Intent
Let researchers select exact motifs and conditions, run multiple profiles, and reproduce the same study unambiguously.

### Implementation Steps
1. Create public submodule `simulation.religion_like_evidence` with frozen slotted DTOs `ReligionLikeStudy`, `ReligionLikeSelector`, `ReligionLikeProfile`, `NativeSourceRef`, `CodedEvidenceRow`, `OwnerLaneCoverage`, `ReligionLikeBoundary` and `ReligionLikeSeries`. Expose explicit `__all__`. Keep names and types confined to research.
2. Specify `religion-like-study-v1`: each selector is `(selector_id, lane, source_key)` with the exact source key shape in Task 2. A profile is `(profile_id, selector_ids, required_lanes, min_distinct_lanes, min_owners, min_ritual_ticks)`. Selectors listed in a profile express the researcher's hypothesized association; same-owner co-occurrence tests that association but supplies no native causal relationship. Separate unrelated possible systems into different profiles. Use exact Python argument and tuple types, exact enum/string values and exact integers (reject bools); researcher IDs match `[a-z][a-z0-9_-]{0,63}`. Require 1–256 selectors and 1–16 profiles, unique IDs per namespace, nonempty unique references resolved within this study, and no duplicate `(lane, source_key)` selectors. Require a nonempty selected lane set; all required lanes must be selected; minimum distinct lanes is `[3, number of selected lanes]`, and cannot be below the required-lane count. Required lanes must include at least one of myths/rituals/symbols/historical narratives and at least one of norms/institutions/identity/authority roles. `min_owners` is `[1,256]`; require `min_ritual_ticks` in `[2,32]` if rituals selected, otherwise require `None`. A profile may not map the same narrative fingerprint both to myth and historical narrative; reject this at construction. Multiple profiles may code a fingerprint differently.
3. Append required `lineage_anchor_lanes` to each profile: a nonempty unique subset of its `required_lanes`, limited to `myths`, `historical_narratives`, `symbols`, `institutions`, `identity` and `authority_roles`. Ritual and norm rows never suffice to link two bundles. Canonicalize unordered field collections (selector/profile IDs, references, required and anchor lanes) by lexical order; retain native ordering where it carries meaning. Serialize to compact sorted-key UTF-8 JSON and hash with SHA-256; include the version and every criterion. No file input, implicit defaults, or free-text matching. Source key parts are exact (reject leading/trailing whitespace, do not normalize), bounded to 128 UTF-8 bytes per token, `None` only when the native shape allows it, and checked against the native type/schema in Task 2. Validate native IDs and digests against native grammars and document authoring shapes. `variant_key = selector_id`; changing a source key changes the study digest.
4. `NativeSourceRef` is `(run_id, owner_id, source_kind, native_id)`. Key `CodedEvidenceRow` by `(lane, selector_id, source_ref)`. Its closed payload is `refs`, `record_refs`, `observation_witnesses`, `narrative_parents`, `first_tick` and `sense_revision`. `refs` is a sorted tuple of `(kind, ref_id)` with kind from `evidence`, `observation_lineage`, `event`, `memory`, `reconstruction`, `declared_root`, `authority`. Historical `record_refs` are sorted `(record_id, observed_revision, role)` tuples from `NarrativeRecordRef`. Observation witnesses are unique `(observation_tick, lineage_ref)` pairs for conventions only; narrative parents are narrative refs qualified by the child's run and owner. `first_tick` is narrative-only, `sense_revision` symbol-only. Reject nonempty or non-`None` fields outside the applicable lane, foreign keys, duplicate entries, and tick-valued observations outside `[0,boundary_tick)`. Equal native refs in different lanes do not count as independent corroboration.
5. `OwnerLaneCoverage(owner_id, lane, status, reason_code)` admits `observed_retained/None` (including observed empty), `partial_retained/native_pruned`, and `unavailable` with `owner_missing`, `owner_inactive`, `ledger_unavailable`, or `ledger_unsupported`. A `None` ledger can mean the mode is off or simply has not produced a ledger by this boundary; do not guess. A partial lane can have positive rows; an unavailable lane cannot. Preserve run/tick/revision, study digest, living roster, sorted rows and coverage in `ReligionLikeBoundary`. `ReligionLikeSeries` adds final committed tick and optional seal reason; boundaries form a contiguous prefix starting at 0, never beyond that tick.
6. Add `ReligionLikeBoundary.canonical_payload()` for detached primitive data only and `capture_charge() -> tuple[int, int]` for atomic units and exact UTF-8 byte length. Use compact JSON with sorted keys and consistent encoding; no debug representation or serialization of checkpoint data. Charge one unit for each boundary, roster entry, coverage row, coded row, nested ref, parent or witness. Task 6 must use this method for quota accounting.

### Required Interfaces and Contracts
- Versioned Python input; no runner schema change. Study and DTO construction must detach inputs and enforce duplicate/foreign run, owner, lane/selector and future-witness constraints; recheck study-specific cross-references in the report builder because a boundary only carries a digest.
- Native `None` is unavailable; do not guess disabled versus supported-but-unavailable where runtime checkpoint cannot distinguish. Explicitly observed empty remains distinguishable from `None`.

### Requirement Evidence
Original Request — researcher-defined criteria and narrow claims; architecture — Key Principles and V4-45 seam.

### Error Handling and Logging
Pure validation with a closed `ReligionLikeEvidenceError.reason_code` and payload-free messages. No per-row logs.

### Tests and Verification
In `tests/unit/test_religion_like_evidence.py`, exercise invalid lane/provenance shapes, type coercion, duplicate and unknown selectors, unsafe pair-only profiles, anchor subset rules, dual narrative coding, threshold bounds, permutation-stable digest, digest changes on anchor/criteria/selector edits, and independent verification of byte/atomic charge including nested refs. Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_evidence.py -q`; expect accepted studies exactly reflect declared profiles.

### Acceptance Criteria
Profiles are deterministic and express differing evidence combinations without a default definition or a two-lane ritual/story shortcut.

## Task 2: Project all eight native evidence lanes

### Intent
Use existing owner-scoped evidence without treating native labels, authority, testimony, or overlapping roots as proof.

### Implementation Steps
1. Add pure `project_religion_like_owner(checkpoint, *, run_id, owner_id, boundary_tick, study)` in `religion_like_evidence.py`. Check expected checkpoint and ledger owners and types. Index selectors by `(lane, source_key)` once per boundary and reuse across owners. Inspect only lanes selected by at least one profile. No generic reflection over arbitrary fields: use the exact lane dispatch below. Rows that fail a native eligibility filter remain unclassified, never negative evidence about an agent's beliefs. Retain distinct native rows even when they map to one selector; dedupe only identical projections at the same owner boundary.
2. Use the following selectors and gates; enum fields are their exact `.value`, optional values use `None`, IDs/digests are exact opaque strings. Retain no unstructured content.

| Lane / `source_kind` | Checkpoint field and exact key | Eligibility, native ID and provenance |
|---|---|---|
| `myths` / `narrative` | `cultural_narratives.variants`; `(content_fingerprint,)` | `NarrativeStatus.ACTIVE`, explicit myth selector, `repetition_count >= 2` and at least one retained `NarrativeEvidenceItem`; ID `variant_id`. Retain native `first_tick`, parent variant IDs, source event/memory/reconstruction refs and root when present as typed opaque claims. Repetition is descriptive, not independent corroboration or historical disproof. |
| `historical_narratives` / `narrative` | Same rows and fingerprint shape; separately coded | `ACTIVE` and at least one native source event ID or `record_refs` entry; retain the same narrative ID, parent refs, `first_tick`, and typed event/record refs. This is a claimed historical anchor; no event alignment or historical truth claim. |
| `rituals` / `convention` | `social_conventions.beliefs`; `(situation, usual_action, location_id, day_phase, counterpart_class, counterpart_id)` from `ConventionContent` | `ConventionStatus.ACTIVE`; ID `belief_id`; retain only `OBSERVED` evidence `(observation_tick, lineage_ref)` with `observation_tick < boundary_tick`. Use `ConventionEvidenceItem.tick` as stored, never derive an event tick from the ref. Fallback refs are scoped to the owner/source. Retelling and memory alone cannot pass. |
| `symbols` / `symbolic_composition` | `symbolic_language.compositions`; `(kind, first_part, second_part, referent_kind)` | `SymbolicStatus.ACTIVE` with an actual `referent_hypothesis`; ID `composition_id`; retain `sense_revision` and symbolic evidence IDs. Two different observed referent kinds need different selectors even for the same surface; revision is owner-local and not a cross-owner equivalence. No visibility or uptake inferred from inscriptions or delivery. |
| `norms` / `norm` | `social_norms.beliefs`; `(pattern, expectation, context.location_id, context.counterpart_id)` | `NormStatus.ACTIVE`; if context has a `window_until_tick`, exclude when latest observation tick (`boundary_tick - 1`) exceeds it. ID `belief_id`; retain typed evidence IDs and distinguish normative expectation from observed behavior. |
| `institutions` / `institution_concept` | `institution_concepts.concepts`; `(anchor_digest,)` for an exact member of `anchor_digests` | `InstitutionConceptStatus.RECOGNIZED`, positive procedure recurrence, and a retained procedure-recurrence evidence item with the exact selected anchor. ID `concept_id`; preserve qualifying evidence IDs/lineage refs. Multiple selected anchors may point to the same concept; those are never multiple distinct lanes. |
| `identity` / `group_membership` | `group_formation.beliefs`; `(stance, *sorted_member_ids)` | `GroupStatus.ACTIVE`, `GroupStance.WE`, `social_evidence=True` and owner in the member set. ID `belief_id`; retain founding evidence refs available on the belief. This is an owner-held “we” belief, not a declaration of faith, inferred affiliation from co-location, or objective membership. |
| `authority_roles` / `office` | `office_concepts.concepts`; `(function, context_key, authority_kind)` | `OfficeConceptStatus.RECOGNIZED` and positive matching authority belief with at least one evidence ID resolving inside the concept's retained `evidence`. ID `office_id`; retain authority/evidence IDs, role context and vacancy/contestation only as context if retained, never as permissions. Disputed/non-recognized office states cannot qualify. |

3. Keep provenance tagged by kind and implicitly qualified by the row's run/owner when native refs are owner-local. Never treat bare IDs, declared roots, or shared byproducts (such as a convention reused by an institution concept) as corroboration. Parse neither narrative prose nor belief labels; export only refs used by coded rows. Mark the office lane `partial_retained/native_pruned` when a selected recognized concept has a positive matching authority with any unresolved evidence ID and reports evidence pruning. Emit a positive row only when at least one evidence ID resolves, include only resolved IDs, and keep the partial status even when a positive row survives. Without a pruning signal, an unresolved positive authority still cannot qualify without a resolved ref; retained coverage makes no claims about history before the retained data.
4. Reject nested native owner mismatches, mixed run refs (where the native source carries run identity), and ticks beyond the boundary. Precharge native scans across living owners at 8,192 inspected entities per boundary (native rows, nested evidence/anchors inspected and normalized records). Reject before crossing the cap; match costs are bounded by the indexed study. No per-row reconstruction, expensive history load, or prior-world-event scan.

### Required Interfaces and Contracts
- The export reports existing belief, provenance and observed recurrence, not verified myth, sacred symbolism, permission, factual history or group membership.
- No reactivation of retired owners; Phase 2 establishes the endpoint denominator.

### Requirement Evidence
Original Request — eight distinct lanes; architecture — owner-scoped cognition and testimony. Codebook mapping is analytical; native source eligibility is bounded by the table.

### Error Handling and Logging
Pure adapter reports closed `owner_mismatch`, `native_tick_mismatch`, and `boundary_budget` errors. An absent/unsupported ledger gets a coverage row, and no raw native data is logged.

### Tests and Verification
In `tests/unit/test_religion_like_evidence.py`, use real native DTO fixtures for all lanes. Verify conflicting symbol senses, myth vs historical anchor, convention witnesses by channel, inactive/expired norms, institution anchor mismatch, inferred/outgroup identity rejection, recognized vs disputed office and pruned refs, no cross-lane double use of one narrative, corrupt owner/tick refusal, and duplicate/budget checks. Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_evidence.py -q`; expect all eight input adapters to be exercised.

### Acceptance Criteria
Every coded lane reports a traceable exact source. An unmatched, unavailable, or retained-empty source cannot be silently replaced with other owners' or analytical evidence.

## Task 3: Export guarded finalized boundaries

### Intent
Collect comparable owner portfolios from the real runner without changing world, cognition, publication or checkpoint state.

### Implementation Steps
1. Add `SimulationRunner.export_religion_like_boundary(*, study: ReligionLikeStudy) -> ReligionLikeBoundary` in `src/simulation/runner.py` using forward/type-only annotations and local imports following `export_ideology_belief_boundary`. Call `_assert_finalized_boundary_ready(allow_terminal=True)` before sampling. For boundary >0 require last finalized receipt with `tick == boundary-1`, matching `resulting_tick`, engine revision and detached objective hash; boundary 0 requires no committed receipt. Do not call `export_finalized_research_boundary` (exports all prior events and fork state).
2. Use ordered registrations and detached physical bodies to identify owners with `LifeStatus.ALIVE`. Require each registration to resolve to exactly one body and reject duplicate registered owner/body keys. Map runtimes by `AgentId`. For each living owner with an active runtime, call `export_runtime_checkpoint` once and immediately project; emit `owner_missing` for absent runtime or `owner_inactive` for a non-active runtime. Exclude dead bodies from the living denominator. Bound the living roster to 256; accept an empty living roster explicitly. Keep native objects private to the runner and projection seam.
3. Construct and sort the boundary; validate no duplicate per-owner lane status, no duplicate coded row keys and complete coverage matrix for the selected lanes over the living roster. Return the detached object. Use the established finalized guard for durable cursors/publication; do not install callbacks, call observer/persistence directly, or expand fork eligibility.

### Required Interfaces and Contracts
- No raw events, native checkpoints, ledgers, world snapshots or secrets in the returned object. No migration, runner-config field, checkpoint serialization or public HTTP surface.

### Requirement Evidence
Architecture — objective authority, outer composition, and V4-45 finalized evidence precedent.

### Error Handling and Logging
Raise the existing guard error at unready boundaries and `ReligionLikeEvidenceError` for receipt/roster corruption or limit breaches. Successful DEBUG metadata: run ID, boundary tick, observed owner count and coded row count only. Never log payloads, source refs or codebook entries.

### Tests and Verification
In `tests/unit/test_religion_like_boundary.py`, use real `SimulationRunner` at initial, ordinary, and post-`finish_run` finalized boundaries; check pending/mismatch rejection, missing/unsupported vs empty coverage, terminal-owner exclusion, idempotent repeated reads and no mutation/invocation. Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_boundary.py tests/unit/test_religion_like_evidence.py -q`; expect no unguarded or cross-owner export.

### Acceptance Criteria
Only finalized, detached evidence leaves the runner. Capture preserves all existing lifecycle, fork and world contracts.

## Phase Risks and Mitigations
- Native classes use opaque digests or domain-specific values. Author typed exact selectors and document native retained scope instead of adding NLP or inferring meaning from labels.
- Some native lanes will be sparse or unavailable under default configurations. Make this visible without enabling cognition automatically.

## Phase Completion Checklist
- Tasks 1–3 meet their contract and pass focused verification.
- Update only the task ledger in `index.md`.
