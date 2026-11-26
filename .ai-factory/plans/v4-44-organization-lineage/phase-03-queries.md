# Phase 3: Publication, historical queries, and qualification

Plan: [index.md](index.md)  
Tasks: 5–7  
Depends on: Phase 2 / Tasks 3–4

## Objective

Publish immutable lineage history explicitly and expose bounded historical queries without changing the existing Organizations or Lineage Explorer contracts.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/persistence/organization_filesystem.py` | `FilesystemOrganizationPublisher`, `FilesystemOrganizationReader`, `_atomic_write` | Existing filesystem publication, safe path, byte quota, and digest verification precedent. |
| `src/api/routes/organization.py` | `_authorize`, `_decode_cursor`, `organization_lineage` | Existing researcher capability, purpose-bound paging, and legacy lineage route. |
| `src/api/app.py`, `src/api/dependencies.py`, `src/infrastructure/settings.py` | `_attach_organization_reader`, `get_organization_reader`, `organization_root`, `organization_cursor_key` | Existing deployment and auth configuration. |
| `src/simulation/organization_ports.py` | `OrganizationReadPort`, `OrganizationCursor`, `organization_query_fingerprint` | Neutral port segregation and signed-query binding precedent. |
| `docs/development.md`, `.ai-factory/ARCHITECTURE.md` | Focused feature lanes, versioned extension baseline | Qualification commands and unchanged pins. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/organization_lineage_ports.py`, `src/persistence/organization_lineage_filesystem.py`, `src/experiments/organization_lineage_publication.py` | Create | Separate publication/read ports, immutable filesystem adapter, publication bridge. |
| `src/simulation/organization_lineage_query.py`, `src/api/organization_lineage_schemas.py` | Create | Pure bounded selectors and strict historical responses. |
| `src/api/routes/organization.py`, `src/api/app.py`, `src/api/dependencies.py`, `src/simulation/organization_ports.py` | Modify | New GET routes, sibling reader wiring and new cursor purposes. |
| `tests/unit/test_organization_lineage_store.py`, `tests/unit/test_organization_lineage_api.py`, `tests/architecture/test_organization_lineage_boundaries.py` | Create | Artifact, API, authorization, and boundary regressions. |
| `docs/organization-lineage.md`, `README.md`, `AGENTS.md`, `docs/development.md`, `.ai-factory/DESCRIPTION.md`, `.ai-factory/ARCHITECTURE.md`, `.ai-factory/ROADMAP.md` | Create feature page; update named sections | API/example, test gate, evidence semantics, documented V4-44 landing under M8. |

## Task 5: Publish immutable lineage snapshots

### Intent

Expose completed-run history to research reads with atomicity, retry safety and artifact integrity.

### Implementation Steps

1. Define `OrganizationLineagePublicationPort.publish(snapshot)` and `OrganizationLineageReadPort.load(run_id)` using neutral snapshot types; export an immutable read result with the snapshot and digest. Implement `publish_organization_lineage(capture_result, publisher)` in experiments; require a present validated snapshot from `complete` or `partial` capture, a typed non-failure `SimulationRunnerResult`, and matching run ID and committed tick count. Zero history rows are valid. Recheck `is_failure_stop_reason` at the bridge and reject inconsistent capture status/high-water combinations. Never publish automatically from capture.
2. Implement a filesystem reader and publisher under `<organization_root>/organization-lineage-v1/<sha256(run_id)>/snapshot.json`. The generated lowercase directory component cannot traverse paths. Store one immutable canonical envelope `{schema_version: "organization-lineage-store-v1", snapshot_digest, snapshot}`. Verify exact envelope fields, path/run agreement, schema, canonical bytes and digest. Bound reads to 16 MiB plus 4 KiB envelope allowance before parsing; do not load unbounded files. Preserve owner-private store mode (`0700` new directories / `0600` files) and reject symlink paths beneath the configured resolved trusted root.
3. Write and fsync a unique same-directory temporary file; publish via atomic no-clobber hard link. Fsync the leaf and parent directories up through the configured root before reporting success (including newly created directories). On an existing snapshot compare validated digest: an identical retry must repeat the directory fsyncs before succeeding, while different bytes fail `organization_lineage_publication_conflict`. If durability fails after linking, leave the visible immutable snapshot in place, return a storage error, and make retry safe; never unlink or repair the committed target. Clean only the current call's temp file on normal failure. Readers ignore staging files and see either no publication or a fully written publication.

### Required Interfaces and Contracts

- New sibling namespace and format; `organization-snapshot-v1` through `v3` and the legacy organization store remain byte-identical. Keep analysis outside persistence.
- One immutable publication per run; a partial publication cannot later be replaced under the same run ID. Publisher is explicit so a caller may withhold partial capture.

