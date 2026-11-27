# Phase 3: Snapshot and publication

Plan: [index.md](index.md)
Tasks: 5–6
Depends on: Phase 2

## Objective

Make analytical histories reproducibly publishable and independently readable, with explicit revision selection and no application writes from the read API.

## Current-Code Evidence

| Path | Symbols / seams | Why it matters |
|---|---|---|
| `src/simulation/organization_lineage_ports.py`, `src/simulation/organization_lineage_codec.py` | Separate ports, canonical codec and digest | Existing detached DTO and versioning conventions. |
| `src/experiments/organization_lineage_publication.py` | Explicit post-completion publication; run/coverage validation | Composition precedent without automatic runtime writes. |
| `src/persistence/organization_lineage_filesystem.py` | Reader factory, hashed run path, validated bounded envelope, no-clobber publication | Atomic commit and retry precedent. |
| `tests/unit/test_organization_lineage_store.py` | Conflict, concurrent writer and interruption cases | Reuse fault-injection patterns. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/civilization_analytics_models.py`, `src/simulation/civilization_analytics_codec.py`, `src/simulation/civilization_analytics_ports.py` | Create | Canonical neutral snapshot types, validation, and separate read/write ports. |
| `src/experiments/civilization_analytics_publication.py` | Create | Explicit conversion from completed harvest to snapshot and optional publish call. |
| `src/persistence/civilization_analytics_filesystem.py` | Create | Bounded immutable revision store and independent reader/publisher factories. |
| `tests/unit/test_civilization_analytics_snapshot.py`, `tests/unit/test_civilization_analytics_store.py` | Create | Artifact, privacy, atomicity and fault tests. |

## Task 5: Define canonical snapshot and detached publication bridge

### Intent

Publish reproducible, reviewable histories with a stable schema, verifiable evidence references, and no private payloads.

### Implementation Steps

1. Define frozen `CivilizationAnalyticsSnapshot` with exact version `civilization-analytics-snapshot-v1`: run ID, study ID, policy ID, immutable terminal committed tick, declared region scope, source manifest, window coverage rows, candidate-window rows with regional panels, and transition rows. Add `CivilizationAnalyticsSnapshotRef(run_id, digest)`. Store scoped, typed, bounded source references and counts; do not serialize internal member/owner sets, belief bodies, memory, text, credentials, or generic arbitrary metadata maps. Reject dangling endpoints, out-of-range times, cross-run source references and duplicate row keys.
2. Add exact-key codecs with deterministic JSON bytes (UTF-8, sorted keys, compact separators, `allow_nan=False`; reject duplicate JSON keys, unknown/missing fields, unknown versions and typed range violations; re-encode for strict canonical validation). Digest is SHA-256 of canonical snapshot bytes as 64 lowercase hex characters. Apply source/window/row and byte limits before unbounded allocations; enforce Phase 1 budgets and an 8 MiB canonical byte ceiling. Reject overflow with `civilization_analytics_limit_exceeded`; never silently truncate.
3. In `src/experiments/civilization_analytics_publication.py`, provide `build_civilization_analytics_snapshot(completed_harvest)` and synchronous `publish_civilization_analytics(completed_harvest, publisher)`; both require the same verified completed-run harvest from Phase 1. Consume Task 2's sealed alignment result, then run `detect_window` for each slot → `build_civilization_history` → map to neutral DTOs → canonical validation. Publish only on explicit invocation. An incomplete scientific run is not publishable; a successfully completed run with incomplete lanes may publish coverage-only windows. There is no dependency from simulation DTOs on analysis or concrete adapters.
4. Define synchronous `CivilizationAnalyticsReader.load(ref) -> CivilizationAnalyticsSnapshot | None` and `CivilizationAnalyticsPublisher.publish(snapshot) -> CivilizationAnalyticsSnapshotRef`, as the existing organization lineage filesystem ports do. Keep the explicit publish bridge synchronous; async callers can offload it. Serve through synchronous FastAPI handlers so file reads and validation do not block the event loop. Share only models and versioned codec; never pass a publisher into the API.

### Required Interfaces and Contracts

- `source_manifest` tracks each lane's pinned source kind, producer/policy version, covered occurrence ranges, and canonical normalized lane digest; unavailable lanes have an explicit reason and no fabricated digest. The bounded witness index stores only closed lane/carrier kind, exact window bounds and safe region selectors under an opaque witness ID. Mint IDs from a domain-separated canonical encoding of run, study, region scope, window and typed internal native receipt key, without hashing message/belief content. Validate correct lane and window for every ref, including each side of a transition. The candidate's three-lane proof points to privacy-safe summary rows resolvable in the same revision. Publish neither raw IDs nor internal preimages.
- Any different canonical snapshot content yields a different digest. There is no `latest` pointer, backward rewrite, auto-publish, or cross-run query.

### Requirement Evidence

The detached publication contract follows `.ai-factory/ARCHITECTURE.md` under **Requirements for later changes** and implements the exact original-request analytical/engine boundary; lifecycle and regional rows preserve Phase 2 qualifiers.

### Error Handling and Logging

Use typed stable errors (`civilization_analytics_invalid_snapshot`, `civilization_analytics_incompatible_source`, `civilization_analytics_limit_exceeded`). The bridge emits DEBUG bounded stage/lane counts and INFO completion outcome and digest, with WARN reason codes for rejected publication, without payloads, owner identifiers or absolute filesystem paths.

### Tests

Byte-equal twins; fixture mutations for wrong schema/version, foreign run, noncanonical bytes, wrong digest, duplicate/oversized/invalid numeric input and dangling edges; legitimate complete-empty and incomplete coverage rows; failed-run publish denial and explicit mock publisher call; recursively inspect encoded keys and values for internal IDs/payloads.

### Acceptance Criteria

A researcher can build a detached snapshot from valid completed inputs, verify its digest and retained provenance, and explicitly publish through a neutral port.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_analytics_snapshot.py -q` — deterministic round-trip, strict rejection and privacy cases pass.

