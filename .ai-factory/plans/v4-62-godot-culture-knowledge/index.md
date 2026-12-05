<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-62 Godot Culture and Knowledge

Mode: ultra  
Plan identifier: `v4-62-godot-culture-knowledge`  
Branch: `main`  
Created: 2026-12-05

## Original Request

v4-62 Godot culture knowledge

Naming requirement:

Use `v4-62-godot-culture-knowledge`.

Extend V3 cultural overlays for V4.

Support:

- technology diffusion
    
- scientific models
    
- cultural narratives
    
- vocabulary
    
- ideology-like analytical clusters
    
- religion-like analytical clusters
    
- institutional norms
    

All macro classifications must be clearly labeled ANALYTICAL.

Allow:

select trait  
→ show geographical/social distribution  
→ play historical diffusion  
→ inspect lineage

Support objective/researcher and selected-agent perspective modes.

## Settings

- Testing: yes.
- Logging: verbose; metadata-only with closed status/reason codes.
- Docs: yes; mandatory `aif-docs` checkpoint.
- Git: branch creation is disabled by project config. Use the requested slug on the current branch.

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Extend V3 observer overlays with detached cultural and scientific evidence presentation over existing V4 contexts.

## Requirements Reconciliation

Authority: The original request controls scope. `AGENTS.md`, `.ai-factory/RULES.md`, `.ai-factory/rules/base.md`, and `.ai-factory/ARCHITECTURE.md` govern boundaries; executable native schemas and capture contracts govern what evidence can establish. The roadmap identifies M8 scope. Existing V3/V4 observer docs refine evidence classes and navigation. No separate AI Factory research source is configured on disk; the domain reports below are implementation evidence.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Researcher + any of seven families: exact retained, authorized snapshot; private rows are `SUBJECTIVE`, detached comparisons and all macro classifications are `ANALYTICAL`. Study/capture absent stays unavailable. | Original Request; `docs/godot-civilization-overlays.md` — evidence classes; `src/experiments/ideology_like_systems_capture.py`, `src/experiments/religion_like_systems_capture.py` — named report wrappers | Seven positive producer/API lanes; badge checks on lists, legends, social and lineage. |
| Objective + observed physical executions: show objective witnesses only; other families show the evidence-class limit. No objective learning, ideology, religion, or norm enforcement inferred. | `.ai-factory/ARCHITECTURE.md` — objective authority; `src/api/observer_service.py` — `experiment_resolved` selector | Objective-only API and canvas use; vary private partitions and compare output. |
| Selected owner + five native families: show only explicitly retained owner evidence with exact identity; macro cluster views are researcher-only. Debug authorizes retained owner scope; agent-visible alone grants no retained private rows. Scope caps are independent. | `docs/godot-civilization-overlays.md` — selected-owner evidence; `src/api/routes/inspection.py` — capability gates; `src/simulation/subjective_projections.py` | Switch researcher→A→B with delayed responses, reopen while scoped, and compare unaffected owner pages/cursors when another owner exceeds its actual capture cap. |
| Selected trait + exact eligible boundary B: geographic placement only on a qualified frame anchor, social evidence uses typed participants/categories/counts; unknown or partial coverage stays explicit. No live checkpoint fallback. | `src/analysis/civilization_overlays.py` — `compose_culture_rows`, `compose_technology_rows`; `docs/observer.md` — historical reads | V3 seeded scenario, same-label identities, unplaced rows, and complete-empty/partial/unavailable tests. |
| Historical Play starts from first observed sample and waits for an owned completion plus scoped evidence at each exact full frame. Scheduled gaps get a labeled dwell; transport failures stop. Selection never seeks. | `clients/godot-observer/scripts/net/session.gd` — `_accept_history_target`, `_handle_history_state_response`; `src/analysis/religion_like_lineage.py` — qualified adjacency; `src/analysis/ideology_like_systems.py` — transitions and censoring | Select at latest, play from origin through a labeled gap, and exercise pause/manual scrub/scope cancel and unrelated same-tick requests. |
| Feature off or authorized revision changes: ordinary observer unaffected; close data and reload revision explicitly, with no silent latest substitution. | `src/api/routes/observer_institutions.py` — bounded gated sidecar; `.ai-factory/ARCHITECTURE.md` — default-off/exact schema rules | Attachment and cursor conflict tests; original V3/V4 observer controls and frames regression lane. |

## Architecture and Decisions

