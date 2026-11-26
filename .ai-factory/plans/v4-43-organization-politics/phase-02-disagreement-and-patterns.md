# Phase 2: Disagreement and faction-like patterns

Plan: [index.md](index.md)  
Tasks: 4–5  
Depends on: Tasks 1–3

## Objective

Identify explicit rival proposals and four kinds of dispute within an
evidence-qualified organization window, and infer faction-like patterns from
independent alliance and issue-position lanes.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/analysis/organization_evidence.py`, `organization_detection.py`, `organization_identity.py` (same package) | `build_organization_windows`, `detect_organization_candidates_with_contributors`, `assign_organization_identities` | Existing window identity with exact owner/concept contributions |
| `src/analysis/offices.py` | `OfficeSnapshotRow`, `align_office_roles` | Align a role by function and context |
| `src/agents/cognition/organization_agency.py` | `_position_counts`, `generate_organization_agency_proposal` | Runtime tallies are not proposal-isolated and autonomous generation is single-active per local concept; use committed declarations independently |
| `src/agents/cognition/organization_operations_communication.py` | `OrganizationOperationClaim`, `_claim_for_assignment`, `_claim_for_procedure` | Closed acts and opaque target/authority refs; an unanchored procedure claim does not qualify |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/organization_politics_issues.py` | Create | Scope joins, proposal timeline, active stances, dispute rows and coverage |
| `src/analysis/organization_politics_factions.py` | Create | Alliance graph and deterministic evidence-qualified clusters |
| `src/experiments/organization_politics_capture.py` | Modify Task 3 file | Adapt detached scope facts and receipts into pure calculator inputs |
| `tests/unit/test_organization_politics_issues.py`, `tests/unit/test_organization_politics_factions.py` | Create | Truth-table, adversarial joins and ordering tests |

## Task 4: Resolve exact issues and classify disagreements

### Implementation Steps and Contracts
1. Adapt captured organization facts to `OrganizationWindowEvidence` in
   `analysis`. For `[start, stop)` use only scope sampled at boundary `start`,
   set the existing detector's `end_tick=stop-1`, and preserve the absolute
   window index even if preceding windows were empty. Run
   `detect_organization_candidates_with_contributors` over the resulting
   opening views, then `assign_organization_identities`. Use the actual
   `(window_index, candidate_key, owner_id, concept_id)` contributor tuples
   and `candidate_ids` map; do not mint a separate organization identity.
   Qualify each actor against the frozen candidate and its contributing concept
   in the boundary immediately before the receipt tick is resolved (boundary
   `tick`). Use the same check for help. Require exactly one shared candidate,
   or exactly one after filtering by an explicit
   token that resolves uniquely in the receiving scope. A supplied unresolved
   token never falls back to an unqualified guess. Don't use final-window
   member overlap, future scope or display labels to pick a candidate.
   A label token is resolved against the addressee's preceding scope; retain
   only its digest in the detached view and require unique local resolution
   before intersecting candidate identities.
   Unmatched or ambiguous evidence is counted and excluded. New organizations
   can first qualify at the next opening boundary. Mid-window loss prevents
   later attribution but cannot retroactively erase an earlier witness.
   If an opening view has over 128 owner/concept contributions, skip detection
   for it and mark an explicit work-limit gap. A candidate with over 128
   resolved people or over 512 scoped receipts is excluded for the window
   with the same coverage status. Apply a shared run budget of 1,000,000
   candidate comparisons (input pairs, issue tuples and clique expansion
   checks); debit before each comparison. An exhausted global budget returns
   `report_error` with `analysis_work_limit` and no partial artifact.
2. Replay direct agency declarations in commit order within the window.
   Scope proposal identity by `(organization, proposal_ref)` and the
   prevailing revision by the first valid `propose` followed by proposer
   `amend` with exactly next revision. Repeated identical opens by the same
   speaker are duplicates; incompatible opens on the same ref invalidate that
   ref in the window. Use a validation pass before emitting findings so a
   poisoned ref contributes no earlier comparison. A proposer's `withdraw` closes its proposal on the
   declared projection; other withdrawals clear only that actor's stance.
   An identical repeated open cannot reactivate a withdrawn proposal.
   Other valid current-revision `support`, `oppose`, and `abstain` replace
   that actor's prior position, keyed by both proposal and revision. A stale,
   future or unknown revision cannot borrow support. Same-tick processing
   follows committed occurrence order, never event-ID lexical order. State
   resets at a window boundary; report missing starts as unresolved. Describe
   this as a window-local declaration history; don't infer authoritative
   decision or expiry from a witness's silence.
