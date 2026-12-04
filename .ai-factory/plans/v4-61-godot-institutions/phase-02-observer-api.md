# Phase 2: Serve bounded observer institution reads

Plan: [index.md](index.md)
Tasks: 4–5
Depends on: Phase 1 / Task 3

## Objective

Expose exact finalized publications and a separately verified event target through authenticated, discoverable observer sidecars.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/api/observer_service.py` | `ObserverReadService.resolve_v4_history` | Proves journal boundary and can reject hidden event prefixes. |
| `src/api/observer_diplomacy_conflict_service.py` | `_scope`, `_resolve_occurrence` | Exact predecessor verification and comparison of full event occurrence. |
| `src/api/observer_diplomacy_conflict_cursor.py` | `ObserverDiplomacyConflictCursorCodec` | Purpose-specific HMAC paging contract. |
| `src/api/routes/observer_research_modes.py` | `get_observer_research_modes` | Closed query, shared read admission, redacted logging. |
| `src/api/security.py`, `src/api/app.py` | `require_http_capability`, `_api_error_exception_handler`, `_attach_observer_research_modes_service` | Existing capability gates, lifespan composition and `no-store` errors. |
| `src/infrastructure/settings.py`, `src/api/presentation_static.py` | Observer sidecar roots/cursor keys and version metadata | Configure only through existing settings/composition pattern. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/api/observer_institutions_service.py`, `src/api/observer_institutions_schemas.py`, `src/api/observer_institutions_cursor.py` | Create | Query service, strict typed wire projection, scope-bound cursor. |
| `src/api/routes/observer_institutions.py`, `src/api/routes/__init__.py` | Create / modify | Two GETs, strict query normalization, auth-first and admission. |
| `src/api/app.py`, `src/api/dependencies.py`, `src/api/presentation_static.py`, `src/api/routes/version.py`, `src/infrastructure/settings.py` | Modify | Lifespan, route registration, errors, settings and discovery. |
| `tests/unit/test_observer_institutions_api.py`, `tests/unit/test_presentation_static.py` | Create / modify | Read responses, proof, permission, cursor, availability and compatibility. |

## Task 4: Query pinned evidence and verify event targets

**Intent.** Project a bounded organization selection without rerunning research analysis or using an unverified display position.

**Steps and contracts.**
1. Define strict query/envelope adapters in `observer_institutions_schemas.py` before the service or routes. Use the table below as the joint Python/Godot contract. Make `data` a closed per-kind discriminated DTO and reuse immutable domain validation at the serialization seam. Pre-size and emit the same canonical serialized UTF-8 response bytes, including cursor; do not measure a different serialization from the one sent.
2. In `ObserverInstitutionsReadService`, depend on the Task 1 read port, `ObserverReadService`, and the purpose-specific cursor codec. Boundary directory reads only the validated index; return indexed boundaries and client revision newest first; a configured empty index yields an available empty directory. Before any organization payload, verify the exact indexed document and call `resolve_v4_history(run_id, tick=B, through_sequence=None, family=None)`; require the exact full proof and matching predecessor hash (genesis, if decodable, uses `null`). If not captured return `unavailable/not_captured`; unreachable or anchor mismatch → 409; corrupt/unavailable backing proof → 503. A candidate absent from a verified publication → 404. Do not substitute run head or cache verified data across an unproven revision.
3. Filter by family and exact candidate before sorting. Organizations use ascending `id`; regular lanes use newest `last_tick` then `first_tick`, followed by ascending `id`; Timeline uses descending native `display_tick`, descending `recorded_boundary`, ascending `id`. Set `available|partial|unavailable` explicitly. Cap at 25 rows and 256 KiB including cursor, with continuation after the last returned row; if one mandatory row cannot fit, fail without issuing a no-progress cursor. Sign scope `(run, family, organization, boundary, lane, limit, client revision, exclusive sort key, expiry)` under `observer-institutions-page-v1` with 900 s TTL and constant-time verification. Directory cursor pins the digest of the public boundary/index rows, not the internal storage index. Bad signature/expiry/selector mismatch → 400; old directory continuation after a new boundary is published, or a well-shaped detail revision different from the verified boundary's client revision → 409. Existing detail continuations remain valid when a different boundary is added. Never replace a same-boundary publication to simulate staleness.
4. `read_event_target(run_id, boundary, revision, organization_id, row_id)` checks one pinned row of an eligible displayed kind. If a witness exists, `resolve_v4_history` uses `through_sequence` and `require_visible_event=True`; compare exact native event ID, tick and sequence at `T < B`. Return only visible `tick`, `sequence`, `event_type`, `after_boundary=T+1`. Normalize the ordinary observer's `observer_event_not_found` to the same `unavailable/no_visible_occurrence` body as missing/mismatched witnesses. Other backing replay failures use a generic retryable 503. List rows expose no witness bit, dates derived from witnesses, event-specific source digests or event-count/scan metrics. Do not add logs with private witness coordinates or IDs. One target lookup uses at most one additional historical fold rather than one fold per list row; both routes share read admission and bounded filesystem dispatch.

