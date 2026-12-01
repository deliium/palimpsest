# Phase 1: Exact replay timeline and navigation

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: V4-56 multiscale observer in the current tree

## Objective

Resolve every timeline action to an integer committed world boundary; drive
the existing observer playback/session rather than creating a simulation or
folding a second history in Godot.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `docs/observer.md` §§ Routes, Demographic and generation projections, Historical state and seek | Tick-only state is the start-of-tick frame; generation markers are admitted generations with a post-entry seek target. A resume pair alone does not mean prefix. |
| `clients/godot-observer/scripts/net/session.gd` | `_on_http`, `_cancel_http`, `_apply_sought_frame`, `configure_credentials`, `forget_credentials`; generic epoch rejection can swallow a completion, and inspection credential changes currently request live state and open a socket. |
| `clients/godot-observer/scripts/net/generational_source.gd`, `clients/godot-observer/scripts/protocol/demographics.gd` | `_marker_query`, typed marker parser and exclusive `after_generation_index` pagination. |
| `src/api/observer_service.py` | `/observer/run` exposes durable `tick` but no earliest verified boundary. |
| `clients/godot-observer/scripts/view/world_view.gd` | `world_replaced` and `state_tick` are the scene's accepted-state entry points. |
| `clients/godot-observer/scripts/ui/multiscale_panel.gd` | Existing observer panel, controls and test probe conventions. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `clients/godot-observer/scripts/ui/history_timeline_model.gd` | Create | Pure integer boundary/period and generation mapping. |
| `clients/godot-observer/scripts/ui/history_map_panel.gd` | Create | Mode, scrub controls, selected versus displayed state and UI actions. |
| `clients/godot-observer/scripts/net/session.gd` | Modify | Reuse seek, accepted-frame and cancellation lifecycle; expose the precise frame acknowledgment needed by the panel. |
| `clients/godot-observer/scripts/main.gd`, `clients/godot-observer/scripts/ui/ui_layer.gd`, `clients/godot-observer/scenes/ui/ui_layer.tscn` | Modify | Instantiate panel and connect session, camera and mode-specific controls. |
| `clients/godot-observer/scripts/net/history_map_source.gd` | Create | Independent generation marker queue and typed results; extended in later phases. |
| `clients/godot-observer/tests/test_history_timeline_model.gd`, `clients/godot-observer/tests/test_history_map_navigation.gd` | Create | Pure selector and integrated session-path tests. |
| `clients/godot-observer/tests/run_protocol.gd` | Modify | Register both new suites with their tasks so the phase verification actually executes them. |

## Task 1: Define tick, admitted generation, and historical period selectors

1. Implement `HistoryTimelineModel` as `RefCounted`. Store an immutable-for-
   the-entry run-local head `H` from the current `/observer/run` response
   (`tick`, never `latest_tick`); candidate view ticks are `[0,H]`. The API
   does not promise an earliest replayable boundary: a replay failure remains
   unavailable even for an in-range tick and never substitutes a nearby state.
   The integer tick picker can directly
   jump to any such tick. Its typed entry rejects fractional, negative,
   greater-than-head and unsafe Godot/JSON numeric inputs. Scrub widgets use
   step 1. Rendering uses the accepted tick, not widget values.
2. Use the existing `/observer/generation-markers` projection and typed
   parser, with `tick=H`, `from_tick=0`, `to_tick=H`. Keep that query fixed
   and follow `next_after_generation_index` using `after_generation_index`.
   Retain one 50-row page (retry first page once at limit 1 after
   `limit_exceeds_maximum`), allow First and Next actions and one bounded
   previous cursor stack (16 entries); pause paging if the selection changes
   source/head. Store rows by exact generation index and show
   their actual number (no dense numbering). Founder seeks 0; other rows
   use the server's `seek_tick` without recomputing from pedigree, lifecycle
   stage, or expected schedule. Disable the control with an explanation when
   the run lacks markers; distinguish request failure or a page with
   continuation from an empty response. Retain the user's explicit generation
   selection only if its seek landed; independent tick/period seeks clear
   the selection unless they match a loaded `seek_tick`. Do not assign an
   inferred generation to all ticks between markers.
3. Historical periods are presentation intervals. Include a deterministic
   default grid of 32-boundary intervals starting at 0, with the last one
   clipped to the inclusive `H`; compute index/range arithmetically and
   display only the chosen interval and immediate neighbors. Permit a
   researcher to add, rename or remove up to 64 named periods for the current
   history session. Require trimmed 1–64 character label, integer inclusive
   bounds within `[0,H]`, `start <= end` and a unique name; overlaps are legal
   and never imply coincident societal epochs. The selector lands at the
   interval's first exact tick and provides both named/default ranges and a
   tick scrub within the selected range. A global seek outside a named
   range returns the period selector to the default containing that tick.
   Custom periods are session-local and intentionally do not create run
   metadata or citations. A zero-tick run still has one selectable period.

**Contract and tests:** Original Request's three controls; `docs/observer.md`
generation marker and finalized-boundary rules. Add cases for head 0/31/32/33,
terminal-inclusive periods, sparse generation indices, admissions at the pinned
end, partial/unavailable marker data, overlapping/named bounds, and out-of-range
input. Incomplete coverage stays labeled; do not log user labels or row payloads.
Run the pinned protocol suite from Phase 4 and require exact integer outputs.

