# Phase 2: Candidate detection and historical lineage

Plan: [index.md](index.md)
Tasks: 3–4
Depends on: Phase 1

## Objective

Turn aligned history into deterministic, inspectable candidate systems with regional variation and evidence-qualified temporal transitions.

## Current-Code Evidence

| Path | Symbols / seams | Why it matters |
|---|---|---|
| `src/simulation/macro_society_models.py` | `MacroSocietyWindowRecord`, `MacroSocietyCandidateRecord` | Window candidate IDs and lifetime candidate membership are different contracts; never replay the latter as historical membership. |
| `src/analysis/collapse_recovery_report.py`, `src/analysis/collapse_recovery_lineage.py` | `build_collapse_recovery_report`, `build_collapse_lineage` | Precedent for forward-only transitions with independent panels and continuity annotations. |
| `src/analysis/religion_like_lineage.py` | Adjacent-window lineage with exact native witnesses | Precedent for requiring continuity witnesses rather than deriving succession from aggregate similarity. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/civilization_candidates.py` | Create | Pure regional candidate detection and regional panels. |
| `src/analysis/civilization_transitions.py` | Create | Pure time-forward fold with deterministic identity allocation and typed witnesses. |
| `tests/unit/test_civilization_candidates.py` | Create | Qualification, scope, regional contrast, determinism and real captured candidate from Task 2. |
| `tests/unit/test_civilization_transitions.py` | Create | Exhaustive lifecycle and incomplete-history cases. |

## Task 3: Detect candidates and regional variation

### Intent

Identify multi-region systems using convergent evidence, retaining enough history to explain both a match and a complete no-match.

### Implementation Steps

1. Introduce `detect_window(window: CivilizationEvidenceWindow) -> CivilizationWindowDetection`. For each finalized complete study window, construct a vertex `(macro_society_id, region_id)` from distinct region-attributed members of the actual window frame. Require at least two living attributed members per vertex at the window cutoff. A member present in two macro candidates can support each; within a vertex and within a regional count deduplicate by member ID.
2. For every unordered pair in distinct regions, collect attributable institution, exchange, and cultural links from Phase 1. Generate pair candidates from the normalized link endpoints via inverted indexes, never by cross-product over all people or regions. A vertex pair qualifies when it has witnesses from at least two of those lanes with disjoint known native witness roots and distinct endpoint owners. Cap each window at 512 vertices and 16,384 projected witness/vertex-pair associations; stop before retaining an out-of-budget association and return `insufficient_coverage` with `budget_exceeded`, never a truncated graph. Same-region corroboration may appear in panels but never forms graph edges. Regional co-presence, a shared label, and a shared macro ID alone never form a link.
3. Sort vertices and qualified edges; compute connected components. Retain only components with at least two distinct regions and a witness selection with one witness from each of the institutional/economic/cultural lanes and pairwise disjoint root sets. Only witnesses participating in an admissible two-lane proof on their own vertex pair are eligible for that three-lane selection. Use bounded inverted root sets and at most 65,536 witness-set comparisons per window across pair and component qualification; if exceeded, emit `insufficient_coverage` with `budget_exceeded` for the window. Retain a deterministic proof (first by canonical witness order) plus other eligible witnesses as context, distinguished in the data. Distinct components can overlap in people. Do not assign exclusive membership, select a dominant candidate, or infer borders.
4. Emit separate regional panels at the same cutoff: deduplicated anchored occupants and cohort counts (including unknown cohort), distinct institution candidate IDs/count, completed receipt count by native item kind (direction kept as inbound/outbound), and distinct qualified cultural keys/count by native dimension. Use only rows associated with this component: owners must belong to its vertices, and both endpoints must qualify for receipts linking two vertices. Count a receipt at most once per direction, region and kind, with a distinct unstratified receipt count for the denominator. For institutions and culture expose counts with the observed/eligible owner denominators; for cohorts use anchored occupants as the denominator. Variations are direct side-by-side differences of identical typed measures; retain denominators and sort by region ID. Do not sum unlike quantities or compute a rank.

### Required Interfaces and Contracts

- `CivilizationWindowDetection`: window coordinates, `matched | complete_no_match | insufficient_coverage`, sorted candidate drafts, and lane coverage. `insufficient_coverage` emits no candidate drafts, not a zero or negative observation. Empty complete detection is a first-class result.
- `CivilizationCandidateDraft`: sorted anchor vertices, owner set for internal continuity, distinct region footprint, qualified typed link witnesses, and sorted regional panels. Keep owner IDs internal to the producer; public rows use counts and safe source references.
- Integer comparisons only. Stable sorting and deduplication precede hashing and publication. The minimum-region, minimum-member, and lane thresholds are fixed conventions of `civilization-analytics-policy-v1`, not calibrated empirical boundaries.

### Requirement Evidence

Combines all histories requested in `index.md#original-request`: macro anchors and demographics qualify vertices, institutions/exchange/culture corroborate edges, and regional comparisons retain source denominators. Fixtures include the same anchor across two regions and distinct anchors joined across regions.

### Error Handling and Logging

Propagate incomplete coverage with its reason codes; reject structurally invalid endpoints and duplicate primary keys during normalization. Leave detection pure and emit only enclosing DEBUG counts of qualified vertices, edges and windows.

### Tests

Add complete positive fixtures covering all lanes, disjoint multi-system and shared-member cases, an apparent third lane that shares a root with a qualifying lane on another edge, three-lanes-on-unqualified-edges failures, unknown and missing coverage, directional counts, cap exhaustion and input permutation equality. Include an anchored 3-region component and verify retained regional denominators differ. Pass Task 2's `capture_positive_civilization_fixture` through `detect_window` and require a candidate with a three-lane proof and at least two regional panels.

