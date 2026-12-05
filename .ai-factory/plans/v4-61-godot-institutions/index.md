<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-61 Godot Institutions

Mode: ultra
Plan identifier: `v4-61-godot-institutions`
Branch: `main`
Created: 2026-12-04

## Original Request

v4-61 Godot institutions

Naming requirement:

Use `v4-61-godot-institutions`.

Implement comprehensive organization/institution exploration.

Selecting an organization should show:

- membership
    
- disputed membership
    
- roles
    
- resources
    
- procedures
    
- decisions
    
- predecessor/successor lineage
    
- current disputes
    
- agreements
    
- historical timeline
    

Visualize organization splits and mergers.

Show role succession over time.

Support legal/dispute event visualization without treating a resolution as objective moral truth.

## Settings

- Testing: yes
- Logging: verbose, with the repository's metadata-only allowlist
- Docs: yes, mandatory `aif-docs` checkpoint
- Git: branch creation disabled by project config; bundle uses the requested slug

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"
Rationale: Read-only observer composition over existing organization, legal, office and agreement evidence is part of ongoing M8 presentation work.

## Requirements Reconciliation

Authority: The original request sets feature scope; `AGENTS.md`, the project rules and `.ai-factory/ARCHITECTURE.md` govern boundaries; executable native artifact/auth/replay contracts govern what existing evidence proves. The roadmap is a scope indicator. `docs/organization-lineage.md`, `docs/observer.md` and `docs/godot-observer.md` refine the read and navigation contracts. The warmed description/roadmap contain older version counts; use `simulation.compatibility` for exact executable pins and verify no writer/version change from this plan.

| Decision / supported combination | Source path and section | Verification evidence |
|---|---|---|
| Selected candidate + organization publication: render reported membership, disputed membership, roles, resources, procedures and decisions; historical or legacy schema gaps remain labeled. No state changes. | Original Request; `src/simulation/organization_models.py` — candidate/member/operation/decision contracts | Projection and all-tab headless tests; positive published API/browser rows. |
| Terminal owner exports + matching finalized receipt + verified journal boundary B: publish; an objective commit alone cannot certify owner state. Prior/gapped optional history stays unavailable or partial. | `src/simulation/runner_models.py` — `SimulationRunnerResult`, `FinalizedTickReceipt`; `src/experiments/organization_lineage_capture.py` — capture result | Phase 1 real runner, positive durable sidecar and missing-receipt/wrong-boundary cases. |
| Exact contributing owner/concept + native lineage/office/legal/agreement link: show only qualified association. Missing, cross-run or ambiguous anchors show coverage gaps; no reassignment or graph completion. | `src/analysis/organization_detection.py` — contributor tuples; `docs/organization-lineage.md`; Task 2 native anchors | Same-name/cross-owner/missing fixtures, split and merge junctions, conflicts and succession gaps, real played lineage. |
| Configured debug + exact eligible publication B: pin revision and serve data at B. Disabled, empty, unavailable, partial and stale revisions stay distinct; no fallback to the playback tick or head. | `src/api/security.py`; `src/api/observer_service.py`; `.ai-factory/ARCHITECTURE.md` — research capabilities | Header-auth matrix, 409 restart, unavailable source and feature-off playback tests. |
| Debug-only or no verified event: retain evidence and attribution, no seek. Visible exact occurrence + inspection: explicit Jump to event prefix in ordinary mode, or full `T+1` in in-range history mode. No witness bit or derived event date in list pages. | `docs/observer.md` — observer replay; `clients/godot-observer/scripts/net/session.gd` — `seek_event`/`seek_history_tick` | Identical lists for hidden vs absent witnesses; wrong sequence/no credential; ordinary prefix and owned history intent tests. |
| Open/reopened vs apparently resolved vs unknown: label each native account independently; show conflicts side by side. No verdict, correctness, ranking or moral ground truth. | Original Request; `src/agents/cognition/legal_disputes.py` — dispute status and resolution records; `src/experiments/dispute_publication.py` — ranked `_case_status` is not owner state | Same case with two incompatible owner statuses; headless labels and positive browser selection. |

