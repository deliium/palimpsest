# Phase 1: Research-mode contract and science evidence

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Expose a bounded, capability-gated sidecar for one historical boundary. Deliver four retained science lanes and wire up ordinary experiment occurrences as the fifth science lane.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `docs/observer.md` | V4 representations (V4-55); diplomacy and conflict (V4-58) | Existing sidecar auth, exact publication, digest-pinned continuation and discovery patterns |
| `docs/scientific-hypotheses.md`, `docs/scientific-models.md` | Retained snapshots and route semantics | Owner-local claims and versions; detached distribution evidence |
| `docs/scientific-replication.md`, `docs/science-diffusion.md`, `docs/competing-theories.md` | Published provenance and coverage | Keep study location, transmission, support and opposition distinct |
| `src/api/observer_v4_service.py`, `src/api/observer_v4_retained.py` | `ObserverV4ReadService._retained`, `project_retained`, `_science` | Existing retained read and data-minimized model projector |
| `src/experiments/observer_v4_anchor_publication.py`, `src/simulation/observer_evidence_anchor.py` | `verify_completed_run`, `publish_completed_run_scientific_models`, `ObserverEvidenceAnchor` | Native publication can be joined to an exact completed journal boundary |
| `src/api/routes/observer.py`, `src/api/observer_service.py`, `src/world/events.py` | `list_observer_events`, `ObserverReadService.events`, `build_occurrence_context` | The ordinary event origin is exact; the current bounded event branch rejects `event_type` |
| `src/simulation/scientific_models_codec.py`, `src/simulation/science_diffusion_codec.py`, `src/simulation/competing_theories_codec.py` | `scientific_models_snapshot_digest`, `science_diffusion_digest`, `competing_theories_digest` | Existing canonical digests for checking native artifacts against anchors |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/observer_research_modes.py` | Create | Closed wire-independent detached contracts, limits and row validation |
| `src/api/routes/observer_research_modes.py`, `src/api/observer_research_modes.py` | Create | GET route and source dispatch, gating and bounded page construction |
| `src/api/observer_research_science.py` | Create | Adapt existing retained science readers and verify optional map placement |
| `src/api/app.py`, `src/api/routes/__init__.py`, `src/api/presentation_static.py` | Modify | Register route; reuse attached readers and the observer replay/service assembly; advertise extension |
| `src/simulation/observer_evidence_anchor.py`, `src/experiments/observer_v4_anchor_publication.py` | Modify | Add explicit boundary-indexed anchor publication/read for the three additional retained science sources |
| `src/api/routes/observer.py`, `src/api/observer_service.py`, `tests/unit/test_observer_api.py` | Modify | Allow exact experiment domain filter in bounded reads and verify selector, placement, and paging |
| `tests/unit/test_presentation_static.py` | Modify | Pin the additive discovery contract alongside existing fields and capabilities |
| `tests/unit/test_observer_research_modes.py` | Create | Contract, auth, exact-boundary, cursor and science projection tests |

## Task 1: Define the bounded research sidecar

### Intent
Use one discoverable read surface with authorization determined by the selected family before source resolution.

### Implementation Steps
1. Register `GET /v1/simulations/{run_id}/observer/research-modes`. Add `research_modes` to `/version.observer_capabilities` and `observer_research_modes_protocol: "observer-research-modes-v1"` using `version_payload`. Discovery advertises protocol support, never whether a run contains evidence or a caller can access it.
2. Validate query shape: required `family` and nonnegative `boundary`; optional `window_start` only on history families, default `max(0, boundary - 32)` with a maximum span of 32 ticks; optional `limit` from 1 to `min(25, api_max_page_size)`, default that maximum; paired `revision` and `after_key` on continuation only. Use the V4 representations integer limit and duplicate/unknown-key validation. Reject future boundaries and oversized/inverted ranges. History uses receipts in `[window_start, boundary)`; `boundary=0` with start 0 is valid and empty. No implicit latest or nearest boundary.
3. Assign one existing capability per family: `OBJECTIVE_INSPECTION` for ecology; enabled `SUBJECTIVE_DEBUG` for retained science and epidemic. Call `require_http_capability` before looking at a run, replay, file or continuation. No inspection fallback on restricted families; a Godot researcher still needs its ordinary inspection session for the accepted base frame.
4. Return `{schema, family, run_id, boundary, window_start, evidence_class, availability, revision, rows, next_after_key}` (nullable window/continuation). Evidence classes are `objective`, `subjective_evidence`, `analytical`, and `restricted_objective`. Row variants have `row_id`, a family-specific closed field set, nullable `location_id` where allowed, and receipt tick only for event-backed rows. Validate identifiers and enums, integers, finite numeric values, and exact keys on both sides.
5. Mirror V4 representation keyset pagination without additional secrets: stable total order, opaque `after_key` that must match an existing row in the exact scope, and a revision over run, family, boundary/window, limit and the authorized projection. Bind retained revisions to the publication digest; never disclose raw journal hashes or use them as an objective ecology revision input. A mismatched revision is a conflict and clears the lane. Bound each encoded response to 256 KiB including envelope. Bound queries to the exact boundary, retained artifact, or 32 receipt ticks. Four displayed pages per family and no automatic draining on each seek.
6. Register the new router before static mounts and compose the service where `app.py` attaches the V4 observer readers, after native readers are configured. Read no family source in dependency construction. Update the exact `/version` keys and capability list in `test_presentation_static.py` against actual current fields, including `observer_economy_protocol` and its existing capability token; retain exact equality and the old pins in that test.

### Required Interfaces and Contracts
- Snapshot families: `science_hypotheses`, `science_models`, `science_diffusion`, `science_theories`, `epidemic_infections`. History families: `epidemic_symptoms`, `epidemic_spread`, `ecology_changes`, `ecology_disasters`. Experiment occurrences and stock levels reuse existing separate GETs (Tasks 2 and 4).
- `availability`: `available` (an exhausted, verified empty lane means none in scope), `partial` (source explicitly reports gaps/exclusions), `disabled` (feature or configured reader is off), `not_captured` (source proves no native capture at the requested key), `boundary_unavailable` (source cannot prove this boundary). No rows or continuation on the last three states. An unconsumed continuation means the display covers only loaded rows. Keep a scope-stable revision for data pages.
- Reuse status/error conventions of V4 sidecars for 400 malformed selector/key, 401/403 denied, 404 missing run, 409 stale revision/replay integrity conflict, and bounded read pressure. A per-read verification budget failure returns 503 `observer_research_budget_exceeded` without rows, continuation, or counts. Use `Cache-Control: no-store`, including restricted error responses.

### Requirement Evidence
- `.ai-factory/ARCHITECTURE.md` — Layer/Module Communication and Versioned Extension Contract; `docs/observer.md` — V4 representations auth/pagination; Original Request — modes and history.

### Error Handling and Logging
- Use existing admission/read pressure limits rather than an unbounded worker. DEBUG: family, accepted boundary/window, availability code and timing. WARN for detected integrity or unsupported data shape, using only safe reason codes; never log cursor text, IDs of hidden bodies, restricted counts or row payloads.

### Tests
- New unit module: table-test all gates, future and zero boundary, unknown/duplicate selectors, event range endpoints, continuation scope/revision changes, response cap and deterministic ordering. Spy on adapters to prove no read on denied calls. Assert `/version` remains additive and reports no run data.

### Acceptance Criteria
- Every supported family has an explicit gate and type contract; unauthorized callers cannot distinguish missing and populated evidence; historical requests never silently resolve another boundary.

### Verification
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_research_modes.py tests/unit/test_presentation_static.py -q`; expect all contract tests to pass.

