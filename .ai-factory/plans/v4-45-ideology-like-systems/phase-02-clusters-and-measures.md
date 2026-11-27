# Phase 2: Clusters and measures

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1 / Task 2

## Objective

Produce deterministic, overlapping, time-indexed belief clusters with five separately interpretable measures and explicit limits on what was observed.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/memory/beliefs.py` | `BeliefRevision`, `BeliefActivationState` | Value/activation changes and actual supporting evidence already have native identity. |
| `src/analysis/organization_history.py` | Detached lineage calculations | Prior art for forward-only historical analysis with attributed evidence; organization identity is not an input here. |
| `docs/institution-networks.md` | Observed vs hypothetical cascades and coverage | Follow the distinction between observed evidence and an analytical interpretation. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/ideology_like_clusters.py` | Create | Pure cluster detection and within-window metrics over Task 1 DTOs. |
| `src/analysis/ideology_like_systems.py` | Create | Pure report assembly, uptake attribution and adjacent-window comparison. |
| `tests/unit/test_ideology_like_clusters.py` | Create | Detection, denominator and determinism cases. |
| `tests/unit/test_ideology_like_systems.py` | Create | Attribution, time alignment, coverage and change cases. |

## Task 3: Detect coherent shared cores and measure social clustering

### Intent

Find repeated cross-theme co-endorsement without converting broad similarity or shared social labels into a membership registry.

### Implementation Steps

1. For each 32-tick window `[s, e)` with all 33 finalized boundaries present, form owner portfolios at boundary `e`. Start windows at ticks `0, 32, 64, …`. Exclude dead/unobserved owners from the observed portfolio set; keep owners with complete empty portfolios. Report living/observed owner counts and structure coverage: `unavailable` if living owners exist but none is observed; `partial` if some are missing; `complete` otherwise. A genuinely empty living roster is complete-empty. An owner who holds conflicting values for one codebook issue contributes neither value to a core for that issue; count the contested issue in diagnostics and keep the conflict visible for uptake qualification.
2. Build the posting list of owners for each distinct `(issue_id, value_id)` atom. Enumerate unordered atom pairs from different themes. A pair supported by at least two owners defines its **extent** (intersection of posting lists). Compute the core by intersecting the complete portfolios of that extent. Emit one row per exact core, deduplicating identical rows across seed pairs. The extent is precisely owners holding the whole core. Set iteration order must have no effect; sort atoms, owner IDs and output rows. Allow overlapping rows, including nested rows with distinct cores; do not union bridge-linked groups.
3. `coherence` means cross-theme agreement in the observed portfolios. For member `o`, let `P(o)` be the unambiguous atom set at `e`. Report `sum(|core|)` over the extent as the numerator and `sum(|P(o)|)` over the same members as denominator, plus counts of core atoms, distinct themes and owners. Report the ratio in integer milli, rounded half up (`(2000*n+d)//(2*d)`); a zero denominator yields `None`. Display member-level belief references underlying each retained core atom (both sources when both were present), not raw claims. This measures how much of the members' coded belief content they share; it is not logical consistency or truth.
4. `social_clustering` measures structured contact concentration among members versus between members and nonmembers. Restrict to owners alive and observed at every boundary from `s` through `e`; `M` is the intersection of the extent with that cohort, `O` the remaining cohort. Deduplicate committed addressed `Talked`/`Told` events to unordered non-self dyads, including deliveries with no coded claim. Report `within_observed / (|M|*(|M|-1)/2)` and `cross_observed / (|M|*|O|)` with raw counts. When both denominators are nonzero return signed within-minus-cross milli, rounding the exact difference once (round the absolute rational half-up, then restore sign). Otherwise return `None` for the contrast. Report cohort counts so the complete-case estimate is not mistaken for a full-population estimate.
5. Give every row an `ilc-` ID using the first 32 lowercase hex SHA-256 characters of compact canonical JSON `[run_id, codebook_digest, e, sorted_core]`. IDs identify analytical observations and are never assigned to an agent. Before materializing rows, charge at most 4,096 cluster observations and 65,536 owner–atom source references across the report. If adding an entire window would exceed either cap, omit that window and the rest and return an explicit analysis coverage limit. Keep transmission witness records at window level and use only counts per cluster so overlapping clusters cannot multiply witness storage. Do not silently top-k rank.

