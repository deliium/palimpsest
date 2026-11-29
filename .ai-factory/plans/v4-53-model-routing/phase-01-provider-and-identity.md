# Phase 1: Provider routing and identity

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Resolve an immutable task-to-model profile inside the normal provider stack. Pin the profile in runner configuration and maintain correct structured-output recording and replay.

## Current-Code Evidence

| Path | Seam |
|---|---|
| `src/llm/models.py`, `src/llm/contracts.py` | `LLMRequestContext.component` is local metadata; `LLMRequestOptions` intentionally excludes provider/model overrides. |
| `src/llm/factory.py`, `src/llm/providers/openai_compatible.py` | `create_llm_provider` creates a fixed-model adapter; `_attempt` supplies that model to the wire codec and normalizes response metadata. |
| `src/llm/recording/provider.py`, `src/llm/recording/cache_key.py` | `RecordingLLMProvider` hashes a fixed model; BY_CORRELATION bypasses direct cache-key lookup and currently checks prompt/schema compatibility only. |
| `src/simulation/runner_models.py`, `src/simulation/runner_serialization.py`, `src/simulation/compatibility.py` | V64–V67 split the wire envelope from the accepted domain base; `runner_config_fingerprint` and `provider_fingerprint` are separate. |
| `src/simulation/runner.py` | `RunnerDependencyFactories.create_provider`, `_default_provider`, `_inner_provider_for_recording`, `SimulationRunner.from_config`, `from_fork_checkpoint`. The concurrency wrapper is run-scoped; replay uses a non-network inner stub. |
| `src/api/simulation_manager.py`, `src/api/durable_runner.py` | `_validate_event_driven_wire` drives strict payload validation for enumerated envelopes. The default durable factory supplies neither external credentials nor a recording store. |
| `src/llm/recording/{models,store,cache_key}.py` | `LLMExchangeRecord` has no cache-key field. `get_by_correlation` returns the record alone. `put` rejects divergent bytes at an existing key and its correlation index is single-valued. |

## Files to Change

| Path | Action |
|---|---|
| `src/llm/routing.py`, `src/llm/__init__.py` | Add routing values/resolver, export public facade. |
| `src/llm/factory.py`, `src/llm/providers/openai_compatible.py` | Inject the same immutable resolver; pass the resolved model per call. |
| `src/llm/recording/{factory,provider}.py` | Bind routed lookup, persist, and replay consumption to the effective model. |
| `src/llm/recording/cache_key.py`, `src/llm/errors.py` | Reconstruct key material from exchange fields; add a sanitized exact routed replay integrity error. |
| `src/simulation/{runner_models,runner_serialization,compatibility,runner,__init__}.py` | Add V68 wire envelope, identity, and construction. |
| `src/api/{simulation_manager,durable_runner}.py` | Strictly validate V68 at existing ingress and retain the host's existing external-provider composition boundary. |
| `tests/unit/test_llm_model_routing.py`, `tests/unit/test_runner_model_routing.py`, `tests/integration/test_llm_recording_replay.py` | Focused configuration, transport, and replay coverage. |

## Task 1: Define the routing profile and runner identity

### Intent

Make treatment assignments explicit and reproducible, with no change for old configurations.

### Implementation Steps

