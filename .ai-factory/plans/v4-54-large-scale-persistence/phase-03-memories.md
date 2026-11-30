# Phase 3: Owner-scoped memory storage

Plan: [index.md](index.md)  
Tasks: 5  
Depends on: Tasks 1–2

## Objective

Bound SQL hydration overhead and accelerate eligible memory inspection without changing the memories cognition retrieves.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `src/persistence/memory_sqlalchemy.py` | `SqlAlchemyMemoryService._load_filtered_traces`, `_assemble_traces` | Applies owner/run and shortlist limits in SQL; expands candidate IDs across multiple side-table queries |
| `src/persistence/inspection_sqlalchemy.py` | `_load_memory_id_page` | Materializes and sorts owner metadata before applying the cursor; pinned pages require special high-water handling |
| `alembic/versions/0017_memory_embedding_hnsw.py` | Existing migration | No ANN index for the untyped vector column despite its name; current path still uses exact SQL distance shortlist and existing rerank |
| `docs/v4-population-scale.md` | Detached 128-trace probe | 3.2/28.5 ms warm p95 in memory/pgvector with matched ordered scores; not a full-run capacity result |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/persistence/memory_sqlalchemy.py` | Modify | Compact candidate-ID binds for existing hydration queries |
| `src/persistence/inspection_sqlalchemy.py` | Modify | Push unpinned memory keyset ordering, cursor, projection and limit into SQL |
| `tests/integration/test_episodic_memory_pgvector.py`, `tests/integration/test_memory_concurrency.py` | Extend or run | Real SQL ordered-hit and transaction parity |
| `tests/integration/test_v4_memory_inspection_paging.py` | Create | Compare real memory inspection pages before/after at pinned and live boundaries |

## Task 5: Optimize exact memory hydration and inspection

### Intent

Keep retrieval, reconsolidation and owner scope unchanged while eliminating per-ID bind expansion and unneeded inspection row hydration.

### Implementation Steps

1. Measure shortlist SQL, dependent row queries and Python ranking separately on sparse and dense per-owner data (including over the default candidate cap), with and without embeddings. Keep existing candidate order, caps, filters, malformed-dimension behavior, and final scoring. In `_assemble_traces`, trial a single typed PostgreSQL array bind per side-table ID predicate (`memory_id = ANY(...)`) matched to the column type, keeping existing owner/run predicates, per-memory ordinal ordering and candidate output order. Keep the empty-candidate fast exit. Do not issue side queries concurrently or cross owner scopes to populate a batch.
2. In `_load_memory_id_page`, trial an unpinned SQL keyset path after run/owner validation. Keep all source kinds and forgotten rows, as the existing unpinned metadata path does. Select `created_tick` and `memory_id`, use `limit + 1`, and build continuation from the last emitted row only when an extra row exists. Preserve the existing PostgreSQL `ORDER BY created_tick, memory_id` (column collation), but use explicit C collation for the ID comparison in the cursor predicate to match the existing Python comparison. Do not also change the sort collation: locale-sensitive ordering is already observable. Compare per-page counts and cursors against the prior adapter on default and available non-C locales; if equivalence cannot be established for a deployment collation, use the original path. Preserve pinned memory handling, including the direct-then-communicated clamped sequence and its current continuation behavior. No pushdown of the limit ahead of that logic.
3. Promote each trial on its own primary measure (SQL hydration p95/bytes or inspection rows plus p95). Leave existing mutable head and append-only memory revision paths, paging response codes, `snapshot()` cap, and runtime recall algorithm unchanged. Do not add ANN, new embeddings, changes to the shortlist cap/order, or archive subjective state via ordinary retrieval.

### Required Interfaces and Contracts

- Both in-memory and PostgreSQL implementations retain current interfaces. Include no-embedding and embedded queries, ordinary and forgotten traces, high-water and unpinned inspection, and multi-owner/run isolation in parity evidence.
- Stable trace IDs, revisions, ordered scores, reconsolidation and provenance remain identical on qualifying comparisons; no new migration or dependency.

### Error Handling and Logging

Preserve current validation, rollback, and repository error mappings. Log candidate/result counts, bounded query spans and safe path codes; never log SQL params, embeddings or memory content.

### Tests

Use real pgvector fixtures for equal-score cases, heterogeneous existing dimensions, empty and large shortlists, all side-table relations, soft-forgotten and mixed-source rows, pinned high-water with later inserts, equal-tick IDs across pages, and owner/run collisions. Exercise cursor comparisons with IDs whose locale order differs from code-point order and compare counts/continuations against the unchanged reference. Reuse concurrency tests for append/retry atomicity.

### Acceptance Criteria

Retained paths return exactly the same traces, ordered scores and inspection page metadata, with SQL/read costs measured separately and qualifying under Task 2.

### Verification

`uv run pytest -m integration tests/integration/test_episodic_memory_pgvector.py tests/integration/test_memory_concurrency.py tests/integration/test_v4_memory_inspection_paging.py` on disposable PostgreSQL.

## Phase Risks and Mitigations

- Shape-equivalent SQL can change ties, collations or optimizer plans; compare actual candidate and output order under real PostgreSQL and reject the trial on any difference.
- A cursor applied before high-water clamping changes pinned membership; keep that path intact.

## Phase Completion Checklist

- Pgvector parity and candidate receipts recorded.
- Mark Task 5 in `index.md` after verification.
