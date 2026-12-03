# Phase 1: Detached economy evidence

Plan: [index.md](index.md)
Tasks: 1–3
Depends on: none

## Objective

Produce a bounded, immutable, opt-in projection from one verified completed durable run. Keep the existing native publications and their codecs intact.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/experiments/observer_v4_anchor_publication.py` | `verify_completed_run`, `CompletedRunProof` | Validates terminal run-control state, boundary, and journal commit chain. |
| `src/simulation/replay.py`, `src/simulation/journal.py` | `_iter_verified_batches`, `_iter_verified_batches_per_tick`, `StreamedTickCommitVerifier` | Verify the payload as well as chain links; reuse inside replay, where the streamed verifier is private. |
| `src/analysis/trade_networks_events.py`, `src/analysis/trade_networks_detection.py` | `trade_transfer_rows_from_events`, `TradeTransferRow`, `TradeLocalSupplyRow`, `detect_corridors` | Consecutive observed locations and item tokens exist in detached inputs, but trade snapshots retain class totals. |
| `src/experiments/supply_chain_completed_run.py`, `src/experiments/supply_chain_publication.py` | `supply_chain_recipe_specs`, `build_completed_run_supply_chain_analysis`, `compose_supply_chain_snapshot` | Run-specific recipe vocabulary; native snapshot stage tokens are recipe IDs and cannot resolve chain references. |
| `src/experiments/market_institutions_completed_run.py`, `src/experiments/credit_relationships_completed_run.py`, `src/experiments/economic_inequality_completed_run.py` | `build_completed_run_*_analysis` | Defaults and actual evidence policies already implemented. |
| `src/persistence/observer_diplomacy_conflict_filesystem.py` | Native reader/publisher factory pattern | Composition-owned storage, strict decoding and verified reads. |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/simulation/observer_economy_evidence.py` | Create | Closed immutable document, codec, reader/publisher ports. |
| `src/simulation/replay.py` | Modify | Expose a bounded verified receipt read for explicit publication; reuse existing batch verification. |
| `src/persistence/observer_economy_filesystem.py` | Create | Atomic single-publication store with bounded reads. |
| `src/analysis/observer_economy_flows.py`, `src/analysis/__init__.py` | Create/modify | Pure named-flow fold and explicit public export used by experiments. |
| `src/experiments/observer_economy_publication.py` | Create | Verify evidence, reuse existing analysis, project allowlisted rows, publish explicitly. |
| `tests/unit/test_observer_economy_evidence.py`, `tests/unit/test_observer_economy_flows.py`, `tests/unit/test_observer_economy_publication.py` | Create | Artifact, flow and actual publication coverage. |

## Task 1: Define and store the economy evidence publication

### Implementation Steps

1. Define `ObserverEconomyEvidence`, `ObserverEconomyFamily`, and the typed rows below. The closed research family values are `trade`, `resource-flows`, `supply-dependencies`, `production-chains`, `market-locations`, `credit-debt`, and `inequality`. The API-only `catalog` selector in Phase 2 describes these lanes and named filters. Infrastructure and route condition remain existing objective V4 families and are absent from this publication.
2. Encode one `observer-economy-evidence-v1` canonical JSON document containing `run_id`, `boundary_tick`, `predecessor_commit_hash`, `window_ticks=32`, ordered window records and source policy/digest references. SHA-256 of canonical bytes is its external revision. Window `i` is `[32*i,min(32*(i+1),B))`, where `B=boundary_tick`; only the final window may be short and it is marked `terminal_partial`. For each window/lane use a coverage enum (`complete`, `partial`, `missing`) and closed reason (`none`, `not_captured`, `source_partial`, `limit_reached`); rows may be empty with any coverage, but `missing` has none. Missing trailing windows never become complete zeros. A short terminal window describes less elapsed time; it does not by itself mean incomplete capture.
3. Use typed row discriminators and reject unknown keys, duplicate window/family/row keys, nonfinite numbers, out-of-range indices, and extraneous keys. Use existing stable-ID constraints for location IDs; labels are bounded configuration vocabulary, never speech or testimony. Sort by `(window_index, family, row_key)`; row IDs use `eco-` plus a SHA-256 over a canonical tuple of the family and stable source key, including the window. Store opaque relationship tokens in their credit namespace only. Add a sorted per-window selector catalogue; each entry names one typed key and a bounded label. Typed keys are `product:<sha256(canonical [item_kind, output_name])>` and `resource:<sha256(canonical [resource_input_name])>`.
4. Define `ObserverEconomyReader.read(run_id)` returning evidence plus its verified revision and `ObserverEconomyPublisher.publish(evidence)` returning the revision; expose `create_observer_economy_reader(root)` and `create_observer_economy_publisher(root)` in the persistence adapter. Persist one canonical wrapper `{revision, evidence}` per validated run ID; `revision` is the SHA-256 of the canonical `evidence` bytes, recorded at publication and checked independently on read. With a fixed run filename, hashing only the loaded bytes would accept an accidentally modified but canonical file. This checksum is integrity within a trusted store, not an authentication signature. Cap the entire wrapper at 8 MiB and 512 windows (16,384 ticks); bounded read of max bytes plus one, validate exact keys/canonical bytes/run ID, and reject symlink traversal. Stage and flush a temporary file in the same directory, then atomically publish by **no-overwrite** link. Identical retry succeeds only if the existing file validates and is byte-identical. Corrupt or conflicting existing data fails closed. Remove staging files on exit and never serve them. Request composition creates readers only.

