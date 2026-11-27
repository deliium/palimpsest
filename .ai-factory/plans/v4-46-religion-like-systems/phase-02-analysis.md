# Phase 2: Profile matches, variation and lineage

Plan: [index.md](index.md)
Tasks: 4–5
Depends on: Phase 1 / Tasks 1–2

## Objective
Evaluate explicit research criteria against observed bundles; report variants and a forward-only lineage graph with auditable edge bases.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/simulation/ideology_belief_evidence.py` | `IdeologyBeliefSeries`; complete-window contract | Precedent for using finalized boundary sequences, without importing the ideology-specific schema. |
| `src/analysis/ideology_like_clusters.py`, `src/analysis/ideology_like_systems.py` | V4-45 cluster/report implementation | Overlapping evidence-based candidates, separate measures and stable ordering; V4-46 has different inputs and selection. |
| `src/analysis/organization_lineage.py` | Detached organization continuity | Precedent for qualifying and retaining native lineage rather than joining bare IDs. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/religion_like_systems.py` | Create | Pure window evaluation, evidence-based variants, report DTOs and builder. |
| `src/analysis/religion_like_lineage.py` | Create | Pure adjacent-window lineage and variation calculator. Keep core report types in `religion_like_systems`; use type-only imports from the lineage module if needed to avoid a runtime cycle. |
| `tests/unit/test_religion_like_systems.py`, `tests/unit/test_religion_like_lineage.py` | Create | Classification, lineage, variation and determinism checks. |

## Task 4: Evaluate profiles and retain window-local variation

### Intent
Describe how an exact research profile matches a bundle of existing evidence, without turning a pair of practices or stories into a blanket classification.

### Implementation Steps
1. In `religion_like_systems.py`, add frozen `ProfileWindow`, `PatternVariant`, `PatternSupport`, and `ReligionLikeSystemsReport` DTOs, and public pure `build_religion_like_systems_report(series, *, study)`. Use marker `religion-like-systems-report-v1`; include run ID, full study digest, run final tick, last trusted boundary, seal reason, trailing tick count, ordered profile windows and lineage panels. Require matching study digests, contiguous boundaries starting at 0, a consistent run, and at least one complete window; public malformed inputs raise a closed report error.
2. Use logical observation-tick windows `[start, end)` with boundaries `start..end` inclusive (0–32, 32–64, …); discard the trailing short interval from evaluation but count it explicitly as captured trailing ticks. `PatternSupport` is endpoint-based: only owners alive at `end` can contribute and only source rows present at `end` can count. Owners born midwindow can contribute only evidence actually captured after admission. An owner who dies before the endpoint contributes no endpoint support; expose endpoint population and excluded earlier owners as separate counts.
3. For one profile, consider only its selected atoms and exact source selectors. As boundaries arrive, index the earliest retained `observation_tick` per `(native source ref, lineage_ref)` from coded ritual rows, using only boundaries at or before the evaluated endpoint. Dedupe before filtering ticks to `[start,end)`, then require at least `min_ritual_ticks` distinct ticks for each source row present at `end`. A repeated ref with later observation stamps cannot count again in another window. A receipt from world tick 31 first seen at observation tick 32 and finalized at boundary 33 belongs to the second window. No past cumulative repetition count and no communicated/remembered witness can meet recurrence. Include counted observations and refs on the support row. Other lanes use endpoint presence.
4. For each owner and profile, form a sorted distinct signature of `(lane, variant_key)` from all qualifying coded atoms in scope. Keep each profile independent. An owner must meet `required_lanes` and `min_distinct_lanes` in that same signature. Group exact signatures, preserving member owner IDs, coded refs and projected source provenance (including symbol revision numbers). Variants qualify when distinct owner count reaches `min_owners`; keep smaller eligible groups as `below_owner_threshold` and exclude them from lineage. Report each signature and support count separately. Per atom, report total positive owner count, positive complete-case owner count, and complete-case/eligible owner counts; only the complete-case positive count may be divided by its matching denominator. Count atom support before whole-profile qualification so single-lane positive evidence remains visible. No sum of lanes as prevalence, universal score, or religion prediction.
5. Outcome is `matched` if any variant qualifies, `insufficient_coverage` if none qualify and profile coverage is incomplete, and `not_matched_in_retained_evidence` otherwise. A complete owner/lane requires `observed_retained` at `end`; rituals also require it at each boundary `start+1..end` where the owner was living and is still living at `end`. For rituals only, an unavailable ledger strictly before that owner's first observed retained ritual ledger in the run is still unavailable, not a known absence of occasions. Expose per-lane endpoint status counts and per-ritual owner-boundary status counts. A profile is coverage-complete only if all selected lanes are complete for every endpoint owner; `partial_retained` counts as incomplete even when its positive evidence contributes. A zero endpoint roster yields `coverage_complete=False` with `no_endpoint_owners`; infer no decline in belief.
6. Mint window-local node IDs as `rls-` plus SHA-256 of compact canonical JSON of `(run_id, study_digest, profile_id, start, end, sorted_signature)` with a version/kind prefix in the hashed payload. Do not include member counts, coverage flags, future windows, or wall time. For deterministic report checks, collect outputs as immutable sorted tuples (profile, window start, signature/ID; owner and witness keys lexically). Retain overlap across profiles and across time without an exclusive assignment.

### Required Interfaces and Contracts
- Atoms use Phase 1 variant keys; no scoring from raw native text, role names, or owner labels. Variants are exact bundles, not inferred organizations or globally canonical schools.
- Explicit caps: at most 16 configured profiles, 256 selectors, and 8,192 `PatternVariant` rows across one report. Exceeding the output cap raises a closed `analysis_budget` error, never publishes a sorted subset as complete. The wrapper turns this into `report_error`.

