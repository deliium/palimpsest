<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-44 Organization Lineage

Mode: ultra  
Branch: main  
Created: 2026-11-26  
Plan identifier: `v4-44-organization-lineage`

## Original Request
v4-44 organization lineage

Naming requirement:

Use `v4-44-organization-lineage`.

Allow organizations to:

- split
    
- merge
    
- dissolve
    
- create successors
    
- absorb others
    

Track:

predecessors  
successors  
records  
resources  
roles  
membership claims

No automatic inheritance of legitimacy.

Provide historical lineage queries.

## Settings

- Testing: yes
- Logging: verbose, metadata only
- Docs: yes (mandatory checkpoint through `$aif-docs`)

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: Extend organization history through agent-mediated declarations, captured owner evidence, and detached read-only queries.

## Requirements Reconciliation

Authority: The Original Request defines lifecycle and query scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define trust and compatibility boundaries. The roadmap scopes the milestone. Existing wire and fixture behavior defines the compatibility baseline. The dated V4-43 architecture baseline supplies current pins where older roadmap counts are historical.

| Decision / supported combination | Source and section | Verification evidence |
|---|---|---|
| All five acts, including a distinct new successor and an existing surviving absorber | Original Request; architecture “Memory, testimony, and subjective concepts” | Tasks 1, 3–4: cardinality, owner-native edges and ordinary-delivery positives with distinct survival and creation cases. |
| Track predecessor/successor and all four evidence lanes without inheritance | Original Request; architecture “Key Principles”; V4-03 organization concepts and V4-43 politics seam | Tasks 2–4: dated before/after records, resources, roles and membership claims; carried evidence does not grant authority. |
| Existing native recognition, direct declaration, forwarded testimony, and absent/partial capture remain distinguishable | `src/agents/cognition/organization_concepts.py` owner lineage; architecture finalized evidence high-water boundaries | Tasks 2–4: delayed testimony with effective and observed timestamps; no dissolution from aging, expiry alone, or missing evidence; conflicts remain attributed. |
| Authorized as-of history, both traversal directions and stable pagination | Original Request; architecture “LLM and outer composition”; `src/api/routes/organization.py` legacy contract | Tasks 5–6: nonempty played snapshot through app factory to authorized GET; no look-ahead in evidence or owner coverage; legacy compatibility. |
| Optional capture, unchanged world/cognition behavior and preserved legacy pins | `.ai-factory/ARCHITECTURE.md`, “Current baseline through V4-43” and “Requirements for later changes” | Tasks 4 and 7: off/on parity, old schemas/routes and version-pin gates. |

## Architecture and Decisions

- Keep the existing owner-concept split, merge and dissolution mechanisms. All five acts can also be expressed by agents as attributed, structured declarations using ordinary `Talk`/`Tell`. This plan adds a builder for agent policies and controlled runs; it does not add a default strategy that initiates succession or absorption. The new history is opt-in, detached, and never feeds cognition.

| Act | Declaration cardinality | Historical interpretation |
|---|---|---|
| `split` | 1 predecessor → 2–3 distinct successors | Branching into later distinct concepts; record every branch. |
| `merge` | 2–3 predecessors → 1 distinct successor | Convergence into a later distinct concept. |
| `dissolve` | 1 predecessor → 0 successors | An attributed cessation; ending a run or losing coverage does not create one. |
| `create_successor` | 1 predecessor → 1 distinct later successor | Continuation claim for a newly evidenced identity; the predecessor need not disappear. |
| `absorb` | 1–3 absorbed predecessors → 1 distinct existing survivor | The absorber retains its identity. Track evidence separately for each absorbed source. |

- Declaration bounds apply to the speech frame only. Preserve all endpoints from valid native owner-ledger rows under snapshot quotas. No automatic copy of legitimacy, mandates, recognized authority, permissions, or physical holdings. Existing owner concept state stays private; report structural continuity is separate from owner claims and physical custody facts.
- Query IDs are opaque, run-scoped, and qualified by the declaring/observing owner. Leave legacy analyst candidates and `/organizations/lineage` untouched; V4-44 does not coalesce owner viewpoints by similarity. Use finalized capture boundary `t+1` for visibility of speech at occurrence `t`; a retrospective declaration can specify a separate effective tick `e <= t` used for evidence matching and traversal, without backdating its visibility. The documented baseline pins and existing schemas remain supported.
- Storage/publication is explicit and independent of scientific completion. The GET-only API uses existing organization settings and subjective-debug capability. No SQL migration or presentation-client change.

## Phase Index

1. [Phase 1: Owner lineage and committed evidence](phase-01-evidence.md) — Tasks 1–2
2. [Phase 2: Historical model and capture](phase-02-history.md) — Tasks 3–4
3. [Phase 3: Publication, historical queries, and qualification](phase-03-queries.md) — Tasks 5–7

## Cross-Phase Dependencies

- Task 3 depends on Task 2's typed finalized-boundary evidence; Task 4 depends on the Task 3 builder.
- Task 5 depends on Tasks 3–4's canonical snapshot and completed-run contract.
- Task 6 depends on Task 4's nonempty played-snapshot fixture and Task 5's read port; Task 7 verifies the full workflow through Task 6.

## Tasks

### Phase 1: Owner lineage and committed evidence

- [x] Task 1: Add structured lifecycle declarations ([details](phase-01-evidence.md#task-1-add-structured-lifecycle-declarations))
- [x] Task 2: Project finalized lineage evidence ([details](phase-01-evidence.md#task-2-project-finalized-lineage-evidence)) (depends on 1)

### Phase 2: Historical model and capture

- [x] Task 3: Build the historical lineage snapshot ([details](phase-02-history.md#task-3-build-the-historical-lineage-snapshot)) (depends on 2)
- [x] Task 4: Collect a bounded historical run and qualify normal execution ([details](phase-02-history.md#task-4-collect-a-bounded-historical-run-and-qualify-normal-execution)) (depends on 3)

### Phase 3: Publication, historical queries, and qualification

- [x] Task 5: Publish immutable lineage snapshots ([details](phase-03-queries.md#task-5-publish-immutable-lineage-snapshots)) (depends on 3, 4)
- [x] Task 6: Serve authorized as-of organization history ([details](phase-03-queries.md#task-6-serve-authorized-as-of-organization-history)) (depends on 4, 5)
- [x] Task 7: Qualify the feature and document the research workflow ([details](phase-03-queries.md#task-7-qualify-the-feature-and-document-the-research-workflow)) (depends on 6)

## Commit Plan

- **Commit 1** (after Tasks 1–4): `feat(organization): capture attributed lifecycle history`
- **Commit 2** (after Tasks 5–7): `feat(api): expose historical organization lineage`

## Definition of Done

- A controlled runner delivers all five declarations through ordinary commands. Typed history fixtures separately prove corroboration, including a successor with no inherited legitimacy and an absorption with a surviving destination ID.
- Historical queries navigate both directions and expose separately attributed records, resources, roles and membership claims without future evidence or inferred physical transfers.
- Capture-off parity, legacy artifact/route contracts, static checks, and the default covered suite are verified; documentation includes a working capture, publication and query example.
