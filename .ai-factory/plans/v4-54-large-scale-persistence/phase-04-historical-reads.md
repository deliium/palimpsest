# Phase 4: Cold history and historical read models

Plan: [index.md](index.md)  
Tasks: 6–7  
Depends on: Tasks 1–2; Task 7 also depends on Task 5 for the shared inspection adapter

## Objective

Reduce retirement churn and repeated work on verified historical reads while retaining original records, coverage, owner attribution and access controls.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `src/simulation/runner.py`, `src/simulation/retired_owners.py` | `_retire_terminal_active_ordinals`, `_freeze_retired_owner`, `_detached_boundary_inputs`, `RetiredOwnerRecord` | Complete frozen records are process-local; retirement currently rebuilds the roster per owner |
| `src/persistence/history_archive_filesystem.py` | `FilesystemHistoryArchiveReader.list_events_keyset`, `_lookup_index`; writer event/snapshot lanes | Existing copy-only objective archive; point and late keyset reads scan earlier descriptors |
| `src/simulation/history_archive.py` | `_copy_segments`, `_copy_index_segments` | Validate types and lanes but do not enforce cross-descriptor sort order or disjoint ranges |
| `src/social/fork_state.py`, `src/analysis/network_metrics.py` | `RelationshipForkState.__post_init__`, `build_signed_trust_digraph` | Full revision history carries owner-local evidence; graph uses latest qualifying revision, not latest head |
| `src/persistence/inspection_sqlalchemy.py` | `load_relationships_page`, `_load_subjective_head_page` | Owner metadata is materialized before a page is cut |
| `src/persistence/organization_lineage_filesystem.py`, `src/simulation/organization_lineage_query.py` | `FilesystemOrganizationLineageReader.load`, `_traverse_transitions` | Canonical organization history is decoded repeatedly; as-of adjacency is rebuilt on history reads |
| `src/persistence/lineage_filesystem.py` | Versioned institution-family and office paging | Existing paged analytical lineage store remains the reference and is separate from organization lineage |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/runner.py`, `src/persistence/history_archive_filesystem.py` | Modify | Cohort retirement swap and range-aware cold archive reads |
| `src/social/fork_state.py`, `src/persistence/inspection_sqlalchemy.py` | Modify | Index validation input and page eligible relationship metadata in SQL |
| `src/analysis/network_metrics.py`, `tests/unit/test_network_metrics.py` | Modify / extend | Trial one-pass graph edge selection and compare against the stable-sort reference |
| `src/persistence/organization_lineage_filesystem.py` | Modify | Fixed-size, digest-keyed decoded publication cache after file validation |
| `tests/unit/test_retired_owners.py`, `tests/unit/test_history_archive.py`, `tests/integration/test_history_archive.py` | Extend | Cohort/fork and cold event paging parity |
| `tests/unit/test_subjective_relationships.py`, `tests/unit/test_organization_lineage_store.py`, `tests/unit/test_organization_lineage_api.py` | Extend | History, permissions and version/cursor behavior |
| `tests/integration/test_v4_relationship_inspection_paging.py` | Create | Exact SQL/reference metadata parity by cursor and scope |

## Task 6: Optimize dead-owner retirement and cold reads

### Intent

Bound repeated roster allocation during large death cohorts and reduce late historical lookup work on verified immutable copies.

### Implementation Steps

1. Keep retirement opt-in and the existing finalized/dead/fork-capable criteria. Trial building a single replacement roster per cohort: prepare each owner’s record and replacement in ordinal order without mutating live state across awaited exports; retain unsupported owners and existing counters. Apply prepared replacements with `freeze_terminal` at the same finalized boundary, with no await between swapping a runtime and committing matching roster entries. Publish the tuple once; if a later freeze fails, keep already paired successful replacements coherent and leave failed owners resident. Do not compact/reuse ordinals. Capture full frozen bytes and process RSS as separate measures.
2. Trial binary search only after validating, once per pinned manifest, that each relevant descriptor sequence has complete bounds, valid first/last pairs, and strictly increasing non-overlapping adjacent ranges. Use `(tick, sequence)` for event segments and string keys for event/snapshot indexes. Store only the eligibility flags alongside the existing pinned manifest; keep a sequence on the unchanged linear path when its ranges do not establish the invariant. For an eligible index, bisect descriptor `last_key` in `_lookup_index`, check `first_key`, then use the existing verified decoder. For eligible event segments, bisect to the first last occurrence greater than the exclusive cursor and break after the inclusive `to_tick`. Do not build full key lists per lookup. Preserve physical segment digest checks, actor-or-target filtering, pinning and the full `verify_storage` pass. Include first-open descriptor validation cost in cold measurements; report warmed late reads and point lookup separately.
3. Retain SQL originals, archive originals, and all frozen subjective evidence. Keep the archive explicit, objective and copy-only; no cold subjective restart or automatic API failover. Report archive export/verification peak allocation separately; do not combine publication-format changes with this optimization.

### Required Interfaces and Contracts

- Existing retention policy and owner checkpoint/fork exports; existing archive reader, validated canonical archive manifests and segment/index digests. Point reads and keyset pages return the same results, in the same order.

### Error Handling and Logging

Preserve unsupported/dead-owner handling and corruption rejection. Record cohort size, frozen/unsupported counts and bounded archive pages/bytes, never frozen state or subjective data.

### Tests

Exercise multiple owners retiring at once, unsupported and failed export/freeze, cancellation during preparation, fork equivalence and historical capture parity. Test archived dead actor and target, equal-tick segment boundary, first/last/missing keys, eventless ranges, existing pinned archive restart, and tampered selected segment/index files. Compare the exact legacy read result or error for digest-valid manifests whose descriptors are disordered, overlapping or missing sequence endpoints; assert they never enter binary search. Include an actual export from disposable PostgreSQL, then compare journal and archive history across a death boundary.

### Acceptance Criteria

Frozen owner identity/fork/evidence is unchanged, cold results match the original prefix, and retained changes improve either cohort churn or late lookup under the gate. No history is removed.

### Verification

`uv run pytest tests/unit/test_retired_owners.py tests/unit/test_history_archive.py` and `uv run pytest -m integration tests/integration/test_history_archive.py tests/integration/test_generational_history.py`.

## Task 7: Optimize social graphs and institutional history

### Intent

Reduce revision and publication work while keeping exact social graph and as-of institutional results.

### Implementation Steps

1. Trial indexing `RelationshipForkState.__post_init__` input revisions by profile identity in one pass; preserve existing validation, duplicate/error behavior, evidence order and original revision tuples. In `load_relationships_page`, trial the unpinned owner/run metadata page by `(created_tick, relationship_id)` with `limit + 1`, using Task 5's separate SQL ordering and cursor comparison contracts. Limit this new path to relationship metadata; leave semantic-belief callers and manifest-pinned high-water handling on existing logic.
2. Profile detached `_relationship_rows` and `build_signed_trust_digraph` separately. Trial removing the full revision sort in `build_signed_trust_digraph`: still collect nodes from every row; apply the same active/trust/confidence filters before comparing each qualifying row's `(logical_tick, ordinal)` with the current winner for its directed pair. Replace on greater or equal keys (the existing stable sort lets the later input row win an exact tie). Preserve sorted node/edge insertion, dead-node handling and all detached revision evidence. Compare against a test-only copy of the current stable-sort selection; compare shuffled inputs to their own reference result when exact ties exist.
3. In `FilesystemOrganizationLineageReader.load`, trial a per-reader LRU of decoded, immutable read results keyed by `(run_id, SHA256(full envelope bytes))`. Cap at 2 entries and twice the existing single read byte cap in retained source bytes; record actual RSS and evict oldest entries synchronously. On every request, still check path/size and read/hash the physical file; only skip decode for byte-identical, previously validated copies. Do not cache missing/invalid files, partial reads, or positive auth decisions. Existing enabled/disabled, empty, unavailable, and corruption states, publication digest, coverage, HMAC cursor and as-of traversal budgets remain untouched. Measure decode savings and confirm the existing paged institution/office lineage surfaces and organization histories remain independent.
4. Qualify social validation, graph construction, unpinned SQL and institution reads as separate trials. Leave archive/snapshot/result schemas and organization/institution publication bytes unchanged; if cache residency fails the combined budget, remove the cache and retain the measured diagnosis.

### Required Interfaces and Contracts

- No new operator knobs, role semantics, publication format, registry, graph authority, or network consensus value. Institutional and organization lineage remain detached; authorization and published high-water still govern reads even on cache hits.

### Error Handling and Logging

Keep closed missing/unavailable/corrupt distinctions and never serve stale data on read failure. Record revision rows, decoded bytes, safe cache counters and pages; no labels, claim content or graph payloads in operational logs.

### Tests

Check asymmetric/isolated/dead graph parity, latest nonqualifying revision, stable exact ties in both input orders, permutation stability on distinct keys, fork validation and invalid records. Run equal-tick IDs, non-C ordering, pinned append-after-boundary and multi-owner SQL cases; demonstrate unchanged semantic-belief pages. Use the existing organization-lineage fixture for cold/warm, changed/tampered/missing file after cache warmup, eviction and as-of traversal/cursor parity, and existing institution lineage/office tests for coexistence.

### Acceptance Criteria

Qualified paths reduce measured work with identical validated evidence and research-visible pages and without increasing authority, residency beyond configured bounds, or information exposure.

### Verification

`uv run pytest tests/unit/test_subjective_relationships.py tests/unit/test_network_metrics.py tests/unit/test_institution_lineage.py tests/unit/test_lineage_api.py tests/unit/test_organization_lineage_store.py tests/unit/test_organization_lineage_api.py tests/unit/test_organization_lineage_history.py` and `uv run pytest -m integration tests/integration/test_v4_relationship_inspection_paging.py`.

## Phase Risks and Mitigations

- A cache can mask corruption; verify physical bytes on every request and reuse decoded results only for an exact match.
- A cohort change can release live services before complete evidence exists; prepare first and replace paired runtime and roster state without intervening awaits.

## Phase Completion Checklist

- Verify cold, social and institution outputs against pre-change and legacy fixtures.
- Record qualifying and rejected trial evidence before updating Tasks 6–7 in `index.md`.
