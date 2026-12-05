# Phase 2: Pinned observer reads

Plan: [index.md](index.md)  
Tasks: 4–6  
Depends on: Phase 1 / Task 3

## Objective

Serve scoped, reproducible pages from a verified culture publication. Keep permissions, cursors, and caching independent of the existing civilization overlays.

## Current-Code Evidence

| Path | Symbol / contract | Why it matters |
|---|---|---|
| `src/api/routes/observer_institutions.py` | `_items`, explicit capability checks, shared `ObserverAdmission` | Neighboring strict, bounded, header-authenticated GET. |
| `src/api/observer_service.py`, `src/api/observer_institutions_service.py` | `ObserverReadService.resolve_v4_history`, `_verify_boundary` | Existing full-boundary `v4_proof`; ordinary `resolve_objective_history` does not supply that proof. |
| `src/api/routes/replay.py`, `src/api/routes/inspection.py` | `OBJECTIVE_INSPECTION`, `AGENT_VISIBLE`, `SUBJECTIVE_DEBUG` | Agent observation and private retained evidence have different permission levels. |
| `src/api/app.py`, `src/api/routes/version.py` | attachment pattern and capability discovery | Opt-in startup/discovery without affecting legacy observer reads. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/api/observer_culture_service.py`, `src/api/observer_culture_cursor.py` | Create | Bounded typed reads and dedicated HMAC paging. |
| `src/api/routes/observer_culture.py`, `src/api/routes/__init__.py`, `src/api/app.py` | Create / modify | Register one GET, compose persistence reader and journal verifier, and reuse shared admission. |
| `src/infrastructure/settings.py`, `src/api/routes/version.py`, `src/api/presentation_static.py` | Modify | Opt-in root and secret; add `observer_culture_knowledge_protocol` only when wired. |
| `tests/unit/test_observer_culture_api.py` | Create | Contract, scope, proof, and error matrix. |

## Task 4: Serve verified revision scoped pages

1. Implement `ObserverCultureReadService.read(query)` in `src/api/observer_culture_service.py`. Open one Phase 1 scope under the reader's snapshot contract; reject mismatching scoped revision with `409 observer_culture_revision_changed`. Use `ObserverReadService.resolve_v4_history(run_id, tick=B, through_sequence=None, family=None)` as in `ObserverInstitutionsReadService._verify_boundary`, checking `v4_proof.resolved_tick`, null prefix and predecessor hash. Verify the terminal once per request and, for detail, the requested B (deduplicate if terminal==B). The `boundaries` catalog contains publication-verified scheduling hints only, not map state or owner rows; each display boundary is independently reverified on detail read. Earlier lineage rows retain their publication-verified, digest-bound sample provenance; no replay per edge. Use existing read admission to bound this work. Do not use the normal observer state response, an unverified commit lookup or frame cursor as evidence proof.
2. Closed request sections: `boundaries` (no trait or boundary), `traits` (mandatory `boundary`, no trait), `distribution` and `lineage` (mandatory `boundary` and `trait_id`). All require `section`, `family` and `view`; `owner_id` required only for `agent`. `revision` optional only for the first `boundaries` request and mandatory with cursor. Return scheduled slots, including proved gap descriptors, for the requested family/view. Filter the directory and lineage as of B before paging; a trait qualified in this scope but introduced after B has `200 unavailable / trait_not_yet_observed` in detail, without the future label, sample or edges. An unknown or wrong-family/scope trait has ordinary scoped 404.
3. Strict envelope keys `schema`, `run_id`, `revision`, `family`, `view`, `owner_id`, `section`, `boundary`, `trait_id`, `coverage`, `reason`, `rows`, `next_cursor`; `schema=observer-culture-page-v1`. `boundary` is null only for `boundaries`; `owner_id` null outside `agent`; `trait_id` echoed exactly for detail and null elsewhere. Rows are closed by Task 1. Complete empty lists have complete coverage, no rows and null cursor. Scheduled unavailable/gap or pre-origin detail has no rows or continuation; unscheduled boundaries return scoped 404. For an existing scope an unsupported family returns `200 unavailable / researcher_only` without rows. Unknown run, absent publication, unknown owner or owner outside the retention tier share 404 `observer_culture_scope_unavailable`; a retained owner without a sample uses the scheduled unavailable status. Never substitute a nearby sample.
4. Implement a dedicated HMAC cursor binding scope (`run_id`, revision, section, family, view, owner, boundary, trait, limit, stable last key) and a version/purpose string. Sort by Task 1 keys and apply an exclusive continuation. Default limit 25, range 1–25; encode the strict validated envelope once and return those exact canonical UTF-8 bytes as the JSON response. Enforce 256 KiB including continuation and envelope on those bytes. If a row would cross the cap, continue after the prior emitted row; reject an indivisible oversized row rather than return an empty looping page.

**Errors/logging:** Malformed/tampered cursor or invalid selector → 400; missing run/publication/out-of-scope trait → generic scoped 404; stale revision → 409; corrupted/unprovable evidence → fail closed without rows; log only closed operation/reason, timings and returned count. No labels, trait/owner IDs, row payloads, cursors or headers in new logs.

**Tests / acceptance:** In `tests/unit/test_observer_culture_api.py`, pin a two-revision fake and a journal fake with one mismatched hash; verify no rows on stale/corrupt reads; assert latest never substituted, partial vs complete-empty, stable tied-order boundaries, cursor scope tampering and cross-owner replay rejection, page accounting and future exclusion. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_observer_culture_api.py`.