### Required Interfaces and Contracts

| Row discriminator | Fields beyond key and coverage |
|---|---|
| `trade_corridor` | Two directed location IDs, corridor ID, transfer count, native class/count pairs. |
| `resource_movement` | Typed selector keys, origin/destination location IDs, observed item count. |
| `resource_activity` | Typed selector keys, nullable location, `harvested`/`crafted`/`local_transfer`/`unplaced_transfer`, observed item count. |
| `supply_dependency` | Typed endpoint kind/token, edge kind, recipe ID, observed/completed counts, `share_milli`, `created_elsewhere_count`, filter keys. Only explicitly typed location endpoints are placeable. |
| `production_site` / `production_chain` | Site: location or null, recipe/action, output label, attempts, completions, filter keys. Chain: native chain ID, depth, completed count, bounded ordered edge references with typed endpoint summaries for resolved edges, and filter keys. |
| `market_venue` | Venue ID, exact location or null, native status/market-like flag, exchange/proposal counts, recurrence milli. |
| `credit_relationship` | Relationship ID, opaque owner/counterparty tokens, native direction/status, principal and repayment kind and integer quantity, nullable due tick and coverage. |
| `inequality_dimension` | Dimension and measure, source `window_tick`, observed and total owner counts, nullable p25/median/p75 and indices (Gini, Theil T, Atkinson, top share) in native units; native availability. |

Cap each window/lane at 100 rows in canonical key order and catalogue at 100 selectors in type/label/key order; mark affected scope `partial/limit_reached`. Cap display strings at 128 UTF-8 bytes and a row at 8 KiB; a valid row that exceeds the presentation budget is omitted with partial coverage. Resolve selector references before applying the selector cap; catalogue truncation has its own coverage and does not discard otherwise valid rows from All. Hard document overflow rejects the publish with a closed reason (no seemingly complete empty file).

### Error Handling and Logging

Report missing file separately from malformed or oversized data. Use safe reason, row/window counts, source family, duration, and publication outcome; omit payloads, owner data, credentials and paths containing user inputs. Debug logs for successful validation/verification, warnings for limits and integrity failures.

### Tests, Acceptance, Verification

`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_economy_evidence.py`: exact canonical round-trip, short terminal window, empty versus missing, duplicate and unknown-field rejection, max-byte read, conflicting and identical retries, concurrent no-overwrite, corrupted final file and path isolation. Acceptance: only immutable, bounded, validated artifacts become readable; existing store and native publication bytes remain unchanged.

Include a canonical payload mutation with the original stored digest, a matching digest over noncanonical bytes, and a different run ID at the same filename. All must fail before row selection.

## Task 2: Derive named resource and product flows from committed observations

### Implementation Steps

