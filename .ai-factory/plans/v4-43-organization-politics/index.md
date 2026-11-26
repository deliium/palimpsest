<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-43 Organization Politics

Mode: ultra  
Branch: main  
Created: 2026-11-26

## Original Request

v4-43 organization politics

Naming requirement:

Use `v4-43-organization-politics`.

Extend organizations with internal disagreement.

Support:

- competing proposals
    
- factions as emergent clusters
    
- role competition
    
- resource disputes
    
- succession disputes
    
- procedural conflict
    

Do NOT hard-code political parties.

Agent alliances and issue positions produce faction-like patterns analytically.

## Settings

- Testing: yes
- Logging: verbose, metadata only
- Docs: yes, mandatory `$aif-docs` checkpoint
- Git: use current branch; automatic branch creation is disabled

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations (in progress)"  
Rationale: Extend the existing organizations research surface with detached
composition following V4-42. This plan does not close M8.

## Requirements Reconciliation

Authority: Original Request defines what the feature surfaces;
`.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define the authority
boundaries; the M8 roadmap defines where the remaining composition lives.
The new closed analytical qualification policy is specified in Phase 2.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Existing organizations lane with capture off: no projection or behavior changes. Capture on: only finalized bounded receipts feed the report. | `.ai-factory/ARCHITECTURE.md` — Objective authority and runtime; `docs/institution-networks.md` — Programmatic capture | Task 3 off/on, failure and terminal-boundary checks; Task 7 runs existing `institutions-combined-v56` with parity |
| Successful terminal receipts become inspectable after `finish_run`; exact 32-tick windows include the final committed tick. | `src/simulation/runner.py` — `_assert_finalized_boundary_ready`, `finish_run` | Task 3 checks a final-tick-only witness at an exact window boundary |
| Distinct simultaneously open revisions of different proposals, exact common issue, and cross-opposed positions qualify as competition. Amendments and unrelated proposals do not. | Original Request — competing proposals; `.ai-factory/ARCHITECTURE.md` — V4-05 collective-agency seam | Task 4 same-revision isolation, incompatible camps, ambiguity, amendment and withdrawal tests |
| Exact matched role, resource, succession episode, or procedure and opposing direct evidence produce their own dispute rows. Neither physical effects nor testimony alone establish permissions. | Original Request — four dispute kinds; `.ai-factory/ARCHITECTURE.md` — V4-04 operations and V3-30 office seams | Tasks 4 and 7 positive and near-miss cases for each kind |
| Reciprocal observed help plus aligned, active, explicit issue positions qualify a pair; either input alone does not. The analytical result is never an actor, party or roster. | Original Request — factions and no parties; `.ai-factory/ROADMAP.md` — M8 Next plans | Tasks 5 and 7 independent-lane negatives, overlap and no feedback tests |
| Covered-empty, unsupported, unavailable, and report-error outcomes are distinct; scientific completion is separate. | `docs/institution-networks.md` — Programmatic capture and Interpretation limits | Tasks 3 and 6 bounded intake, early stop, strict output and failure tests |

## Architecture and Decisions

- Reuse the owned `organizations` capability and existing bounded `org_ca_v1`
  and `org_op_v1` declarations. The extension observes disagreement in ordinary
  agent behavior; it does not change proposal generation, appraisal, speech,
  checkpoint recovery or action admission. Controlled qualification proves
  the mechanism; spontaneous rivalry or faction emergence has no quota.
- Keep physical receipts, attributed declarations, and derived patterns
  separately typed. Freeze candidate attribution from opening-boundary
  evidence, then check receipt-time scope and declared-root independence;
  retain contradictions and missing coverage, and use no peer-ledger access
  inside cognition. No political party types, organization actor, binding
  vote, fixed roster, winner, authority adjudication, or feedback into cognition.
- Deliver a programmatic `organization-politics-report-v1` via trusted opt-in
  `run_with_organization_politics_capture`. Preserve exact existing runner,
  result, event, finalization and organization snapshot versions; no API/client,
  metric-catalog, database, or default configuration change.
- Known code limitation: existing `_position_counts` can mix different
  proposals at the same revision. This report rebuilds positions from direct
  committed frames instead of using those tallies. Existing cognition behavior
  stays outside this analysis-only change.
- Use the V4-42 baseline in `ARCHITECTURE.md` (275 metric families) and executable
  compatibility pins. Older roadmap and description counts are historical or
  stale and do not define this plan's runtime contract.

## Phase Index

1. [Phase 1: Evidence and capture](phase-01-evidence-and-capture.md) — Tasks 1–3
2. [Phase 2: Disagreement and faction-like patterns](phase-02-disagreement-and-patterns.md) — Tasks 4–5
3. [Phase 3: Report and qualification](phase-03-report-and-qualification.md) — Tasks 6–8

## Cross-Phase Dependencies

- Task 4 consumes the bounded sealed capture and exact scope from Tasks 1–3.
- Task 5 consumes Task 4's revision-scoped positions and Task 1's independent help.
- Task 6 combines Tasks 4–5 using Task 3's completion/status contract.
- Task 7 exercises Tasks 1–6; Task 8 documents and verifies the shipped path.

## Tasks

### Phase 1: Evidence and capture

- [x] Task 1: Define and project politics evidence ([details](phase-01-evidence-and-capture.md#task-1-define-and-project-politics-evidence))
- [x] Task 2: Export finalized organization scope and office context ([details](phase-01-evidence-and-capture.md#task-2-export-finalized-organization-scope-and-office-context)) (depends on 1)
- [x] Task 3: Collect bounded finalized windows ([details](phase-01-evidence-and-capture.md#task-3-collect-bounded-finalized-windows)) (depends on 2)

### Phase 2: Disagreement and faction-like patterns

- [x] Task 4: Resolve exact issues and classify disagreements ([details](phase-02-disagreement-and-patterns.md#task-4-resolve-exact-issues-and-classify-disagreements)) (depends on 3)
- [x] Task 5: Derive faction-like patterns from two evidence lanes ([details](phase-02-disagreement-and-patterns.md#task-5-derive-faction-like-patterns-from-two-evidence-lanes)) (depends on 4)

### Phase 3: Report and qualification

- [x] Task 6: Compose and encode the bounded report ([details](phase-03-report-and-qualification.md#task-6-compose-and-encode-the-bounded-report)) (depends on 3, 4, 5)
- [x] Task 7: Prove the complete path and capture noninterference ([details](phase-03-report-and-qualification.md#task-7-prove-the-complete-path-and-capture-noninterference)) (depends on 6)
- [x] Task 8: Document the research interface and run release gates ([details](phase-03-report-and-qualification.md#task-8-document-the-research-interface-and-run-release-gates)) (depends on 7)

## Commit Plan

- After Tasks 1–4: `feat: capture and classify organization disagreements`
- After Tasks 5–8: `feat: report evidence-qualified organization politics`

## Definition of Done

- A controlled ordinary-command run produces all five qualified disagreement
  kinds and a faction-like pattern. Each necessary evidence condition has a
  negative case, and unassisted runs may truthfully produce empty results.
- Capture does not affect scientific execution. Tests verify exact
  attribution, canonical bytes, deterministic order and both evidence lanes.
- The V4-42 pins and legacy flags-off gates pass; the programmatic interface,
  coverage limits and interpretation are documented.

## Verification Receipt (2026-11-26)

Focused:

```text
uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_*.py \
  tests/architecture/test_organization_politics_isolation.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py -q
→ 96 passed
```

Static: `ruff check` on politics modules/tests + allowlist/gate surfaces clean;
`mypy` on politics modules/capture/evidence/operations/contracts clean;
`lint-imports` 25 kept.

Docs: `docs/organization-politics.md` linked from README, AGENTS.md, and
`docs/development.md`; `.ai-factory/ARCHITECTURE.md` baseline through V4-43.

Regression fixes for the full-suite survivors: flag allowlists include
institution/politics capture; simulation politics evidence may import agents
parsers; office resolution uses window-opening offices; procedure-family merge
tolerates stance-less records.

Unit + architecture (no coverage):

```text
uv run --frozen --python 3.12.14 pytest tests/unit tests/architecture -q
→ 13620 passed, 2 skipped
```

Still out of changed surface / unexecuted here: Compose, PostgreSQL disposable
DB, Godot, browser, and long-horizon scale profiles.