## Task 2: Project retained science lanes

### Intent
Show hypothesis/model distribution, recorded experiment sites, knowledge diffusion and competing-theory support with visible publication provenance.

### Implementation Steps
1. For models, read canonical `spub-{boundary:010d}` via the attached `scientific_models_reader.read_snapshot`. Reuse `scientific_models_snapshot_digest` for both the reader and `publish_completed_run_scientific_models`; test byte-for-byte parity with existing model anchors. Read the existing anchor by digest, verify publication, run, exact boundary and predecessor against `ObserverReadService.resolve_v4_history(..., through_sequence=None, family=None)` and its `v4_proof`, then reuse `project_retained(SCIENTIFIC_MODELS, ...)` before applying the new family allowlist/pagination. Other sources use `app.state.scientific_hypotheses_reader.read_snapshot(run_id, publication_id)`, `science_diffusion_reader.read(run_id, publication_id)` and `competing_theories_reader.read(run_id, publication_id)`, plus the existing source-specific configured roots.
2. For those three sources, add `read_observer_research_anchor` and `write_observer_research_anchor` in `observer_evidence_anchor.py` at `<native-root>/<run>/observer-research-mode-anchors/<family>/<boundary>.json`. Reuse exact `ObserverEvidenceAnchor` canonical bytes and validation. Load one exact file and one explicitly addressed native artifact under bounded filesystem admission; validate run, publication ID, canonical digest and predecessor commit against the same replay proof as models. Use hypothesis `internal_digest` after native decoding, `science_diffusion_digest`, and `competing_theories_digest` as appropriate. In `observer_v4_anchor_publication.py`, add explicit programmatic adapters for successful completed-run native publication: hypothesis `build_completed_run_scientific_hypotheses_analysis` → `compose_scientific_hypotheses_snapshot` → native publisher; use the existing completed-run competing-theory composition and captured-diffusion assessment as inputs to `compose_competing_theories_snapshot` and `compose_science_diffusion_snapshot`, then the corresponding native `publish`. Obtain `verify_completed_run` proof and check source run and captured/harvested cutoff before composing. Label partial capture as partial; reject rows confirmed beyond the anchor. Write the anchor only after native persistence, with an atomic install-if-absent, identical bytes accepted on retry and conflicting contents rejected. No lookup of unrelated latest payloads, HTTP write, or capture trigger.
3. Map the latest retained hypothesis window in the publication, using claim/hypothesis token, status, window and source coverage. Deduplicate by native token within that window, not label. Only an explicit `condition_pairs["location"]` value matching an accepted public location can mark a **declared context**; an unmatchable or absent value is unplaced. Models keep published opaque owner/model tokens and lifecycle. Present distribution grouped by model owner, or by hypothesis declared context and status; no join from opaque owner tokens to body IDs, and no serializing text to force matches.
4. Extend bounded `/observer/events` in `ObserverReadService.events` to allow only the exact domain `event_type=experiment_resolved` with the existing paired bounds. Keep agent, location, catch-up, and other event filters rejected in bounded mode and reject duplicate `event_type` there. Pass the exact kind into `read_event_keyset_page` alongside the hidden-kind exclusion, before `limit`; preserve the existing inclusive window and cursor, response shape and unfiltered/unbounded behaviors. Godot still validates exact domain kind. Plot only the occurrence origin from `adapt_event`; keep missing origins unplaced. A resolved event proves execution; it does not identify hypothesis motivation or replication success. Ordinary inspection authorizes this lane.
5. Map `TransmissionRow` and `ChangeRow` from science diffusion into an off-map relationship list grouped by source/target version, native stage/transformation, confirmation boundary and coverage. Keep absent version refs unresolved. Map `support` and `citations` from competing theories at native window, with supporter/claim refs, polarity where native, and complete/omitted coverage. Produce off-map grouped support and counterevidence; do not turn a citation into a vote or recompute consensus.

