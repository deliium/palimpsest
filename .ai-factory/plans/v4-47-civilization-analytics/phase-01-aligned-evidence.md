# Phase 1: Aligned historical evidence

Plan: [index.md](index.md)
Tasks: 1–2
Depends on: none

## Objective

Seal all five evidence lanes from a single ordinary execution, preserving absolute time, provenance, and missingness.

## Current-Code Evidence

| Path | Symbols / seams | Why it matters |
|---|---|---|
| `src/experiments/civilization_benchmark_execution.py` | `execute_stepped_benchmark_runner` | Single finalized-boundary fan-out, including boundary zero and successful terminal boundary. |
| `src/experiments/collapse_recovery_capture.py` | `_sample_boundary` | Checks `last_tick_result`, revision, event IDs, and exact batch tick against finalized evidence. |
| `src/simulation/civilization_boundaries.py`, `src/simulation/runner.py` | `CivilizationBoundaryInput`, `CivilizationCaptureSink`, `set_civilization_boundary_sink` | Read-only physical geography and registration, with an explicit failure status. |
| `src/experiments/macro_society_completed_run.py`, `src/analysis/macro_society_detection.py`, `src/analysis/macro_society_identity.py` | Legacy bucket adapter, per-window detection and `window_assignments` | Existing macro detector can be reused; the legacy adapter drops empty periods and the published record uses latest membership. |
| `src/experiments/institution_networks_capture.py`, `src/experiments/institution_networks_evidence.py` | `export_institution_network_boundary`, `_snapshot_from_boundary`, contributor-to-org assignment | Existing exact-boundary organization harvest and per-window analytical attribution. |
| `src/experiments/cultural_evidence.py`, `src/analysis/cultural_evolution_evidence.py` | `install_cultural_recorder`, `cultural_evolution_inputs_from_capture`, `InventoryBoundary`, `TransmissionEdge` | Exact inventory coverage and provenance-qualified acquisition without copying peer ledgers into analysis output. |
| `src/analysis/cultural_evolution_evidence.py`, `src/agents/cognition/practical_knowledge.py` | `_transmission_edges`, native `teach:<occurrence>` evidence refs | The current normalizer emits practical-knowledge transfers only, with `evidence_ids=()` even when resolved. Recover the native witness from the exact receiver export, not the normalized edge's evidence list. |
| `src/world/events.py` | `ExchangeCompleted`, `AgentCreated` | Physical completed exchanges and objective cohort labels; use typed payloads and exclude commitments/failed actions. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/civilization_analytics_capture.py` | Create | Explicit bounded, fresh-run capture and outcome envelope. |
| `src/experiments/civilization_analytics_sources.py` | Create | Convert native exports to aligned evidence, with exact keys and coverage. |
| `src/analysis/civilization_history_evidence.py` | Create | Frozen inputs and validation for pure consumers; no runner imports. |
| `tests/unit/test_civilization_analytics_capture.py`, `tests/unit/test_civilization_analytics_sources.py`, `tests/unit/test_civilization_analytics_positive_run.py` | Create | Runtime parity, native adapter fixtures, control run and fail-closed cases. |

## Task 1: Capture one verified run

### Intent

Collect bounded detached history without adding a hook, ID, setting, or authority to `WorldEngine` or changing scientific execution.

### Implementation Steps

1. Add `CivilizationAnalyticsStudy(study_id, region_ids)` with a stable nonempty study ID and sorted unique 2–32 configured region IDs. Fix v1 to origin-aligned 32-occurrence-tick windows, `32 <= configured max_ticks <= 512` for capture, at most 256 registered bodies per boundary, 32,768 committed records examined, and 65,536 retained projected rows total. Validate study shape before starting; require zero committed/engine ticks, empty committed history, and pre-start runtimes, following the institution-network capture preflight pattern. Reject a nonfresh runner when capture is requested; never restart it or install sinks. For a fresh runner whose regional configuration is unsupported or analytics would conflict with preinstalled sinks, run the ordinary path once and return unavailable. Verify configured region IDs against `regions_migration`; reject unknown IDs when the geography is configured.
2. Add `run_with_civilization_analytics_capture(runner, *, study: CivilizationAnalyticsStudy | None = None) -> CivilizationAnalyticsCaptureResult`. With `None`, call `runner.run()` once; install no sinks, inspect no history, produce no harvest. Preflight the public capture statuses for both sinks before installing either, without replacing caller sinks. Otherwise install existing physical and cultural sinks before start, using a bounded receiver for `CivilizationBoundaryInput` and `install_cultural_recorder` without a spool and with caps of at most 513 frames and 32,768 cultural rows within the total study cap. Keep exact-boundary body/location/journey rows only from physical input; discard unrelated map/owner rows. Configure `wants_boundary` for every boundary because location resolution, registration and acquisition coverage must be exact. Use `CulturalEvidenceRecorder.result()` after completion; the culture export has run and tick but no revision field, so match its exact run/tick/owner scope to the verified physical frame in the same execution, never claim an independent cultural revision match or accept foreign exported frames.
3. Execute once via `execute_stepped_benchmark_runner`. In its boundary observer, read `runner.engine.last_tick_result` at `B > 0`, verify successful fully finalized receipt plus `tick == B-1`, run ID, resulting revision, unique event IDs and consistency with same-boundary physical cursor. Read `export_institution_network_boundary` only at 32-tick cutoffs and verify run/config scope, boundary tick and matching revision/preceding receipt before accepting. Use ordinary engine outputs only as an input; copy allowlisted typed receipts immediately and do not retain raw event/message bodies. Include a proven empty event batch if the finalized revision matched. At B=0 require exact physical and cultural baseline and no preceding batch.
4. Account incrementally against all limits before retaining rows: the 65,536-row cap includes bodies, journey participants, projected receipts, institutional contributor/claim rows and cultural native rows. Give each producer its native cap, debit copied rows once, and reconcile cultural recorder counts before admitting another boundary; if a producer trips its native cap, retain only its verified prefix. A failed/missing physical frame censors dependent joins at that tick; a failed independent owner export does not erase verified physical receipts. Report the first rejected boundary per exhausted lane. Do not return a harvest for an `ABORTED` attempt or `is_failure_stop_reason`; never translate a scientific exception or coroutine cancellation into a capture result. The stepped driver's terminal observer must test the receipt/stop reason before reading; use the same physical/cultural observation point as nonterminal windows (already captured by `run_tick`), read only the endpoint institutional export after `finish_run`, and do not resample or count the batch twice. Verify a terminal full-window institutional sample against the same commit and add a terminal/nonterminal prefix test to detect finalization-phase differences.
5. Seal `CivilizationAnalyticsCompletedHarvest` with `run_id` in its canonical string form (`WorldEvent.run_id` is `str`, `runner.run_id` is `RunId`), one config fingerprint, scientific stop and committed horizon, verified rows, and source coverage intervals. Normalize once after successful science; capture status is `complete` if the requested full-window lane inputs are all complete, `partial` if a harvest exists but has any gap or short slot, `unavailable` if no trustworthy harvest exists, and `off` only without a study. Preserve capture-off execution, benchmarks, and runner contracts.

### Required Interfaces and Contracts

- `CivilizationAnalyticsCaptureResult` includes unchanged scientific result, `off | complete | partial | unavailable`, bounded reason code, and optional sealed completed harvest. Complete refers to **capture**, not empirical confirmation. Do not add analytics fields to runner config/result.
- Use explicit `wants_events=False` for the existing physical sink: events are verified separately against the committed result, rather than consuming lossy presentation receipts. Use the runner's public capture status and native frame identity to check continuity; mismatched/failed exports cannot be marked complete.
- Record occurrence windows `[s,e)` and endpoint state at `B=e`. Preserve final partial `[s,terminal)` as a coverage-only slot; never pad or infer a full window. A completely empty terminal history produces no synthetic slots.

### Requirement Evidence

`index.md#original-request` and `.ai-factory/ARCHITECTURE.md` **Objective authority and runtime** / **Requirements for later changes**: histories are observations of ordinary committed science. No analytical ID enters world or runner execution.