3. Evaluate the following predicates at the end of each committed tick for
   simultaneous alternatives. Collapse identical findings to one row per
   window and key, keeping the earliest qualifying tick, canonical witness
   set, and last qualifying tick. A restatement by the same actor or a
   declared relay never supplies an independent root.

   | Kind | Required comparison | Exclusions |
   |---|---|---|
   | `competing_proposals` | Two distinct, concurrently open proposal refs by different speakers, same exact `(domain, target_ref, procedure_ref)` with a target or procedure anchor, distinct terms, and two independent explicit actors taking opposite sides (each supports one current revision and opposes the other). | A later revision of the same proposal, opaque terms alone, unanchored similarity, or mere co-occurrence. |
   | `role_competition` | Same unambiguous aligned office; two independent `assign` declarations with `assigned` or `claimed`, each naming a different resolved person, plus a separate direct `assign/disputed` or `remove/removed` challenge naming one of those alternatives. Retain both positive nominations and the challenge. | Unaligned office refs, two unrelated roles, or two candidates without an explicit challenge. Exclude the exact successor pair already classified below at that tick. |
   | `resource_dispute` | Same uniquely resolved `item`/`resource` anchor; direct `authorize_control/recognized` versus `revoke_control/former` or `authorize_control/disputed` from different speakers. | Shared-use differences, transfer alone, same speaker retraction and ungrounded resource name. |
   | `succession_dispute` | Same unambiguous aligned office, previously uniquely attributed incumbent from uncontested `assign/assigned` in the window, then a committed death for that exact person, then two different resolved successor nominations from different speakers for that office. | Prior vacancy with unknown incumbent, assignments predating the transition, death alone, a single candidate or later window guessed incumbent. |
   | `procedural_conflict` | Same uniquely resolved, recognized, record-backed procedure: direct `invoke_procedure/recognized` versus direct `invoke_procedure/disputed` by different speakers. Both use `anchor_kind="artifact"` and `anchor_ref=organization_operation_ref(record_anchor_id, namespace="anchor")`; the record and procedure must share the exact anchor in the scoped concept. | An `authority_ref` alone, an unbacked procedure anchor, failure to execute, different procedures, or proposal opposition alone. |

4. Resolve physical and person refs by the existing `organization_operation_ref`
   namespaces. Resolve a role only through a unique `role_signature` match to
   an office linked to the scoped organization; match the nominated person
    independently against that organization's attributed people.
    Collapse equivalent owner-local offices with `align_office_roles` only on
   unambiguous function/context. Reject collisions. Use existing permit-free
   speech fields as research evidence, never as permission checks.
   Keep latest attributed nomination per actor/role; `remove` retires that
   actor's matching nomination and can be a separate actor's challenge, but
   does not erase another person's claim. Track latest attributed claim for
   each `(actor, resource/procedure key)`; ignoring unknowns must not turn them
   into endorsements. Opposing speakers and evidence stay visible even where
   their positions cannot be independently verified as true.
5. Use closed comparison tuples: rival proposals use `(domain, target_ref,
   procedure_ref, ordered (proposal_ref, revision) pair)`; role competition
   uses `(aligned_role_key, sorted nominee_ids)`; resource dispute uses
   `(anchor_kind, anchor_key)`; succession uses `(aligned_role_key,
   deceased_person_id, death_event_id, sorted nominee_ids)`; procedural
   conflict uses `(procedure_key,)`. Null is permitted only for the rival
   proposal target/procedure fields, with at least one grounded field.
   Derive an issue ID from the canonical tuple `(run_id, organization_id,
   window_start, kind, comparison_key)` with a full lowercase SHA-256 digest.
