<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-46 Religion-like Systems

Mode: ultra
Branch: main
Created: 2026-11-27

## Original Request
v4-46 religion like systems

Naming requirement:

Use `v4-46-religion-like-systems`.

Do NOT create Religion as a predefined gameplay mechanic.

Analyze emergent combinations of:

- myths
    
- rituals
    
- symbols
    
- norms
    
- institutions
    
- identity
    
- historical narratives
    
- authority roles
    

Allow researcher-defined analytical criteria.

Avoid declaring all ritual/narrative combinations "religion."

Track lineage and variation.

## Settings
- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage
Milestone: "M8 — V4 Open-Ended Civilizations"
Rationale: V4-46 extends the detached analytical composition track described under M8 without acquiring authority or closing the milestone.

## Requirements Reconciliation
Authority: The Original Request defines feature scope. `.ai-factory/RULES.md`, `.ai-factory/rules/base.md`, and `.ai-factory/ARCHITECTURE.md` constrain implementation; `.ai-factory/ROADMAP.md` — M8 supplies direction. V4-45 is a composition precedent, not a source of religion labels or inputs.

| Decision / supported combination | Source and section | Verification evidence |
|---|---|---|
| Eight evidence lanes; myth and ritual are explicit researcher codings. A social or authority belief confers no permission. | Original Request; architecture — Memory, testimony, and subjective concepts | Eight adapter fixtures; no double counting of one narrative as myth and history within a profile. |
| Capture off → ordinary run; capture on + valid study + supported fresh runner → detached evidence/report; invalid study → reject before running; valid study + unsupported runner → ordinary run with `unsupported`. | Original Request; architecture — Key Principles / V4-45 seam | Runner lifecycle, no-export control and invalid-study tests; paired parity using the repository reference scenario. |
| Declared sufficient combination on the same owner's portfolio → `matched` for that profile only. Ritual + myth/history alone → never sufficient. Two profiles may reach different results on identical input. | Original Request | Profile-specific contrast, civic routine with recurring story, and disjoint-owner union negatives. |
| Ritual recurrence uses the owner observation tick and exact retained observed evidence; one native occurrence can contribute only once per window and row. | Original Request; `src/agents/cognition/social_conventions.py` — `_apply_meeting_evidence`; `src/world/_perception.py` — prior events | Boundary-straddling receipt, duplicate lineage, and native convention runner tests. |
| Observed matches and qualified positive edges can survive partial source coverage. Empty ledgers, uninitialized/absent ledgers, explicit pruning, and missing time intervals have different meanings. | Architecture — Key Principles / Versioned Extension Contract | Empty vs missing ledger, pruned-positive evidence, death, capped prefix and trailing window cases. |
| Adjacent comparisons require a declared anchor and qualified same-run witnesses. A partial pair retains witnessed edges but cannot determine split/merge or absence. Report composition changes separately from native revisions. | Original Request; architecture — V4-44 and V4-45 seams | Shared routine false-bridge negative, partial qualified edge, symbol revision with unchanged signature, split/merge, gaps and prefix stability. |

## Architecture and Decisions
- In-process, default-off experiments wrapper. `simulation` projects narrow neutral evidence; `analysis` evaluates researcher profiles and lineage; `experiments` composes the report after ordinary execution. Reuse existing native ledgers, without writes or feeding findings back to the runner.
- Study consists of exact, versioned source selectors and explicit combination profiles. No default classifier, free-form text classifier, universal score, population religion label, or new gameplay mechanic. A reported match is a result under one named profile.
- Use fixed, non-overlapping 32-tick windows and exact owner-portfolio variants. Compare support, composition, native revisions and witnessed lineage separately. Preserve sample/coverage metadata alongside results.
- Implementation does not extend the metric catalog, V4 contexts/flags, world commands/events, runner or result schema, finalization codes, observer, API, clients, persistence, or migrations. Preserve V4-45 pins: default runner/result `v4`/`v2`, latest feature runner `v63`, 45 commands, 73 observer semantic types, 275 metric families, 17 V4 contexts and 12 owned flags, Alembic `0017`, `/v1`, `observer-protocol-v1`. Existing accepted pairs stay accepted; verify against `simulation.compatibility` rather than historical roadmap counts.

## Phase Index
1. [Phase 1: Study contract and native evidence](phase-01-native-evidence.md) — Tasks 1–3
2. [Phase 2: Profile matches, variation and lineage](phase-02-analysis.md) — Tasks 4–5
3. [Phase 3: Opt-in composition and documentation](phase-03-composition.md) — Tasks 6–7

## Cross-Phase Dependencies
- Task 4 consumes the Task 1 study and Task 2 evidence; Task 5 consumes Task 4 nodes.
- Task 6 drives Task 3 through the ordinary runner and calls the Task 4/5 analysis after sealing capture. Task 7 verifies and documents the complete path.

## Tasks

### Phase 1: Study contract and native evidence
- [x] Task 1: Define versioned study inputs and detached evidence contracts ([details](phase-01-native-evidence.md#task-1-define-versioned-study-inputs-and-detached-evidence-contracts))
- [x] Task 2: Project all eight native evidence lanes ([details](phase-01-native-evidence.md#task-2-project-all-eight-native-evidence-lanes)) (depends on 1)
- [x] Task 3: Export guarded finalized boundaries ([details](phase-01-native-evidence.md#task-3-export-guarded-finalized-boundaries)) (depends on 2)

### Phase 2: Profile matches, variation and lineage
- [x] Task 4: Evaluate profiles and retain window-local variation ([details](phase-02-analysis.md#task-4-evaluate-profiles-and-retain-window-local-variation)) (depends on 1, 2)
- [x] Task 5: Derive evidence-qualified lineage and change panels ([details](phase-02-analysis.md#task-5-derive-evidence-qualified-lineage-and-change-panels)) (depends on 4)

### Phase 3: Opt-in composition and documentation
- [x] Task 6: Compose capture and report without affecting execution ([details](phase-03-composition.md#task-6-compose-capture-and-report-without-affecting-execution)) (depends on 3, 5)
- [x] Task 7: Document use and verify the real runner and boundaries ([details](phase-03-composition.md#task-7-document-use-and-verify-the-real-runner-and-boundaries)) (depends on 6)

## Commit Plan
- After Tasks 1–3: `feat(simulation): project detached religion-like analysis evidence`
- After Tasks 4–7: `feat(experiments): compose religion-like profile and lineage reports`

## Definition of Done
- Researchers can supply two different profiles to the same run and trace each result back to its criteria, retained evidence and coverage.
- Routine ritual/story co-occurrence does not qualify on its own. Missing evidence and analytical disagreement remain expressible.
- Variation and forward-only lineage are reproducible and evidence-qualified. Capture-off and capture-on twins retain identical scientific execution.
- Focused tests, default unit/architecture gates, and static checks pass with coverage enabled; the documentation checkpoint explains limitations and contains a runnable in-process example.