### Requirement Evidence

- Architecture “Requirements for later changes”; legacy organization store is the compatibility case.

### Error Handling and Logging

- Absent publication returns `None`. Bad digest, corrupt artifact, unsupported schema or unreadable storage fail closed with safe codes. Log counts, bytes and closed reason codes; never include file bodies or paths derived from credentials.

### Tests

- Complete and partial round trips, covered-empty snapshot, forged completed wrapper around a failed run, exact retry, conflicting concurrent writers, interrupted pre-link write, post-link fsync failure followed by identical retry, symlink/oversize/corrupt artifact, and coexistence with a legacy v3 publication.

### Acceptance Criteria

- A query never observes a partially published snapshot. Repeating a successful identical publication never changes its bytes.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_store.py tests/unit/test_organization_codec.py -q` — new and legacy artifacts pass.

## Task 6: Serve authorized as-of organization history

### Intent

Let researchers find lineage nodes, navigate predecessor/successor relationships, and inspect the related four evidence families as of a requested boundary.

### Implementation Steps

1. Wire `get_organization_lineage_reader` in `api.dependencies` and the reader in `api.app._attach_organization_reader` alongside the existing reader when both organization settings are present. Reuse `OrganizationCursorCodec` and add distinct purposes `organization_history_nodes` and `organization_history_node` in `simulation.organization_ports`; use the validated existing publication-ID format derived from the digest, while also binding the full digest. Do not accept legacy-route cursors.
2. Add two synchronous (`def`) FastAPI GET handlers under `/v1/simulations/{run_id}/organizations/historical-lineage` so the bounded filesystem read, strict JSON validation and selection run in FastAPI's worker pool. The base path lists evidenced node IDs in canonical order; `/{node_id}` returns paged history for the identified node. Both take `as_of` (defaults to last covered boundary), `limit` (default 50, max 100), and `cursor`. Node history additionally takes `view=transitions|records|resources|roles|membership_claims|physical_facts` (default `transitions`); transition queries also accept `direction=predecessors|successors` (default `successors`), optional lifecycle `kind` filter, and `depth=1..4` (default 1). Declare transition-only selectors nullable at the HTTP boundary, reject any supplied selector in other views, then normalize omitted defaults before fingerprinting. Each response carries snapshot digest, effective `as_of`, ordered items and `next_cursor`, with overall `ticks_committed`/`last_covered_boundary` explicitly separated as publication metadata. Base coverage is counts by owner coverage status; node coverage describes only its own owner. Reconstruct both by folding coverage deltas only through `as_of`; do not expose a future owner, gap reason, or owner state in an earlier view.
3. Implement pure selectors in `simulation.organization_lineage_query`. Filter by `observed_boundary <= as_of` before building adjacency; traverse `owner_observed`/`evidenced` edges in strict effective tick order (descending upstream, ascending downstream), with no initial tick bound for the root, and visited `(node, effective_tick, remaining_depth)`. Return immediate `declared`/`unresolved` assertions for the root where a bound endpoint matches, without traversing them. Unbound forwards and conflict notices remain snapshot provenance, not node edges. Include dissolve downstream of its subject without expansion. Deduplicate results by row ID, sort `(observed_boundary, id)`, and apply `kind` after traversal. Cap at 4,096 adjacency examinations, returning `organization_lineage_query_budget` without partial results. Evidence views return only the selected node's dated rows; sort claim rows by `(observed_boundary, reference, change, id)` and facts by `(observed_boundary, reference, fact_kind, id)` before paging.
4. Require `SUBJECTIVE_DEBUG` before touching reader/cursor, set `Cache-Control: no-store`, and bind cursors to run, full artifact digest, purpose, node, as-of, filters, and page size using the existing fingerprint codec. Out-of-prefix `as_of` (including a committed tick beyond capture) returns `404 organization_lineage_boundary_unavailable`; unknown node or node first observed after as-of returns `404 organization_lineage_node_missing`. A covered view with no rows is `200` with empty items; retain explicit coverage when an owner is unavailable. Respect the existing API response byte budget.

### Required Interfaces and Contracts

- Both routes are read-only research surfaces with strict response DTOs. No API imports from analysis, no settings keys, no client changes, no default capture or live query.
- `as_of` is a finalized boundary, not an event occurrence tick. Link pointers expose opaque scoped IDs and attributed evidence; dissolve has no successor node. Existing `/organizations/lineage` and Lineage Explorer family contracts remain unchanged.

### Requirement Evidence

- Original request, historical lineage queries; project rules on default-disabled gated subjective inspection.

### Error Handling and Logging

- Use existing API error helpers: `503 organization_lineage_disabled` for missing setup; `404 organization_lineage_publication_missing` for an unpublished run; safe `503` for corrupt/unreadable data; `400` for invalid bounds/filters, query budget or cursor mismatch; `410` for an expired cursor. Use FastAPI validation conventions for invalid input types. Log DEBUG route, row count and closed result status; never log cursor tokens or contents.

### Tests

- Test authorization with a reader spy, explicit/missing settings through `api.app.create_app`, missing/corrupt publication, known-empty history, partial-prefix boundaries, both directions/depths, effective-tick order differing from declaration order, absorption survival, dissolution termination, unqualified edges excluded from walks, and each evidence view. Assert an earlier query omits a later retrospective assertion, later owner coverage/gap and later claims. Check default-normalized and changed filters, wrong-run/purpose/expiry/tampered cursors, traversal/read quotas and v3 legacy behavior. Publish Task 4's nonempty played snapshot through the adapter, build the app with its actual settings and no reader override, and assert both GET routes return an observed node and a delivered transition with the planned timestamps.

### Acceptance Criteria

- An authorized researcher can discover a node and query its predecessor, successor and evidence history without leakage across runs, dates, viewpoints, or cursor semantics.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_api.py tests/unit/test_organization_operations_api.py tests/unit/test_lineage_api.py -q` — route and compatibility checks pass.

