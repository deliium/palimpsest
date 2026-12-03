# Phase 3: Godot economy controls, reads, and rendering

Plan: [index.md](index.md)
Tasks: 6–8
Depends on: Phase 2

## Objective

Enable an optional economy workspace in the Godot observer, including resource/product tracing and a historical window selector.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/net/session.gd` | `_adopt_frame`, `_apply_sought_frame`, `_token_for`, `enter_history`, `_handle_history_state_response` | Accepted scope, read-only headers and pinned historical head. |
| `clients/godot-observer/scripts/main.gd` | `_on_multiscale_scope_changed`, `_on_multiscale_live_event`, `_on_history_mode_changed`, `_on_history_state_changed`, `_history_descriptors` | Only acknowledged display frames can drive overlay scope. |
| `clients/godot-observer/scripts/net/diplomacy_conflict_source.gd`, `clients/godot-observer/scripts/net/history_map_source.gd` | Latest-wins dispatch and windowed trade precedent | Use the existing client transport idiom, separate legacy lanes. |
| `clients/godot-observer/scripts/view/world_view.gd`, `clients/godot-observer/scripts/presentation/diplomacy_conflict_view.gd` | `centers_snapshot`, `place_rows` | Geometry comes from the actual accepted frame; unmatched IDs remain unplaced. |
| `clients/godot-observer/scripts/view/trade_overlay.gd` | Existing legacy trade glyphs | Keep new directed traces visibly distinct from old overlays. |

## Files to Change

| Path (relative to `clients/godot-observer/`) | Action | Responsibility |
|---|---|---|
| `scripts/protocol/economy_models.gd`, `scripts/net/economy_source.gd` | Create | Parse, select credentials, dedupe, page and discard stale replies. |
| `scripts/presentation/economy_view.gd`, `scripts/view/economy_layer.gd` | Create | Pure geometry, retained renderer and legends. |
| `scripts/ui/economy_panel.gd`, `scenes/ui/economy_panel.tscn` | Create | Independent controls, counts and evidence detail. |
| `scripts/main.gd`, `scenes/main.tscn`, `scripts/net/session.gd`, `scripts/ui/ui_layer.gd`, `scenes/ui/ui_layer.tscn`, `scripts/ui/status_bar.gd`, `scenes/ui/status_bar.tscn`, `scripts/view/world_view.gd`, `scenes/world_view.tscn` | Modify | Wire source, scope, toggle, capability and separate drawing layer. |
| `tests/test_economy_models.gd`, `tests/test_economy_source.gd`, `tests/test_economy_view.gd`, `tests/test_economy_panel.gd`, `tests/run_protocol.gd` | Create/modify | Pinned headless coverage with injected transport. |

## Task 6: Add a strict client parser and bounded read slot

### Implementation Steps

1. `economy_models.gd` parses the new closed envelope and rows with explicit allowlists and integer, null, coverage, count and byte checks. Verify every echoed query field, revision, bounds and row order, applying the catalogue's `(type, label, key)` ordering rather than lexicographic hash order. Reject repeats across pages and nonadvancing/repeated opaque cursors. Reuse the physical V4 parser/schema helpers for infrastructure and routes; do not accept an analytical family in a physical reply. Validate available, proved-but-missing, and unproved combinations separately as specified in Phase 2.
2. `economy_source.gd` exposes `configure(origin, token_resolver)`, `set_transport`, `set_context`, `set_enabled`, `set_scope`, `set_families`, `load_more(family)`, `retry(family)` and `clear`. Use one read in flight across the panel, one latest pending intent, 250 ms live debounce, 10 s timeout and 256 KiB body limit. Add `catalog` when a filterable lane is enabled; request it before sending a selected key in a new window. Use the endpoint's default page size on the first page and continuations so deployments with `api_max_page_size < 25` work. Research accepts at most 25 rows per page and four pages/family; objective accepts the existing V4 default (at most 50 rows), up to four pages/family. Use `revision` plus `after_key` for objective and `revision` plus signed `cursor` for research. Show `client_limit` when a continuation remains. Selector/window changes replace only affected lanes; pending GETs for unchanged lanes are deduplicated.
3. Use `ObserverUrls.build_get` and `HttpClient.build_headers`, only inspection for objective and only debug for research. Suppress a dispatch with missing required credential, even if UI invoked it directly. Cancel on context/credential generation change, unsupported/offline, close or scope invalidation; reject delayed replies unless run ID, transport serial, epoch and scope all match. Include historical mode generation, cutoff, window and selector in the research intent; objective identity uses only accepted frame basis so adjusting window/filter never refetches unchanged physical rows. Never merge pages across revisions or silently reset after a conflict.

### Error Handling and Logging

Expose unsupported, authorization needed, disabled, unavailable proof, loading, captured-empty, partial, malformed, stale, overload, and explicit retry. No automatic retry loop. Clear affected rows/geometry immediately when their valid scope changes. Use fixed debug markers for family/outcome/page/counts only; no URLs with credentials, no response body, keys or owner tokens in logs.

### Tests, Acceptance, Verification

Register model/source suites in `tests/run_protocol.gd`. Use strict fixtures and fake transport: mismatched echoes/ticks, duplicate or invalid keys, presence-preserving credential replacement, omitted creds on both gates, 403/409/503, latest-wins and page cap, cancel during close/scope changes, stock frame and replay unchanged. Run `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd` after editor import. Acceptance: stale bytes cannot render, and filtered and unfiltered pages never mix.

## Task 7: Render placeable evidence and preserve analytical meaning

### Implementation Steps

1. `economy_view.gd` builds a detached layout from verified lane rows and `WorldView.centers_snapshot()` for the accepted frame. `economy_layer.gd` queues bounded retained draws only on layout/selection change; `world_view.gd` exposes set/clear like diplomacy/conflict. Missing/ambiguous endpoints are counted unplaced and inspectable. Never derive endpoints from agent positions, market/claim tokens, nearest neighbors or graph adjacency.
2. Infrastructure: draw site markers for point assets and line glyphs for assets with two exact endpoints; expose kind, status and integrity. Route quality: a separate directed line/status style with blocked/seasonal patterns and fixed width; show native duration (ticks), capacity, risk and infrastructure quality. No route classification from trade or supply counts.
3. Trade: show directed analytical transfer lines with legend and class-count details. Named resource flows: use a separate accent/stroke for attributed directed movements and local glyphs for harvested/crafted/local-transfer activity, including null creation locations in unplaced detail. Sum disjoint retained named groups at identical directed endpoints; add each group once in All. Label displayed sums as incomplete if the lane or pages are partial. For both transfer lines use `level=min(1.0,log(1.0+count)/log(65.0))`, width `1.5+5.0*level` px, alpha `0.30+0.60*level`, nonpositive count produces no line. Use the same fixed scale across windows; opposite directions get stable offsets and distinct arrows. Never feed width/count into route or simulation state.
4. Supply: draw only proved location anchors; show typed dependency graph/detail for abstract endpoints with observed/completed counts and milli shares. Production: list chains and use their own bounded edge summaries, including when Supply is off. Place site rows from their own exact locations. A chain edge may highlight a site only if the edge carries that exact location and the site has its recipe and window; sharing a recipe alone is not enough. A one-ended location edge gets a site marker or detail, never a geographic line between guessed sites. Market: distinguish persistent, other recurrence, and dormant native rows; never interpret a trade post as a market. Credit: use a bounded off-map graph, orient owner→counterparty for `owner_debtor` and counterparty→owner for `owner_creditor`, with row-level status; do not merge contradictory owner claims or place opaque tokens on the map. Inequality: neutral chart/table per dimension and measure, quantile band, sample and native milli metrics; null differs from zero and there is no individual rank or fabricated heatmap.
5. Show authority in the legend: objective as of displayed tick, analytical time window plus publication boundary, subjective credit claims plus publication boundary. Status, direction and series must remain identifiable by glyph/pattern/labels as well as color. Detail selection persists only while its exact row/scope is still rendered; selecting a chain highlights only retained related glyphs.

### Error Handling and Logging

No row is placed from unverifiable locations or an invalid envelope. Missing optional fields are shown with a coverage label. Debug summaries include placed/unplaced counts and lane category, never native tokens or raw labels.

### Tests, Acceptance, Verification

In `tests/test_economy_view.gd`, test reverse arrows, monotone and capped widths/alpha independent of page and window, route unchanged under high trade counts, wrong location namespace, one-ended route, chain with missing member, same-site glyphs, nonmap credit, null/zero inequality and no writes to frame dictionaries. Run the registered headless suite; acceptance is that economic intensity changes drawing alone and unresolved facts are never placed.

## Task 8: Add Economy UI and synchronize it with accepted live and historical scope

### Implementation Steps

1. Add a default-closed Economy button and panel with independent toggles for all nine requested lanes, using infrastructure and route quality as initial checked lanes when opened. Connect signals through `ui_layer.gd`. Enable the grouped resource/product dropdown after enabling a filterable lane (include a visible “Enable Resource Flows” affordance). A named choice enables `resource-flows` and filters enabled supply/production detail. In a new window, keep the choice while the catalogue loads. If it is still absent after a complete catalogue, show `selector_unavailable`; when catalogue is capped show `catalogue_incomplete` with More until the cap. In either case offer explicit `All`; never widen the filter. A proved selector with no matching results in another covered lane shows captured-empty there.
2. Provide Latest elapsed, Previous, Next and an integer window picker; display actual `[start,end)` and the proof boundary when available. Latest elapsed is `floor(tick / 32) - 1`, or none before tick 32; manual indices through `floor((tick-1)/32)` can request the possible short last window. Disable stepping beyond those bounds; when a seek makes a manual choice future, show out-of-range until user picks a valid window or returns to Latest. Changing windows never changes playback or performs a seek. Objective lanes retain the displayed full tick and are explicitly labeled as such. Market, credit, inequality and unfiltered trade retain their independent selected-window semantics.
3. In live/time-travel, use only full scope emitted by `_adopt_frame` / `_apply_sought_frame`; invalidate time-sensitive data on `_on_multiscale_live_event` until the next full frame and show unavailable on event prefixes. In history, suspend live wiring (including live frame scope emitted during history acknowledgements) and use `history_runtime_snapshot()` keys `state=ready`, `displayed_tick`, `head`, and `epoch`. While a seek is pending or fails, retain already rendered rows at the prior accepted tick; suspend new scope changes until a frame is acknowledged so a response cannot be placed on a pending map. Mode entry/exit, a successful different seek, credential generation changes, close, and run/source switch invalidate pending data. Check `observer-economy-v1` and `observer-v4-representations-v1` independently in `/version`; capabilities and required tokens are also enforced inside the source, not just by disabled UI.
4. Put stable browser control IDs on Economy open/close, window mode/step, filters, lanes, More/Retry and named detail choices. Reuse standard UI focus/navigation, clear before redraw, and leave legacy V4, history, diplomacy, trade, camera, bookmarks and replay control entry points intact. Scope and credentials are memory-only; no storage, query credentials, or new focus URL contract.

### Error Handling and Logging

The header always labels the displayed frame and selected window separately. Show a short explanation when previewing a partial capture, unproved window or cap. Metadata-only acceptance markers report lane availability, placed/unplaced counts, window bounds and render count; owner or resource labels can appear in UI but not in logs.

### Tests, Acceptance, Verification

In `tests/test_economy_panel.gd`, cover default-close and default checked lanes, disabled until full frame, latest/previous/next and manual ranges at 0/31/32/64, terminal-short labels, no implicit seeks, prefix clearing, explicit filter unavailable, superseded history seeks, and mixed inspection/debug readiness. With `GODOT_BIN` pinned by `clients/godot-observer/export/pins.env`, run editor import and `run_protocol.gd`, expecting `godot_protocol_tests failed=0`. Acceptance: researcher can pick a named product and inspect where evidence places it, or step between covered windows on an acknowledged historical frame, without changing playback.

## Phase Risks and Mitigations

- Live frames can outpace optional requests: debounce and coalesce, never keep previous-scope visuals under a new frame label; pause or history can be used for stable inspection.
- Typed analytic IDs may look like world IDs: placement requires explicit location type and exact center match.

## Phase Completion Checklist

- Tasks 6–8 meet their acceptance criteria, the pinned headless suite passes, and `index.md` records verified completion.