### Required Interfaces and Contracts
- Science row allowlists: hypothesis/model (native opaque owner token when published, record token, native status, nullable declared context only for hypotheses; no fabricated model revision field); diffusion (edge/change ID, typed source/target refs, native stage/transformation and confirmation boundary); theory (theory ref, support/citation type, native stance/polarity when present, opaque supporter/citation ref and retained window). Do not serialize propositions, messages, forecast values, free-text beliefs or unrelated private ledger state. Validate the exact replay proof before computing the source revision. No coordinates in the sidecar.
- Preserve `subjective_evidence` for hypothesis/model distribution and `analytical` for diffusion/theory relationships; ordinary experiment occurrences are `objective`. Matching a declared condition to a location does not upgrade it to an occurrence.

### Requirement Evidence
- `docs/scientific-hypotheses.md`, `docs/scientific-models.md`, `docs/scientific-replication.md`, `docs/science-diffusion.md`, `docs/competing-theories.md` refine the Original Request's science mode. `docs/observer.md` refines historical publication provenance.

### Error Handling and Logging
- Disabled reader → `disabled`; exact model publication absent → `not_captured`; configured retained reader without proof for this boundary, or a missing/evicted artifact named by an anchor → `boundary_unavailable`. A present anchor with invalid identity/digest/predecessor, or malformed native bytes, is an integrity failure (409), never an empty result. Continuation after source disappearance or change is a conflict. An absent digest-addressed model anchor with no identity-indexed proof is unavailable; do not search for or use another publication. Disconnected placement is unplaced. Log no owner content.

### Tests
- Add real retained-reader round trips (native publisher output) and cases with different owners sharing names, owner moves after publication, missing experiment site, later-publication rejection, partial diffusion and disputed support. Test existing model digest parity, evicted artifact, wrong predecessor/digest and stale continuation isolated by family. Extend `test_observer_api.py` with a dense window containing later in-window trials, same-semantic calibration, out-of-window trials and multiple pages of exact-kind matches; confirm filter-before-page behavior, no bogus empty result and unchanged unsupported combinations. Real browser proof is Task 8.

### Acceptance Criteria
- Five independently available lanes give the requested four science views, at exact supported boundaries, with no fabricated coordinates, support or retrospective state.

### Verification
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_research_modes.py tests/unit/test_observer_api.py tests/unit/test_observer_v4_anchor_publication.py -q`; expect science, bounded journal, and publication-anchor cases to pass.

## Phase Risks and Mitigations
- Sparse publication is not continuous historical capture. Report the gap instead of interpolating, carrying a later report backwards, or reading from live owners.

## Phase Completion Checklist
- Contract and populated science cases pass with existing routes unchanged.
- Mark Tasks 1–2 in [index.md](index.md) after verification.
