# Phase 2: Coordination, law, and inter-society cases

Plan: [index.md](index.md)  
Tasks: 4–6  
Depends on: Task 2

## Objective

Prove native social mechanisms without converting testimony or analytical candidates into permissions, institutions into world actors, or authored controls into evidence of unassisted emergence.

## Current-Code Evidence

Reuse `src/experiments/organization_{harvest,publication,lineage_capture,politics_capture}.py`, `src/experiments/formal_rule_{harvest,publication}.py`, `src/experiments/diplomacy_{harvest,publication}.py`, `src/experiments/borders_harvest.py`, `src/experiments/migration_displacement_harvest.py`, `src/experiments/cultural_contact_scenario.py`, and `src/experiments/civilization_benchmark_institutions.py`. The architecture's V4 organization, formal rules, dispute, evidence, diplomacy, and conflict seams define the closed authority boundaries; `docs/organization-lineage.md` specifies declared lifecycle vs analytical lineage.

## Shared execution contract

Each task adds the named `src/experiments/open_ended_benchmark_*.py` module with `cases()` entries and extractor functions. Each row has a controlled and an autonomous assignment; start from the matching native catalog fixture/config and capture adapter. For cross-generational cases use native cohort admission and content-empty initialization, not inherited injected beliefs. Bound controlled horizons to 192 ticks and autonomous horizons to 384; declare the exact horizon in the case record (192/384 by default). Use at least two regions for inter-society cases and 32 founders in the organization growth case; respective fixture specs must freeze roster, places, resource opportunities, actor role selectors, and tick schedule. In the controlled lane only, drivers wait for a committed prerequisite or fail by the horizon with the missing check ID. Autonomous variants never stop on a target observation and do not inherit the controlled overrides. Use native authority-separated rows and normal event occurrences as specified below. Every row emits independent check IDs for the semicolon-separated endpoints and negatives.

Use metadata-only logging from Task 3. A missing native surface or incomplete coverage is `unavailable`, which fails the controlled check and cannot be counted as an autonomous negative.

## Task 4: Implement organization and coordination cases

Create `src/experiments/open_ended_benchmark_organizations.py`.

| Case ID | Fixture and ordinary action opportunity | Terminal assertions and negative control |
|---|---|---|
| `organization-growth` | Two connected work sites, shared production bottleneck, 32 founders and no initial organization; repeated complementary actions and independently attributed role/procedure speech in the controlled lane | Candidate qualifies from multiple independent owners; report largest candidate and participation distribution (predeclare ≥8 distinct evidenced contributors for the large-organization phenomenon); no global roster, org actor, or duplicated-root credit. Controlled qualification proves the detector under ordinary authored opportunities; measure unassisted size independently. |
| `organization-decision` | Common work goal, proposals and position/duty claims with one actor following through and one explicit refusal | Preserve proposal, individual implementation receipt and explicit refusal separately; silence gives no proof of refusal; proposal does not grant admission. |
| `organization-representation` | Competing representatives, recognized procedure but distinct owner endorsements and objections | Disputed representation persists; unsupported legitimacy does not confer authority or block ordinary authorized physical actions. |
| `organization-continuity` | Function persists across departure and successor; later independent split and merger opportunities using changing participant cohorts | Bind succession to retained lifecycle evidence and distinguish split from merger; forward-only lineage, shared roots do not create continuity or transfer legitimacy. |

**Tests and verification:** Create `tests/unit/test_open_ended_benchmark_organizations.py`; assert every controlled typed receipt, literal negative, complete autonomous null interpretation, and checked contributor denominator with duplicate evidence. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_organizations.py`.

## Task 5: Implement formal rules, law, and evidence cases

Create `src/experiments/open_ended_benchmark_law.py`.

| Case ID | Fixture and ordinary action opportunity | Terminal assertions and negative control |
|---|---|---|
| `formalized-norm` | Repeat shared practice, relay local expectations, record a norm and recognize a revised rule following cohort admission | Assert native ordered rule stages and parent revision lineage, receipt from each cohort and earlier version retained; an otherwise feasible prohibited act still resolves normally, impossible action remains rejected. |
| `contract-dispute` | Separately attributed conflicting commitment statements, named parties, ordinary mediation proposal, observe then deliver explicit voluntary acceptance | Preserve contested commitments and proposals plus independently chosen follow-through receipt; no binding enforcement or forced transfer; one-sided acceptance stays incomplete. |
| `fallible-evidence` | Two independently sourced contrary statements and a durable mark that conflicts with a committed physical fact; a third retelling shares a root | Store genuine delivery, attributed interpretations, inconsistent objective alignment only in researcher evidence, and retained inaccurate record; shared roots are not corroboration and text never rewrites the committed fact. |

**Tests and verification:** `tests/unit/test_open_ended_benchmark_law.py` pins each revision, same-root counterexample, actual follow-through, and permission/authority isolation. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_law.py`.

## Task 6: Implement inter-society dynamics cases

Create `src/experiments/open_ended_benchmark_inter_society.py`.

| Case ID | Fixture and ordinary action opportunity | Terminal assertions and negative control |
|---|---|---|
| `diplomacy-treaty` | Two local networks at a passage, attributed diplomatic delivery and complementary treaty declarations; later feasible contradictory action by one signatory | Bind delivery/version/violation observations to actors and receipts; retain the violated expectation without magical enforcement or physical rollback. |
| `contested-border` | Overlapping attributed claims over a reachable crossing and observable use | Keep claim, agreement, presence/use, and analytical boundary distinct; competing claims can coexist and grant no world power. |
| `conflict-ceasefire` | Actors with a resource bottleneck; controlled actual contest actions then subsequent ceasefire declarations and independent behavior | Require action evidence for conflict, distinguish ceasefire statement from behavior, absence of conflict and violation evidence; no declaration-only conflict, forced peace or war threshold. |
| `migration-contact` | Two viable destinations linked across regions, cohort with travel opportunity and contact after arrival | Require completed journeys and retained contact; define mass movement as ≥8 unique arrivals in a fixed 32-boundary window, count opportunities/arrivals with distinct IDs; no automatic integration or exchange from proximity. |

**Tests and verification:** `tests/unit/test_open_ended_benchmark_inter_society.py` proves actual vs declared actions, overlap, window/arrival de-duplication, and detached contact. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_open_ended_benchmark_inter_society.py`.

## Phase Risks and Mitigations

- Do not infer objective agreement, legitimacy, borders or group membership from a label. Match every authored receipt to its native authority and provenance.
- Combined cultures, generations and features must round-trip through a legal native config; split each required check into published subcells of its case if the combined root is not legal, preserving one registry coverage row per check and avoiding cross-run causal claims.

## Phase Completion Checklist

- All eleven cases exercise their controlled positives and negatives; autonomous absence remains legal with coverage.
- Run all named checks and update verified tasks in `index.md`.