1. Pass the committed prefix and trusted run recipe specs to `build_observer_economy_flows` in `src/analysis/observer_economy_flows.py`. Reuse `trade_transfer_rows_from_events` with the run recipe kind mapping for transfers. Index direct successful `ResourceHarvested` and completed `ItemCrafted` receipts by created item token; these receipts determine identity even when `TradeLocalSupplyRow` was omitted for missing location (`emit_supply` returns early). For each creation match `SupplyRecipeSpec.recipe_id`, exact action and output; if occurrence origin is absent, emit known `harvested`/`crafted` count with null location. A harvest with exactly one known resource input contributes that resource selector and the resulting product selector. An unresolved/mismatched creation stays unnamed. Item IDs are join keys, never user selectors; never match using free text, class labels, fuzzy names, or recipes authored after the run.
2. For a transfer with known creation strictly before `(tick, sequence)`, use the transfer row's consecutive observed previous/current locations to count one directed movement of the selected item. Resolve `TradeTransferRow.event_token` against the verified event order. If both locations match, count local turnover; if either is absent, count an unplaced transfer. Locally observed creation gets a separate marker. Unknown lineage contributes only to the existing class-level trade lane, not a guessed named product. A harvested input selector follows that harvested item's evidence only; it does not follow transformation into later outputs without a committed item identity chain.
3. Group by window, row type, directed endpoints (or site), and identical sorted selector set. Count each qualifying `(event_id, item_id)` once per row; All ignores selector multiplicity. Keep reverse directions independent. Chains, stocks, item kinds, accounting sums, consumed quantities and current inventory never substitute for movement. Build the catalogue after row caps from retained named rows and filterable supply/production rows. Track unresolvable name attribution as partial separately from known unplaced counts. For filtered display, render sums of disjoint retained groups sharing the same directed endpoints (and the same row type for local rows). Never add class-level trade counts to this sum.

### Required Interfaces and Contracts

Pure typed inputs and detached outputs; no filesystem, API, engine mutation or base observer DTO imports. Use existing trade location semantics rather than interpreting agent journeys as item hauls. Units are **observed item occurrences**, with `harvested`, `crafted`, transfer and corridor counts separate; no amount/rate or route traversal is inferred.

### Error Handling and Logging

Unknown recipe/item evidence degrades attribution; conflicting creation evidence must fail closed for the affected item. Duplicate event identity or invalid occurrence ordering rejects the source. Verbose counts and closed reason codes only.

### Tests, Acceptance, Verification

`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_economy_flows.py`: verified-shape wood and stone harvests, tool craft, two products of the same kind, directed crossings in both directions, same-site turnover, unresolved endpoint, unmatched preexisting item, failed harvest, recipe ambiguity, multi-tag no double count, and ticks 31/32. Acceptance: selecting the exact named product changes the shown path and never promotes a broad item class to an exact match.

## Task 3: Compose one verified completed-run publication

### Implementation Steps

