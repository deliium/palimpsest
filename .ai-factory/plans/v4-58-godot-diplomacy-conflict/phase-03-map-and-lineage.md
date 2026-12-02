# Phase 3: Map, selection, and event lineage

Plan: [index.md](index.md)  
Tasks: 6–8  
Depends on: Phase 2

## Objective

Make the four border categories independently readable and all nine requested families discoverable. Selecting an agreement or conflict opens its attributed evidence and committed event lineage without changing replay position.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/view/border_overlay.gd` | `KIND_TO_LAYER`, `_marker_style`, `_rebuild` | Existing classification is useful; `_rebuild` deduplicates by location and falls back to `Vector2.ZERO`, both unsuitable for the new view. |
| `clients/godot-observer/scripts/view/world_view.gd` | `set_border_overlay`, `clear_border_overlay`, multiscale layer and glyph selection | Add a sibling presentation layer; keep legacy overlays and camera behavior intact. |
| `clients/godot-observer/scripts/main.gd` | `_on_event_seek`, `_on_multiscale_lens`, `_on_multiscale_live_event`, history mode hooks | Existing accepted frame, scope and seek wiring remain authoritative. |
| `clients/godot-observer/scripts/ui/overlay_legend.gd` | `_build_toggles`, `overlay_toggled` | Existing evidence badges and independent overlay controls. |
| `clients/godot-observer/scenes/ui/multiscale_panel.tscn`, `clients/godot-observer/scripts/ui/multiscale_panel.gd` | `Column/EvidenceRow`, `_bind_existing` / `_ensure_layout` | Concrete entry region for the new panel; both scene and fallback controls must expose it. |
| `docs/godot-observer.md` | Multi-scale navigation; Historical map mode | Coarse gestures have one camera owner; historic maps distinguish requested from displayed tick. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `clients/godot-observer/scripts/presentation/diplomacy_conflict_view.gd` | Create | Pure row selection, exact placement, style, and display cap logic. |
| `clients/godot-observer/scripts/view/diplomacy_conflict_layer.gd` | Create | Non-interactive canvas drawing over the current layout. |
| `clients/godot-observer/scripts/view/world_view.gd` | Modify | Own and clear the new renderer on frame/source transitions. |
| `clients/godot-observer/scripts/ui/diplomacy_conflict_panel.gd`, `clients/godot-observer/scenes/ui/diplomacy_conflict_panel.tscn` | Create | Closed-by-default panel with filters, evidence rows, coverage, and lineage. |
| `clients/godot-observer/scripts/ui/ui_layer.gd`, `clients/godot-observer/scenes/ui/ui_layer.tscn`, `clients/godot-observer/scripts/main.gd` | Modify | Mount the panel; route scope, selection, retry, and explicit seek through the normal entry point. Preserve the existing history-map controls and layout. |
| `clients/godot-observer/scenes/ui/multiscale_panel.tscn`, `clients/godot-observer/scripts/ui/multiscale_panel.gd` | Modify | Add the collapsed entry button in `Column/EvidenceRow` and the equivalent dynamic fallback. |
| `clients/godot-observer/tests/test_diplomacy_conflict_view.gd`, `clients/godot-observer/tests/test_diplomacy_conflict_panel.gd`, `clients/godot-observer/tests/run_protocol.gd` | Create / modify | Exercise placement, rendering metadata, keyboard selection, and lifecycle. Register new cases in the existing runner. |

## Task 6: Render distinct evidence layers

### Intent and implementation

1. `diplomacy_conflict_view.gd` takes validated rows, the accepted layout's location centers, and the current lens/scope. Build glyphs keyed by `(family, row_id, anchor)`. Map accepted center IDs independently with the native schemes `bloc-` + first 16 hex SHA256 of the ID, and `mdl-` + first 16 hex SHA256 of `location|<ID>`. Check deterministic token parity against native vectors. Preserve typed namespaces and reject ambiguous tokens, unknown positions and out-of-scope endpoints for drawing; keep list rows with coverage. Do not join labels or infer place from last-seen participants. Movement waves draw endpoint witnesses only: never a straight connector as a claimed route.
2. Use four separate checkboxes and a legend: **Claim** uses dashed rings; disputed claims add a split marker and “disputed” text. **Agreement** uses double-outline markers or a double link when an explicit endpoint pair is known; Treaty and Ceasefire labels come from the source kind. **Physical control** uses a solid outlined glyph labeled “observed presence/use,” never “owner” or “sovereign.” **Analytical society boundary** uses dotted hollow witnesses/links only where the source supplies explicit place or edge evidence; otherwise show a clearly analytical, unplaced row. No fill, hull, guessed boundary, or mutation of terrain, region guides, graph adjacency, route availability, or collision state.
3. Use separate family badges/icons for representatives, diplomatic communication, organized conflict, and movement groups. Draw a solid crossbar labeled “Route closed” only for a verified closed route matching its native edge and both accepted location IDs. Do not derive a closure from a ceasefire, conflict episode, movement wave, or ordinary restricted route. These families are separate from the four border categories. Preserve independent rows at the same place with deterministic screen-space offsets.
4. `diplomacy_conflict_layer.gd` uses a bounded draw list (160 glyphs, 80 links, 48 labels, lower of those caps and loaded coverage); no capture of canvas input. Maintain the existing camera ownership and fine/coarse hit-testing. Panel row selection is the supported pointer/keyboard selection path; highlight the selected item's glyph if placed. Show per-family unplaced and local omission counts; do not collapse counts to zero on budget exhaustion.

### Errors, tests, and completion

- Drop malformed geometry at the validated input boundary; a valid row with unknown geometry is unplaced, including at `(0,0)` where a real exact anchor may legitimately exist. Use closed reason and aggregate count logs only; do not log IDs, coordinates, or payloads.
- In `test_diplomacy_conflict_view.gd`, cover overlapping claims, disputed versus uncontested, distinct category shape/text/authority, unresolved and colliding tokens, a known real origin, same endpoint pair with two different route IDs, no inferred society edge/fill, deterministic cap, and identical world topology/terrain before and after toggling. Test renderer reset and selected-glyph highlighting.
- Run `godot --headless --path clients/godot-observer --script res://tests/run_protocol.gd`. Expect `failed=0`; with all four categories visible, each is independently recognizable without color and toggling any one leaves the other three intact.