1. Define `CognitiveModelTask` with `routine_social`, `planning`, `reflection`, `institutional_reasoning`, and `critical_decision`. Define frozen `ModelRoutingSpec` with policy version `model-routing.v1` and a detached, canonically ordered map of one to five task overrides. Model IDs are opaque configuration values: 1–128 ASCII characters, initial alphanumeric, remaining characters from `[A-Za-z0-9._:/@-]`, no whitespace. Do not infer task, size, cost or capability from a model ID.
2. Map trusted local components: `theory_of_mind` and `teaching` → routine social; `prospective` → planning; `reflection` → reflection; `institutional_memory_selection` → institutional; `critical_prospective` → critical. Unmapped components use the base model. Components for critical and institutional are emitted only when their task override is configured. Other classified requests with no override use the base and keep their task classification. Expose one pure resolver returning task (optional), effective model and whether an explicit override matched. Do not add a model field to the request, option or upstream schema.
3. Add `SimulationRunnerConfig.model_routing: ModelRoutingSpec | None`, default `None`. `runner-config-v68` is a flat wire-only envelope with exact required keys `schema_version`, `base_config`, `model_routing`; optional `cognitive_lod`, `event_driven_cognition`, `routine_policy`, `hierarchical_scheduler`. Reuse the sibling codecs and prerequisites (scheduler requires wake policy; routine still requires its audited domain base). Add V68 to `SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS` and compatibility `accepted_restore`/`bump_trigger`, never to `SUPPORTED_RUNNER_SCHEMA_VERSIONS`; reject it as `base_config.schema_version` and exclude it from physical codec selection. `model_routing` has exact keys `policy_version` and `models`; reject duplicate, unknown or empty keys and nested envelopes. Use a duplicate-aware V68 parse without tightening the legacy decoder. Keep `scheduler_schedule_fingerprint` unchanged: the routing profile identifies provider treatment, not the scheduler calendar.
4. Require a valid explicit base model with routing. Permit `DETERMINISTIC_FAKE` with its existing default disabled adapter setting, and otherwise require an enabled existing external adapter and a valid live/record/cache/replay combination. `provider-settings-v1` stays unchanged. Bind the canonical profile into both fingerprints when enabled; retain byte-for-byte legacy behavior and existing exact document identity fields. Check manual config reconstruction/copy paths (new-owner/restore/fork, trusted experiment factor clones); never erase routing during a copy. Where an existing consumer does not support a routed base, reject it explicitly instead of stripping routing.
5. Include V68 in the module-level `_validate_event_driven_wire` guard used by `SimulationManager`. Verify declared version against payload version in both directions and use the canonical decoder. The default durable runner factory accepts routed fake configs and keeps existing cold-resume restrictions for wake/routine siblings. Reject routed non-fake configs there with the existing typed provider-construction failure before allocating a provider; external runs use a composition that supplies credentials and/or recordings. Preserve defaults, legacy opaque executor inputs, and existing HTTP paths and permissions.

### Interfaces and Contracts

- Routing profile contains no secrets, prices, endpoint, recording path, wall time, or task trigger state.
- Default write remains runner v4/result v2. Domain base chooses the physical replay and pending codec. No database, command, event, observer-protocol or API version change.
- Existing legacy archive formats retain their key sets; retain routing provenance through the pinned config payload and fingerprints.

### Error Handling and Logging

Fail closed before constructing a transport on unsupported versions, missing prerequisites, or invalid routing. Use safe reason codes and field paths; never echo settings or endpoint/model input on rejection.

### Tests and Verification

`uv run pytest tests/unit/test_runner_model_routing.py tests/unit/test_runner_serialization.py tests/unit/test_hierarchical_scheduler_checkpoints.py tests/unit/test_v1_regression_gate.py -q`

Round-trip partial and complete profiles; test v68 with v67 scheduling siblings and a non-default physical base; reject empty maps, unknown task, duplicate keys, invalid base/model and nested envelopes. Changing one override changes both config/provider fingerprints, canonical insertion order does not, and an existing V1 reference config and unmodified v67 bytes/fingerprints remain stable. Extend `tests/unit/test_hierarchical_scheduler_checkpoints.py` for strict API ingress: differing declared/payload versions in both directions, duplicate V68 key, valid scheduled V68, and untouched opaque legacy input. In the same test module exercise the default durable factory with a fake runner construction stub and no external provider resources: allowed routed fake and rejected routed external.

### Acceptance Criteria

Enabled routing survives config encode/decode and relevant clones, with no version or identity drift for a disabled route.

## Task 2: Route transport and structured recordings consistently

### Intent

Select one actual upstream model per call, and never accept a cached or replayed result from an incompatible route.

### Implementation Steps