### Required Interfaces and Contracts

- Introduce `detect_window_clusters(window: CompleteBeliefWindow) -> tuple[BeliefCluster, ...]`. The DTOs are immutable; `BeliefCluster` carries ID, ending boundary, core, owner/evidence references, coherence and social-clustering panels. A complete-empty window is a known observation with zero clusters.
- No floating point or graph library is required. The 128-atom/256-owner bounds from Phase 1 also bound posting lists and the number of seed pairs. Cache distinct extents before computing their intersections.

### Requirement Evidence

- Original Request: multi-theme coherent socially transmitted belief clusters and separate coherence/social clustering. Shared cores are preliminary; Task 4 attaches observed transmission separately.

### Error Handling and Logging

- Reject duplicate/conflicting or out-of-order boundary keys and mismatched run/codebook identities rather than repair them. Work-cap exhaustion is reported as partial coverage, not a scientific failure. Pure analysis emits no logs.

### Tests and Acceptance Criteria

- Cover disjoint, overlapping, nested and bridge-linked portfolios, duplicate pair seeds, same-theme-only pairs, no two owners, contested value and known-empty owners. Reverse input order at construction and assert identical canonical rows and IDs after canonicalization.
- Fixture `{A,B}` and `{A,B,C}` sharing core `{A,B}` yields coherence `4/5 = 800`; test repeated/directed/self deliveries, owners born or lost mid-window, negative contrast, zero cross denominator, no contact with eligible dyads (`0`, not `None`), all living owners missing versus extinct, and both report caps.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_ideology_like_clusters.py -q` — exact clusters, evidence refs and numerator/denominator expectations pass.

## Task 4: Measure transmission persistence and change

### Intent

Distinguish a repeated belief pattern, delivery of a claim, and a delivery associated with a recipient's actual belief adoption.

### Implementation Steps

1. Build delivery opportunities for exact semantic claim identities on committed addressed `Talked`/`Told` events. Require the sender to hold the same exact active claim at the pre-delivery boundary and both parties to be distinct living owners there. Exclude known out-of-scope deliveries (e.g. sender definitely did not hold the exact active claim) and keep a separate unknown pre-delivery count when owner coverage is missing or the issue is contested. Classify a recipient already affirming that atom at delivery separately (`already_held`); exclude it from the uptake denominator. Codebook aliases can align portfolios, but cannot substitute for an exact semantic claim on the transmission path.
2. For delivery at action tick `d`, use the memory written at receiving observation tick `d+1` and its finalized boundary `d+2`. Require an observed, uncontested recipient issue at both boundaries `d` and `d+1`, with no active atom there (`already_held` if present at either); at `d+2` require an uncontested active `SemanticBelief` and the matching `d+1` activation witness. Verify its new positive support, exact native event ID, recipient owner, mapped speaker, communication ID, declared root, source tick and original claim identity. A translated different claim is outside exact uptake. With complete observation, no qualifying activation/support yields `delivery_only`; missing, ambiguous or otherwise unobservable joins (including loss of recipient coverage before assessment) are `unknown`. Check `already_held` or definitive exclusion on observed pre-state before assigning `right_censored` if a needed future boundary lies beyond the captured prefix. A missing earlier owner observation stays unknown. `uptake_supported` describes one receiving tick and is not causal attribution.
3. Score deliveries individually first. Across the series, if multiple declared roots qualify for one `(recipient, atom, revision_id)` activation, downgrade all those attributions to unknown; if an unresolved support link could carry a competing root, the attribution is likewise unknown. Then within a window group by `(recipient, atom, declared_root)`. Select one representative per group using precedence `uptake_supported`, `unknown`, `right_censored`, `delivery_only`, `already_held`, with ties broken by earliest `(tick, sequence, event_id)`. Count remaining eligible/uncertain deliveries as repeats and retain hop/relay counts separately. A later relay may supply the representative uptake but never an extra count for its root. Counts represent window-local opportunities; do not sum them as globally independent lineages. Report `uptake_supported / (uptake_supported + delivery_only)`; zero -> `None`. Legacy-only evidence cannot justify exact uptake.
4. Assign deliveries to the window containing the action tick, using its one extra lookahead boundary only when captured. Group once over all relevant deliveries for the window totals, and group again **after filtering** to cluster core atoms and within-extent sender/recipient for each cluster's counts. Use the same already-resolved per-delivery outcomes; filtering cannot remove cross-root ambiguity. This ensures an earlier or better-supported delivery from outside the cluster does not mask the intra-extent record. A cluster is `transmission_observed` when there is at least one supported intra-extent uptake. Otherwise use `unknown` for any unknown or right-censored intra-extent opportunity, missing end-roster coverage, or member/core atom with only legacy evidence at the endpoint. Use `not_observed` otherwise. Preserve rows under all three labels.
5. Between adjacent complete windows with complete ending portfolio coverage only, calculate core Jaccard over exact atoms. An edge requires at least one common atom, Jaccard `>= 1/2`, and a unique reciprocal top-scoring match (compare ratios by cross multiplication). Candidate ties or nonreciprocal conflicts are `ambiguous`; never break ties using IDs. Unmatched rows without competing eligible edges are `newly_observed` or `no_matching_core`, not an emergence/extinction claim. Gaps, incomplete ending portfolio coverage, and truncated ending windows censor lineage. A linked episode starts at its first observed window ID; `persistence` is the count of consecutive linked window observations, their span (`32 * count` ticks, not evidence of uninterrupted belief holding), and start/end censoring at capture edges or gaps. Stable content can persist despite complete turnover of holders.
6. `change` for each linked pair reports retained/added/dropped exact atoms, issue value replacements, atom Jaccard and the separate member Jaccard numerator/denominator (zero denominator -> `None`), plus joined/exited holders. On unmatched, ambiguous or gap cases give a reason with no fabricated deltas. Explicitly distinguish an owner leaving the observed population from a continuing owner leaving a cluster. No split/merge inference in v1.

### Required Interfaces and Contracts

- `build_ideology_like_systems_report(inputs: IdeologyBeliefSeries) -> IdeologyLikeSystemsReport`; frozen result carries `format_version="ideology-like-systems-report-v1"`, run/codebook identity, coverage and deterministically ordered window/cluster/transition rows. Expose typed ratios as counts plus nullable milli. Only finalized boundaries may be supplied. Ignore a trailing fractional window for detection and report its length separately. A captured prefix may support a partial report; never bridge an absent window.
- Keep raw typed claims and legacy propositions out of returned rows. Content refs are run-scoped identifiers, not anonymous disclosures; the in-process caller is trusted.

### Requirement Evidence

- Original Request: measure persistence, transmission and change from Belief evidence. Architecture: declaration lineage is testimony and deliveries establish eligible delivery only.

### Error Handling and Logging

- Typed validation errors with closed codes; pure report builder is silent. Treat failed attribution as an evidentiary status, not a run error.

### Tests and Acceptance Criteria

- Test exact uptake, ignored delivery, preexisting or contested claim, missing/negative support, wrong event/owner/tick/speaker/value, reconstructed or translated mismatch, competing roots (including unresolved support), missing recipient observation, and run-end censoring. Assert that a later supported relay replaces an earlier delivery-only representative without increasing the root count, and a run-wide representative outside the cluster cannot mask valid intra-cluster evidence. Check first/last tick and ambiguity resolved before grouping.
- Test adjacent stable cores with member turnover, replacement on same issue, ambiguous reciprocal matches, no match, gaps, threshold equality, stable IDs and empty complete windows. Verify all five panels exist independently and neither evidence list size nor aggregate score determines candidate identity.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_ideology_like_clusters.py tests/unit/test_ideology_like_systems.py -q` — all source and report checks pass without Docker or network access.

## Phase Risks and Mitigations

- Exact matching undercounts semantically similar expression and transferable beliefs that were not captured; expose this limitation and all eligible/unknown denominators.
- Window or cohort selection may change the descriptive statistics. Fix window size on the absolute tick axis and identify the eligible cohort and raw counts.

## Phase Completion Checklist

- Verify Tasks 3 and 4 with exact fixtures and deterministic twin input.
- Update only the progress ledger in [index.md](index.md).