## Task 7: Add a selectable diplomacy and conflict panel

### Intent and implementation

1. Add a **Diplomacy & conflict** toggle in `MultiscalePanel/Column/EvidenceRow`, in both its scene and fallback builder. Mount `DiplomacyConflictPanel` as a hidden sibling of `MultiscalePanel` in `ui_layer.tscn`; `ui_layer.gd` binds the toggle, panel visibility and matching close action without changing the existing Details or history controls. Controls each own disjoint lane sets: **Claim** → territorial/disputed; **Agreement** → border/diplomatic agreements, treaties/ceasefires; **Physical control** → physical control; **Analytical society boundary** → border pattern witnesses. Independent checkboxes enable representatives, diplomatic communication, organized conflict, movement groups, and route blockages. No lane is requested merely by opening. Render 25 rows for the active lane page; “More” uses that lane's cursor only. Use keyboard-reachable list rows and distinct copy for restricted, disabled, not captured, partial, empty, unavailable and outside coverage.
2. `diplomacy_conflict_panel.gd` emits filter changes, manual retry, and a typed selection `(family, row_id, revision)`. Render only minimal typed copy; do not expose raw speech, private payloads, or credentials. List/unplaced selection must work identically to placed selection. Selecting a populated agreement/conflict opens the lineage region inside the same panel; a selection with no retained lineage shows that state explicitly.
3. `main.gd` uses the validated source scope and current layout to feed panel and view in the same update. A change of selection clears old detail synchronously before requesting new detail. Reset selection/highlight on panel close, family disable, frame boundary change, scope change, source swap or credential change, and whenever the pinned revision changes. Keep user toggle state memory-only; clear rows on run/source change. On entering history-map mode suspend the new panel's reads and paint and clear selection; on plain exit require a still-valid normal observer scope or wait for its next accepted frame.

### Errors, tests, and completion

- Failure in a lane leaves other lanes usable. No automatic retry on reject or restriction. UI uses friendly text; debug transitions contain status and counts only.
- Test pointer and keyboard selection, unplaced selection, exact scope switch, all category/family combinations listed in the index, simultaneous objective-only and debug-only visibility without merging, stale selection removal, offline no-network, and historical map entry/exit. Include a Godot viewport check that the collapsed and expanded panel does not take over camera gestures outside its bounds.
- Run the headless protocol suite. Expect all nine requested families to be reachable without enabling an unrelated evidence class and selection to preserve frame, cursor, playback and follow.

## Task 8: Show event lineage and provide an explicit event jump

### Intent and implementation

1. Use the pinned row key to request detail only for agreement and conflict rows (border/diplomatic agreement, treaty, ceasefire, organized conflict). Show explicit relationship labels (e.g. predecessor version, issued claim, response, supporting committed event) from the proven link kind, with version sequence and verified event coordinates. Always distinguish committed **delivery/action** from the attributed claim made through it. Display forward-only retained edges without synthesizing gaps, multiplying shared-root support, or implying an enforceable outcome.
2. Show retained version links even if an event is unresolvable. Keep a single unresolvable bucket for hidden, missing, or unverifiable events; only use partial/truncation copy for known bounded loss. Never expose an event ID or coordinate in that bucket. A selectable border agreement with no retained occurrence shows “Event lineage not captured.” Render at most 25 rows per page in the server's version-then-occurrence order. “More” preserves scope, selection and revision; late results for selection A never replace selection B.
3. Enable **Go to event** only for a projected ordinary observer event with exact `(tick, sequence)` already verified in the current run and at or before the accepted boundary. Route the explicit click through `main.gd`'s existing `_on_event_seek` / `session.gd::seek_event`; selection, highlighting, paging, and lineage row expansion never seek. A failing request follows the existing observer seek behavior.

### Errors, tests, and completion

- Treat forbidden/hidden, missing and version-only records as non-navigable; no nearest-tick or freeform ID lookup. Log closed outcome counts only.
- In `test_diplomacy_conflict_panel.gd`, select each agreement/conflict family, verify ordering with same-tick sequences, partial and no-lineage copy, stale replies, visible versus unverified rows, and one explicit exact seek event. Assert no seek signal upon normal selection, paging, or hover. Run the headless protocol suite; expect `failed=0`.

## Phase Risks and Mitigations

- Concentrated glyphs could hide contradictory evidence: preserve attributed rows, use deterministic offsets and provide the full bounded selection list.
- Dotted analytical marks may be mistaken for terrain: use hollow witness-only styling, explicit analytical badges, and disallow inferred geometry in both projector and painter tests.

## Phase Completion Checklist

- All four independent layers render only the relevant evidence; no terrain changes.
- An agreement or conflict opens meaningful lineage without seeking, and explicit jumps use exact verified events.
- Headless suite passes; mark Tasks 6–8 complete individually in `index.md`.