1. Thread an optional immutable resolver through runner factories and the LLM factory. For HTTP, capture the effective model in `generate` and pass it into every retry and into success metadata; never mutate adapter state or trust response-echoed names. Keep one client, credential resolver, recording wrapper and concurrency limiter per run. For the deterministic fake, set metadata using the effective model; preserve existing synthetic behavior and the legacy fake identity when routing is absent. Reject routed construction with an existing raw custom `provider_factory` because it cannot prove agreement with recorder model identity. Test the normal factory with `httpx.MockTransport` installed at the existing injectable adapter client seam. Carry the profile into the existing supported deterministic fake fork path; do not expand external fork/resume guarantees.
2. Pass the same resolver to the recorder. Derive the current key from the effective model and actual adapter defaults, including configured temperature, by sharing one `ProviderDefaults` input. Recompute the record's key with `derive_cache_key` using its own namespace, provider/model, mode, schema, prompt, request digest, `EffectiveOptions` constructed field-for-field from `ExchangeEffectiveOptions`, `correlation.agent_id`, and component. Compare inferred key to requested key in both lookup modes before payload revalidation. For correlation reads also compare stored tick/request ID with the lookup tuple; do not impose those fields on BY_CACHE_KEY, which intentionally allows time-independent reuse. Keep `llm-exchange-v1` unchanged.
3. If the routed cache correlation entry is incompatible, check the requested key-addressed entry before a refill. If it is absent, refill only on the selected model. An incompatible object found *under* the requested cache key is store corruption: fail closed and retain it for diagnosis rather than attempting an overwrite. On routed replay mismatch/miss/corruption/revalidation failure, return a typed nonretryable configuration error, with a dedicated `RoutedReplayIntegrityError` subtype when `exact_reproducibility=REQUIRED`. The recorder emits that subtype; transport and budget code never do. Preserve legacy lookup and drop-through behavior when routing is absent. Emit replay consumption only after verification; its key is the verified key.
4. Validate upstream normalized provider and effective model before recording; failure must not persist a misleading record. Pass the factory's configured adapter identity to recorder and transport from a single source; do not introduce provider-name branches. Isolate experiment profiles by recording namespace (including distinct seeds/cases when using correlation); do not assume the existing correlation index is multi-valued across profiles.
5. Test one provider resource owner under concurrency and ensure shutdown/cancellation propagate normally. The exact-replay integrity error is consumed by the invocation gate in Task 3; live errors and non-exact replay retain deterministic selector fallback. Startup in replay neither resolves external credentials nor constructs an HTTP client.

### Interfaces and Contracts

`LLMProvider.generate` and structured-output models remain unchanged. Adapter names and credentials stay in current factory/composition settings. Mode `replay` is transport-free; verification of exact replay is contingent on complete recording consumption.

### Error Handling and Logging

At DEBUG record closed task, fixed reason/status, and safe counts. Keep existing sanitized retry and recording errors. Do not log model text, raw correlation payloads, request/response bodies, headers or exceptions that can contain those values.

### Tests and Verification

`uv run pytest tests/unit/test_llm_model_routing.py tests/unit/test_openai_compatible_provider.py tests/unit/test_llm_recording_provider.py tests/unit/test_llm_recording_cache_key.py tests/architecture/test_llm_provider_isolation.py -q`

Use two interleaved request components and force a retry. Assert wire model, result metadata, cache key, record and replay consumption agree. Exercise default/base fallback, temperature `0`, changed model/prompt/options at the same correlation, correlation mismatch with an already populated requested key, corruption under the requested key, zero-transport replay, and legacy lookup. Use a codec-encoded `LLMExchangeRecord` for wrong-record tests. Leave the whole-run integration scenario to Task 6; Task 2 proves the provider/recorder boundary.

### Acceptance Criteria

No cross-model record is accepted, matching recordings replay the same validated output, and routing does not increase configured provider concurrency.

## Phase Risks and Mitigations

- Fixed recorder model can poison cache or replay. Derive it from the same resolver as transport and validate the stored identity.
- A new runner wire version can accidentally select a physical codec. Test routed and unrouted versions of the same base.

## Phase Completion Checklist

- Verify both tasks and update only their checkboxes in `index.md`.