## Task 5: Wire authorization and optional discovery

1. Add `GET /v1/simulations/{run_id}/observer/culture-knowledge` in `src/api/routes/observer_culture.py`. Parse query `multi_items()` once; reject unknown keys, repeats, noncanonical numbers, non-ASCII identifiers, and invalid enum/section combinations. Use existing run/agent identity validation and bound trait and cursor strings before decoding; use lowercase 64-character hex revisions and integer boundaries `1..2**31-1`.
2. Gate `objective` on `OBJECTIVE_INSPECTION` and both `researcher` and `agent` on `SUBJECTIVE_DEBUG`, matching existing V3 retained analytical and owner-scoped overlays. `AGENT_VISIBLE` alone is an observation capability and grants no private retained rows. Reuse `require_http_capability` and the single established credential header; do not add multi-token auth. Objective inspection for the base map is independent of access to the supplement. Require authorization before store lookup, owner existence resolution, revision lookup, or cursor decoding; `objective` never reads retained private or analytical rows. Do not introduce owner identity authentication claims: the established debug credential authorizes research, and `owner_id` scopes the projection. Inspect only owner-filtered rows after authorization.
3. Attach the reader at startup when both `PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_ROOT` and `PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY` are configured and `ObserverReadService` is available. Use a `SecretStr` cursor key and shared `observer_v4_admission`. Set `observer_culture_knowledge_protocol` to `observer-culture-knowledge-v1` via `version_payload` when attached, otherwise null; objective discovery does not require debug. Base protocol and existing capability names remain. Feature-off returns `503 observer_culture_disabled` after authorization. Set `Cache-Control: no-store` on the success response and add the path to `_api_error_exception_handler` in `src/api/app.py` for auth, overload, and validation failures. Map journal mismatch to `409 observer_culture_boundary_mismatch` and corrupt/unavailable storage/proof to `503 observer_culture_source_invalid`, both without rows.

**Errors/logging:** Log attachment status and low-cardinality reason codes only; never log root contents, key, or query. Objective-only or observation-only credentials cannot open selected-owner retained data. Do not include IDs of candidate scopes in errors.

**Tests / acceptance:** Test with distinct production-mode credentials (including agent-visible-only denial and debug with an exact owner), injected spy reader that must not be called on authorization failures, explicit disabled/enabled `/version`, overload, response cache policy, malformed duplicate keys and cross-view switching. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_observer_culture_api.py tests/unit/test_observer_institutions_api.py`.

## Task 6: Verify server projection isolation and compatibility

1. In `tests/architecture/test_observer_culture_boundaries.py` assert `api` imports public simulation contracts and persistence read adapter, never producer, analysis, owner ledgers, or native capture code. Assert new read contract contains no order/admission/control actions and no publication write port is exposed via the router.
2. Add a seven-family authorization/coverage matrix in `tests/unit/test_observer_culture_api.py`. For agent fixtures insert a second owner, a researcher-only future row and an unattributed source. Assert byte-level noninterference by varying those hidden inputs while keeping the selected owner's exposed rows and proofs valid: compare data, coverage, counts, continuation and public revision/cursor bytes. Include a changed private proof digest backed by a valid fixture replay, asserting that it is checked but does not become a public revision. Objective uses the same principle with all retained private inputs. Changes to another scope alone must not invalidate selected paging. Test the isolated writer's cap in the durable lane as well.
3. Verify preserved v1 routes, settings with feature off, normal observer frames and capability shape. Run `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_observer_culture_api.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/architecture/test_observer_culture_boundaries.py` and `uv run --frozen --python 3.12.14 lint-imports`.

**Errors/logging:** Tests assert errors and overloads expose only the authorized contract; never log malformed inputs unredacted.  
**Acceptance:** Existing gates pass, and the same selected-owner response is provably independent of changes in the researcher and other-owner partitions.

## Phase Risks and Mitigations

- A global revision or count would leak activity across scopes. Sign scoped revisions and test byte noninterference, including continuation and absence semantics.
- A retained page is not proof of a historical map state. Require journal proof independently and let Godot use its existing frame path.

## Phase Completion Checklist

- Tests and architecture checks pass with coverage enabled.
- Mark Tasks 4–6 complete in `index.md` only after their checks pass.