## Task 6: Store immutable analytical revisions

### Intent

Persist independent revisions for one run without a mutable latest pointer or changes to scientific history.

### Implementation Steps

1. Implement read-only and publication factories in `src/persistence/civilization_analytics_filesystem.py`; namespace under `civilization-analytics-store-v1/<sha256(run_id)>/<digest>.json`. Prevent symlink traversal for namespace, run directory, lock and document; validate selector shapes before filesystem access. Readers do not create directories or repair files.
2. Bound successful publications to 16 revisions per run, each at most 8 MiB. Serialize quota checking and commit for a single run with a POSIX advisory exclusive lock on a stable regular lock file (held by an open descriptor, released by the kernel on failure or exit; never delete the lock to break contention). Scan directory entries incrementally, stopping at either 17 matching digests or 128 examined entries; return a typed quota or scan-budget error rather than accepting an unverified count. Process an identical retry before scanning; reject a nonregular digest entry. Use directory-relative no-follow operations and `fstat` regular-file checks for the final opened files; a string `is_symlink()` preflight alone is insufficient. Document the Linux deployment assumption.
3. Write a same-directory exclusive temp file, verify length/digest, flush and fsync it, use no-clobber link as the commit point, then fsync the directory; clean up the writer's temp in `finally`. A retry after an ambiguous success verifies exact bytes and fsyncs the directory before returning the same ref. A failed operation cannot replace previously committed content. Readers cap reads, validate canonical bytes, run ref and digest, and distinguish missing from unreadable/corrupt.
4. Translate only typed store errors at composition boundaries. Publication never runs from API startup, GET requests, engine hooks or capture-disabled runs.

### Required Interfaces and Contracts

- Separate factory functions `create_civilization_analytics_reader(root)` and `create_civilization_analytics_publisher(root)` return objects exposing only the appropriate port. The store cannot create a simulation run or alter any upstream artifact.
- Publication selector is explicit and stable across retries. Previously published revisions remain pageable after a new valid revision is published.

### Requirement Evidence

Matches the immutable detached artifact contract in `.ai-factory/ARCHITECTURE.md` and the exact original-request boundary. Frozen revisions preserve reproducibility of analytical transitions even when a study is rerun.

### Error Handling and Logging

Return `None` only for an absent revision; surface corruption and storage failure as typed service-unavailable errors. Log DEBUG safe status/size/revision counts at outer boundary and WARN safe error code on failure; never log filesystem paths or snapshot payloads.

### Tests

`tmp_path` cases: independent revisions, exact same-ref retries even at quota, two simultaneous writers at quota, oversized and symlink inputs, a nonregular digest entry, junk-entry scan-budget exhaustion, missing and corrupt documents, interruption before link and after link before directory fsync, and an unchanged earlier revision after later publication. Verify read-only factory never creates missing directories.

### Acceptance Criteria

Revisions are bounded, immutable, atomically visible, and safely retryable. Historical reads always identify the precise artifact being read.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_civilization_analytics_snapshot.py tests/unit/test_civilization_analytics_store.py -q` — concurrency, fault and digest assertions pass without a database.

## Phase Risks and Mitigations

- **Publication could leak private evidence.** Map source fields explicitly, use opaque receipt refs and validate the output shape before publication.
- **A failed publish may have committed before a process exits.** Treat the digest path as the only commit point and provide exact-byte idempotent retry.

## Phase Completion Checklist

- Both tasks meet their acceptance criteria and verification passes.
- Update verified Tasks 5–6 in `index.md`.
