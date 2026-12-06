# Phase 2: Comparison reads and Godot workspace

Plan: [index.md](index.md) · Tasks: 4–6 · Depends on: Tasks 1–3

## Objective

Compare two independently authorized subjects with one shared time viewport, qualified provenance, and no effect on the connected observer cursor or selected perspective.

## Current-Code Evidence

| Path | Existing seam |
|---|---|
| `src/api/routes/civilization_analytics.py`, `src/api/civilization_analytics_cursor.py` | Digest-pinned immutable reads and purpose-bound continuation design; do not reuse another route's cursor purpose. |
| `src/api/observer_culture_service.py`, `src/api/app.py`, `src/api/presentation_static.py` | Scope checks and attachment behind optional settings; `/version` feature handshake. |
| `src/api/security.py`, `src/api/routes/observer_culture.py` | `extract_http_credential` yields one capability token; `require_http_capability` has no run argument. Culture selects exactly one capability by view before lookup and uses `observer_v4_admission`. |
| `clients/godot-observer/scripts/net/culture_knowledge_source.gd`, `scripts/protocol/culture_knowledge_models.gd` under the same client | Same-origin transport, response-size limits, closed protocol validation, stale request rejection. |
| `clients/godot-observer/scripts/main.gd`, `scripts/ui/status_bar.gd` under the same client | Capability-driven tool visibility; control wiring and boundary/restriction notifications. |

## Files to Change

| Path | Action / role |
|---|---|
| `src/api/routes/observer_comparison.py`, `src/api/observer_comparison_service.py`, `src/api/observer_comparison_schemas.py` | New route, bounded query/read projection, strict response/cursor contract. |
| `src/api/app.py`, `src/api/dependencies.py`, `src/api/routes/__init__.py`, `src/api/presentation_static.py`, `src/infrastructure/settings.py` | Attach the optional reader and advertise the additive capability. |
| `clients/godot-observer/scripts/net/comparison_source.gd`, `clients/godot-observer/scripts/protocol/comparison_models.gd`, `clients/godot-observer/scripts/protocol/urls.gd` | New request slots and parser; bounded path builders. |
| `clients/godot-observer/scripts/main.gd`, `clients/godot-observer/scripts/ui/ui_layer.gd`, `clients/godot-observer/scripts/ui/comparison_panel.gd`, `clients/godot-observer/scripts/presentation/comparison_view.gd` | Reuse `ui_layer.gd` status/panel signal wiring (as for Culture), default-closed workspace and shared time view. |
| `tests/unit/test_observer_comparison_api.py`, `clients/godot-observer/tests/test_comparison.gd`, `clients/godot-observer/tests/run_protocol.gd` | New route and client tests; register suite. |

## Task 4: Expose bounded authenticated reads

### Implementation steps and contracts

1. Add `GET /v1/simulations/{run_id}/observer/comparison`. Every request selects `view=objective|researcher`. A catalogue request accepts only `view` and optional `revision`; it lists its projection's qualified scopes, family/indicator registry, stock kind/unit strata and applied shock selections, with bounded coverage metadata. A series request requires `revision`, `scope`, `family`, `indicator`, `start`, and `end`, and accepts optional `cursor`, `stratum` (required only for stock indicators) or `shock` (required only for resilience). Match indicator to family and reject unknown or duplicate parameters and incompatible selectors. `start/end` select absolute closing/basis ticks in `[start,end)` including the chosen episode; display-relative alignment is a client operation. Return echoed view and series identity, `observer-comparison-v1`, exact units/coverage, and the finalized head. Changes to a pane's run or view re-pin explicitly; later GETs never resolve latest again.
2. Before any existence, artifact, cache, or candidate lookup, gate the selected view with the existing single-token `require_http_capability`: `OBJECTIVE_INSPECTION` or enabled `SUBJECTIVE_DEBUG`, respectively. Objective allows only `scope=run` and population, completed exchanges, stocks, and objective retention. Researcher allows the full pinned catalogue. Keep deployment-wide capability semantics; do not build run ACLs or require two headers. A successful request in one pane conveys nothing about the other pane's selected view. Never consult the researcher projection while answering objective; its presence, statuses, digest and latest pointer are unobservable through objective reads. If debug is disabled, researcher requests fail before any lookup. No selected-agent view parameter; the client closes on perspective entry.
3. Restrict a series read to 4,096 ticks, 64 chronological sample rows per page and 256 KiB response. The selected series occupies one contiguous slice of the validated sorted read model; use `bisect` (or equivalent bounded range lookup), not per-page full-artifact filtering. Bind a signed dedicated continuation to run, view, revision, scope, family, indicator, stratum or shock, bounds and exclusive last sample key. Reject non-progressing/mismatched cursors. Reuse `observer_v4_admission`; offload verification/decode under its limit, and keep at most two verified projections with a total 32 MiB encoded budget, no authorization cache, and fresh verification on replacement. Return `Cache-Control: no-store` on success and handled errors (including auth/dependency/validation/overload); cover that path explicitly.
4. Add `PALIMPSEST_OBSERVER_COMPARISON_ROOT` and `PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY` (secret at least 32 UTF-8 bytes); attach only when both present. Advertise `observer_comparison_protocol` in `/version` only for attached reader; omitted when disabled. Two series are just two independent GETs. No run mutation, new base protocol, generic analysis API, or replay-on-read.

