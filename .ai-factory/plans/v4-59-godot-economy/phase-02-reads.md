# Phase 2: Authorized read contract

Plan: [index.md](index.md)
Tasks: 4–5
Depends on: Phase 1

## Objective

Provide bounded, revision-pinned, read-only access without changing existing observer or research endpoints.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/api/routes/observer_v4.py`, `src/api/observer_v4_service.py` | `get_observer_representation`, `ObserverV4ReadService.read` | Existing objective routes, strict selectors, proofs, no-store and bounded admission. |
| `src/simulation/observer_v4_facts.py` | `ObserverV4InfrastructureRow`, `ObserverV4RouteRow` | Existing placeable IDs, integrity, status, season, duration, capacity, risk, infrastructure quality. |
| `src/api/observer_diplomacy_conflict_service.py`, `src/api/observer_diplomacy_conflict_cursor.py` | `_scope`, cursor codec | Proof and purpose-bound pagination precedent. |
| `src/api/app.py`, `src/api/presentation_static.py` | `_attach_observer_v4_service`, `_attach_observer_diplomacy_conflict_service`, `version_payload` | API lifespan, route registration and additive capability advertisement. |
| `src/simulation/replay.py`, `src/simulation/run_control.py`, `src/api/app.py` | `ReplayService.head`, `RunControlRecord`, `_api_error_exception_handler` | Lightweight durable head and terminal proof; FastAPI replaces the injected success response on errors. |
| `src/api/routes/economic_inequality.py`, `src/api/routes/credit_relationships.py` | Native analysis gates | Researcher visibility already uses `SUBJECTIVE_DEBUG`. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/api/observer_economy_schemas.py`, `src/api/observer_economy_service.py` | Create | Strict transport models and proof-pinned bounded read. |
| `src/api/observer_economy_cursor.py`, `src/api/routes/observer_economy.py` | Create | Signed continuation and GET-only route. |
| `src/api/app.py`, `src/api/dependencies.py`, `src/api/routes/__init__.py`, `src/api/presentation_static.py`, `src/infrastructure/settings.py` | Modify | Compose reader and shared read admission; add settings and capability advertisement. |
| `tests/unit/test_observer_economy_api.py` | Create | Authorization, scope, revision, resource and window contract. |

## Task 4: Resolve a verified economy window and project bounded pages

### Implementation Steps

1. Implement `ObserverEconomyReadService.read(run_id, family, query)` in `src/api/observer_economy_service.py`. Require explicit `tick` (displayed full frame), `publication_cutoff`, `window_index`, and optional `selector`, `limit`, `revision`, `cursor`. `tick <= publication_cutoff <= verified durable head`; the live client sets cutoff equal to tick, and historical mode uses the pinned durable head. `through_sequence` is not accepted. Reject unknown/repeated selectors and noncanonical numerics; use bounded stable tokens. Parse family and authorize before reading run existence, evidence, head, or cursor details.
2. After authorization and admission, read only the validated economy document via the Phase 1 port, offloading bounded filesystem decoding to a worker. Compare `B` and its predecessor hash with `ReplayService.head(RunId(run_id))` and the run-control record's `COMPLETED`, unleased state and `ticks_committed=B`. This is a terminal-publication proof: a matching earlier commit on a live run cannot prove a terminal or short window. Reject `publication_cutoff` above head and `B` above cutoff. Serve only a window whose actual end is at/before `tick`; the client must independently have an accepted full frame at that tick. The head check uses no historical scene fold and the GET never recomputes analysis. Revalidate on each continuation; never silently read an unrelated native publication.
3. Return `observer-economy-v1` with exact `run_id`, family/authority (`analytical`, except `credit-debt` uses `subjective`), echoed `tick`, `publication_cutoff`, `window_index` and selector, `window_start`, `window_end`, `terminal_partial`, `publication_boundary`, revision, coverage/reason, typed rows and `next_cursor`. Unproved replies (`disabled`, `not_captured` for absent publication, `outside_coverage`, `proof_mismatch`) have null revision/boundary/window/terminal flag, zero rows, no cursor. Once the publication and window are proved, retain revision and actual bounds even for lane-level `missing` or `selector_unavailable`; return no rows or cursor for either. This distinguishes a captured complete zero from unavailable evidence in a proved window. Compare explicit expected revision before evaluating a stale selector or serving unavailable rows; if an earlier available revision is gone, changed, or no longer provable, return 409 rather than resetting the page.
4. `catalog` uses the same query/window/proof (without `selector`) and returns selector entries. Order catalogue rows by `(type, label, key)` as published; use an opaque canonical continuation ordinal for that order rather than comparing the typed selector hash lexically. Accept a named filter only on `resource-flows`, `supply-dependencies`, and `production-chains`; apply exact typed-key filtering **before** pagination. A valid window key with no matching rows in a separately covered lane may yield a captured empty; return `selector_unavailable` for absence in a complete catalogue and `catalogue_incomplete` when the key may have been omitted by incomplete capture or a cap. Broad `trade` always shows native class totals separately.
5. Paginate in stored canonical order using `limit` default `min(25, settings.api_max_page_size)` and cap 25 rows and 256 KiB of emitted UTF-8 bytes including continuation. Validate and serialize exactly once into the response bytes used for the budget check; when sizing candidates, include the correctly sized next cursor. Stop before the first row that would exceed the budget and advance only from the last emitted row. Bind the HMAC cursor to run, family, tick, cutoff, effective window/selector, limit, revision and last position. Require an explicit revision for continuations. No cursor loops, silent restart or partial page merging. Use the signed-cursor-key pattern of V4-58.