### Acceptance Criteria

Candidates and regional panels are reproducible and traceable to the five histories. Missing data and true no-match are distinct, and uncorroborated regional similarity does not create a system.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_candidates.py -q` — exact candidate, witness, and regional assertions pass.

## Task 4: Fold historical transitions and successor lineage

### Intent

Distinguish historical transitions from coverage gaps and keep identity stable across ordinary growth.

### Implementation Steps

1. Introduce `build_civilization_history(run_id, study_id, study_region_ids, detections) -> CivilizationHistory`. Process a sorted contiguous sequence of window slots. Build an immutable node for each qualifying candidate/window. Use a run/study/policy-scoped `civ-` ID minted from canonical `(run_id, study_id, sorted_study_region_ids, policy, birth_window_start, sorted_birth_vertices)` using full SHA-256 over canonical UTF-8 JSON; later candidate rows cannot rename the birth ID. Node key is `(civilization_id, window_start)`.
2. Between adjacent complete windows only, compute eligible prior/current links using sorted/inverted indexes. A link requires at least two shared attributed owners and `2 * intersection_count >= min(previous_owner_count, current_owner_count)`, **plus** an exact shared native organization contributor `(owner_id, concept_id)` or cultural source-entry continuity key on eligible supporting links at both endpoints. Retain both window-specific witness references and the overlap numerator/denominator. An inherited `org-` ID, a shared `msoc-` anchor, trade counts, geographic overlap, and demographic totals are not continuity witnesses by themselves. Do not force best matches or link across gaps. Complete turnover without the required overlap means no v1 link, even when native continuity still exists; document the historical scope of that inference.
3. Compute degrees in the eligible bipartite graph before assigning IDs. Apply the following rules simultaneously:

   | Prior/current situation | Identity and annotations |
   |---|---|
   | Current node has no incoming links, previous window complete | Mint ID and annotate `emergence` (observed analytical emergence); a complete window with prior candidates but no qualifying link also follows this rule. |
   | Initial study slot is complete, or complete slot immediately follows incomplete history | Mint ID and annotate `first_observed` for the initial slot or `observed_after_gap` for a noninitial slot; do not infer emergence across unknown history. |
   | Exactly one edge at both endpoints; at least one exact anchor vertex survives | Keep ID and record `continuation`; add `expansion` if prior regions are a strict subset of current regions. Record added and removed region sets independently for all comparable edges. |
   | Exactly one edge at both endpoints; no exact anchor vertex survives | Mint ID and record a `successor` edge, retaining the qualifying witness. |
   | Prior endpoint has multiple children, current endpoint has multiple parents, or both | Mint fresh IDs for all affected destination nodes. Record `fragmentation` on each edge with prior out-degree > 1 and `merger` on each edge with current in-degree > 1. The same edge may have both labels; do not pick an heir by sorting or largest size. |
   | Known-empty current window | Publish no candidate rows and no inferred death or extinction. |
   | Incomplete window | Publish coverage only; no incoming or outgoing inferred edges. |

4. Record these as closed observation labels, not world events. Keep lineage directed strictly from previous to adjacent next window, including continuation edges. Validate that an entity appears at most once per window, transition endpoints exist, both published witness refs are valid, and unchanged verified full windows produce byte-stable candidate/edge prefixes when later slots are appended. Exclude terminal short slots and whole-artifact metadata from the prefix comparison (a later completed window replaces a formerly short slot). A changed input window produces a new analytical revision, never a rewrite of a published snapshot.

### Required Interfaces and Contracts

- `CivilizationHistory`: window observations, node rows, transition rows, policy and source identity. A transition carries endpoint keys, sorted closed labels, regional additions/removals and witnesses. Emergence/first observation are node annotations with no artificial parent.
- Candidate IDs are only meaningful within `(run, study, policy)` and are invalid as world, agent or organization identifiers. No cross-run identity matching, historical legitimacy, inherited authority, causal attribution, or inferred transition across unknown history.

### Requirement Evidence

The lifecycle table implements every requested transition; strict temporal and evidence qualification follows `.ai-factory/ARCHITECTURE.md` under **Versioned Extension Contract**, **V4-41 collapse and recovery seam**, and **V4-46 religion-like systems seam**.

### Error Handling and Logging

Reject nonmonotone/overlapping slots, invalid witness references and conflicting ID preimages with a bounded reason code. Gaps remain explicit rows. Fold code does not log payloads or emit operational side effects; outer composition logs bounded transition counts by label.

### Tests

Use two complete windows (prior known empty) for emergence; one-to-one two-to-three region growth with the same ID; one-to-one reconfiguration for successor; split, merge and many-to-many simultaneous edges; inherited organization ID with no shared native support, same native support with complete actor turnover, and shared owners with no durable witness; unrelated replacements; start/missing-middle uncertainty; and full-window prefix/ordering/property checks. Verify no duplicate node IDs within a window and no edge outside consecutive complete windows.

### Acceptance Criteria

All requested transitions have deterministic classifications and IDs. A disappearance, missing source, or omitted window cannot manufacture a lineage link, and regional changes are independently queryable.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_candidates.py tests/unit/test_civilization_transitions.py -q` — all lifecycle and reproducibility cases pass.

## Phase Risks and Mitigations

- **Transitive grouping may bridge heterogeneous systems.** Expose exact typed edge evidence, regional panels, and overlaps; label output as a candidate under a versioned policy.
- **Sparse evidence may suppress real-world-like continuity.** Prefer explicit insufficient coverage and bounded claims; do not relax thresholds or infer across a gap.

## Phase Completion Checklist

- Both tasks meet their acceptance criteria and verification passes.
- Update verified Tasks 3–4 in `index.md`.