### Closed wire contract

| Path below `/v1/simulations/{run_id}/observer` | Query and selectors | Success body |
|---|---|---|
| `/institutions` | `family=boundaries`: no organization, boundary, revision or lane. `family=organizations`: required exact `boundary`, optional exact `revision`; no organization or lane. Other families: required `boundary`, `organization_id`, `revision`. `lane` only for `timeline`, with membership/roles/resources/procedures/decisions/lineage/disputes_rules/agreements. Common `limit` defaults to 25 (1–25); optional cursor at most 4096 bytes. Reject duplicate/unknown keys, `through_sequence`, and loose numeric syntax. | Exact keys `schema_version` (`observer-institutions-page-v1`), `run_id`, `family`, `organization_id`, `boundary`, `lane`, `revision`, `availability`, `reason_code`, `rows`, `next_cursor`. Inapplicable nullable fields stay present. Boundary rows contain `boundary` and `publication_revision`; other rows have Task 1 public fields and no `occurrence` or presence flag. Timeline additionally has `display_tick` and native family. |
| `/institutions/{organization_id}/occurrences/{row_id}` | Exactly `boundary` and `revision`; scope must match run, candidate and row. | Exact keys `schema_version` (`observer-institutions-occurrence-v1`), `run_id`, `organization_id`, `row_id`, `boundary`, `revision`, `availability` (`available|unavailable`), `reason_code`, `target` (nullable Task 4 verified metadata). |

Both routes enforce existing run/`org-` validators, 64 lowercase hex revisions, and Task 1 token and integer caps.

**Requirement evidence, tests and verification.** `.ai-factory/ARCHITECTURE.md`; `docs/observer.md` replay and V4 visibility; original legal event requirement. Test exact/ahead/wrong-hash boundaries, unseen candidate, deterministic paging, selector mismatch, index revision drift vs surviving detail continuation, corrupted bytes, byte-equivalent lists for hidden vs absent witnesses under the same redacted projection, same-tick exact sequence, independent target suppression and budget. Run phase unit/architecture command. Accept when no public list shape or revision reveals a hidden witness.

## Task 5: Register routes, authentication and feature discovery

**Intent.** Preserve the existing protocol and capability model; expose the explorer only through its named optional read surface.

**Steps and contracts.**
1. Register both Task 4 GETs. Parse queries explicitly from `Request.query_params` with the Task 4 validators, route malformed input through project `ApiError`, and reuse the strict response adapters without FastAPI re-serializing sized responses.
2. Require `ApiCapability.SUBJECTIVE_DEBUG` on both routes before service resolution, checked store access, cursor validation and occurrence lookup. A throwing FastAPI dependency can run before the handler's auth; resolve the optional app-state service only after the debug check. Preserve existing 401 for enabled debug with missing/wrong credentials, 403 for disabled/misconfigured debug, and 503 `observer_institutions_disabled` for authorized requests without a reader. Use only header credentials and reject query-string secrets. The existing state/seek route independently checks objective inspection. Extend the existing `ApiError` handler for `no-store` and set it on all successful reads. Use existing overload status and `try_acquire_read`/`finally` release.
3. Add `PALIMPSEST_OBSERVER_INSTITUTIONS_ROOT` and `PALIMPSEST_OBSERVER_INSTITUTIONS_CURSOR_KEY` in `infrastructure.settings` using the neighboring validated optional `Path`/`SecretStr` patterns. Attach service only when reader, replay service, and cursor key are available. Add `observer_institutions_protocol` to `/version` via `routes/version.py` passing an attached-service boolean to `presentation_static.version_payload`: `observer-institutions-v1` only when attached and debug is enabled, otherwise `""`; this is a capability advertisement, not a grant. Test static/version factory behavior using the patterns in `tests/unit/test_presentation_static.py`. Leave old version keys and Playwright acceptance wiring for existing protocols unchanged; do not import analysis or experiments in API.

**Requirement evidence, tests and verification.** `.ai-factory/RULES.md` secret-safe settings and `docs/observer.md`; run phase command. Test 401/403/disabled vs configured-empty, authenticated positive rows, all invalid selector combinations, absent feature advertisement and exact old frame/legacy observer behavior, `no-store` on each error class and success, logs redacting credentials and private data. Accept when authorized clients discover and use only the new bounded GETs and deployment can leave them disabled.

## Phase Verification

```sh
uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_institutions_api.py tests/unit/test_observer_api.py tests/unit/test_presentation_static.py tests/architecture
```

## Phase Risks and Mitigations

- Debug and inspection use different credentials. Keep the route gates separate and verify inspection visibility server-side and navigation authorization through the existing state route.
- Scope/anchor changes during pagination can silently cross history. Pin boundary and digest, require exact scope, invalidate and restart instead of falling forward.

## Phase Completion Checklist

- Run the focused and architecture suites; verify feature-off compatibility and no-store errors.
- Update Tasks 4–5 in `index.md` after verification.