### Error Handling and Logging

- Invalid selector/cursor envelope: safe 400. Changed publication under an explicit revision: safe 409. Invalid source/decode or service saturation: safe 503. Missing/unpublished/outside-window are typed availability replies. Extend the path check in `_api_error_exception_handler` so expected errors carry `Cache-Control: no-store` independently of success headers; parse manually as in V4 to keep malformed input on the same error path.
- Cancellation must not release the shared admission lease while filesystem work still runs. Put acquisition and release in an owned read task, shield it from request cancellation, keep a strong reference until completion, and consume/log its outcome without trying to send a cancelled response. Use the same bounded decoder; do not schedule replacement work outside admission.
- Debug for proof and pagination, info for response outcome, warning for overload/integrity; log route template, family, counts, duration and closed reason only.

### Tests, Acceptance, Verification

`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_economy_api.py`: boundary 31 lacks window 0 until end 32 or verified short terminal; disallow future publication beyond pinned cutoff; historical on pinned completed head enables an elapsed retrospective window; tampered digest/predecessor and disabled/missing differ from valid empty; filters isolate same-kind products and work before paging; actual bytes capped; replay proof only after authorization; scope changes and cursor tampering fail closed. Acceptance: identical stable selectors produce identical evidence and paging cannot cross scopes or revisions.

Also test a valid anchor on a nonterminal run, missing lane versus missing file, exact envelope bytes with quoted/non-ASCII labels, page order after filtering, and a held decoder: cancelling its requester must not allow a second request into a single shared slot before the decoder completes.

## Task 5: Expose capability and wire production composition

### Implementation Steps

1. Register `GET /v1/simulations/{run_id}/observer/economy/{family}` in `src/api/routes/observer_economy.py` and include the router. Gate **every** family, including `catalog` and `credit-debt`, through `require_http_capability(... SUBJECTIVE_DEBUG)`; no read or existence check on failure. Resolve the service after authorization without a dependency that raises availability errors before the gate. In `app.py`, pass the existing local `replay` instance and `create_run_control_repository(session_factory)` from the persistence-service attachment to the new service. Inject only a reader and use shared `app.state.observer_v4_admission`; no new concurrency pool or write route.
2. Add optional `PALIMPSEST_OBSERVER_ECONOMY_ROOT` and `PALIMPSEST_OBSERVER_ECONOMY_CURSOR_KEY`, with the existing secret-key pattern (at least 32 UTF-8 bytes). Neither configured is valid and disables research; both enable it; incomplete/invalid configuration fails closed without weakening other observer reads. Add `observer-economy-v1` to `/version` observer capabilities as protocol support; distinguish separately whether the deployment has a reader in the availability response, never advertise roots or keys.
3. Infrastructure and route-quality client requests use `GET /v1/simulations/{run_id}/observer/representations/objective/{infrastructure|routes}` with `OBJECTIVE_INSPECTION`. Existing schemas, limits, capability strings, cursor rules and feature-off behavior remain authoritative. Keep state/frame and events endpoints and their payloads unchanged. For economy UI use tick-only scopes for all families; no automatic substitution of the next boundary for event prefixes.

### Error Handling and Logging

Use metadata-only initialization/debug logging and a closed reason when a reader cannot attach. Preserve existing capability-error semantics and no-store header on the new route. Missing debug must leave infrastructure and route reads available; do not send an inspection credential to research routes or accept it as debug.

### Tests, Acceptance, Verification

`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_economy_api.py tests/architecture`: app lifespan integration with no config and a configured filesystem reader; test debug-off and inspection-only access with unchanged V4 response bytes; advertised protocol plus optional research root; count fake calls on unauthorized requests and saturate shared admission. Acceptance: the new endpoint is discoverable, no regression in existing objective reads, and an inspection-only user cannot infer credit existence or see its rows.

## Phase Risks and Mitigations

- Archive replay can be expensive: only bounded proven windows, one verification per request, shared read admission and no client fan-out; do not add an unverified shortcut.
- Mixed readiness must not collapse into a global error: return one authority and one family per bounded page.

## Phase Completion Checklist

- Tasks 4–5 meet their acceptance criteria and architecture tests pass; update only their index checkboxes.
