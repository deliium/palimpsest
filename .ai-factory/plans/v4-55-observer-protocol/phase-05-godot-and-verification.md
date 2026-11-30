# Phase 5: Godot objective presentation and release verification

Plan: [index.md](index.md)  
Tasks: 8–9  
Depends on: Tasks 6–7

## Objective

Present the three ordinary V4 objective families at the accepted Godot cursor, without making researcher data part of playback, perspectives or knowledge, and qualify the extension against real stored runs and both client generations.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/net/version_client.gd`, `scripts/ui/status_bar.gd` | `/version` parser and display | Additive capability discovery can leave base version negotiation alone. |
| `clients/godot-observer/scripts/net/session.gd`, `scripts/net/http_client.gd` | `_adopt_frame`, `_apply_sought_frame`, `_accept_playback_bundle`, `_pump` | There are multiple accepted-frame paths; the existing HTTP queue serializes work, so sharing it would delay seek/catch-up. |
| `clients/godot-observer/scripts/net/civilization_source.gd` | Scope pinning and stale-reply checks | Reuse the lifecycle pattern, not the private data or credentials. |
| `clients/godot-observer/scripts/main.gd`, `scenes/main.tscn` | `world_replaced`, `frame_sought`, separate overlay wiring | A panel has its own output path, independent of frame reduction. |
| `clients/godot-observer/tests/run_protocol.gd`, `docs/development.md` | Pinned Godot headless verification | Existing suites and reproducible invocation. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `clients/godot-observer/scripts/net/version_client.gd`, `scripts/ui/status_bar.gd`, `scripts/net/session.gd` | Modify | Forward validated server discovery through the existing version path and bind requests to accepted frame/seek generations. |
| `clients/godot-observer/scripts/net/v4_objective_source.gd`, `scripts/protocol/v4_objective_models.gd` | Create | Three hard-coded objective selectors, strict isolated parsing and bounded client reads. |
| `clients/godot-observer/scripts/ui/v4_objective_panel.gd`, `scripts/main.gd`, `scenes/main.tscn` | Create/modify | Default-closed V4 world facts panel with family selection, cursor, coverage, rows and load more. |
| `clients/godot-observer/tests/test_v4_objective_source.gd`, `tests/run_protocol.gd` under that client | Create/modify | Cross-channel rejection, stale reply, backward seek and legacy fallback fixtures. |
| `tests/integration/test_observer_v4_replay.py`, `tests/compose/test_observer_v4_browser.py` | Create/extend | Durable checkpoint/replay and rendered-client verification. |
| `docs/observer.md`, `docs/godot-observer.md`, `docs/development.md` | Modify | Extension wire contract, source gaps/gates, client isolation, verification recipes. |

## Task 8: Render only authorized ordinary objective facts in Godot

### Implementation Steps

1. In `version_client.gd` validate the optional protocol list without widening `models.gd`'s v1 playback parser. Forward positive discovery from `status_bar.gd`’s existing `/version` fetch through a dedicated signal bound to the active backend generation and expose the last accepted generation's value so an early response cannot be missed. Use the same resolved origin as the session's V4 requests; clear support and invalidate older discovery replies before fetching for a different backend. Local baked metadata, `/version` failures, malformed arrays and legacy responses cannot enable the panel. Leave it closed initially; discovery is credential-free.
2. Create a dedicated panel/source/parser. URL construction uses a fixed `OBJECTIVE` segment and only `infrastructure`, `routes`, `ecological-state`, with the ordinary inspection credential already used by playback. There is no option to pass arbitrary family/channel/owner, no debug credential path and no researcher payload parser. Show bounded typed rows in a plain-text table with explicit `OBJECTIVE` and cursor labels. Use dedicated signals to this panel; do not put objects in frame bodies, map/world models, ordinary HUD/event log, perspective overlays, agent knowledge or shared research caches.
3. Publish a dedicated accepted-scope signal after `_adopt_frame`, `_apply_sought_frame` and `_accept_playback_bundle`. In the explicit seek branch preserve whether `state_cursor` or `state_tick` was accepted and its original request parameters; `_begin_seek` stores a focus sequence of zero for a full-tick request, so focus metadata alone is ambiguous. For full frames use `frame.world.tick` and null sequence; for explicit event seeks retain the requested pair and independently normalize to a full boundary only if the accepted frame advanced to `T+1`. Never use `cursor_after_tick`, the last visible event, transport focus or an in-flight seek as the displayed cursor. Before the next accepted frame, clear V4 rows if live events change the display; never request on each event or label rows as current for an unverified display state.
4. Give the V4 source its own `HTTPRequest`, with no session queue or playback deadline dependency, one in-flight GET, 256 KiB `body_size_limit`, a second size check before JSON parsing, five-second timeout and no redirects. Fetch one page on open/family change or at a new accepted frame. While one live request is in flight, invalidate its displayed rows when the scope changes and keep at most one pending intent for the newest accepted scope; do not repeatedly cancel the request on live advancement. An explicit seek, backend/run reset, family/credential change or close clears and cancels immediately. On overload wait for another accepted scope or explicit reload. Validate request generation, run, requested and resolved cursor, family, exact channel, version, coverage and revision before updating the panel; reject cross-channel or disease payloads without drawing any rows. Load-more uses the accepted revision and continuation. Omit `limit` and accept the server's capped default of at most 50; render at most 200 rows. Keep the panel independent of the playback queue, reducer and research caches.
5. Use existing `ObserverLog` at DEBUG for canceled/stale requests and WARN for malformed replies, with family and closed reason only. Do not log response text, rows, request headers, URL queries, credentials or page keys. The panel displays the generic local failure code and never embeds an error response body.

### Tests and Acceptance

Run the checksum-pinned Godot 4.7.2 commands:

```bash
"${GODOT_BIN}" --headless --editor --path clients/godot-observer --quit
"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd
```

Expect `godot_protocol_tests failed=0`. Cover tick zero, socket hello/live change, full seek immediately after event seek, actual sequence zero, partial/last-event normalization, accepted playback-bundle advance, backend/credential switch, later page, oversized body, and legacy discovery. Block the V4 HTTP request and prove the legacy queue can still accept a seek; inject a delayed researcher-shaped response and verify identical world, perspective and event output. Assert no forbidden URLs, debug auth or protected rows enter the V4 panel.

## Task 9: Qualify durable seek and document the extension

### Implementation Steps

1. In `tests/integration/test_observer_v4_replay.py`, use the project's disposable PostgreSQL fixture and native scenario builders to create active feature runs for travel/infrastructure and separate disease/ecology replay variants where configuration compatibility requires it. Use native versioned checkpoints (including an existing ecology/overexploitation fixture shape and disease without continuation policy). Restart the service and compare head, explicit full seek, supported prefix and last-event alias; when the last event is hidden use the public next-tick boundary. Exercise a checkpoint between sought boundaries, backward/forward seek, verified snapshot fallback and corrupted anchor rejection. Through `create_app` and actual stores, publish and retrieve at least one anchored research artifact from that run; prove that a later boundary or changed digest does not serve it. Assert commit and snapshot counts/hashes do not change during reads. Pair with one legacy v1 fixture and the original v1 WebSocket reconnect path.
2. In `tests/compose/test_observer_v4_browser.py`, use existing attested Godot Web deployment fixtures and a V4-enabled published run. Seek, open the panel, observe typed objective rows, hold a panel request while legacy seek completes, then release the stale reply and assert that it cannot overwrite the newer scope. Check no debug endpoints or researcher fields are requested, cached or surfaced. Test extension absent and old-client/new-server base behavior. Reuse the Playwright browser boot conventions in `test_observer_civilization_browser.py`; use bounded waits for signals/state rather than fixed sleeps.
3. Use the mandatory `aif-docs` checkpoint to extend `docs/observer.md` with the pair/gate/allowlist matrix, clocks, payload examples, limits, failure codes, version negotiation and publication anchoring semantics. Document the Godot panel and explicit absence of protected V4 data from it in `docs/godot-observer.md`, and add focused verification commands in `docs/development.md`. Preserve historical docs and version pins; do not claim broad performance or capacity qualification.
4. Keep test and documentation diagnostics to fixture identifiers, reason codes and outcomes. Never print disposable DSNs, debug credentials, raw owner payloads or browser request headers, including in failed assertions.

### Verification

```bash
uv run --frozen --python 3.12.14 pytest
uv run --frozen --python 3.12.14 ruff check src tests
uv run --frozen --python 3.12.14 mypy src tests
uv run --frozen --python 3.12.14 lint-imports
uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_observer_v4_replay.py tests/integration/test_observer_stream_backpressure.py -q
uv run --frozen --python 3.12.14 pytest -m compose tests/compose/test_observer_v4_browser.py tests/compose/test_observer_civilization_browser.py -q
```

Also run the Task 8 Godot gate. Use `PALIMPSEST_TEST_DATABASE_URL` only for the project-authorized disposable test database. For env-gated suites record the actual outcome, command, fixture/revision, and prerequisites or blockers; a skip does not certify replay or rendered browser behavior.

## Phase Risks and Mitigations

- A UI can hide a data leak without preventing it. Enforce URL, decoder, signal, state and credential isolation, and exercise both network and rendered behavior.
- Fast tests can miss durability/cursor differences. Use a real supported codec/checkpoint in PostgreSQL and a bounded browser flow; do not extrapolate a scale claim.

## Phase Completion Checklist

- Godot keeps existing playback seek and reconnect behavior and renders only permitted V4 objective rows.
- Required integration, static, client and docs evidence is recorded with actual results.
- Record verified completion only in `index.md`.
