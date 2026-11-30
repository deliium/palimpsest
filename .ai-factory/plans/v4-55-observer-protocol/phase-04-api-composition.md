# Phase 4: Read-only API composition and access gates

Plan: [index.md](index.md)  
Tasks: 6–7  
Depends on: Tasks 2–5

## Objective

Serve the versioned pages through an authenticated, bounded observer GET, with no new write path, stream message, or dependency on analysis.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/api/routes/observer.py` | `_inspect`, `_debug`, `_reject_unknown_query`, observer admission use | Existing authorization and query discipline. |
| `src/api/security.py` | `ApiCapability`, `require_http_capability` | Inspection and debug are distinct policies; debug stays fail-closed. |
| `src/api/observer_admission.py`, `src/api/app.py` | `ObserverAdmission.read`, `_api_error_exception_handler`, router registration | Reuse immediate read admission and the final error response hook; a temporary FastAPI `Response` does not carry headers through an exception. |
| `src/api/civilization_service.py` | `CivilizationApiService`, `ArtifactCivilizationApiService` | Separates exact replay and retained artifact adapters without API importing analysis. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/api/routes/observer_v4.py` | Create | Route, query, pair authorization, admission, error mapping and no-store. |
| `src/api/observer_v4_service.py` | Create | Cursor pinning, typed dispatch, canonical projection revision and page selection. |
| `src/api/app.py`, `src/api/dependencies.py` | Modify | Compose the service with existing observer and existing configured artifact read ports. |
| `src/api/presentation_static.py`, `src/observer/capabilities.py` | Modify | Activate Task 2 additive discovery. |
| `tests/unit/test_observer_v4_api.py`, `tests/architecture/test_observer_v4_isolation.py` | Create | Verify HTTP, capability matrix, data flow and read-only boundaries. |

## Task 6: Wire the versioned GET and read service

### Implementation Steps

1. Add `GET /v1/simulations/{run_id}/observer/representations/{channel}/{family}` in a dedicated observer router. Only a pair in the closed registry resolves; other pairs return 404 `observer_v4_representation_unknown`. Validate header-only credentials with existing `require_http_capability` (including query-secret rejection). Require `OBJECTIVE_INSPECTION` for infrastructure, routes and ecology; require `SUBJECTIVE_DEBUG` for disease and every `SUBJECTIVE`/`ANALYTICAL` pair. A single credential satisfies the selected gate per existing API practice; there is no fallback from debug to inspection and `AGENT_VISIBLE` does not grant these reads. No source, readiness or run lookup before authorization.
2. Reject unknown/repeated selectors and malformed numbers/keys with 400 `invalid_observer_v4_query` without echoing input. Parse query strings explicitly to avoid default framework validation echoing them. Cap path selectors and run identity using the existing validation convention. Use a separate process-local V4 instance of `ObserverAdmission`, initialized by `create_app` from `observer_max_concurrent_reads`, so a slow V4 artifact read does not consume legacy HTTP/WebSocket admission. Return 503 `observer_overloaded` immediately on saturation. For synchronous retained-store work, start one off-loop worker after admission; shield/join work already started on cancellation before releasing its permit. Verify cleanup under the application's async test backend. Do not hold a permit while sending bytes.
3. Call `ObserverReadService.resolve_v4_history` for all pairs: cursor-plus-facts for objective, cursor-only proof for retained. Dispatch to **one** Task 4/5 producer; do not load another endpoint, compare cross-channel payloads, or silently substitute another run/revision/family. Compare the revision before checking key membership, and enforce Task 1’s byte limit on the actual serialized response. Keep the path read-only all the way down: no runner/manager lookup for facts, no `open_durable`, repair, refresh, lazy capture, analytics computation, or network provider.
4. Compose read-only injected ports in `api.app` using existing configured app-state stores; a missing port gives `disabled/source_unconfigured` after authorization and valid cursor resolution (or 409 for a pinned unavailable revision). No new settings, cursor secret, migration, runner config, event codec or websocket message. Mount the new router and activate Task 2 capability discovery in the same change. Set `Cache-Control: no-store` on the actual successful byte response and in `_api_error_exception_handler` for this route, matching the V4 route template rather than a broad observer path check. Cover debug denial, invalid input, cursor conflicts, unavailable and over-budget errors.
5. Preserve existing unknown-run, unreachable, and invalid sequence semantics from the replay resolver (404 missing run/event, 409 ahead, 503 unverifiable history). A stale revision is 409, unknown continuation in a valid revision is 400. Map artifact corruption, inconsistent rows or bounded source exhaustion to 503 with distinct closed codes `observer_v4_source_invalid` and `observer_v4_read_budget`. Never represent errors as known-empty coverage.

