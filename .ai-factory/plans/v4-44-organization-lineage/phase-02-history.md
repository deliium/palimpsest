# Phase 2: Historical model and capture

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1 / Task 2

## Objective

Build an immutable, temporally correct lineage report from a bounded, finalized run prefix, with a queryable distinction between attributed transitions and their supporting evidence.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/analysis/organization_lineage.py` | `derive_organization_lineage` | Legacy run-wide similarity projection; leave unchanged because absence and overlap cannot prove V4-44 lifecycle acts. |
| `src/analysis/organization_identity.py` | `assign_organization_identities`, `OrganizationIdentityAssignment.candidate_ids` | Latest candidate values are not safe historical mappings. V4-44 uses qualified owner-local identity throughout. |
| `src/experiments/organization_politics_capture.py` | `_run_and_collect`, `_seal_inputs`, `run_with_organization_politics_capture` | Fresh-run tick loop, finalization, bounded prefix, and failure isolation. |
| `src/simulation/organization_codec.py` | `encode_organization_snapshot`, `decode_organization_snapshot` | Canonical, strictly versioned snapshot patterns. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/organization_lineage_models.py`, `src/simulation/organization_lineage_codec.py` | Create | Neutral immutable snapshot and strict canonical encoding. |
| `src/analysis/organization_history.py` | Create | Pure history builder. |
| `src/experiments/organization_lineage_capture.py` | Create | Explicit run wrapper, bounded sealing and post-run projection. |
| `tests/unit/test_organization_lineage_history.py`, `tests/unit/test_organization_lineage_capture.py` | Create | Determinism, semantics, and runner noninterference. |
| `tests/unit/test_organization_end_to_end.py` | Modify | Add capture parity on the unchanged representative configuration. |
| `tests/conftest.py` | Modify | Expose the reusable nonempty played snapshot used by capture and HTTP tests. |

## Task 3: Build the historical lineage snapshot

### Intent

Expose predecessor and successor navigation without allowing apparent continuity to transfer legitimacy, custody, participation, offices, or permissions.

### Implementation Steps

