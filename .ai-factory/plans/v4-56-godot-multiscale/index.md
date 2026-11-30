<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-56 Godot Multi-Scale World

Mode: ultra  
Branch: main  
Created: 2026-11-30  
Identifier: `v4-56-godot-multiscale`

## Original Request
v4-56 Godot multi scale world

Naming requirement:

Use `v4-56-godot-multiscale`.

Extend the existing zero-install Godot Web observer.

Continue using the currently pinned repository Godot version unless a separate upgrade is justified.

Godot remains:

- GDScript
    
- Web export
    
- read-only
    
- location-based
    
- prebuilt in CI
    

Implement smooth researcher navigation across:

AGENT SCALE  
LOCATION SCALE  
SETTLEMENT SCALE  
REGION SCALE  
WORLD SCALE

At agent scale show individual events.

At settlement scale prioritize:

population  
activity  
structures  
institutions

At region/world scale prioritize:

migration  
trade  
major organizations  
society boundaries/claims  
large events

Rendering scale must never change simulation fidelity.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: V4-56 extends the V4 observer with location-based presentation of
existing facts and evidence, keeping scientific execution isolated. M6 and
M7 are earlier, open milestones with unrelated work.

## Requirements Reconciliation

Authority: the Original Request defines the five user-facing lenses.
Repository rules, architecture, and the existing wire contracts constrain
what evidence those lenses may display. The roadmap identifies scope. The
existing five-level population taxonomy serves a different purpose and does
not rename the requested lenses. Current source pins take precedence over
older narrative version/count examples in the description and roadmap.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| All five lenses at the same accepted cursor; a deliberate event click may seek. Scope and camera are memory-only and do not alter playback or simulation fidelity. | Original Request; `.ai-factory/ARCHITECTURE.md` §§ Objective authority and runtime, Versioned Extension Contract; `src/observer/scale.py` | Tasks 1–3, 7–8: accepted-cursor/reducer parity, population mirror, interruption and actual Web navigation. |
| Inspection-only full frame or event prefix: exact physical scope; visible event rows clipped to that cursor, with Agent receipts joined through the body's `entity_id` and bounded history labeled partial when necessary. Settlement still works as location context without a candidate. | Original Request; `docs/observer.md` §§ Routes, Bounded playback; `src/api/observer_service.py` (`_event_matches_agent`); `docs/godot-civilization-overlays.md` §§ Evidence classes, Historical playback | Tasks 4, 6, 8: distinct body/registration IDs, dense tail and earlier gaps, origin/arrival, genuine event prefix and capture-off Web. |
| Full boundary plus authorized and opted-in evidence: settlement and institution rows join only at exact scope; Region/World trade, organizations and macro-society rows remain typed, coverage-labeled and pinned. | `docs/godot-civilization-overlays.md` §§ HTTP sidecars, Availability and errors; `docs/observer.md` §§ V4 representations, Cursors and coverage, Evidence anchors | Tasks 5–6, 8: exact and wrong pins, owner isolation, no guessed institution/headquarters; real published history plus typed positive fixtures. |
| Region/World claims are attributed, separately opted-in publication evidence, not replay-time borders. Configured regions are layout, not sovereignty. Macro-society aggregates are not geometry. | `src/api/borders_schemas.py` (`BordersClaimOut`); `src/api/observer_v4_schemas.py` (`MacroSocietyRowOut`); `docs/godot-civilization-overlays.md` § What each visualization means | Tasks 5–6: pinned claims lookup, overlapping or unplaced claim rows, no territory generated from aggregates. |
| Prefix, disabled/uncaptured source, missing anchor, wrong credentials, malformed/stale response: preserve accepted objective view and show the lane's actual coverage. No stale row can cross run, cursor, owner or credential generation. | `.ai-factory/RULES.md`; `docs/observer.md` §§ V4 representations, Limits and failures; `docs/godot-civilization-overlays.md` § Historical playback | Tasks 4–5, 7–8: races, capture-off, legacy discovery, truncation, explicit prefix and debug revocation. |
| Coarse clicks, pans and fine drill-down use the same location layout. Coarse input has one owner; hidden fine layers cannot select or consume the gesture. | Original Request; `clients/godot-observer/scripts/view/{agent_layer,location_layer,camera_rig}.gd` (`_unhandled_input`) | Tasks 2–3, 6, 8: click/drag distinction, stable overlapping targets, modal controls, and legacy input restored on drill-in. |
| GDScript Web export stays pinned at `4.7.2-stable` and runs from the existing CI-prebuilt image without a local Godot install. | Original Request; `clients/godot-observer/export/pins.env`; `.github/workflows/observer-image.yml` | Task 8: Chromium canvas interactions, served assets and export engine attestation, required no-skip image lane. |

## Architecture and Decisions

