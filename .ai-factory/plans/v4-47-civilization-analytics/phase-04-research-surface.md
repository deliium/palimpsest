# Phase 4: Research API, UI, and authority verification

Plan: [index.md](index.md)
Tasks: 7–8
Depends on: Phase 3

## Objective

Make precise analytical revisions navigable from Research UI and verify the firewall around all authoritative and subjective runtime paths.

## Current-Code Evidence

| Path | Symbols / seams | Why it matters |
|---|---|---|
| `src/api/routes/organization.py`, `src/api/app.py` | Historical-lineage GETs and `_attach` startup reader pattern | Existing authorized, no-store, disabled/missing/corrupt read-only contract. |
| `src/api/organization_cursor.py`, `src/api/security.py`, `src/infrastructure/settings.py` | `OrganizationCursorCodec`, shared capability enforcement, `SecretStr` cursor key settings | Model purpose-bound paging and fail-closed startup; keep legacy allowed purposes unchanged. |
| `clients/research-ui/src/views/RunOverview.svelte`, `clients/research-ui/src/views/MacroSocietiesPanel.svelte` | Run-scoped Research tab and detached candidate view | Use existing navigation and epistemic labels rather than observer/world presentation. |
| `clients/research-ui/src/research/requests.ts`, `clients/research-ui/src/research/paging.ts` | `ResearchScopeController`, `ExplicitPager` | Abort or ignore stale pages when the run, access token, selection or snapshot changes. |
| `tests/architecture/test_organization_lineage_boundaries.py`, `tests/architecture/test_religion_like_boundaries.py` | Detached imports, authority and current compatibility pin checks | Mirror project AST test conventions. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/api/routes/civilization_analytics.py`, `src/api/civilization_analytics_schemas.py`, `src/api/civilization_analytics_cursor.py` | Create | Read GETs, explicit schemas and purpose-bound cursors. |
| `src/api/app.py`, `src/infrastructure/settings.py` | Modify | Attach reader only with both explicit settings; include router. |
| `clients/research-ui/src/views/CivilizationAnalyticsPanel.svelte`, `clients/research-ui/src/api/civilizationAnalytics.ts` | Create | Secure retrieval and read-only timeline/regions UI. |
| `clients/research-ui/src/views/RunOverview.svelte`, `clients/research-ui/src/research/selection.ts` | Modify | Add run-scoped tab and selection token. |
| `tests/unit/test_civilization_analytics_api.py`, `tests/architecture/test_civilization_analytics_boundaries.py` | Create | Auth, stale/tampered requests, end-to-end artifact, and authority tests. |
| `clients/research-ui/src/views/CivilizationAnalyticsPanel.test.ts` | Create | Availability, evidence, paging, and stale-data cases. |
| `docs/civilization-analytics.md`, `README.md`, `docs/configuration.md`, `docs/development.md`, `.ai-factory/DESCRIPTION.md`, `.ai-factory/ARCHITECTURE.md` | Create/modify via documentation checkpoint | Explain the opt-in publication workflow, policies, query contract, and compatibility boundaries. |

## Task 7: Serve digest-pinned research queries

### Intent

Provide authorized, bounded reads for the exact snapshot a researcher requests.

### Implementation Steps

1. Add `PALIMPSEST_CIVILIZATION_ANALYTICS_ROOT` (optional path) and `PALIMPSEST_CIVILIZATION_ANALYTICS_CURSOR_KEY` (optional `SecretStr`, ≥32 UTF-8 bytes); `create_app` attaches only a reader plus configured cursor signer when both are set. No implicit random key, producer, or live fallback. Add a synchronous GET router at `/v1/simulations/{run_id}/civilization-analytics`, distinct from `/observer/civilization`. Call `require_http_capability(... SUBJECTIVE_DEBUG)` before interpreting selectors or touching the store. Apply `Cache-Control: no-store` to normal and problem responses using a route-local wrapper that delegates `ApiError` rendering to the existing handler and sets the response header. Setting the injected success response header alone does not cover exceptions.
2. Require exact `snapshot` (64 lowercase hex digest) on every route. Use the single verified loaded snapshot throughout each request. Define strict summaries and stable sort keys:

   | GET suffix | Result and selectors |
   |---|---|
   | base path | Snapshot summary with run/study/policy, committed horizon, declared regions, coverage totals and source manifest. |
   | `/windows` | Window/coverage page, sorted by start tick; `through_tick` optional inclusive cutoff on window end. |
   | `/candidates` | As-of candidate-window page, sorted by ID; optional `as_of_tick` defaults to terminal tick. Select the latest slot whose end is at or before the query, without falling back behind an incomplete slot. Include selected slot/status (or `before_first_window`); optional exact `region_id` filters candidate presence and returned panels. |
   | `/candidates/{civilization_id}/history` | Exact entity's candidate-window and regional panels sorted by window start, optionally through `through_tick`. An existing entity before its first observation returns an empty page; unknown ID is `404`. |
   | `/transitions` | Edges ordered by target window start then source ID then target ID; optional exact `civilization_id` matches either endpoint and `through_tick` bounds the destination cutoff. Include closed labels and both endpoint witness refs, without internal IDs. |
   | `/witnesses/{witness_id}` | Look up one opaque witness in the same digest; return its limited lane/carrier, window and region metadata, or `404` for a well-formed missing ref. No live lookup or access to raw evidence. |

   Parse route-specific query parameters as raw strings **after** capability checking; reject duplicate, unknown and malformed fields via the existing `bad_request` helper. Direct FastAPI typed query validation would send an automatic `422` before the route's capability check. Accept bounded ASCII decimal selectors (0–512 before loading; enforce `<= ticks_committed` after load) and exact ID/digest shapes; region outside the study is invalid. Validate low-cost syntax before I/O. Each paged endpoint filters before applying offsets. Page limit defaults to 25, range 1–50, and include exact digest and normalized scope with result. Return normalized integer selectors and consistent filtered order. A well-formed, unknown optional `civilization_id` filter on `/transitions` yields an empty page; the path-based entity query returns `404`.
3. Follow `OrganizationCursorCodec` signing/expiry pattern in a dedicated codec with analytics-only purposes (`civilization_analytics_windows`, `_candidates`, `_history`, `_transitions`, each with the full `civilization_analytics_` prefix). Bind run ID, digest, normalized filters, path ID, page size and offset; validate a bounded signed schema and reject differently scoped tokens. Keep fixed ordering and no automatic switch to a new publication.
4. Map disabled/unreadable/corrupt to `503`, absent snapshot or unknown exact history entity to `404`, malformed selector or invalid/mismatched cursor to `400`, expired cursor to `410`; retain existing capability denial semantics. Proven empty and coverage-only snapshots return `200`, with explicit status/codes. Set bounded safe response error codes.

### Required Interfaces and Contracts

- API transport and storage always use the explicit `CivilizationAnalyticsSnapshotRef`; no engine lookups for IDs or read-side publication. All routes are GET-only and expose researchers' counts and source refs, not raw belief records or membership claims presented as facts.
- Apply renderer-independent type validation at the API boundary. Use the same digest across all routes and expose a null cursor for the last page.

### Requirement Evidence

`index.md#original-request` requires researcher-facing history and variation while `.ai-factory/ARCHITECTURE.md` defines research capabilities and read-only projections.

