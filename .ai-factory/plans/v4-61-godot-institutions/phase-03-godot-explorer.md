# Phase 3: Build the Godot institutions explorer

Plan: [index.md](index.md)
Tasks: 6–8
Depends on: Phase 2 / Task 5

## Objective

Researchers can select an organization, inspect its evidence, follow lineage and role changes, and explicitly jump to a visible event from a legal/dispute timeline.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/net/research_modes_source.gd` | dedicated latest-wins source; `set_perspective` | Reference for cancellation, per-intent generation and credential isolation. |
| `clients/godot-observer/scripts/net/version_client.gd` | `observer_research_modes_protocol` | Feature discovery defaults to unsupported. |
| `clients/godot-observer/scripts/protocol/diplomacy_conflict_models.gd` | `SCHEMA`, `PROTOCOL` | Strict parsing of bounded retained rows and exact occurrences. |
| `clients/godot-observer/scripts/main.gd` | `_on_perspective`, `_on_history_mode_changed`, `_on_multiscale_frame_sought`, `_on_event_seek` | Context invalidation and existing navigation; no independent player. |
| `clients/godot-observer/scripts/net/session.gd` | `seek_event` | Existing same-run event navigation. |
| `clients/godot-observer/scripts/ui/ui_layer.gd` | `ResearchModesPanel` wiring | Existing panel toggles, signals and status. |

## Files to Change

Paths in this table are relative to `clients/godot-observer/`.

| Path | Action | Required change |
|---|---|---|
| `scripts/protocol/institutions_models.gd`, `scripts/net/institutions_source.gd` | Create | Strict parser and isolated paginated GET source. |
| `scripts/net/version_client.gd`, `scripts/net/session.gd` | Modify | Discover protocol, own the source, provide current context/credentials and normal event navigation. |
| `scripts/main.gd`, `scripts/ui/ui_layer.gd`, `scenes/main.tscn` | Modify | Default-closed entry point, view lifecycle, mount the new panel and connect signals. |
| `scripts/ui/institutions_panel.gd`, `scenes/ui/institutions_panel.tscn` | Create | Directory, detail tabs, timeline, keyboard-selectable evidence and navigation controls. |
| `scripts/presentation/institutions_view.gd`, `scripts/ui/institutions_lineage_graph.gd` | Create | Pure render model plus bounded directed lineage and role track drawing in the panel. |
| `tests/test_institutions_models.gd`, `tests/test_institutions_source.gd`, `tests/test_institutions_panel.gd`, `tests/test_institutions_view.gd`, `tests/run_protocol.gd` | Create / modify | Register all four suites and exercise adverse and success paths. |

## Task 6: Add strict Godot protocol and transport

**Intent.** Make this a separately cancellable observer read with bounded memory and no accidental disclosure.

**Steps and contracts.**
1. Teach `version_client.gd` to return `observer_institutions_protocol`, default `""`; only exact `observer-institutions-v1` enables the toggle. Parse the Task 4 envelopes in `InstitutionsModels.parse_page` and `parse_occurrence`, both with `expected_intent`. Require exact keys, closed enums, exact scope, numeric integral/nonnegative values within the interoperable safe-integer range, and bounded text/IDs/counts. Check run, family, organization, boundary, revision (also on first detail page), and derived `after_boundary` for event targets. Reject duplicate row IDs, cross-family payloads, and internal occurrence fields in list rows before changing panel state.
2. In `InstitutionsSource` implement `configure`, `set_context`, `request_page`, `request_occurrence`, `load_more`, `retry`, and `clear`; emit changes only for the current scope. Session owns one dedicated `HTTPRequest` as in `research_modes_source.gd`; set its body limit before request, disable redirects, and send only same-origin debug header credentials using the session capability selection. One in-flight request plus one replaceable pending intent; bind kind, context generation, boundary, revision, family/lane, organization, row and cursor when applicable. Invalidate synchronously via `credentials_changed` (including forget/same-run replacement), `source_cleared`, `run_id_applied`, session source teardown/origin replacement, and `main.gd` perspective entry; cancel the pending request, clear rows, selected target, notices and pending UI state before any redraw. Compare a late callback's full intent before mutating even a busy/error indicator. Ordinary frame advancement alone never clears the independent evidence pin.
3. Cap responses at 256 KiB, 25 rows/page, four retained row pages per tab (100 rows). For more results use explicit next/previous page windows, replacing older rows; keep only bounded page start tokens, and allow restarting from page one. A `409` invalidates that scope and offers restart, never appends entries from a new revision. Timeout/overload shows retry; 401/403 shows restricted with rows cleared; unsupported/disabled/unavailable remain distinct. Deduplicate defensively during the bounded append; duplicates across pages invalidate that result rather than silently hiding them.

**Evidence, tests and verification.** User-requested exploration; `.ai-factory/ARCHITECTURE.md` research capabilities; Task 5 wire table. Add parser tests for unknown keys, malformed numeric/enum fields, wrong family/org/revision, oversized/duplicate data and impossible occurrence; source tests with injected completions for A→B, same-tick credential revocation, perspective switch, rapid tab change, cursor invalidation, cap and retry. Run the two pinned Godot commands below. Accept when stale/incompatible responses cannot render and toggle-off never issues a read.

## Task 7: Build the organization selector and detail tabs

**Intent.** Make each requested organization field discoverable with understood provenance.

**Steps and contracts.**
1. Add the `Institutions` toggle and mount `InstitutionsPanel` beside existing sidecars. Open a directory for the connected run and select the most recent retained boundary at/before the accepted full-frame boundary; if the first page has only newer boundaries, follow its continuation until a match or exhaustion (max 32 entries), then require explicit selection if none. Selection pins the directory row's `(B, publication_revision)` for organization and detail pages. Always show `Evidence at boundary B` independently of `World at boundary W` (label a partial prefix by its accepted tick/sequence). Refresh never moves a selected pin. Explicit boundary change clears candidate/tab state; first candidate selection opens Membership. Keep selection across ordinary playback and explicit jumps. After any context-clearing event require explicit reopen. Without a debug credential show local restricted state and issue no institutions request; a debug-only panel remains usable without navigation.
2. Add Membership, Roles, Resources, Procedures, Decisions, Lineage, Disputes & rules, Agreements and Timeline. Keep disputed membership and normal reports distinct; show role references and native succession evidence; distinguish resource claims from verified custody; show procedure reports and decision/implementation status as attributed. Agreements distinguishes internal commitments and linked agreements. Disputes & rules groups `current`, `not_current` and `unknown` from the same pinned owner reports and shows conflicting accounts side by side; keep children qualified per parent. Display evidence class, source coverage and dates, with a contextual legend. Unknown/unlinked evidence is visible in section summaries and never assigned to the candidate.
3. Use the repo's basic Godot controls (`Tree`/`ItemList`, `TabContainer`, `RichTextLabel` with BBCode disabled, focusable buttons); give stable control names `InstitutionsToggle`, `InstitutionsPanel`, `OrganizationList`, `InstitutionTabs`, `InstitutionJump`. Wire `boundary_selected`, `organization_selected`, `tab_selected`, `page_requested`, `retry_requested`, `jump_requested` through `ui_layer.gd`. A single click, double click, and keyboard navigation only select/inspect unless the explicit Jump or related-organization button is pressed. Clear incompatible panel data immediately on lifecycle changes; no logs with labels, names, participant claims, or selections.

**Evidence, tests and verification.** User's selection list; `docs/godot-observer.md` V4-57/58/60 UI conventions. Add headless scene tests for default-off older server, exact boundary label independent of current frame, each tab, membership group, related-candidate selection, no implicit seeks, credentials/perspective revocation, unavailable vs empty. Run the pinned suite below. Accept when every requested field is available through an explicitly labeled tab and global browsing remains unchanged when closed.

## Task 8: Visualize split/merge, role succession and legal timeline

**Intent.** Show temporal structure without suggesting inferred authority or moral conclusions.

**Steps and contracts.**
1. Implement pure `InstitutionsView.build_lineage(rows)` and `build_role_tracks(rows)`; build a focused one-hop directed graph with all endpoints of each returned transition. Each split/merge is one labeled junction; predecessor links enter and successor links leave. Use boundary as horizontal ordering, qualified ID as deterministic tie-break, and a stable vertical row per visible node or role. Draw explicit endpoints and labels in a scrollable `Control` with a keyboard-selectable text equivalent. Distinguish candidate lineage from attributed lifecycle by line style and legend. Use complete textual fallback above 64 visible nodes/128 links. A server-qualified selectable endpoint carries its candidate ID; open it directly via the pinned Membership query even when the directory page has not been loaded. Stubs without a qualified ID remain text-only; a pinned 404 clears that attempted navigation without selecting another candidate.
2. Role tracks are per qualified organization role/office and, where applicable, per source perspective; plot native occupancy/assignment observations, vacancy, contest and evidence gaps at actual recorded ticks. Draw connecting arrows only for matched native succession/supersession edges; observed assignment sequences remain tick markers, visible side by side when contradictory. No winner selection, gap interpolation, or invented handover. Equal-tick markers sort by qualified row ID and remain distinct.
3. In Timeline use API order, lane filters, and distinct labels for observed delivery/act, claim, proposal, response, apparently accepted report, and analytical transition. Do not imply a verdict or moral rank. Selection opens metadata; with an inspection credential it requests an event target for every eligible kind, regardless of internal witness presence. Hide Jump until a current-scope verified target arrives. Ordinary explicit Jump uses `seek_event(T, sequence)` and acknowledges the existing accepted cursor (possibly a partial prefix). History explicit Jump uses `seek_history_tick(T+1, intent_id)` within the pinned range and accepts only the session-confirmed full frame; use `history_state_changed` and the session's applied-frame path, treating an already displayed full target as success and another consumer's in-flight target as pending without claiming ownership. Cancel only this explorer's owned history intent on invalidation via `cancel_research_history_intent`; never cancel a user's unrelated scrub. A hidden or absent witness is rendered identically; without inspection, no lookup or jump is attempted. The evidence pin survives a successful jump.

**Evidence, tests and verification.** Original split/merge, succession and legal requirements; `docs/organization-lineage.md`; `docs/observer.md` historical map and V4 diplomacy. Test 1→2 then 2→1, missing endpoint, selectable endpoint beyond first directory page, initial pin found on the second boundary page, large junction fallback, competing office claims and gaps, no-witness vs hidden outcomes, exact ordinary prefix, already-displayed and superseded history targets, stale response/error silence and no inspection credential. Run pinned tests below. Accept when graph and list explain the same transitions, and only explicit Jump can alter world position.

## Phase Verification

```sh
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

Use the pinned `4.7.2-stable` editor; require clean import and `godot_protocol_tests failed=0`.

## Phase Risks and Mitigations

- A selected organization can outlive the world frame or change while a request is in flight. The panel keeps a separate evidence pin and response generation; Jump rechecks membership in the active view.
- Split/merge and recurrent contested assignments can be visually dense. Keep ordered text alternatives and explicit draw bounds, with paging rather than client-side inference.

## Phase Completion Checklist

- All registered suites pass and every tab renders the correct evidence class and coverage state.
- Verify current selection survives an ordinary frame change and explicit jump, and is cleared on privacy changes.
- Update Tasks 6–8 in `index.md` after verification.