6. Expose `classify_organization_politics` returning sorted `PoliticsIssueRow`
   and exact current-revision declaration positions as of each covered window
   end for Task 5. Include closed coverage/denominator rows by kind for
   `ambiguous_organization`, `unresolved_anchor`, `unresolved_revision`,
   `shared_or_relayed_root`, `pruned_context`, `insufficient_evidence` and
   `analysis_work_limit` (including candidate/people caps).

### Requirement Evidence, Logging and Verification
- Original Request: five issue kinds; `.ai-factory/ARCHITECTURE.md` →
  V4-03/04/05 and owner-local office semantics. A label, count, generic disputed
  status, opaque terms hash, or physical receipt is insufficient by itself.
- No per-declaration logs; report reason counts via Task 6.
- `test_organization_politics_issues.py`: one positive and near miss per table
  row, actor and root dedup, two revision-1 proposals, amendments and withdrawal,
  repeated candidate/office ties, cross-window turns, same-tick changes,
  conflicting reused roots, a mid-window join that cannot backfill attribution,
  work-limit edges, and matching procedure anchors versus authority-only
  lookalikes. Confirm overlapping candidate evidence is
  attributed once or excluded; no substitute identity after a split.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_issues.py -q`.
  Accept only independent, exact, reproducibly ordered findings.

## Task 5: Derive faction-like patterns from two evidence lanes

### Implementation Steps and Contracts
1. In `organization_politics_factions`, define `derive_organization_politics_patterns`.
   Partition by organization/window. Keep actor pairs only when both qualify
   for the same organization in their help receipts and issue evidence.
   Alliance proxy requires at least two distinct positive `Helped` occurrences
   in the window on distinct ticks, with at least one in each direction.
   Record the lexicographically earliest canonical pair of qualifying witnesses
   ordered by `(tick, event_id)`. Do not reuse agency declarations as help.
2. Independently compare effective explicit `support`/`oppose` positions
   from Task 4 on the same still-open proposal revision. Keep an edge if the
   pair aligns on at least one exact proposition and has no opposition mismatch
   on any exact proposition both agents took a stance on. Unknown, withdrawn,
   stale, abstained and missing positions contribute neither alignment nor
   opposition. Each qualifying edge carries sorted aligned issue keys and
   both sets of independent witnesses.
3. For each qualified graph vertex in sorted actor order, start a candidate
   with that seed. Iterate all other vertices in sorted order; add one only
   when adjacent to every current member and the intersection of aligned
   proposition keys across all candidate edges would remain nonempty. For the
   first addition use the seed edge's keys as the intersection. Keep size ≥2;
   collapse duplicate sets and drop strict subsets of retained sets. This
   bounded deterministic search reports observed complete-link patterns,
   not every possible clique. Keep overlap across retained sets; never assign
   membership or promote these results to lasting identity.
4. Emit sorted frozen `PoliticsPatternRow` with content-addressed ID scoped
   to run/organization/window and sorted people and shared proposition keys,
   pair witness counts and canonical links. No persistent lineage, names,
   political party types or faction score. Report complete/partial inputs
   and counters for alliance-only and alignment-only excluded pairs.

### Requirement Evidence, Logging and Verification
- Original Request: alliances **and** issue positions generate patterns
  analytically. M8 and `ARCHITECTURE.md` forbid cognition feedback. The
  calculator is pure and silent; only the research wrapper logs safe counts.
- `test_organization_politics_factions.py`: two evidence lanes required;
  one-way or zero-help, proximity or vote-only do not qualify; shared issue
  intersection, opposite positions, triangle vs transitive chain, overlapping
  candidates, withdrawal, empty capture, duplicates and order invariance.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_factions.py -q`.
  Accept only windows with reciprocal help and exact shared positions, and no
  chain grouping without qualified pair evidence.

## Phase Risks and Mitigations

- Owner-local joins can create accidental cross-organization disputes:
  use exact contributors, preceding-boundary scope and explicit exclusions.
- Positions on unrelated revision-1 proposals currently mix in an owner
  tally; neither the research classifier nor factions consume those tallies.
- Meaning is not proven by speech: output attributes declaration-based
  disagreement and separately tags physical help and death.

## Phase Completion Checklist

- Tasks 4–5 meet acceptance criteria and required commands pass.
- Mark verified task checkboxes only in `index.md`.