1. Define immutable `OrganizationLineageSnapshot` in `simulation` with schema `organization-lineage-snapshot-v1`, run ID, config fingerprint, committed tick count, last covered boundary, coverage reason, ordered per-owner coverage deltas, ordered nodes, transitions, and evidence changes. Node identity is the run-scoped owner-qualified concept token from Task 2, serialized as `orgln-` plus full hex digest. Store `first_seen_boundary` and the retained owner concept creation tick. No analyst `org-` join in v1; differently attributed concepts remain separate even if their names/members agree. Include source/capture boundary on every row.
2. Implement `build_organization_lineage_snapshot(sealed_input)` in `analysis`. Deduplicate native split/merge/dissolve by owner and original lineage ID; translate the dissolution self-marker to an empty successor tuple. Other native kinds remain in the legacy surface. Set `owner_observed` when each required endpoint was captured at or before first receipt of the row, otherwise `unresolved`; later pruning does not downgrade previously captured evidence. For speech, deduplicate by `(carrier, communication_id)` from earliest observation, ignoring repeated identical semantic payloads. A conflicting payload retains an opaque conflict notice from the conflict boundary, never rewrites an earlier as-of answer or creates another qualified edge. Resolve forwarded testimony only to a unique earlier or same-batch direct root with identical canonical atom digest; inherit the direct row's namespace and effective tick. Resolve all root deliveries in a batch before its forwards. Unmatched forwards keep an opaque carrier/root and no navigable endpoint. Forwarded rows never qualify as independently evidenced. Conflicting independent declarations remain separate; no winner is selected.
3. For delivery occurrence `t`, let `e` be its declared effective tick or `t`. Require captured owner samples at `e` and `e+1` and show the assertion only from its own observed boundary `t+1`. Every predecessor must be present at `e`. For split/merge/create-successor, the distinct destinations must be present at `e+1`, absent at `e`, and have a creation tick later than all predecessors. For split, merge and dissolution require an exact owner-native row with kind, endpoints and source tick `e`, first captured by `t+1`. A bare `dissolved` status is not corroboration: `_age_concept` and `_expire_concept` produce it without an explicit edge. For create-successor require one exact independently evidenced link in records, resources, or roles (see Step 4). For absorption the survivor must be present under the same ID at `e` and `e+1`; for each predecessor require positive contraction and at least one fresh exact link to the survivor. Positive contraction is an exact native ending edge at `e`, or a source still present at `e+1` with a membership claim newly marked `former` by fresh evidence on a non-expiry tick. Disappearance, eviction, terminal owner or status aging alone is insufficient. When samples or endpoint identity are unavailable mark `unresolved`; when present but not corroborated mark `declared`; a matched declaration is `evidenced`. Never revise a declaration using samples captured after delivery.
4. Store four kind-specific evidence streams as canonical change rows keyed by `(node_id, lane, reference)` with `observed_boundary`, `added|changed|no_longer_observed`, attributed status, opaque evidence refs and the source span. Initial appearance is a change; identical next rows are not. Emit `no_longer_observed` only when the owner was sampled in adjacent complete boundaries. Never count evidence reappearing after an unavailable gap as confirmation of continuity. For a continuity comparison, exact same-kind means the same typed anchor for record/resource, office ID for role, or member ID for membership, always inside the same owner namespace. A destination row counts as `independently_observed` only when a new destination evidence ref is absent from the predecessor's **and** destination's earlier row and its source `last_tick` is the compared occurrence tick; require `independently_evidenced` additionally for membership. Otherwise use `carried_or_unverified`. For absorption use the same freshness test for each source → survivor pair. Capture ordinary objective associations as separate `objective_fact` observations keyed by `(node_id, lane, reference, observed_boundary, fact_kind, physical_holder_or_repository_ref)`; collapse exact duplicates only. A copy, co-reference, or holder change between samples is insufficient evidence of a transfer.
5. Return deterministically sorted, bounded data. Use a snapshot-local ID from canonical content for each transition: hash `(run, provenance, owner_or_carrier, source_id)` with source ID = native lineage ID or utterance ID. An internally contradictory native source ID fails the capture; conflicting speech follows Step 2. Add strict duplicate/unknown-field rejection, exact schema and scalar types, canonical serialization and SHA-256 digest in `organization_lineage_codec.py`. Validate node and edge links for qualified rows and require `effective_tick < observed_boundary` for bound speech. Unbound forwards have a nullable effective tick and no node links; unresolved endpoint tokens never become discoverable nodes. Validate all observation boundaries against the sealed prefix. Cap snapshot at 16 MiB; if exceeded return closed report-budget failure without publication.

### Required Interfaces and Contracts

- Historical rows reflect first observed evidence, not retroactive truth. Retained superseded assertions are queryable. Report statuses (`owner_observed`, `evidenced`, `declared`, `unresolved`) describe evidentiary footing, not a vote, organization status, or legitimacy.
- The only lineage direction is source → destination. Historical visibility uses `observed_boundary`; traversal chronology uses effective tick (native source tick or declared `e`), strictly increasing downstream and decreasing upstream. Report both timestamps. Absorption does not mint a new destination ID.

### Requirement Evidence

- Original request, all tracking fields and no automatic inheritance of legitimacy.
- Phase 1 finalized receipt contract; architecture “Memory, testimony, and subjective concepts” and “Requirements for later changes.”

### Error Handling and Logging

- Invalid payload, contradictory source ID, invalid timeline, and budget failure return closed reason codes through the wrapper. Log DEBUG counts, coverage and reason codes only.

### Tests

- Positive and negative pairs for all five kinds, overlapping split branches, merge versus absorption, surviving destination, old destination mislabelled as new, contested claims, observed-past/delivered-later, covered-empty versus missing, exact versus same-label anchor, disappearance/expiry versus dissolution, historical evidence on both sides of transitions, copy without transfer, retired/pruned owner rows, and deterministic bytes under input permutations at the adapter boundary. Include predecessor-recognized/new-succession cases asserting no legitimacy, mandates, permissions or independently observed membership are copied.

### Acceptance Criteria