## Task 2: Connect history mode to the accepted-frame playback path

1. Mount the `HistoryMapPanel` beside the existing playback/multiscale controls
   through `ui_layer.tscn`, `ui_layer.gd` and `main.gd`. Enable entry only after
   session bootstrap for the current run/layout; enter an explicit Session
   history mode, call `pause()`, enter replay, and close the live socket.
   Suppress outstanding bootstrap/refresh and socket adoption on entry. Read
   a fresh inspection-scoped `/observer/run` for the active entry and pin only
   a matching response. Failure shows retry/exit and sends no seek. Always make
   one tick-only seek on entry to prove the cursor, using the previously
   displayed tick when it is within `[0,H]`, else `H` with a visible range
   status. Never seed history from the previous displayed frame. If coming from a genuine prefix
   (`world.tick == after_tick` with a valid event pair), issue a tick-only
   seek to that tick's start and show “loading boundary” until accepted. An
   ordinary full frame with `after_tick < world.tick` is already a boundary
   and keeps that same tick on entry.
   Freeze `H` when opening; offer explicit Refresh range using the same
   separately tagged GET. Ignore delayed or regressing head replies, retaining
   the previous pin and visible error on failure. A higher accepted head
   resets horizon-scoped pages/cursors, clamps no previously valid tick and
   does not seek. The legacy live-head poll cannot set the history range.
2. Route all historical seeks, including marker clicks in Phase 3, through
   one method that accepts a tick only. Debounce drag changes by 120 ms and
   submit the final release/keyboard action immediately. Keep at most one
   dispatched frame read and one latest pending target; coalesce same-target
   requests and invalidate superseded callbacks before they can replace the
   accepted map. Add `Session.seek_history_tick(tick, intent_id)` using the
   same `state_tick` dispatch and seek metadata; extend `_begin_seek` with an
   opt-out of the eager `events_window` fetch only for history. Gate in
   the state reply handler **before** `_apply_sought_frame`; generic
   `frame_sought` remains the accepted-world signal. Add a dedicated
   outcome signal keyed by intent. In `_on_http`, retire a dispatched intent
   exactly once, even when superseded or when dispatch fails before enqueue;
   cover transport/HTTP failure, parse failure, and a valid frame.
   Because `_cancel_http` clears pending metadata, explicitly
   retire/reset history slots on lifecycle cancellation; do not wait for an
   ignored callback. A superseded completion frees the slot without applying
   or flashing a failure; pump only the newest intent. Track a local epoch that
   changes on enter, exit, source or credential changes; bind seeks to
   `(epoch, run, layout, target)`. Before `_apply_sought_frame`, check current
   request metadata (layout is not echoed in the frame), `cursor.run_id`,
   replay mode, raw integral safe `world.tick == target`, and a null resume
   pair or a complete pair with `after_tick < target`. The existing parser
   coerces some numbers; validate identity/cursor fields before relying on it.
   On exit invalidate pending history work in `Session`; preserve
   ordinary seek handling. Expose requested vs displayed tick and bounded
   `loading`, `ready` and `unavailable` status; if a read fails retain or mask
   the last valid map under its original tick, never relabel it as the target.
3. Keep pan, zoom, and read-only V4-56 drill-down. Suppress event animations,
   interpolation and incremental event writes into the history scene;
   render only acknowledged full frames. While active, route history tick
   actions through the history path; disable legacy play, event navigation,
   and any pending focus/deep-link action that would directly seek a prefix.
   Live first exits history and then follows `return_to_live()`. Plain exit
   clears history chrome and leaves the last accepted replay position paused.
   Source/branch/layout replacement exits and clears all history evidence.
   In `configure_credentials` / `forget_credentials`, keep mode ownership:
   debug-only changes clear gated rows and old callbacks but keep the displayed
   inspection frame and retry an outstanding requested tick under the new
   epoch; inspection replacement clears the displayed/queued data until the
   same boundary is reauthorized (again using tick-only seek). Inspection
   removal clears objective state, pins and controls before any new request.
   Do not call `_open_socket` or fetch `state_live` inside history for any of
   these changes. Do not substitute fixture history when connected to an API.

**Contract and tests:** Original Request's replay fidelity; `docs/observer.md`
full-vs-prefix semantics; `.ai-factory/ARCHITECTURE.md` objective authority and
stable protocol. Test entry/exit, phase-1 selectors to accepted frame, branch/run
and credential replacement, wrong-run/wrong-tick/prefix responses, URL-build
failure, ignored canceled completion, bad head retry, rapid A→B→A with delayed
responses, no live GET/socket on credential changes, and regular event-prefix
seeks after exit. Register suites in `run_protocol.gd` as they are added and
run the pinned protocol suite; assert no further mutation or new frame requests on
simple layer/camera changes. Debug-log transition/skip reason, bounded timings and
counts; no credentials, raw cursor objects, response bodies or custom labels.

## Phase Risks and Mitigations

- An accepted resume cursor can be mistaken for a prefix: use the frame tick
  and pair together; ordinary event-prefix behavior remains independently tested.
- Dragging across a long history can flood replay: debounce/coalesce requests and
  pin the range; never prefetch one frame per intervening tick.

## Phase Completion Checklist

- All three selectors issue exact seeks; accepted-frame and failure states
  remain visible and independent of optional evidence.
- Phase tests pass and Tasks 1–2 are marked only in `index.md`.