### Errors, tests, and acceptance

Use existing status conventions: unauthorized/forbidden, invalid query/cursor, not published, corrupt/read unavailable, busy; no credentials/rows in INFO or DEBUG. Test distinct nonmatching inspection/debug tokens, disabled debug, no lookup on denied inputs, unchanged objective bytes/latest when only researcher input changes, wrong view/scope/digest/series binding, strict paging, caps, end-of-history, `no-store`, and unchanged legacy versions in `tests/unit/test_observer_comparison_api.py`. Run `uv run pytest tests/unit/test_observer_comparison_api.py`. Acceptance: protected candidates and revisions cannot leak through objective catalogues, errors or continuations; a valid researcher read works with a debug token different from the inspection token.

## Task 5: Implement two bounded Godot request slots

### Implementation steps and contracts

1. Implement `ComparisonSource` with at most one HTTP request per pane (two total), a generation number per pane plus shared credential/perspective epoch and echoed request identity checks. New selections supersede catalogue/series requests; cancel outstanding `HTTPRequest`, ignore stale callbacks even after cancellation races. Use the session's inspection token for objective and debug token for researcher (`culture_knowledge_source.gd` is the precedent), and `ObserverUrls` path validation. Run fields accept explicit same-origin IDs, never URLs or tokens. Left defaults to connected run with objective `run` scope. Both panes allow explicit researcher view and, then, a qualified catalogue candidate; no original reconnect or extra sockets.
2. Parse before painting: response cap, closed schema/enums, safe ints, matching full request identity/range and strictly increasing keys across continuation. Keep one selected indicator and one active shared time block, at most two 64-row pages per pane per block; pass the exact continuation until complete. Default regular viewport `[0,4096)`; Previous/Next changes the same 4,096-tick block for both charts (explicit user bounds may narrow it). A missing/slow pane doesn't stop the other displaying the same block. If a valid series cannot complete within budget, show explicit partial/overflow; never page one chart into a later period as part of fetching this block. Changing range, indicator, stock stratum, or episode invalidates earlier completions. Clear synchronously on disconnect, credentials, perspective entry/change, capability loss, or close. Exiting perspective needs explicit reopen.
3. Do not auto-seek, activate history playback, run analysis client-side, or infer missing values. Closing a workspace leaves the current map, stream and selected event intact. Refresh discards prior pages and re-pins; there is no spontaneous revision switch on paging.

### Errors, tests, and acceptance

Log bounded query state, bytes and safe reason codes to the existing observer logger (no header/body or credentials). Add allow/deny, out-of-order completions, invalid responses, cross-pane identity, overflow and access-loss tests using fake request callbacks. Exercise two pages, a different stock unit or shock selection, and the same next time block on both panes. Run the pinned protocol suite (commands in Phase 4, runnable before qualification). Acceptance: delayed authorized data cannot paint once the scope, generation, credentials or perspective are invalidated.

## Task 6: Draw side-by-side researcher time series

### Implementation steps and contracts

1. Add a default-closed **Compare** control and bounded `comparison_panel.gd`, with accessible text beside two charts, A/B run/scope selectors, per-pane state, eight family tabs, shared absolute tick range controls, explicit Refresh and per-pane paging. Show pinned revisions and boundary/interval definitions, sample value, source class (objective/subjective/analytical), units, counts/denominator and coverage reason in a selected-sample detail. No rankings, scoreboards, winner styling, badges of superiority, composite normalization or treatment-effect wording.
2. In the pure comparison view, share x range, and share a y scale only for the same indicator, unit, temporal basis, and scope kind/method. Different scope kinds, units, coverage or methods show independent labeled axes and no numeric delta; same kind at different run durations ends with explicit unavailable space. Draw segments only across consecutive complete native samples, including across page joins (per native shock sample order for resilience); missing/censored breaks the line and complete zero is plotted. Use the same selected stock kind+unit where available and distinguish count from per-mille. For resilience, each pane selects its own episode and queries the episode's native absolute extent using catalogue metadata; the chart displays `boundary - shock_tick` on a shared axis only after both are explicitly selected. Keep both shock boundaries visible and never claim the shocks were comparable treatments. Label unselected/no-shock/unknown separately. Provide exact sample navigation without touching observer seek.
3. Implement bounded Godot `Control._draw()` chart series using the loaded point cap; redraw only on data, selection or viewport change. Include bounded family legends and keyboard focus, at both desktop and narrower supported browser widths (stack panes if the viewport cannot fit two legible columns; preserve the shared controls and A/B labels).

### Errors, tests, and acceptance

Verify all tabs and status/detail render paths in `clients/godot-observer/tests/test_comparison.gd`: gap and zero, empty permitted and denied, stock units, unsupported mixed methods, paired shock offsets and censored episodes, keyboard navigation and no seek. Run Task 10's pinned test command. Acceptance: two authorized same-run candidates or independent runs can compare any of the eight domains without changing simulation or framing state.

## Phase Risks and Mitigations

- A convenient shared request could leak existence through a stronger credential; each pane has fully independent authorization and a separate request slot.
- A chart can imply comparability through layout alone; retain explicit units, scope methods, evidence classes, gaps and clock labels.

## Phase Completion Checklist

- Execute Tasks 4–6 verification and update only the index checklist.
