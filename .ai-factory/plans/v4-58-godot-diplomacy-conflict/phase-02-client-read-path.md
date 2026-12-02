# Phase 2: Scoped client reads

Plan: [index.md](index.md)  
Tasks: 4–5  
Depends on: Phase 1

## Objective

Expose typed, bounded evidence and lineage to the Godot presentation layer without fetching or painting data from a different accepted boundary, run, credential, or selection.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `clients/godot-observer/scripts/net/session.gd` | `request_multiscale`, `_history_sidecar_get`, `_token_for`, `_emit_v4_scope`, `invalidate_v4_scope`, `_teardown_source` | Runtime credential resolution, independent HTTP transports, accepted scope and lifecycle hooks. |
| `clients/godot-observer/scripts/net/multiscale_source.gd` | `set_context`, `request_scope`, `_start_lane`, `_on_response`, `_apply_v4` | Latest-wins slot, test transport injection, bounded pages, and credential generation. |
| `clients/godot-observer/scripts/protocol/multiscale_models.gd` | V4 and retained claims parsers | Existing strict parsing precedents and full/prefix boundary distinction. |
| `clients/godot-observer/scripts/net/version_client.gd`, `clients/godot-observer/scripts/main.gd` | Parsed capability lists; established version dispatch | Read the additive capability and schema from the existing version result; never probe an old server. |
| `clients/godot-observer/tests/run_protocol.gd` | `SUITES` | Existing headless protocol runner. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `clients/godot-observer/scripts/protocol/diplomacy_conflict_models.gd` | Create | Closed envelope/row/lineage parser for the additive observer read surface. |
| `clients/godot-observer/scripts/net/diplomacy_conflict_source.gd` | Create | One setup/transport owner with latest-wins reads, pinning, bounds, and explicit errors. |
| `clients/godot-observer/scripts/net/session.gd` | Modify | Wire source setup, capability resolver, scope lifecycle, and removal. |
| `clients/godot-observer/tests/test_diplomacy_conflict_source.gd`, `clients/godot-observer/tests/run_protocol.gd` | Create / modify | Parser, transport, lifecycle, and race regressions. |

## Task 4: Decode and scope evidence pages

1. Add pure `parse_page(body, expected)` and `parse_lineage(body, expected)` methods returning validated dictionaries or a closed rejection code. Require the advertised schema, exact canonical run/boundary, expected family, fixed authority and recognized coverage; validate coverage before requiring a revision so legitimately unavailable rows can have a null revision. Detail always checks selection ID and pinned overview revision, including `not_captured` with no items. Validate integral wire coordinates without coercing strings or fractional/nonfinite numbers. Use Phase 1's closed types, exact coordinate rules, text/list limits and known field sets; reject unexpected private fields and an unknown kind/authority.
2. Validate continuations and page ordering: keep tokens opaque, pass only the token held for that purpose in that scope, and reject identical or previously seen cursors, duplicate row keys or duplicate link identities (do not discard distinct proven links sharing an occurrence). A physical boundary `B` includes events `< B`; a prefix `(T,S)` includes events `<= (T,S)`. Use the accepted canonical scope from Session: the final event of tick `T` is emitted as `(T+1,null)`. Never guess that a response with a different scope is a normalization or silently retry it. Keep revision and publication labels with each row.
3. Complete pages may contain no rows; unknown coverage is not zero. Discard a staged page on structural failure or revision change, keep unrelated lanes intact, and return only bounded status metadata. Log failure codes, route templates, counts and timings only; no query, token, body, IDs or originating communication.

### Tests and acceptance

In `test_diplomacy_conflict_source.gd`, feed matching, malformed, oversized, wrong-family, mixed-authority, wrong-run, wrong-boundary, future-prefix, stale-revision and duplicate responses including an unknown nested field. Assert no invalid row reaches the public result, and the same-tick neighboring event sequence cannot pass clipping. Register the suite and run `godot --headless --path clients/godot-observer --script res://tests/run_protocol.gd`; expect `failed=0`.

## Task 5: Own one bounded sidecar request slot

1. In `session.gd`, instantiate and dispose one new node by the multiscale source lifecycle. Use `HTTPRequest.body_size_limit` before parsing and the existing same-origin URL builder and `_token_for` resolver. Connect only the accepted `v4_scope_changed` plus the existing seek-start/live-pending/source/history/credential invalidation hooks; do not build an accepted scope from an event cursor alone or dispatch in the `frame_sought` callback before `_apply_sought_frame` emits the canonical scope. Discover support through the additive `/version` capability. Disable requests when unsupported, offline, waiting for an applied cursor, or closed. A lane with missing credentials is restricted without a network request. Do not send debug credentials for an inspect-only lane.
2. Key state by run, source epoch, credential generation, layout, accepted tick/nullable sequence, UI scope, enabled family, and request serial. A detail request also keys by selected row and revision. Expose `request_scope`, `request_lineage`, `load_more`, `retry` and `clear`, with a change signal carrying parsed lanes. Take the newest scope after 120 ms for playback/cursor churn; explicit selection, opening, and retry are immediate. Keep one live request and one replaceable intent, with serial checking even after cancellation. Prioritize explicit lineage ahead of subsequent overview pages and resume the ordered visible-family queue after detail.
3. Limit the initial pass to one page per enabled family and 25 rows per page, with at most four pages total per family/detail per scope through explicit “More”; keep one in-memory scope, 100 rows maximum per lane, and 256 KiB hard response cap before parsing. No prefetch or automatic retry. On a revision mismatch clear the lane and its detail and require manual retry. On source, credential, mode or boundary invalidation, synchronously clear buffered rows/detail and cancel pending work; older results must not flash when a request is rejected.
4. Forward only typed lane states to `main.gd`; keep no credential or result in disk/browser storage. Log accepted/disabled/restricted/cancelled/stale/malformed outcomes as codes plus counts/timing, at most one transition log per lane request. Missing transport returns unavailable without raising into playback.

### Tests and acceptance

Drive the injectable transport with delayed replies for A→B scope, debug credential removal/re-entry, generation change on same run, close and reopen, concurrent lane/detail, disable, malformed and cap failures, repeated cursor, and no credential/legacy/offline states. Include `_apply_sought_frame` integration for a final event with a following full boundary, asserting no intermediate prefix request; test a nonfinal event separately. Assert one outstanding feature request, bounded continuations, over-limit rejection, correct auth header selection, no late repaint, and no hidden select/seek side effects. Run the headless protocol suite; expect `failed=0`.

## Phase Risks and Mitigations

- Switching or seeking with an in-flight result: invalidate on start, and accept only the latest verified full or prefix scope at completion.
- The feature may compete with other sidecar traffic: default off, no automatic retry, single dedicated slot, no unbounded page loop.

## Phase Completion Checklist

- Parser and source tests are in `SUITES` with passing results.
- No restricted or stale row survives a session lifecycle transition.
- Mark Tasks 4 and 5 complete individually in `index.md`.