### Error Handling and Logging

Use DEBUG frame/batch/window counts and capture decisions, INFO capture result and committed horizon, and WARN stable reason/lane/stage for gaps or budget seals; no raw events, owners, ledgers or exception payloads. Use closed codes for foreign run, revision mismatch, duplicate/absent batch, unavailable producer and budget failure.

### Tests

Build a real runner using the checked-in `build_v3_visual_fixture` in `src/experiments/civilization_benchmark_visual.py`; use ordinary deterministic cognition for both the captured run and the `runner.run()` twin. Compare encoded scientific result, canonical events and objective and owner-checkpoint fingerprints at identical seeds/IDs. Include unsupported/disabled lanes, preinstalled sinks, terminal sample, early/partial termination, failed science, missing batch, duplicate event, a sink exception and quota overflow. For an initialized/closed runner, test that preflight never installs a partial set of sinks or restarts science. Keep the stock-fixture parity test independent of the controlled positive path in Task 2.

### Acceptance Criteria

One ordinary scientific execution yields exact source coverage or explicit gaps. Capture on/off and failed capture leave authoritative bytes and results unchanged.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_analytics_capture.py -q` — real-run parity and fault cases pass.

## Task 2: Normalize and align five lanes

### Intent

Prepare valid graph/demography inputs without conflating agents with bodies, aggregated history with as-of membership, or absent evidence with observed zero.

### Implementation Steps

1. Introduce frozen `CivilizationEvidenceWindow` with coordinates, exact endpoint roster, macro anchors, typed institutional/exchange/cultural links, and five lane coverage rows; a sealed study carries run/config lineage. Validate run ID and revision per sampled boundary. Normalize identities to owner/agent only via captured body registrations, carry source namespace before joining, and use configured location-to-region assignment. At `e`, exclude dead actors, bodies in an active journey and actors outside scope from vertex membership; count those known exclusions separately from attribution gaps. Do not infer missing bindings from ID spelling or reuse nearest frames. Obtain founder cohort and generation from exact boundary-zero objective `runner.engine.lifecycle_records`, joined to body and agent; for entrants use typed `AgentCreated` joined by both IDs. Keep objective `cohort_id`, `generation_index`, and `unknown` distinct; a cultural-export fallback generation of `0` is not proof of a cohort.
2. **Macro-society:** build `MacroSocietyWindowEvidence` for explicit `[s,e-1]` using the existing `edges_from_communication`, `edges_from_interaction`, `edges_from_exchanges`, `edges_from_journeys` adapters, projecting committed `Talk`/`Ask`/`Tell` delivery, applied help/feed/transport/attack, completed `Give`, and journey arrivals as the legacy bridge does. Add typed `ExchangeCompleted` bilateral endpoints to this adapter only; never reinterpret a failed action as an edge. Map event person IDs through occurrence-boundary registrations and journey locations to configured regions. Include cutoff roster owners and observed attributed endpoints so windows with zero edges and a nonempty roster remain valid; a zero-person slot is a known-empty anchor result and breaks the source sequence. Use `detect_macro_society_candidates` and forward `assign_macro_society_identities` independently for each contiguous covered macro sequence, rebasing ordinal indexes to zero within the sequence only for the library. Preserve absolute tick bounds, and join source candidate keys through `window_assignments` to each exact result's `member_ids`. Do not use the published candidate record or interpolate missing windows. Report unsupported upstream macro sublanes separately.
3. **Institutions:** at each endpoint harvest `organization_concepts` bundles through `harvest_organization_rows`, then use `detect_organization_candidates_with_contributors` and `assign_organization_identities`, following the `_build_windows` attribution pattern in `src/experiments/institution_networks_evidence.py`. Build organization windows at the same study slots and restart upstream attribution across gaps. Scope contributors by `(window_index, candidate_key)`. Generate a link only for two distinct attributed contributors to the same derived organization; it carries both exact `(owner_id, concept_id)` roots, plus canonical committed occurrence roots where the native qualification evidence resolves to them. Compute continuity using one or more identical native contributor roots attached to qualifying links at both endpoints; `org-` is display provenance, not sufficient continuity (the upstream identity itself can inherit from aggregate overlap). Require `organizations` enabled and verify expected living attributed owners against `owner_ledgers`; present empty concepts are observed zero, an absent expected bundle or absent ledger is a gap. Retain the per-owner harvest separately from public DTOs.
4. **Economy:** accept only typed `ExchangeCompleted` receipts as graph support. Normalize the two transfer sides using `actor_id`, `counterparty_id`, and `give_item_kinds`/`take_item_kinds`; deduplicate by event ID and kind per directional panel. Attribute exchange to the participants' anchored regions at window cutoff; this is exchange **between participants associated with different regions**, not evidence that goods crossed the border or that the receipt venue was there. Keep actual receipt location separate if supplied, never use offers, `Give`, balances, inferred prices, or credit. If a participant was known dead, in transit, out of scope, or has no anchor at cutoff, this receipt is excluded from cross-region link analysis and counted as excluded; unknown required registration is a gap.
5. **Culture:** use `cultural_evolution_inputs_from_capture` on exact inventories and `s < acquisition_boundary <= e`. For v1 graph support require the `technology` (practical-knowledge) dimension, with exact complete coverage for expected living in-scope owners at each boundary `s..e`; other covered cultural inventory dimensions may describe regional variation but never substitute for this acquisition source. Match a `resolved` edge to the exact active receiver native entry at acquisition and to the unique source entry in the pre-delivery boundary inventory; verify distinct owners and exact source and receiver local IDs. Require the receiver's native `teach:<event_id>` reference (`teaching._occurrence_token` derives it from `source_event_id`) to resolve to a committed teaching carrier for the matching teacher and learner, no later than the acquisition occurrence. Do not assume delivery and acquisition occur on the same tick. Retain only carrier type/recognized teaching intent, event ID, tick and endpoints; the placeholder `teach:teach`, unsupported carrier, missing or ambiguous grounding cannot qualify a link. A missing required frame is partial, even when no acquisition edge survived normalization. Deduplicate repeated inventory observations by `(receiver_owner, receiver_local_id, acquisition_boundary)` before counting or qualifying. Use the exact native source-entry key for continuity and the canonical delivery event root for independence. Never require nonempty `TransmissionEdge.evidence_ids` or infer provenance from equal content digests.
6. For a complete candidate-bearing slot require all five lanes available under these declared inputs. Represent coverage as `complete | partial | unavailable`, with expected/observed denominators and bounded reason codes per lane. Proven all-empty data can be complete; any incomplete required source or terminal short slot sets `insufficient_coverage`. Retain valid partial lane denominators while suppressing classification. Store each accepted upstream policy and lane digest in the manifest. For link independence retain typed native witness roots, including any exact underlying occurrence refs; do not count the same committed occurrence in two lanes as independent support. In the presence of missing witness identity, a row may contribute contextual coverage but cannot supply a qualifying link.

### Required Interfaces and Contracts

- `align_civilization_evidence(completed_capture) -> tuple[CivilizationEvidenceWindow, ...]`; retain every slot, even a missing middle window. Task 1 defines the pre-alignment capture envelope; Task 2 calls alignment after successful science and stores the validated windows in the completed harvest used by Task 5. In Task 1 verify producer status/intervals; Task 2 computes final coverage/status from the aligned windows. Invalid structure (cross-run or impossible bindings, negative/out-of-bounds input, duplicate IDs) is rejected or censors the affected source before alignment, never silently merged.
- Participants and institutions are anchored at the same finalized cutoff. No artifact-only backfill, historical snapshot shortcut, nearest-sample fill, anonymous pseudo-region or world-wide membership assumption.
- Keep pure DTOs independent of experimental and simulation runtime imports. Institution inference and cultural observation remain separate from objective population and exchange.

### Requirement Evidence

The five exact histories come from `index.md#original-request`. `docs/trade-networks.md`, `docs/cultural-evolution-metrics.md`, and `.ai-factory/ARCHITECTURE.md` supply precedent for event-only transfers, exact provenance, and separated authorities.