1. Implement `publish_completed_run_observer_economy(result: SimulationRunnerResult, *, run_control, replay, publisher)` as an explicit in-process composition after `SimulationRunner.run()` or `finish_run()` and after the durable record has transitioned to unleased `COMPLETED`. Reuse the terminal preflight conditions of `verify_completed_run`, without calling its separate full commit scan. Reject `B` outside `1..16,384` before journal traversal. Verify the persisted `config_payload` SHA-256 against `config_fingerprint`, then decode and check wire schema. Bind run identity through `result.run_id`, the run-control record, and journal head; the runner config itself has no run ID. Use the decoded run config for recipe resolution; pass explicit `recipe_item_kinds`, `recipe_specs` and inequality `runner_config` rather than letting builders fall back to a `runner_result.runner_config` attribute. For exact recipe labels compare full recipe definitions across configured catalogs; conflicting definitions for one ID cannot supply names. No new runner flag or capture on GET.
2. In `ReplayService`, add `read_verified_event_prefix(run_id, *, head, max_events)` for this explicit producer. Obtain the bootstrap snapshot at tick 0; use its revision and predecessor in the existing verified-batch iterators through `head.next_tick-1`. The bounded capture accepts only a verifiable tick-zero bootstrap; a fork or archive missing that prefix yields `prefix_unavailable` rather than invented history. Thread an optional remaining-event budget through both iterator paths, checking declared commit counts before scanning the tick and decrementing on actual receipts before buffering; cap at 100,000. The existing replay call paths keep their defaults. Validate run, contiguous commits, sequence, event payload, and final commit hash including empty ticks. Reject a changed current head or terminal record before publication. Use the actual in-process result for owner exports; do not accept reloaded or synthesized ledgers as equivalent.
3. Run the existing completed-run builders with their default 32-tick policy. Pass `window_tick=B-1` for trade and supply, `window_end=(B-1)//32` for market (it is an index), and `window_end=B-1` for credit and inequality (ticks). Project directly from typed analysis rows to preserve market history and avoid native latest-only caps. Digest the canonical, normalized pre-display-cap rows and source coverage/policy for each lane; do not call a native snapshot's digest the source of rows it omitted. For market use venue evidence coverage, credit use relationship/owner coverage, and inequality keep per-dimension availability; a global summary that combines unrelated lanes must not erase valid rows. A lane is complete-empty only when that lane's source explicitly covers the window; sparse native output alone is not coverage. Propagate truncation conservatively to all potentially affected windows and test clean/partial/missing using native inputs. Aggregate production sites by window/recipe/action/location; count attempt and completion separately. Resolve chain `edge_tokens` against same-window native edges, then use exact location-type edges or site rows with the same recipe/window and a verified location as separate site highlights. Unresolved members stay in detail; no geography is inferred from `stage_token` or from a matching recipe at a different site.
4. Project only market venue observations/classifications (no inferred prices), credit relationships (no raw owner ledgers, token-to-agent resolution, or objective balance), and inequality dimensions (no individual ranks). Preserve null/missing and native sample thresholds. Native classifications from completed-run outputs are explicitly **retrospective**; older windows are not replayed owner state. Do not relabel them as objective facts as of the displayed tick.
5. Verify whole-document shape, byte limits, deterministic ordering and lane coverage before the atomic publish. Return a safe receipt with revision, boundary, counts and skipped/partial reasons. No artifact is attached to runner state, existing results, or automatic publication.

Resolve chain edges by `(window_index, edge_token)` before either lane's display cap. Copy only recipe, edge kind and typed endpoint summaries into the chain row, in native order, at most eight entries; unresolved or omitted members get explicit partial coverage. This keeps production detail usable with the supply toggle off. Site filter keys come from exact recipe inputs/outputs; dependency filter keys come from their exact typed recipe vocabulary, and a chain's filter keys are the union of its resolved member keys. No category/name prefix match.

### Error Handling and Logging

Integrity, terminal identity, invalid config, source validation and hard bounds fail the publish without affecting the run. Explicitly absent optional capture stays missing; malformed capture is not treated as disabled. Metadata-only `observer_economy_publish_*` logs at debug/info/warning; never log input event, owner, catalog text or row data.

### Tests, Acceptance, Verification

`uv run --frozen --python 3.12.14 pytest --cov --cov-report=term -q tests/unit/test_observer_economy_publication.py tests/architecture`: generate from existing production/trade scenario builders and durable-capable test journal, assert native aggregates, compound window/coverage behavior and deterministic retries; test lease, commit/event mutation, config mismatch, disabled capture, no output on failure, ambiguous chain and truncated native data. Acceptance: a real completed fixture yields the sidecar through normal experiment composition; no private world import, event/command/codec change or analytics read path enters cognition.

Count adapter calls to prove a single prefix scan. Exercise both verified batch paths with a zero-event tick, a nonzero/missing bootstrap, a bad event hash under intact commit links, a false declared count, a budget overrun, and a changed terminal head. Verify no partial publication for any failure.

## Phase Risks and Mitigations

- Retrospective sources can include later classification evidence: keep the proof boundary visible and keep retrospective rows out of objective layers.
- Sparse receipts cannot prove physical throughput: keep named attribution and units explicit and expose unplaced/unknown counts.

## Phase Completion Checklist

- Tasks 1–3 meet their acceptance criteria, focused tests and architecture checks pass, and `index.md` records verified completion.