## Architecture and Decisions

- Default-closed Godot Institutions panel: directory, pinned publication/candidate selection, evidence tabs, directed split/merge graph, role tracks, and a legal/history timeline. The evidence pin is independent of world playback.
- Explicit programmatic publication from existing finalized evidence through `research_runner` and `experiments`; a new bounded detached artifact and read port live in `simulation`, with a filesystem adapter in `persistence`. Legal witnesses are read-only metadata proven against committed occurrences. Existing APIs, publications and cognition remain independent of the explorer.
- Two optional authenticated observer GETs and an additive `/version` key; purpose-specific cursors and exact proof. No API import of analysis, new runtime capture hook, SQL migration, runner/result/event/command changes, or base observer protocol change. Existing clients and runs keep their ordinary behavior.
- The explorer links evidence where native provenance qualifies it. Its graph distinguishes inferred candidate transitions and attributed owner-native lineage. Claims and legal resolutions never confer authority or evaluate moral correctness.

## Phase Index

1. [Phase 1: Evidence composition](phase-01-evidence-composition.md) — Tasks 1–3
2. [Phase 2: Observer API](phase-02-observer-api.md) — Tasks 4–5
3. [Phase 3: Godot explorer](phase-03-godot-explorer.md) — Tasks 6–8
4. [Phase 4: Qualification](phase-04-qualification.md) — Tasks 9–10

## Cross-Phase Dependencies

- Task 4 depends on Task 3 for a bounded reader and the durable production fixture. Task 5 consumes Task 4's closed wire DTOs and cursor behavior.
- Task 6 depends on Task 5 for closed schemas, auth and discovery.
- Task 9 depends on Tasks 3, 5 and 8 for end-to-end publication, read and navigation.
- Task 10 depends on Task 9 so docs and validation reflect the delivered interaction and tested limits.

## Tasks

### Phase 1: Evidence composition

