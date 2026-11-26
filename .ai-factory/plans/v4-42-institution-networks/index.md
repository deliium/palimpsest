<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-42 Institutional Networks

Mode: ultra  
Branch: main  
Created: 2026-11-26  
Plan ID: `v4-42-institution-networks`

## Original Request
v4-42 institutional networks

Naming requirement:

Use `v4-42-institution-networks`.

Track dependencies among institutions/organizations.

Example:

archive
→ teaching organization
→ skilled production organization
→ infrastructure maintenance

Represent actual dependencies through:

resources
records
roles
skills
services

Detect systemic institutional dependence analytically.

Support cascades when one organization fails.

## Settings

- Testing: yes
- Logging: verbose (bounded metadata only)
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: The feature extends M8 with detached institutional dependence and cascade analysis over existing operating evidence.

## Requirements Reconciliation

Authority: the Original Request defines the feature; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define authority, provenance and versioning; `.ai-factory/ROADMAP.md` → M8 scopes remaining composition work. The requirements agree when a cascade is a conditional projection over verified receipts, with observed follow-up annotated separately. The roadmap's early “current catalog: 250” and `AGENTS.md`'s ecology 25/`v23` index entry are stale relative to the dated V4-41 baseline and later roadmap entries. No requirements file is edited by this plan.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Five lanes; exact contemporaneous supplier, consumer and use; unverified claims do not qualify | Original Request; `.ai-factory/ARCHITECTURE.md` → Memory, testimony, and subjective concepts; `docs/scientific-institutions.md` → candidate attribution | Evidence tests for five receipt joins, plus real scientific-institutions fixture parity. |
| Used edges support structural exposure; only qualified necessity and a closed provider set support projected loss | Original Request → actual and systemic dependence; V4-41 detached coverage precedent | Ordinary-run exposure with unknown loss, alternate providers, self-coverage and coverage gaps that reopen a provider set. |
| Complete/partial/disabled capture and valid/invalid selectors; no new state persisted | `.ai-factory/RULES.md` axioms; `.ai-factory/ARCHITECTURE.md` → V4-41 seam and Versioned Extension Contract | 96-tick `institutions-combined-v56` parity, verified terminal batch, safe-prefix fallback, explicit historical selection, and scenario/report quota tests. |
| Explicit provider removal vs witnessed interruption; assumed workflow bindings and downstream projections are labeled | Original Request → cascades; `.ai-factory/ROADMAP.md` → M8, Next plans | Four-node chain through normal admission, paired withholding with exact command/outcome checks, backup control, and observed-vs-modeled assertions. |

## Architecture and Decisions

- Work in `experiments` for trusted finalized capture and attribution, and `analysis` for normalized evidence, graph reduction, cascade evaluation and the codec. `simulation` supplies one narrow inspect-only evidence projection. Existing analytical organization IDs anchor institutions; use pre-action attribution and reconcile its contributor set to the sealed window. Owner-local concepts remain private.
- Report version `institution-network-report-v1` is an opt-in programmatic sibling. Edges point provider → consumer, keyed by exact requirement slot. Receipt-backed use, observed necessity and controlled necessity remain distinct. Propagation requires a necessary slot and a closed exhausted provider set; unknown substitutes yield unresolved exposure. A downstream impact withdraws only verified outputs of the studied operation bundle.
- Keep API, clients, replay, SQL, capability and context registry, and metric catalog unchanged. In particular: runner/result default v4/v2, opt-in runner v63, 45 commands, 73 observer semantic types, 275 metric families, 17 V4 contexts, 12 owned V4 flags, Alembic `0017`, `/v1`, `observer-protocol-v1`, ecology event 29/`v27`, disaster event 26/`v24`.
- No new branch or worktree per config. No research artifact influenced this plan.

## Phase Index

1. [Phase 1: Evidence and attribution](phase-01-evidence-and-attribution.md) — Tasks 1–2
2. [Phase 2: Dependency graph and cascades](phase-02-network-and-cascades.md) — Tasks 3–4
3. [Phase 3: Report integration and verification](phase-03-report-and-verification.md) — Tasks 5–6

## Cross-Phase Dependencies

- Task 3 depends on Tasks 1 and 2 for normalized, coverage-aware inputs.
- Task 5 depends on Tasks 2, 3 and 4 for attribution, graph and cascade operations.
- Task 6 uses all preceding contracts through the Task 5 entry point.

## Tasks

### Phase 1: Evidence and attribution

- [x] Task 1: Define bounded dependency evidence ([details](phase-01-evidence-and-attribution.md#task-1-define-bounded-dependency-evidence))
- [x] Task 2: Project operating evidence across organizations ([details](phase-01-evidence-and-attribution.md#task-2-project-operating-evidence-across-organizations)) (depends on 1)

### Phase 2: Dependency graph and cascades

- [x] Task 3: Build evidence qualified dependency graphs ([details](phase-02-network-and-cascades.md#task-3-build-evidence-qualified-dependency-graphs)) (depends on 1, 2)
- [x] Task 4: Propagate bounded provider loss ([details](phase-02-network-and-cascades.md#task-4-propagate-bounded-provider-loss)) (depends on 3)

### Phase 3: Report integration and verification

- [x] Task 5: Integrate opt in institutional reports ([details](phase-03-report-and-verification.md#task-5-integrate-opt-in-institutional-reports)) (depends on 2, 3, 4)
- [x] Task 6: Verify chain and document research semantics ([details](phase-03-report-and-verification.md#task-6-verify-chain-and-document-research-semantics)) (depends on 5)

## Commit Plan

- **Commit 1** (after tasks 1–3): `feat(analysis): derive evidence-qualified institution networks`
- **Commit 2** (after tasks 4–6): `feat(experiments): report institutional dependency cascades`

## Definition of Done

- The example chain is produced through the capture entry point, with three explainable projected waves under qualified conditions and a surviving-backup control. All five lanes have positive and near-miss coverage.
- Every graph distinguishes actual use, necessity, and unknowns. Observed interruption evidence and hypothetical downstream projections remain distinguishable in the canonical report.
- Repeat-run artifact determinism, opt-in parity, boundaries and compatibility pins are verified; the mandatory docs checkpoint and gate receipt are recorded.

## Verification Receipt (2026-11-26)

Focused:

```text
uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_*.py \
  tests/architecture/test_institution_networks_boundaries.py \
  tests/unit/test_v1_regression_gate.py \
  tests/unit/test_v2_scientific_invariants.py \
  tests/unit/test_alembic_head_pin.py \
  tests/unit/test_scientific_institutions_{scenario,completed_run}.py \
  tests/unit/test_economic_cascades_determinism.py \
  tests/unit/test_collapse_recovery_runner.py -q
→ 110 passed
```

Institution-network surface alone: 66 passed.

Static: `ruff check` on new inet modules/tests clean (evidence Task-1/2 test file
retains mid-file imports); `mypy` on graph/report/capture/simulation DTO clean;
`lint-imports` 25 kept.

Still out of changed surface / unexecuted: Compose, PostgreSQL disposable DB,
Godot, browser, long-horizon scale profiles, and full local `pytest --cov`.

