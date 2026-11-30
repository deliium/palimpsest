# Phase 1: Versioned contract and discovery

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Define an opt-in extension of the served `observer-protocol-v1` with independently addressable, strictly typed representations and explicit historical coverage.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/observer/capabilities.py` | `ObserverCapability`, `ObserverCapabilityManifest`, `RESERVED_OBSERVER_PROTOCOL_VERSION` | Capability discovery can be additive; `observer-protocol-v2` is still reserved. |
| `src/api/presentation_static.py` | `version_payload` | `/version` already exposes closed, additive metadata and preserves baked-client mismatch behavior. |
| `src/api/observer_schemas.py` | `ObserverFrameOut`, `ObserverManifestOut`, `ObserverPlaybackCursorOut` | Existing strict models and v1 playback wire shapes are compatibility baselines. |
| `src/api/civilization_schemas.py` | `CivilizationRequestedCursorOut`, `CivilizationOverlayOut` | Separate scope/coverage patterns exist; V4 representation types must not widen these models. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/observer/v4_representations.py` | Create | Closed version, family/channel registry and coverage vocabulary; no adapter dependencies. |
| `src/api/observer_v4_schemas.py` | Create | Strict envelope, cursor, restricted family payloads and response union. |
| `src/observer/capabilities.py`, `src/api/presentation_static.py` | Modify | Add extension discovery while preserving base identifiers and existing capabilities. |
| `tests/unit/test_observer_v4_contract.py` | Create | Contract, coverage, discovery and compatibility tests. |

## Task 1: Define closed representation and cursor contracts

### Implementation Steps

1. Declare `observer-v4-representations-v1` in `observer.v4_representations`. Define the exact family slugs and allowed family/channel pairs listed in phases 2–3. Preserve the uppercase values `OBJECTIVE`, `SUBJECTIVE`, `ANALYTICAL` on the wire. Each pair maps to one schema and one trust policy.
2. In `api.observer_v4_schemas`, define strict frozen-output models with `extra="forbid"` at every nesting level. Implement a Pydantic response union with a distinct literal `(channel, family)` pair per variant; producer and parser must reject a row shape that belongs to a different variant. Define the row-key/field allowlists with phases 2–3; never use arbitrary field bags or serialize a source model wholesale.
3. Use exact envelope fields `schema_version`, `run_id`, `family`, `channel`, `requested_cursor`, `resolved_cursor`, `coverage`, `revision`, `publication_id`, `rows`, `next_after_key`. Cursors have `tick` and nullable `through_sequence`; a full boundary has `through_sequence:null`, a partial event prefix has the exact requested pair. `requested_cursor` is null only for omitted tick (head). A last-event request retains its requested pair and normalizes `resolved_cursor` to the next tick with null sequence. Use the proved commit boundary, never a guessed tick or wall time. Commit hashes and source event metadata are internal only.
4. Define coverage fields `status`, `reason`, `basis`, `completeness`, `evidence_from_tick`, `evidence_through_tick`. `status` is `available`, `disabled`, `not_captured`, or `outside_coverage`; `basis` is `objective_fold`, `retained_publication`, or null; `completeness` is `complete`, `partial`, or null. Evidence ticks are full-boundary anchors, inclusive; an exact full-boundary projection has equal endpoints, event-prefix coverage has both null and uses its resolved cursor. Retained rows may describe windows without certifying other seek positions. Map `feature_disabled` and `source_unconfigured` to `disabled`, `source_missing` to `not_captured`, and `boundary_not_retained` and `unprovable_as_of` to `outside_coverage`. Unavailable responses have no rows, revision, continuation or evidence bounds. A partial empty page is not known-empty; only complete available coverage can attest absence.
5. Specify GET input: optional nonnegative `tick`, optional nonnegative `through_sequence` requiring tick, decimal `limit` default `min(50, api_max_page_size)` bounded 1–100 and by `api_max_page_size`, optional `revision` (64 lowercase hex, requiring explicit tick), optional bounded `after_key` (requires revision), and optional `publication_id` (per-store validated token, only for trade, supply, science and macro-society). Reject duplicates, unknowns, malformed or unsupported selectors without reflecting raw values; reject overflow before passing numbers to storage. Populate `publication_id` only on available pages from the four corresponding multi-publication sources, and require it when continuing those pages. Compute revision as SHA256 of canonical JSON with schema, run, family, channel, normalized boundary, source fingerprint and coverage. Objective fingerprint hashes only the complete allowlisted projection; artifact fingerprint comes from verified canonical bytes. A caller-provided `after_key` is a position, not an authorization token; require membership in the selected projection and return only lexically later rows. If an explicit revision cannot be reproduced because the publication disappeared, became unavailable, or changed, return 409 `observer_v4_revision_mismatch`; corruption still returns 503. Continue a head request using the normalized full boundary and returned revision, never head again.
6. Cap keys at 256 ASCII characters. Keep bounded validated single source IDs; encode composite or longer keys as SHA256 hex of their typed canonical source tuple. Treat duplicate projected keys as corruption. Return up to 100 rows and 256 KiB of UTF-8 JSON, measuring and sending the same canonical bytes, including all envelope fields and any continuation. Validate the closed response variant before serialization. Return a short page with `next_after_key` when the byte limit is reached, or 503 `observer_v4_read_budget` if a single valid row cannot fit. Emit no continuation on a final or unavailable page.

### Error Handling and Logging

Contract failures expose closed codes only. Use route-level diagnostics from Task 6; schema/model tests must verify malformed data cannot cause a response with leaked validation inputs.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_contract.py -q` must cover valid pairs, invalid pairs, extra/nested keys, bounded fields, unavailable vs empty, objective vs retained coverage, partial vs complete event cursor, cross-scope revision mismatch, deterministic continuation, and byte-bound edge cases. Two deterministic source twins give the same ordered page and revision.

## Task 2: Advertise the extension without renegotiating v1

### Implementation Steps

1. Define the extension capability and metadata builder in `observer.capabilities`, without changing active capabilities or `/version` yet. Unit-test the builder and the unchanged baseline. Task 6 activates `v4_representations` and `observer_representation_protocols: ["observer-v4-representations-v1"]` in `presentation_static.version_payload` in the same change that registers the route.
2. Keep `protocol_version`, `supported_observer_protocols`, reserved capabilities, layout schema ID and the legacy stream subprotocol unchanged. Discovery advertises implementation support only, never a run, debug enablement or credentials. Do not change v1 manifest/frame/event schemas or bake the extension into the required client protocol constant.

### Error Handling and Logging

Preserve existing `/version` mismatch diagnostics. No feature state or credentials enter discovery or logs.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_contract.py tests/unit/test_observer_capability_manifest.py tests/unit/test_presentation_static.py tests/unit/test_observer_export_pins.py -q` must show a metadata-only builder and byte/key parity for legacy observer fixtures. Test that `/version` still omits the extension at this checkpoint; Task 6 separately tests the advertised route end to end.

## Phase Risks and Mitigations

- A shared loose schema can relabel evidence. Use pair-specific variants, independent source adapters, and variant-crossing rejection tests.
- A moving head can produce mixed pages. Make every continuation explicit about its boundary and revision.

## Phase Completion Checklist

- Tasks meet acceptance criteria, with activation checked again in Task 6.
- Record verified completion only in `index.md`.