### Error Handling and Logging

Use DEBUG endpoint outcome, `row_count`, snapshot digest and safe reason; WARN typed store failures. Never log cursor bodies, key material, request bodies, raw source IDs, or exceptions that contain private filesystem paths.

### Tests

Use ASGI client and temp store: startup via `create_app` with both settings, either missing, and invalid key; do not assign `app.state` directly for the wiring tests. Assert capability denial precedes selector errors, exact `400` for authorized malformed/duplicate selectors, and `no-store` on success and typed errors. Cover missing/disabled/corrupt artifacts, complete empty and coverage-only, region filter and cutoff (including gap no fallback), stable paging after publishing another revision, unknown ID vs before first observation, witness lookup at the correct digest, illegal write methods, and invalid/expired/tampered/cross-run/cross-purpose/digest/filter/limit cursors. Run Task 2's controlled positive fixture through capture → snapshot → real store → API and assert a qualifying candidate's regions and all three witness types; test transition variants with typed multi-window fixture evidence.

### Acceptance Criteria

Routes offer stable, bounded as-of and historical reads over the selected revision and never touch scientific state.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_analytics_api.py -q` — all read, auth and artifact integration tests pass without PostgreSQL.

## Task 8: Surface research timelines and lock authority boundaries

### Intent

Make publication and history readable without presenting candidate IDs as world facts, and make future reverse dependencies fail verification.

### Implementation Steps

1. Add the run-scoped **Civilization analytics** tab in `RunOverview.svelte` and `selection.ts`. Provide pasteable digest input (deliberate revision selection; no implicit discovery), a window/cutoff selector, optional region selector and explicit pagers. Use `apiFetch`, `ResearchScopeController` and `ExplicitPager`; run, digest, credential, cutoff, and filter changes reset dependent selections and invalidate stale results. No write requests or credentials in URLs.
2. Render source/coverage status, first observation/emergence, per-candidate timeline, explicit typed transition edges, and comparable regional panels with counts, missingness and denominators. On explicit witness selection, load its safe summary from the same digest and latest valid selection; do not fetch all witnesses for every page. Distinguish disabled, unauthorized, missing revision, complete no-match, partial/no coverage, stale cursor, and transport failure. Label rows and IDs as **analytical candidates**; keep them out of Godot and the existing civilization overlay.
3. Add structural tests forbidding imports, DTO fields or `civ-` consumption in `world`, live `simulation.engine`/runner admission and stop policies, cognition, memory, prompts, observers, and wire/event/runner schemas. `simulation` may host neutral read DTOs; it cannot import the producer, analysis, concrete store or API. API imports reader/schema only; persistence never imports analysis; AST-check GET-only. Assert current pins (runner v4/default and latest opt-in v63, result v2/v3, 45 commands, 73 semantic types, 275 metric families, 17 V4 contexts/12 owned flags, Alembic `0017`, `/v1`, `observer-protocol-v1`) and unchanged old observer/civilization paths.
4. Route docs through `$aif-docs` checkpoint. Document a runnable Python example on the checked-in visual fixture: capture one fresh run, build and explicitly publish using the publisher factory, configure both API settings, paste returned digest into Research UI, and read a window, candidate history, and transition page. Explain why fixture coverage may be partial, how to assemble opt-in compatible study inputs, the exact five evidence sources and all transition/region rules, unavailable/observed-zero distinction, tested quotas, and no cross-run or empirical prevalence claims. Link the new page and update current V4-47 seams without rewriting historical descriptions.

### Required Interfaces and Contracts

- Use same selected digest and cutoff throughout visible summaries and drill-down. Render user-facing unknown values distinctly from zero. Scope labels to the study and render only validated structured fields.
- No router/config flag on the runner side, color-coded sovereignty, classifier output in perception, world effects, or scientific stop behavior.

### Requirement Evidence

Covers all `index.md#original-request` deliverables end to end. The dependency firewall follows `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` **Dependency Rules** and **Versioned Extension Contract**.