## Task 7: Qualify the feature and document the research workflow

### Intent

Provide an executable research example and demonstrate separation from runtime authority and legacy contracts.

### Implementation Steps

1. Add `test_organization_lineage_boundaries.py` using the existing organization politics boundary tests as precedent. Assert no reverse dependencies from world/live cognition into lineage history/capture/read/publish, no raw ledger/event export into analysis, API never imports analysis, and pinned flags, runner/result, metric, command, observer, replay and migration contracts remain unchanged. The speech codec's ordinary cognition and simulation imports are allowed; history outputs may never flow back through it.
2. At the mandatory docs checkpoint route updates through `$aif-docs`: create `docs/organization-lineage.md` with the declaration builder, opt-in run and publish example, both GET queries, scope/token semantics, coverage, partial behavior, the five transition forms, and contrast between continuity and legitimacy. Link from README, AGENTS and development docs; update the dated description, architecture seam and M8 landing when verified. Do not close M8. Exercise the sample using the same public entry points in an end-to-end test.
3. Run focused and broad verification with coverage. Record exact receipts in the plan; label unavailable environment-dependent lanes honestly. No throughput or autonomous emergence claim is required.

### Required Interfaces and Contracts

- Preserve the current V4-43 baseline: latest runner opt-in v63; default runner/result v4/v2; 45 commands, 73 semantics, 275 metrics, 12 V4 flags; Alembic `0017`, `/v1`, `observer-protocol-v1`; existing feature-selected replay and finalization codecs.

### Requirement Evidence

- Original request and architecture “Versioned Extension Contract”; V4-43 qualification and repository verification instructions.

### Error Handling and Logging

- Record failing/unexecuted lanes with command, reason, and observed coverage; do not label them passed. Public examples must keep credentials in headers and omit private record content.

### Tests

- Include end-to-end normal and disabled capture, real played organization fixture, synthetic positives for exact action shape, and negative legitimacy/custody/admission twins.

### Acceptance Criteria

- The documented workflow produces queryable history and passes focused, legacy and architecture gates. Neither query output nor a succession relationship establishes a permission or transfers legitimacy.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_*.py tests/architecture/test_organization_lineage_boundaries.py tests/architecture/test_v4_architecture_invariants.py tests/architecture/test_v4_context_registry.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_alembic_head_pin.py -q` — feature, architecture and legacy gates pass.
- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term` — default suite passes with coverage.
- `uv run --frozen --python 3.12.14 ruff check src tests`, `uv run --frozen --python 3.12.14 mypy src tests`, and `uv run --frozen --python 3.12.14 lint-imports` — static checks pass.

## Phase Risks and Mitigations

- Cross-run or cross-purpose cursor reuse can mix evidence snapshots. Signed binding includes both snapshot and selectors; authorize before doing any artifact work.
- Old organization lineage can look similar to historical lineage. Keep its route, closed enum, store and schemas as-is and distinguish each public contract in docs.

## Phase Completion Checklist

- Tasks 5–7 meet their acceptance criteria; verification and docs checkpoint are recorded.
- Include focused Ruff and mypy on this phase's changed Python paths alongside the broad checks.
- Mark Tasks 5–7 in `index.md` after verification.