- **Presentation-only implementation.** Keep the current `Session`,
  accepted frame, `WorldView` and single camera. Add local scope, read and draw
  plans; optical zoom, playback rendering LOD, population profiles and
  simulation cognition fidelity remain independent.
- **Place-based drill-down.** Resolve entity, location and configured region
  from the displayed frame, and settlement candidates from exact retained
  evidence. Use the same location layout at every lens; unregionalized
  runs remain navigable. No new server aggregate, schema, route, or writer.
- **Explicit evidence.** Agent events, settlement counts/activity/structures,
  and regional journeys use existing objective inputs. Institutions, trade,
  organizations, macro-society and claims retain their evidence classes and
  scope. Missing geography remains unplaced. Large events means the curated
  observer-visible types in Task 4; intentionally hidden `disaster_resolved`
  and other private event types are outside this presentation.
- **Bounded client work.** Draw an accepted frame immediately, with one
  optional multiscale read slot and capped, latest-wins updates. No new
  reads of full frames from scale changes. Existing frames are still needed,
  so draw budgets do not qualify server or population scale. Verbose logs
  contain bounded operational metadata only.

## Phase Index

1. [Phase 1: Presentation scope and camera navigation](phase-01-navigation.md) — Tasks 1–3
2. [Phase 2: Cursor-scoped evidence and scale-specific rendering](phase-02-evidence-and-rendering.md) — Tasks 4–6
3. [Phase 3: Compatibility, Web acceptance and documentation](phase-03-acceptance.md) — Tasks 7–9

## Cross-Phase Dependencies

- Task 4 uses the lens, selected scope and accepted-frame lifecycle from Tasks 1 and 3.
- Task 5 extends Task 4's isolated read queue.
- Task 6 uses the camera and UI targets from Tasks 2–3 and lane states from Tasks 4–5.
- Task 7 exercises the integrated Task 6 view; Task 8 uses Task 7's safe
  rendered markers; Task 9 documents the shipped contracts and measured checks.

## Tasks

### Phase 1: Presentation scope and camera navigation

- [x] Task 1: Define five presentation scopes ([details](phase-01-navigation.md#task-1-define-five-presentation-scopes))
- [x] Task 2: Add interruptible camera framing ([details](phase-01-navigation.md#task-2-add-interruptible-camera-framing)) (depends on 1)
- [x] Task 3: Wire the scale bar, drill-down and existing controls ([details](phase-01-navigation.md#task-3-wire-the-scale-bar-drill-down-and-existing-controls)) (depends on 1, 2)

### Phase 2: Cursor-scoped evidence and scale-specific rendering

- [x] Task 4: Read and summarize objective events at the displayed cursor ([details](phase-02-evidence-and-rendering.md#task-4-read-and-summarize-objective-events-at-the-displayed-cursor)) (depends on 1, 3)
- [x] Task 5: Read optional settlement, trade, organization and claims evidence ([details](phase-02-evidence-and-rendering.md#task-5-read-optional-settlement-trade-organization-and-claims-evidence)) (depends on 4)
- [x] Task 6: Render the five lenses without changing accepted data ([details](phase-02-evidence-and-rendering.md#task-6-render-the-five-lenses-without-changing-accepted-data)) (depends on 2, 3, 4, 5)

### Phase 3: Compatibility, Web acceptance and documentation

- [x] Task 7: Prove compatibility and presentation-only behavior ([details](phase-03-acceptance.md#task-7-prove-compatibility-and-presentation-only-behavior)) (depends on 6)
- [ ] Task 8: Qualify the published zero-install Web experience ([details](phase-03-acceptance.md#task-8-qualify-the-published-zero-install-web-experience)) (depends on 7)
- [x] Task 9: Document navigation and hand off verification ([details](phase-03-acceptance.md#task-9-document-navigation-and-hand-off-verification)) (depends on 8)

## Commit Plan

- **Commit 1** (after Tasks 1–3): `feat(observer): add five-lens map navigation`
- **Commit 2** (after Tasks 4–6): `feat(observer): render cursor-scoped multiscale evidence`
- **Commit 3** (after Tasks 7–9): `test(observer): qualify multiscale navigation in the Web export`

## Definition of Done

- All five scales can be opened, drilled and reframed smoothly at the same
  displayed cursor, even on an inspection-only or regionalization-off run.
- Agent shows individual event receipts. Settlement and Region/World show
  their requested priorities with exact scope, provenance and coverage.
- Scale switching does not change simulation, replay, accepted state,
  playback settings, legacy wire contracts, client technology or Godot pin.
- Focused Python regressions, pinned Godot suite, and the published image's
  no-skip Chromium acceptance pass. Timing, bounded-work checks and evidence
  limits are documented. Environment-blocked checks are not certification.