### Error Handling and Logging

Structured DEBUG/INFO: route template, run ID, family, channel, resolved tick/sequence, status, reason code, duration and row count. WARN on corruption or saturation using closed codes; no raw query, authorization, continuation, revision, row contents, hidden facts, or artifact bytes. Preserve the ability of related calls to complete when one request is canceled.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_api.py tests/unit/test_observer_api.py tests/unit/test_observer_v4_contract.py -q`. Test pair/credential matrix, debug disabled, agent-visible denied, anonymous deployment policies, malformed/overflowing selectors, no-store on successful and mapped errors, cross-family/run revision, missing pinned publication, moving head during paging, exact encoded byte cap, discovery and route registration on the real app, and cancellation while a blocked worker still owns its permit. Spy on sources for zero reads before auth and on write ports for zero writes.

## Task 7: Prove noninterference and legacy compatibility

### Implementation Steps

1. Add a dependency/AST test that the observer and API extension have no imports of analysis or private world state, simulation does not import observer, and no V4 representation is consumed by perception, cognition, LLM, memory, world mutations, legacy adapters or the stream codec. Limit checks to the touched entry points and public contracts, including the two replay extraction calls and the restricted family dispatch.
2. Add a differential fixture pair with the same public folded state but different private evidence or hidden disease facts. At full boundaries assert byte equality of ordinary V4 pages/revisions even when underlying private journal bytes differ. Keep the same legacy frame/event cursor fixture when asserting byte equality of v1 (raw occurrence positions may differ when hidden events change sequence numbering). Verify indistinguishable 404 responses for hidden and absent event targets on ordinary V4 pairs, and denial before lookup on protected pairs. Reconnect at the same v1 cursor while V4 is unconfigured, loaded, corrupted or saturated, with a live append and a blocked V4 filesystem worker.
3. Check that archived/checkpoint reads retain verification and read-only semantics. Do not replace legacy observer sidecars or change `observer-protocol-v1`, `observer-layout-v1`, `/v1`, `palimpsest.v1`, event mappings, current Alembic head or compatibility writer selection.
4. Assert the Task 6 diagnostics contain bounded metadata only on replay, denial and invalid-source failures. No extra logging in legacy frames, streams or agent paths is needed.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/architecture/test_observer_v4_isolation.py tests/architecture/test_observer_isolation.py tests/unit/test_observer_v4_api.py tests/unit/test_observer_privacy.py tests/unit/test_observer_export_pins.py tests/unit/test_compatibility_matrix.py tests/unit/test_alembic_head_pin.py -q`. No cross-boundary dependency, hash or key drift; invalid and mixed-version clients cannot trigger a write.

## Phase Risks and Mitigations

- Restricted disease counts are objective facts but not ordinary inspection. Enforce policy by exact family/channel pair, with independent denial tests.
- Concurrent reads can starve playback. Reuse immediate admission and bounded pages; do not enqueue work or aggregate all sources for one request.

## Phase Completion Checklist

- Extension discovery and routes ship together; legacy and security gates pass.
- Record verified completion only in `index.md`.
