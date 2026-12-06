<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-66 Research Reproducibility and Research UI

Mode: ultra
Branch: main
Created: 2026-12-07
Plan ID: `v4-66-research-reproducibility-ui`

## Original Request
v4-66 reproducibility and research UI

Naming requirement:

Use `v4-66-research-reproducibility-ui`.

Make every V4 experiment scientifically auditable.

Record:

- code version
    
- schema version
    
- observer version
    
- world config
    
- seed hierarchy
    
- agent architecture
    
- model/provider
    
- prompt versions
    
- recorded LLM outputs/replay mode
    
- intervention lineage
    
- dataset/analysis version
    

Extend Research UI for:

- organization graphs
    
- legal disputes
    
- diplomacy
    
- conflict timelines
    
- trade/supply networks
    
- prices/credit
    
- inequality/mobility
    
- science/theory competition
    
- epidemic analysis
    
- ecology
    
- resilience/collapse
    
- institution networks
    
- ideology-like/religion-like analytical views
    

Maintain deep links with Godot.

Godot answers:

"What happened where?"

Research UI answers:

"Why, how often, and what macro-pattern resulted?"

## Settings

- Testing: yes
- Logging: verbose, metadata only
- Docs: yes — mandatory `$aif-docs` checkpoint in Task 12

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"
Rationale: This is detached research composition and presentation across V4, consistent with the remaining M8 scope. V4-64/65 are inputs documented in `DESCRIPTION.md` and `ARCHITECTURE.md` despite the roadmap lag. This plan does not close M8.

## Requirements Reconciliation

Authority: The original request defines coverage and audience. `AGENTS.md`, `.ai-factory/RULES.md`, `.ai-factory/rules/base.md`, and `.ai-factory/ARCHITECTURE.md` define constraints. Existing versioned contracts govern how data can be read and verified. `.ai-factory/ROADMAP.md` provides milestone intent.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| New trusted V4 launch: freeze the planned roster and execution identity, distinguishing undispatched, protocol-excluded, interrupted, retryable attempt failure, and native terminal outcomes; keep attempt evidence and reconcile native terminals before dispatch | Original Request — every V4 experiment; `.ai-factory/ARCHITECTURE.md` — V4-64/65 seams | Registered-entry-point coverage plus real native matrix, statistical, and causal artifacts; crash/retry, native adoption, and wrong-input tests |
| Legacy or imported evidence: decode using its original schema and enumerate missing fields; a missing value never becomes a current default or exact replay proof | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract | Representative legacy result and matrix reads preserve original bytes and show explicit partial coverage |
| Deterministic fake, recorded or cached external, exact replay, and unrecorded external: verify immutable exchange bytes separately from observed request correlation and coverage; deployed build identity declares provenance without attesting it | Original Request — model/prompt/output provenance; `.ai-factory/ARCHITECTURE.md` — LLM and V4-53 model routing | Network-free fake, recorded hit/miss, overwritten alias, replay mismatch, missing store and unrecorded fixtures |
| Parent, control and treatment siblings: preserve native fork/anchor/treatment receipts; numeric seed defines the independent comparison block | `.ai-factory/ARCHITECTURE.md` — V4-64/65 seams | Real V4-65 prefix/child and native endpoint verification; mismatch, failed-arm and one-seed exclusions |
| A verified report, a verified endpoint, and verified objective replay are distinct. A provisional report stays pinned to the ledger it used even after resume. | `src/experiments/statistical_execution.py` — `StatisticalRunOutcome`; `src/research_runner/statistical_experiment_composition.py` — `publish_study_report` | Recompute a pinned V4-64 report after resume and separately reject a rehashed wrong scalar, incomplete evidence, and a newer ledger substituted for its original |
| Objective, owner-scoped, analytical, and denied views: apply the native authorization per source, show availability and denominators, and clear results on scope/credential change | `.ai-factory/ARCHITECTURE.md` — Layer/Module Communication; Original Request — Research UI | Capability matrix, pagination/held-response tests, representative populated and unavailable view fixtures |
| Filesystem-only studies have an authorized experiment audit index independent of the manager's live run index; native report projections retain pairing and exclusions | `.ai-factory/ARCHITECTURE.md` — V4-64/65 seams; `src/api/routes/inspection.py` — `list_runs_for_inspection` | Native statistical and causal outputs appear in the Research UI without creating a simulation-manager run |
| Godot links preserve existing `tick`/`sequence` semantics and verify complete occurrences before a new research-evidence seek; analytical evidence without proof stays unlinked | Original Request — deep links and division of responsibility; `clients/godot-observer/scripts/net/session.gd` — `_apply_pending_deeplink`, `seek_event` | Existing links remain byte-compatible; bidirectional browser check and wrong-event-at-valid-coordinate negative case |

## Architecture and Decisions