### Requirement Evidence
Original Request — eight evidence sources, researcher-defined criteria, and no automatic ritual/narrative labeling. Index combinations for matched/missing scenarios and architecture's detached authority rule apply.

### Error Handling and Logging
Keep analysis pure and silent. Raise `ReligionLikeReportError` with a closed code for invalid input, no complete window, or budget exhaustion; wrapper logs only safe metadata.

### Tests and Verification
- In `tests/unit/test_religion_like_systems.py`: two valid profiles with differing outcomes on one series; recurring civic action plus story alone; each lane and all eight together; disjoint owner bundles cannot pool; exact-signature grouping and owner-threshold boundaries; unrelated ritual co-observation excluded; one receipt at two observation ticks, same tick different roots, a repeated ref crossing windows, and a tick-31 receipt observed at 32; missing/uninitialized vs empty source, death/admission, zero owners, exact 32/64 and short tail, partial positives isolated from complete-case fractions, digest/ordering and caps.
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_systems.py -q` — window and validation cases pass.

### Acceptance Criteria
Every match is reproducible from a profile, a complete time interval, and cited owner-scoped evidence; the report preserves distinct variants and describes gaps explicitly.

## Task 5: Derive evidence-qualified lineage and change panels

### Intent
Track continuation, variation, split-like and merge-like relationships with traceable links and without inferring transmission.

### Implementation Steps
1. In `religion_like_lineage.py`, add pure `build_religion_like_lineage(windows, *, study)`; invoke it from Task 4. Compare only adjacent sampled windows (`prior.end == current.start`) in one run, study and profile. Pair status is `comparable` only when both have complete source coverage and `partial_coverage` otherwise. A complete time window with partial source coverage can still contain direct positive witnesses; a missing time window is never bridged.
2. Index qualifying variants by `(lane, NativeSourceRef)`, restricted to the profile's `lineage_anchor_lanes`. Link two nodes only when a participating owner supplies either (a) the exact same qualified native row in that lane, or (b) an explicit native narrative parent→child witness in that lane and owner. For (b), require the child in the later node with native `first_tick` in `[prior.end, current.end)`, and an exact retained earlier parent in the earlier node. Preserve lane, evidence basis and sorted qualifying ref pairs. Shared ritual/norm support, owner overlap, signature equality, transmitted root strings, location or similarity cannot establish a link. Reject self/reverse/cross-profile/cross-run refs. Continuity is of the observed analytical pattern; no cross-owner transmission is inferred.
3. On every witnessed edge set composition `change_kind=continued` when signatures are equal, `varied` otherwise, with shared/added/removed atom tuples describing only endpoint signatures. Separately emit sorted `symbol_revision_changes` as `(source_ref, previous_revision, current_revision)` when the exact same symbol ref appears for the same participating owner in both nodes with different native `sense_revision` values. Report the endpoint difference even if the signature is unchanged; a revision counter alone is neither an identified semantic change nor a lineage anchor. Interpret no evidence as conversion or independent origin.
4. For comparable pairs derive `split_like` from outdegree >1 and `merge_like` from indegree >1 over deduped edges; both may apply. On partial pairs both flags are `None` (undetermined), not false. Emit `no_observed_predecessor` and `no_observed_successor` only for comparable pairs; represent these lists as unavailable (`None`) on partial pairs. Report variant and owner support counts at each endpoint, with differences in support membership separated from changes for retained owners. Partial-pair changes are observations of retained evidence, not disappearance or growth claims. Keep window-local nodes; appending future windows cannot rewrite prior IDs, edges, or pair attributes.
5. Index witnesses without an all-pairs signature-similarity scan. Cap aggregate lineage accounting at 32,768 units (`1` per edge, per unique witness pair on that edge, and per symbol revision row); check before accumulating overflow and raise `analysis_budget`. Sort outputs by profile, earlier window, source ID, target ID, and witness refs.

### Required Interfaces and Contracts
- Edge is `(source_node_id, target_node_id, change_kind, split_like, merge_like, witnesses, shared_atoms, added_atoms, removed_atoms, symbol_revision_changes)`; comparison carries profile, boundaries, pair status and comparable-pair unmatched nodes.
- Evidence supports analytical continuity, not verified transmission or institutional legitimacy. No certainty from non-overlap.

### Requirement Evidence
Original Request — track lineage and variation; `.ai-factory/ARCHITECTURE.md` — memory/testimony boundaries and V4-44 precedent.

### Error Handling and Logging
Pure and silent; use closed `analysis_budget` or invalid-series errors, without printing source text or witness payload.

### Tests and Verification
- In `tests/unit/test_religion_like_lineage.py`: unchanged continuation, revision change on an unchanged signature, coded sense change on same row, shared ritual/norm false bridge, non-anchor row false bridge, preserved parent→child mutation, pre-window child/invalid parent rejected, parallel lookalikes/colliding IDs across owners, split, merge, edge carrying both flags, direct partial edge with undetermined degree flags, incomparable absence, absent time-window no bridge, edge/revision cap, and Hypothesis order-invariance and strictly increasing windows. Verify appending a complete later window preserves old node IDs, attributes and pair rows.
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_religion_like_systems.py tests/unit/test_religion_like_lineage.py -q` — both suites pass.

### Acceptance Criteria
All lines of continuity have a qualified source witness; multiple variants and composition differences remain visible even when lineage cannot be established.

## Phase Risks and Mitigations
- Shared coding or subject matter may look historical: keep coding, support and lineage separate and require native witnesses.
- Source caps may hide evidence: allow qualified positive witnesses but suppress branching and absence inferences under partial source coverage. Never interpolate across a missing time window.

## Phase Completion Checklist
- Tasks 4–5 meet the acceptance criteria and focused verification passes.
- Update only the task ledger in `index.md`.
