<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-58 Godot diplomacy conflict

Mode: ultra  
Identifier: `v4-58-godot-diplomacy-conflict`  
Branch: `main` (automatic branch creation off)  
Created: 2026-12-01

## Original Request

v4-58 Godot diplomacy conflict

Naming requirement:

Use `v4-58-godot-diplomacy-conflict`.

Add visualization for:

- territorial claims
    
- disputed claims
    
- representatives
    
- diplomatic communication
    
- treaties
    
- ceasefires
    
- organized conflict
    
- movement groups
    
- route blockages
    

Never display researcher-inferred borders as objective terrain.

Use distinct overlay categories for:

claim  
agreement  
physical control  
analytical society boundary

Allow selecting an agreement/conflict and viewing its event lineage.

## Settings

- Testing: yes
- Logging: verbose, with closed reason codes, counts and timings only
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: The Godot presentation and detached read composition expose existing V4 evidence while leaving behavior, simulation authority and other M8 work unchanged.

## Requirements Reconciliation

Authority: the original request defines the Godot deliverables; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` govern authority and compatibility; existing typed replay/publication contracts govern which observations and links may be shown. The roadmap indicates scope.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Claim, agreement, physical control, and analytical society boundary can be visible together. Evidence remains separate and togglable; disputed rows are not collapsed into overlap counts. No inferred polygon, terrain conversion, sovereignty, or route change. | Original Request; `docs/godot-observer.md` — Border overlay and Multi-scale navigation; `src/simulation/borders_models.py` — typed layers | Native projector cases; Godot shape/label and coincident markers; Web topology parity. |
| Representatives and attributed speech remain subjective. A committed delivery can prove the speech happened, not that its content or claimed authority is true. Treaty/ceasefire selection retains version/attribution. | `docs/diplomacy.md` — treaties and ceasefires; `src/agents/cognition/diplomacy_communication.py` — bounded frames | Typed frame/lineage tests; real published treaty or agreement in Web. |
| Organized conflict and movement groups use retained episode/wave rows. Only verified closed route state supplies a route blockage; migration causes have no blockage kind and do not imply closure. | `src/simulation/organized_conflict_models.py`, `src/simulation/migration_displacement_models.py` — `_CAUSE_KINDS`; `src/simulation/infrastructure_models.py` — `TravelRouteRecord` | Native candidate-member fixture and a positive closed-route fixture; restricted routes, conflict rows and movement waves cannot supply a closure. |
| Inspection only may read verified route blockages. Debug authorizes retained sources only in their applicable scope; exact physical presence/use from the retained borders store still requires debug. Offline, capture-off, unproved old snapshots, and disabled lanes never fabricate rows. | `docs/godot-observer.md` — Evidence reads; `src/api/routes/observer_v4.py` — capability split | API auth-before-read; Godot no-request; browser capture-off/no credential leakage. |
| Full accepted boundary permits an exact retained publication; an actual prefix clips routes/delivery to its sequence and does not promote the final snapshot to as-of evidence. The final event of tick `T` uses full boundary `T+1`. Historical-map mode suspends this panel. | `docs/godot-observer.md` — Multi-scale navigation and Historical map mode; `src/simulation/replay.py` — `scene_through_event`; `src/api/observer_v4_retained.py` — proved boundaries | Verify early prefix versus final-event normalization, proof mismatch, delayed seek and history-mode invalidation. |
| Selecting an agreement/conflict shows proved native links. Legacy border-domain testimony, hidden events and missing receipts are non-navigable. Go to event is the only new action that seeks. | Original Request; `src/agents/cognition/borders.py` — `AgreementAct.PROPOSE`; `src/api/observer_service.py` — `event`; `src/analysis/organized_conflict_events.py` — harvest indices | Native version refs and exact detector membership, near-neighbor/cross-owner regressions, real Web selection and explicit jump. |

## Architecture and Decisions

- A closed observer sidecar serves overview and selected lineage using existing replay and retained read ports. A small optional digest-bound historical evidence index preserves exact provenance that legacy summary rows omit. Native border and diplomatic agreements share a control while keeping independent read coverage and revisions. No runner config, simulation behavior, command/event taxonomy, SQL migration, observer base protocol or existing HTTP route changes.
- The browser uses default-closed Godot controls, separate evidence classes, an explicit latest-wins request slot, and the already accepted frame/layout. Unknown geometry stays selectable in the list as unplaced; no map or camera authority is granted to overlays.
- Exact retained coverage is deliberately narrower than physical playback. Without a proved publication boundary or occurrence association, the panel reports the gap; a researcher can still navigate to a verified event from a selectable covered row.
- `/version` adds sidecar discovery. Older servers and fixtures demand no new requests. The pinned `4.7.2-stable` export and existing Web verification remain the normal delivery path.

## Phase Index

1. [Phase 1: Observer evidence and lineage](phase-01-evidence-and-lineage.md) — Tasks 1–3
2. [Phase 2: Scoped client reads](phase-02-client-read-path.md) — Tasks 4–5
3. [Phase 3: Map, selection, and event lineage](phase-03-map-and-lineage.md) — Tasks 6–8
4. [Phase 4: Real Web acceptance and documentation](phase-04-qualification.md) — Tasks 9–10

## Cross-Phase Dependencies

- Task 1 declares the neutral evidence read contract and verifies projection with a test reader; Task 2 implements proof publication and the verified adapter; Task 3 wires both into authenticated, canonical requests before the client consumes them.
- Tasks 4–5 provide the typed results and invalidate stale scope before Tasks 6–8 paint or select.
- Task 9 qualifies the end-to-end surface from produced artifacts. Task 10 records the supported contract and actual verification outcomes.

## Tasks

### Phase 1: Observer evidence and lineage

- [x] Task 1: Define and project the observer evidence families ([details](phase-01-evidence-and-lineage.md#task-1-define-and-project-the-observer-evidence-families))
- [x] Task 2: Retain proof for agreement and conflict selection ([details](phase-01-evidence-and-lineage.md#task-2-retain-proof-for-agreement-and-conflict-selection)) (depends on 1)
- [x] Task 3: Serve bounded overview and lineage GETs ([details](phase-01-evidence-and-lineage.md#task-3-serve-bounded-overview-and-lineage-gets)) (depends on 1, 2)

### Phase 2: Scoped client reads

- [x] Task 4: Decode and scope evidence pages ([details](phase-02-client-read-path.md#task-4-decode-and-scope-evidence-pages)) (depends on 3)
- [x] Task 5: Own one bounded sidecar request slot ([details](phase-02-client-read-path.md#task-5-own-one-bounded-sidecar-request-slot)) (depends on 4)

### Phase 3: Map, selection, and event lineage

- [x] Task 6: Render distinct evidence layers ([details](phase-03-map-and-lineage.md#task-6-render-distinct-evidence-layers)) (depends on 5)
- [x] Task 7: Add a selectable diplomacy and conflict panel ([details](phase-03-map-and-lineage.md#task-7-add-a-selectable-diplomacy-and-conflict-panel)) (depends on 5, 6)
- [x] Task 8: Show event lineage and provide an explicit event jump ([details](phase-03-map-and-lineage.md#task-8-show-event-lineage-and-provide-an-explicit-event-jump)) (depends on 3, 5, 7)

### Phase 4: Real Web acceptance and documentation

- [x] Task 9: Verify real replay, capture-off, and Web behavior ([details](phase-04-qualification.md#task-9-verify-real-replay-capture-off-and-web-behavior)) (depends on 8)
- [x] Task 10: Document evidence and coverage ([details](phase-04-qualification.md#task-10-document-evidence-and-coverage)) (depends on 9)

## Commit Plan

- **Commit 1** (after Tasks 1–3): `feat(observer): expose scoped diplomacy and conflict evidence`
- **Commit 2** (after Tasks 4–6): `feat(godot): render scoped diplomacy and conflict overlays`
- **Commit 3** (after Tasks 7–10): `feat(godot): inspect agreement and conflict event lineage`

## Definition of Done

- All nine requested families are visible where evidence is available; all four category toggles and their visual cues remain distinguishable when combined.
- An inferred society boundary can never become objective terrain or change adjacency, routes, collisions, or accepted playback state.
- A real retained agreement and a real retained conflict can each be selected in the Web observer and show proven event lineage. Selection never seeks; an explicit jump uses the exact verified tick and sequence.
- Gaps, incompatible boundaries, unplaced geometry, and restricted evidence are distinguishable from complete-empty evidence; stale replies can never repaint.
- Compatibility, pinned headless Godot, and real Web gates are recorded, with documentation complete and unexecuted lanes identified.