- Add a versioned, local, immutable **research audit sidecar**. Record actual resolved inputs and artifact identities at trusted launch/finalization boundaries; world state, results, existing native artifacts, and replay codecs keep their contracts. Store typed references to approved recording objects; the UI and API never serve prompts, bodies, or raw recording contents.
- Cover the trusted V4 experiment catalog plus every supported first-party V4 experiment launcher and grouped/native workflow. Unclassified direct API or hand-built simulation runs are not V4 experiments by inference. Coverage is enforced against the real registries and command dispatch; analysis-only consumers reference the originating audit identity rather than pretending to rerun it.
- Use `experiments` to assemble detached evidence, `research_runner` to wire local producers, `persistence` to implement read/publication ports, and `api` for authorized reads. Reuse native snapshots and existing Research UI sections; publish missing reports from finalized evidence outside GET. Preserve all three authority layers in storage, responses and presentation.
- Every requested report capture observes the same native run, including when several families are selected. Pin both the terminal head and the boundaries used in derived rows. Promote only allowlisted research summaries to deployments where the experiment output is stored separately.
- “Why” means evidence-grounded mechanisms, reported reasons, or matched-treatment inference where the protocol supports it. “How often” requires a denominator/window and coverage. Macro-patterns retain their method/version and evidence limitations. Godot remains the spatial and playback surface.
- V4-65 simulation and research composition have landed; target the native contracts from `8a17ca2b` and `3569fae1` and preserve existing artifacts.

## Phase Index

1. [Phase 1: Audit contracts](phase-01-audit-contracts.md) — Tasks 1–3
2. [Phase 2: Experiment coverage and verification](phase-02-experiment-coverage.md) — Tasks 4–6
3. [Phase 3: Research evidence and UI](phase-03-research-evidence-ui.md) — Tasks 7–9
4. [Phase 4: Navigation and qualification](phase-04-navigation-qualification.md) — Tasks 10–12

## Cross-Phase Dependencies

- Task 4 depends on Tasks 1–3; Task 5 depends on Tasks 1–4; Task 6 verifies the outputs of Tasks 4–5.
- Task 7 depends on Tasks 3, 5 and 6 for read ports, native report/audit assembly, and published summary contracts. Task 8 consumes the reads; Task 9 also depends on Task 8's shared evidence UI.
- Task 10 depends on Tasks 7–9 for source provenance and UI scope; Task 11 depends on Tasks 6–10; Task 12 depends on Task 11.

## Tasks

### Phase 1: Audit contracts
- [x] Task 1: Define the audit manifest and field coverage contract ([details](phase-01-audit-contracts.md#task-1-define-the-audit-manifest-and-field-coverage-contract))
- [x] Task 2: Capture resolved provider and recording provenance ([details](phase-01-audit-contracts.md#task-2-capture-resolved-provider-and-recording-provenance)) (depends on 1)
- [x] Task 3: Store and read immutable audit records ([details](phase-01-audit-contracts.md#task-3-store-and-read-immutable-audit-records)) (depends on 1, 2)

### Phase 2: Experiment coverage and verification
- [x] Task 4: Cover ordinary V4 experiment runs and matrices ([details](phase-02-experiment-coverage.md#task-4-cover-ordinary-v4-experiment-runs-and-matrices)) (depends on 1, 2, 3)
- [x] Task 5: Cover grouped experiments and detached publications ([details](phase-02-experiment-coverage.md#task-5-cover-grouped-experiments-and-detached-publications)) (depends on 4)
- [x] Task 6: Verify audit bundles and replay eligibility ([details](phase-02-experiment-coverage.md#task-6-verify-audit-bundles-and-replay-eligibility)) (depends on 4, 5)

### Phase 3: Research evidence and UI
- [x] Task 7: Publish missing evidence views and expose authorized reads ([details](phase-03-research-evidence-ui.md#task-7-publish-missing-evidence-views-and-expose-authorized-reads)) (depends on 3, 5, 6)
- [ ] Task 8: Extend governance, conflict, and economy views ([details](phase-03-research-evidence-ui.md#task-8-extend-governance-conflict-and-economy-views)) (depends on 6, 7)
- [x] Task 9: Extend science, environment, and macro-pattern views ([details](phase-03-research-evidence-ui.md#task-9-extend-science-environment-and-macro-pattern-views)) (depends on 6, 7, 8)

### Phase 4: Navigation and qualification
- [ ] Task 10: Preserve exact Godot and Research UI navigation ([details](phase-04-navigation-qualification.md#task-10-preserve-exact-godot-and-research-ui-navigation)) (depends on 7, 8, 9)
- [ ] Task 11: Qualify real runs and prove launch coverage ([details](phase-04-navigation-qualification.md#task-11-qualify-real-runs-and-prove-launch-coverage)) (depends on 6, 7, 8, 9, 10)
- [ ] Task 12: Document reproducibility and research interpretation ([details](phase-04-navigation-qualification.md#task-12-document-reproducibility-and-research-interpretation)) (depends on 11)

## Commit Plan

- After Tasks 1–3: `feat(research): define immutable experiment audit records`
- After Tasks 4–6: `feat(experiments): capture and verify V4 reproducibility evidence`
- After Tasks 7–9: `feat(research-ui): expose V4 evidence and macro-patterns`
- After Tasks 10–12: `feat(research-ui): qualify audit views and Godot navigation`

## Definition of Done

- Every registered first-party V4 experiment execution path produces discoverable audit records at its real run and report boundaries. Required fields have typed values or explicit reasoned dispositions, and no workflow can silently omit them.
- A researcher can verify a retained experiment offline, distinguish integrity from replay eligibility, and identify exactly what is missing or incompatible. Existing artifacts remain readable.
- All thirteen requested UI areas render authorized native evidence or precise availability states with provenance, coverage, and time scope. Research and Godot links preserve established credentials and exact boundary semantics.
- Phase verification, representative real-artifact browser and CLI checks, and the docs checkpoint pass without changing the physical simulation, default writers, migration head or base observer protocol.