### Error Handling and Logging

Fail closed on ambiguous joins, unexpected versions or foreign scope. Record DEBUG per-lane counts of admitted/excluded rows and WARN bounded lane/stage/reason for gaps; normalize pure DTOs without logging internal keys.

### Tests

Fixtures for changed macro membership in two windows, empty and missing-middle slots, exact inclusivity at `e-1` vs `e`, same-spelling incompatible identity namespaces, overlapping macro assignments, directional `give`/`take` bundles for one bilateral exchange, commitments excluded, observed transit vs unresolved binding, founder/entrant cohorts, same-root evidence reused across lanes, and unresolved cultural transmission vs missing coverage. Verify a future frame cannot create or resolve a previous acquisition. Add `tests/unit/test_civilization_analytics_positive_run.py` with reusable `capture_positive_civilization_fixture`: adapt `build_v3_visual_fixture` to an accepted V4 `organizations=True` config using the existing organization-lineage test config pattern; construct at least two residents per named region, seed only native owner-local organization concepts and source practical knowledge in the controlled setup, and use the existing intervention arbiter to realize accepted communication, teaching uptake, exchange and return movement before the first cutoff. The macro window must meet the real detector with at least two lanes. In this task assert all five lanes complete, with known native roots and an attributed cross-region pair meeting the Task 3 preconditions; do not inject finalized frames, generated edges or snapshots. Task 3 asserts a qualifying candidate from this fixture, and Task 7 reads it through HTTP.

### Acceptance Criteria

All five lanes can be assembled from the same run with verified alignment, including covered no-match and incomplete windows. Published-ready evidence exposes no private ledger payload.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_analytics_capture.py tests/unit/test_civilization_analytics_sources.py tests/unit/test_civilization_analytics_positive_run.py -q` — exact alignment, source identity and positive capture preconditions pass independently of Task 3.

## Phase Risks and Mitigations

- **Same-run reports can have incompatible clocks.** Use native boundary/occurrence identity, never external aggregate reports or window ordinal as evidence.
- **Probe work can exceed existing source budgets.** Enforce per-lane bounds, seal failures, and continue the run without pretending omitted evidence is zero.

## Phase Completion Checklist

- Both tasks meet their acceptance criteria and verification passes.
- Update verified Tasks 1–2 in `index.md`.