- All five forms round trip with proper attribution. Every row can be constrained by an as-of boundary, with no future evidence and no authority inherited from either side.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_history.py tests/unit/test_organization_analysis_lineage.py -q` — new model and legacy lineage pass.

## Task 4: Collect a bounded historical run and qualify normal execution

### Intent

Provide an explicit programmatic entry point that collects a scientific run's history without changing its trajectory.

### Implementation Steps

1. Implement `run_with_organization_lineage_capture(runner) -> OrganizationLineageCaptureResult` with `result`, `status`, `reason_code`, and optional `snapshot`. Use the existing V4-43 explicit run-loop pattern: require `organizations=True`, empty fresh runner and explicit finite horizon `1..512`; when unsupported, run normally once and return `unavailable`, without retroactive capture.
2. Sample finalized baseline 0 and then exactly once per committed resulting boundary. Mirror `SimulationRunner.run()` and V4-43 `_run_and_collect`: handle `RunnerAttemptStatus.ABORTED` before sampling, use the receipt stop reason (fallback `AUTHORITY_FAILURE` for aborted, `MAX_TICKS` at the horizon), and call `finish_run` once. Sample a deferred closing boundary only after successful finish and only if newer than the last sample. Keep only a contiguous prefix from zero. Missing/terminal owners remain explicit within that prefix; a failed whole boundary freezes the high-water mark permanently.
3. Charge cumulative caps (32 MiB canonical bytes and 131,072 projected rows) before append. A successful run with all boundaries sampled returns `complete`, including covered-empty snapshots; a surviving prefix after a whole-boundary failure returns `partial`. `complete` describes sampling and may still contain unavailable owners. No baseline or calculator failure returns `unavailable`. An aborted receipt or `is_failure_stop_reason(result.stop_reason)` returns the ordinary typed `SimulationRunnerResult` with `unavailable`, `scientific_abort`, no snapshot. Real runner exceptions/cancellation propagate; catch only projection/calculation failures around those calls, never around `run_tick`/`finish_run`. Neither capture nor publication retries the run.

### Required Interfaces and Contracts

- No new CLI, config schema, scheduler, stop selector or runtime hook. Default runner entry points never instantiate capture.
- Completion without qualification evidence means covered-empty, not successful emergence. `last_covered_boundary` and `ticks_committed` can differ.

### Requirement Evidence

- Architecture's off-path and finalized publication rules; V4-43 capture precedent.

### Error Handling and Logging

- WARN once per degradation with safe status, reason, boundary and counts; DEBUG summary per run. Keep transport and calculator errors separate from scientific outcome; do not log input rows or exception payloads.

### Tests

- Extend `tests/unit/test_organization_end_to_end.py` with off/on result and event digest parity on its unchanged no-declaration `_config`. In `test_organization_lineage_capture.py` use `SimulationRunner.set_intervention_arbiter` before admission for real `Talk`/`Tell` delivery, reading captured owner IDs from a test runner checkpoint before speech. Name a coined successor retrospectively; assert no speech row at the transition boundary and an attributed row at delivery. Exercise delivery for all five forms; cover exact corroboration branches with typed sealed-history fixtures rather than requiring the default strategy to evolve all five mechanisms. Export a reusable nonempty played-snapshot fixture in `tests/conftest.py` for Task 6. Test undelivered attempts separately from run-level abort/no snapshot, exact horizon, missing-middle/cap, deferred terminal sampling, no duplicate receipt sampling, calculator failure and same-run-ID deterministic twins. No event injection.

### Acceptance Criteria

- An actual runner emits a query-ready snapshot; capture failure and disabled capture leave authoritative history identical to the control.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_capture.py tests/unit/test_organization_end_to_end.py -q` — representative runner and capture comparisons pass.

## Phase Risks and Mitigations

- Legacy terminal harvests omit pruned history. Sample finalized boundaries in order and retain first observation in a sealed prefix.
- Gaps can look like disappearance. Change rows and corroboration require adjacent covered samples; missing owners retain explicit coverage.

## Phase Completion Checklist

- Tasks 3–4 meet their acceptance criteria and focused verification passes.
- Run `uv run --frozen --python 3.12.14 ruff check` and `uv run --frozen --python 3.12.14 mypy` with the phase's changed Python paths before recording its receipt.
- Mark Tasks 3–4 in `index.md` after verification.