- [x] Task 1: Define immutable evidence and certainty contracts ([details](phase-01-evidence-composition.md#task-1-define-immutable-evidence-and-certainty-contracts))
- [x] Task 2: Build exact candidate associations and timeline rows ([details](phase-01-evidence-composition.md#task-2-build-exact-candidate-associations-and-timeline-rows)) (depends on 1)
- [x] Task 3: Add explicit durable publication and bounded reads ([details](phase-01-evidence-composition.md#task-3-add-explicit-durable-publication-and-bounded-reads)) (depends on 2)

### Phase 2: Observer API

- [x] Task 4: Query pinned evidence and verify event targets ([details](phase-02-observer-api.md#task-4-query-pinned-evidence-and-verify-event-targets)) (depends on 3)
- [x] Task 5: Register routes, authentication and feature discovery ([details](phase-02-observer-api.md#task-5-register-routes-authentication-and-feature-discovery)) (depends on 4)

### Phase 3: Godot explorer

- [x] Task 6: Add strict Godot protocol and transport ([details](phase-03-godot-explorer.md#task-6-add-strict-godot-protocol-and-transport)) (depends on 5)
- [x] Task 7: Build the organization selector and detail tabs ([details](phase-03-godot-explorer.md#task-7-build-the-organization-selector-and-detail-tabs)) (depends on 6)
- [x] Task 8: Visualize split/merge, role succession and legal timeline ([details](phase-03-godot-explorer.md#task-8-visualize-splitmerge-role-succession-and-legal-timeline)) (depends on 7)

### Phase 4: Qualification

- [x] Task 9: Add positive and negative end-to-end qualification ([details](phase-04-qualification.md#task-9-add-positive-and-negative-end-to-end-qualification)) (depends on 3, 5, 8)
- [x] Task 10: Document operation and prove regression parity ([details](phase-04-qualification.md#task-10-document-operation-and-prove-regression-parity)) (depends on 9)

## Commit Plan

- **Commit 1** (after Tasks 1–5): `feat(observer): publish and serve retained institution evidence`
- **Commit 2** (after Tasks 6–10): `feat(godot): explore organizations and institutional history`

## Definition of Done

- A selected organization exposes every requested section with positive linked data in the acceptance fixture and honest availability for older, partial or unlinked publications.
- A visible directed graph distinguishes split and merge; role tracks show evidenced succession, contested claims, gaps and vacancy. Each has a keyboard-selectable text equivalent.
- The timeline distinguishes committed delivery or acts from claims, proposals, responses and analytical transitions. A resolution is displayed as attributed status and has no moral or adjudicative meaning.
- Event jumps require an exact ordinarily visible occurrence, active authorization and explicit action; inspecting an organization and browsing its lineage never seeks or starts/stops playback.
- Verified positive native-publication → API → Godot Web interaction, feature-off/restricted paths, static/architecture and pinned Godot lanes are reported separately with blockers for any unexecuted lane. Documentation reflects exact contracts and M8 remains open.

## Verification Receipt

Executed locally on 2026-12-04 after `feat(observer)` and `feat(godot)` commits:

- New Python unit lanes: `tests/unit/test_observer_institutions_projection.py`,
  `test_observer_institutions_composition.py`, `test_observer_institutions_store.py`,
  `test_observer_institutions_api.py` — 36 passed.
- Combined targeted + architecture lane: 885 passed, 1 skipped.
- `ruff check src tests`: clean. `mypy src`: clean. `lint-imports`: 25 kept, 0 broken.
- V1 regression, V2 scientific invariants, observer API and presentation static
  suites passed.
- Pinned Godot `4.7.2-stable` editor import: no script parse errors.
- Pinned Godot `4.7.2-stable` protocol suite: `godot_protocol_tests failed=0`,
  including `test_institutions_models.gd`, `test_institutions_source.gd`,
  `test_institutions_view.gd`, and `test_institutions_panel.gd`.
- Web export: `docker build --target observer-export` completed with 10 files,
  41,551,402 bytes.
- Durable PostgreSQL integration: `tests/integration/test_observer_institutions_publication.py`
  — 6 passed against a disposable `palimpsest_test` database, including the
  positive played runner → journal → sidecar path and missing-receipt,
  wrong-run, wrong-boundary and wrong-capture cases.
- Compose/Playwright on `palimpsest-api:v461` (built from this source tree):
  `test_v461_retained_institutions_evidence`,
  `test_v461_browser_institutions_selection`, and
  `test_v461_browser_institutions_restricted` — 3 passed. The browser lane
  opened the real Godot canvas, authenticated, pressed `I`, waited for at least
  six detail lanes/rows, and observed `/observer/institutions` traffic only
  after opening. The restricted lane sent no institution request and kept
  ordinary inspection available.
- Documentation updated in `docs/observer.md`, `docs/godot-observer.md`,
  `docs/development.md`, and `docs/configuration.md`.

No lane remains unexecuted for this bundle. M8 stays open.

The full `tests/unit` run currently reports 16 pre-existing failures unrelated to
this bundle (runner v68 pin guards, stale baseline doc assertions, and unrelated
runner/event tests).

## Remediation Verification (2026-12-05)

- Store recovery now keeps an indexed body and removes only the intent orphan;
  new interruption tests cover index replacement and staged-body cleanup.
- Boundary continuations pin a digest of public directory rows and return 409
  when the directory changed; malformed/expired/cross-scope cursors return 400.
  Detail families require `revision`, corrupt backing stores return 503, and all
  institution error responses use `Cache-Control: no-store`.
- Godot rows now render evidence class, source, tick spans, status/currentness
  and closed payload fields; Lineage and Roles mount bounded graph/role-track
  drawings with keyboard-selectable text equivalents, and the boundary directory
  follows continuations up to its 32-row limit.
- Compose fixture covers resources, procedures, decisions, two role holders,
  split and merge lineage, competing attributed case statuses, missing-revision
  rejection and error `no-store`; the release workflow registers the new lane.
- Revalidated: 894 targeted unit/architecture passed (1 skipped), 6 integration
  passed, 3 Compose/Playwright lanes passed on `palimpsest-api:v461-fix`, and
  pinned Godot `4.7.2-stable` reported `godot_protocol_tests failed=0`.
