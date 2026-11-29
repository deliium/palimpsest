# Phase 3: Cognition traces

Plan: [index.md](index.md)  
Tasks: 4  
Depends on: Tasks 2–3

## Objective

Export the actual per-call model selections for traced cognitive invocations without exposing prompts, introducing replay drift, or influencing execution.

## Current-Code Evidence

| Path | Seam |
|---|---|
| `src/simulation/agent_runtime.py` | `prepare_observation` calls `CognitiveLoop.prepare`; `bind_effective_command` calls `complete` and then `_soft_append_cognition_trace`. Reflection runs in the second path. |
| `src/simulation/cognition_trace.py` | `maybe_append_cognition_trace`, `build_cognition_trace_invocation`, and repository soft caps. |
| `src/simulation/cognition_trace_serialization.py` | Exact v1 keys, canonical bytes and content hash. Stage `llm_meta` is singular and alone cannot track multiple calls or failed attempts. |
| `src/persistence/cognition_trace_sqlalchemy.py` | Stores schema version plus codec bytes and uses shared decode on read; no new table or column required. |
| `src/research_runner/history_archive_composition.py` | Trace-copy path encodes each invocation with the shared codec; use this existing export for mixed v1/v2 coverage. |

## Files to Change

| Path | Action |
|---|---|
| `src/llm/routing.py`, `src/llm/factory.py`, `src/llm/__init__.py` | Add a bounded context-local selection capture and a provider decorator for routed calls. |
| `src/simulation/{runner,agent_runtime,cognition_trace,cognition_trace_serialization}.py` | Carry detached receipts through prepare/bind into the sampled trace, add v2 codec, preserve v1. |
| `tests/unit/test_model_routing_cognition_trace.py`, `tests/unit/test_cognition_trace_models.py`, `tests/unit/test_cognition_trace_persistence_factory.py` | Verify call tracing, legacy fixtures, privacy, caps, failure and concurrency isolation. |

## Task 4: Record model selections in bounded versioned traces

### Intent

Audit what was attempted by a cognitive invocation, including multiple calls and provider failures before selector fallback.

### Implementation Steps

1. Wrap the routed provider stack with a decorator only when routing is enabled. Resolve the same `effective_model` as task dispatch and record one receipt per logical `generate` call under an active capture scope. Reserve bounded invocation-local ordinals at dispatch, before any await, so transport completion order cannot reorder receipts. Store ordinal, `prepare` or `complete` phase, allowlisted component (or closed `other` for unrecognized base calls), task or null, configured effective model, `explicit_override`, and closed `structured_result`/`provider_error` status. `structured_result` means the provider returned a schema-validated result; later selector rejection is distinct. Retries are internal to the call; LOD/budget/provider gates which prevent entry produce no receipt. Do not include elapsed time, usage source (live/cache/replay), raw provider errors, model echo, request identifiers, payloads, or candidate IDs.
2. Open a fresh context-local capture around each `AgentRuntime.prepare_observation` and `bind_effective_command` loop await only when routing and the existing trace sample are enabled. Factor the existing sample predicate so collection and append use the same tick-0/interval decision. Store the closed prepare receipt tuple on `PreparedObservation` as default-empty trace-only data; merge into the complete scope in call order with a shared cap of 32 retained calls and a truncation flag. Close/reset scopes in `finally`; make a closed collector inert for late child tasks, and do not append a partial cancelled invocation. Trace the current bind success/failure paths and routed sampled prepare failures. The Task 3 exact replay guard is independent and must still operate when there is no capture. Trace data is not part of pending finalization, snapshots, scheduled receipts, objective replay, or checkpoint identity. Calls outside the two awaits (e.g. offline sleep consolidation) are outside this cognitive trace scope.
3. Add `cognition-trace-v2` with the v1 fields plus required `model_selections` and `model_selections_truncated`. Use v2 for sampled routed invocations, even when the tuple is empty; keep unchanged v1 key set, encode, decode and hash. Validate bounded tuple, exact row keys, consecutive ordinals, valid task/component/phase/outcome, and validated model labels. Include v2 fields in the normal canonical content hash and both in-memory and SQL/archival read paths. Reuse existing trace repository and query/export interfaces; leave debugger HTTP and client response contracts unchanged.
4. Apply `max_bytes_per_invocation` to canonical v2 bytes, including routing rows. Use existing stage truncation first, then drop routing tail as necessary and set the truncation flag; if even the minimal envelope cannot fit, skip the append with a safe reason. Keep existing overall repository caps. Never change a result or cause a run failure because tracing is disabled, sampled out, full, unavailable, or failed.

### Required Interfaces and Contracts

- A routed successful record/replay yields the same model-selection rows when calls are identical. Trace digest is deterministic for identical invocation identity and normalized results. Preserve existing trace isolation and permissions; model selections are accessible in the read-only trace repository/export.
- No extra events, migrations, command payload fields, or trace-to-policy dependencies.

### Error Handling and Logging

Use existing trace soft-failure diagnostics; add only closed overflow/scope/provider-outcome codes and counts. No logging of model strings, trace payloads, or result bodies.

### Tests and Verification

`uv run pytest tests/unit/test_model_routing_cognition_trace.py tests/unit/test_cognition_trace_models.py tests/unit/test_cognition_trace_projection.py tests/unit/test_cognition_trace_persistence_factory.py tests/architecture/test_cognition_trace_isolation.py -q`

Test interleaved owners, a reversed completion order within one invocation, repeated calls of the same task, prepare/bind merge including reflection, cancellation/late tasks, provider/selector failure, disabled and unsampled traces, 33-call truncation, byte-cap truncation, tiny cap, and sink failure with unchanged command/event and scheduler receipts. Decode a representative existing v1 trace and verify byte/hash parity; round-trip v2 through codec plus repository and export a mixed-version trace stream. Check serialized trace has no prompts, endpoints, facts, responses, model echoes or elapsed times.

### Acceptance Criteria

For every sampled routed invocation, a reader can determine which task selected which configured model and whether selection was explicit, or see that the evidence was truncated.

## Phase Risks and Mitigations

- Per-run mutable collection could mix owners or lose reflection. Use isolated scopes and an explicit detached prepare-to-bind handoff.
- Timing/source metadata would make record/replay comparison unstable. Measure those only in the experiment lane.

## Phase Completion Checklist

- Verify Task 4, then update its checkbox in `index.md`.