- Add a default-closed Culture & Knowledge panel with seven family choices and separate Objective, Researcher, and Selected agent views. V3 culture and technology overlays retain their own controls and contracts.
- Extend detached evidence, not agent or engine behavior. One explicit experiment driver captures finalized samples and reuses the native macros' continuous inputs and detectors. The operator publishes a verified sidecar after successful scientific completion. Macro evidence is absent on older/capture-off runs and cannot be reconstructed from objective replay.
- Use a bounded, revision-scoped GET with independent authorized digests. The objective base frame is separate from culture data; selected-agent mode describes one owner's evidence, not a reconstructed private historical world. Analytical geography requires qualified anchors; no polygons, assigned membership, or fabricated diffusion.
- Play samples via existing exact historical frame acknowledgments. Lineage shows native provenance or a labeled unknown; it does not connect samples by position, spelling or time alone.
- No new command, flag, runner/result wire schema, replay/codec, SQL migration, base observer protocol, or metric family. No analysis enters live authority, cognition, memory, admission, or stop selectors.

## Phase Index

1. [Phase 1: Cultural evidence and publication](phase-01-evidence-publication.md) — Tasks 1, 2, 12, 3
2. [Phase 2: Pinned observer reads](phase-02-observer-api.md) — Tasks 4–6
3. [Phase 3: Godot culture and knowledge workspace](phase-03-godot-explorer.md) — Tasks 7–9
4. [Phase 4: Durable and real-browser qualification](phase-04-qualification.md) — Tasks 10–11

## Cross-Phase Dependencies

- Task 12 compiles Task 2's guarded captures into Task 1's scoped wire data; Task 3 adds publication verification, compiles the verified objective input through Task 12 and writes the durable artifact. Phase 1 ordering follows the ledger.
- Task 4 consumes Task 3's durable reader and proof contract.
- Task 7 consumes Task 6's verified wire, scope and compatibility guarantees.
- Task 10 integrates Task 3's producer, Task 6's route and Task 9's accepted-frame behavior.
- Task 11 records the commands and coverage verified by Task 10.

## Tasks

### Phase 1: Cultural evidence and publication

- [x] Task 1: Define scoped immutable evidence contracts ([details](phase-01-evidence-publication.md#task-1-define-scoped-immutable-evidence-contracts))
- [x] Task 2: Capture finalized inputs from one run ([details](phase-01-evidence-publication.md#task-2-capture-finalized-inputs-from-one-run)) (depends on 1)
- [x] Task 12: Compile the seven family projections ([details](phase-01-evidence-publication.md#task-12-compile-the-seven-family-projections)) (depends on 2)
- [x] Task 3: Publish only verified finalized evidence ([details](phase-01-evidence-publication.md#task-3-publish-only-verified-finalized-evidence)) (depends on 12)

### Phase 2: Pinned observer reads

- [x] Task 4: Serve verified revision scoped pages ([details](phase-02-observer-api.md#task-4-serve-verified-revision-scoped-pages)) (depends on 3)
- [x] Task 5: Wire authorization and optional discovery ([details](phase-02-observer-api.md#task-5-wire-authorization-and-optional-discovery)) (depends on 4)
- [x] Task 6: Verify server projection isolation and compatibility ([details](phase-02-observer-api.md#task-6-verify-server-projection-isolation-and-compatibility)) (depends on 5)

### Phase 3: Godot culture and knowledge workspace

- [ ] Task 7: Implement strict scoped transport and clearing ([details](phase-03-godot-explorer.md#task-7-implement-strict-scoped-transport-and-clearing)) (depends on 6)
- [ ] Task 8: Build trait selection distribution and lineage views ([details](phase-03-godot-explorer.md#task-8-build-trait-selection-distribution-and-lineage-views)) (depends on 7)
- [ ] Task 9: Play exact historical diffusion samples ([details](phase-03-godot-explorer.md#task-9-play-exact-historical-diffusion-samples)) (depends on 8)

### Phase 4: Durable and real-browser qualification

- [ ] Task 10: Qualify real native evidence and perspective switching ([details](phase-04-qualification.md#task-10-qualify-real-native-evidence-and-perspective-switching)) (depends on 3, 6, 9)
- [ ] Task 11: Document and prove compatibility ([details](phase-04-qualification.md#task-11-document-and-prove-compatibility)) (depends on 10)

## Commit Plan

- **Commit 1** (after Tasks 1, 2, 12, 3): `feat(research): publish verified culture and knowledge evidence`
- **Commit 2** (after Tasks 4–6): `feat(observer): serve scoped culture and knowledge history`
- **Commit 3** (after Tasks 7–11): `feat(godot): explore cultural distribution and lineage`

## Definition of Done

- All seven families have positive native evidence in the researcher acceptance fixture. Objective executions and selected-owner evidence are independently tested; all macro classifications visibly read `ANALYTICAL`.
- The real client walks trait → geographic/social distribution → historical diffusion → lineage, including unplaced evidence, a gap, and a perspective change with responses in flight.
- Native provenance and source coverage are preserved, journal anchors verify after restart, and hidden partitions do not affect another scope's data or cursors.
- Documentation and durable, headless, browser and compatibility receipts are complete. Missing prerequisites are explicitly unexecuted and do not count as certification.