### Error Handling and Logging

UI uses existing typed request-state handling. Do not log data, credentials, cursors or errors containing payloads in the browser. Architecture and parity errors should point to the failing invariant and offending path, not evidence values.

### Tests

Svelte mocked GET tests for full timeline with each requested label, regional denominators, explicit digest switching, window and region scope, disabled/absent/incomplete/empty behavior, expired cursor and stale-response isolation. Include state comparison from Task 1 in final verification. Run the default unit/architecture suite with coverage enabled; record any env-gated lanes actually run separately from unexecuted lanes.

### Acceptance Criteria

A researcher can load a precise published history, trace candidate transitions and compare regional variations. An analytical ID cannot enter any authoritative or cognitive path, and legacy wire/version surfaces remain intact.

### Verification

- `uv run --frozen --python 3.12.14 pytest tests/architecture/test_civilization_analytics_boundaries.py tests/architecture/test_v4_architecture_invariants.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py -q`
- `uv run --frozen --python 3.12.14 pytest` (coverage enabled)
- `uv run --frozen --python 3.12.14 ruff check src tests`; `uv run --frozen --python 3.12.14 mypy src tests`; `uv run --frozen --python 3.12.14 lint-imports`
- In `clients/research-ui`: `pnpm test`, `pnpm check`, `pnpm build`
- Expected: all scoped read, UI, pin, authority, and deterministic scientific parity assertions pass.

## Phase Risks and Mitigations

- **Analytical panel mistaken for the objective map.** Use separate location and analytical labels throughout, with explicit revision and as-of cutoff.
- **Read routes accidentally acquire write capability.** Inject the reader-only port and enforce read-only call/import checks.

## Phase Completion Checklist

- Both tasks meet their acceptance criteria and verification passes.
- Documentation checkpoint is complete and verified Tasks 7–8 are updated in `index.md`.
