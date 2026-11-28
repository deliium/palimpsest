# Phase 1: Version and resolve fidelity schedules

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Represent fidelity as a reproducible run policy. Resolve the same directive for an owner and observation tick without consulting wall time, a cache, previous calls, or world state.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner_models.py` | `SimulationRunnerConfig`, `AgentRunnerSpec`, `SUPPORTED_RUNNER_SCHEMA_VERSIONS` | Existing config versions have exact feature families; v63 requires disasters and cannot be a universal base. |
| `src/simulation/runner_serialization.py` | `_encode_runner_document`, `encode_runner_config`, `decode_runner_config`, `runner_config_fingerprint` | The canonical encoding identifies runs and forks. |
| `src/simulation/compatibility.py` | `COMPATIBILITY_MATRIX` runner-config entry, version pins | Advertise the new wire contract without advancing the world or result contracts. |
| `src/simulation/branch_service.py`, `src/api/simulation_manager.py`, `src/api/observer_replay_context.py` | `write_child_run_control_record`, `_warn_unsupported_config_schema`, stored-config replay context | Child record labels and API warning use the wire version; replay inspects the decoded base config. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/agents/cognition/fidelity.py`, `src/agents/cognition/__init__.py` | Create / modify | Closed level and immutable, simulation-independent per-invocation directive, exported through the facade. |
| `src/simulation/cognitive_lod.py`, `src/simulation/__init__.py` | Create / modify | Immutable schedule/config types, canonical validation and a pure owner/tick resolver. |
| `src/simulation/runner_models.py`, `src/simulation/runner_serialization.py`, `src/simulation/compatibility.py` | Modify | Optional domain field and exact outer v64 wire envelope. |
| `src/simulation/branch_service.py`, `src/api/simulation_manager.py` | Modify | Write the wire version on generated child records and recognize it in API diagnostics. |
| `tests/unit/test_cognitive_lod_config.py` | Create | Schedule, codec, fingerprint and legacy parity tests. |

## Task 1: Define closed levels and schedules

1. Introduce `CognitiveFidelityLevel` (`HIGH`, `MEDIUM`, `LOW`, with lowercase wire values) and frozen `CognitiveFidelityDirective` in `agents.cognition.fidelity`. The directive carries level and `expanded_pass_due`; derive the remaining caps and channel gates from the decision table in the index. `None` means legacy execution and is distinct from explicit HIGH for research.
2. In `simulation.cognitive_lod`, define frozen `CognitiveLodTransition(start_tick, level)`, `CognitiveLodOwnerSchedule(agent_id, transitions)`, and `CognitiveLodSpec(default_schedule, founder_overrides=())`. Use ordered tuples; require a nonempty schedule beginning at tick 0, strictly increasing exact nonnegative integer ticks (reject bool), no adjacent equal levels, at most 256 segments per schedule and at most 4,096 overrides. Overrides are unique and strictly sorted by lexical `agent_id.value`; the runner config validates founder membership and that every start is below `stop_policy.max_ticks`.
3. Resolve `directive_for(agent_id, observation_tick)` using the most recent applicable transition. An override replaces the entire default schedule for that founder. Later admissions use the global schedule, with no inherited owner history and no extra first-tick exception. Compute due with `(tick - start_tick) % cadence == 0` for cadences HIGH=1, MEDIUM=2 and LOW=4. Compile founder lookup once per runner; use ordered transition lookup without scanning owners. No ordinal, run ID, population estimate, or load enters the calculation.

**Failure and logging:** Fail early with field-specific validation; never silently sort or normalize user-provided transitions. Resolver is pure and emits no per-owner log.

**Evidence and acceptance:** Covers the original request's configurable levels and transitions, and the architecture's deterministic seed/time contract. Test mixed owners, boundary ticks, admission defaults, terminal horizon, invalid ordering/duplicates/unknown levels, and repeated/out-of-order resolution. Verify with `uv run pytest tests/unit/test_cognitive_lod_config.py -k schedule`.

## Task 2: Encode the opt-in runner envelope

1. Append `cognitive_lod: CognitiveLodSpec | None = None` to `SimulationRunnerConfig`. Domain `schema_version` remains the underlying feature version consumed by existing simulation and API replay selection. Reserve `runner-config-v64` as a **wire-only wrapper**; reject construction of the domain model with v64 as its base version.
2. In `encode_runner_config`, keep the old path byte-for-byte when absent. When present, emit exactly `{"schema_version":"runner-config-v64","base_config":{...},"cognitive_lod":{"default_schedule":[...],"founder_overrides":[...]}}`. A transition has exactly `start_tick` and `level`; an override has exactly `agent_id` and `transitions`; `founder_overrides` is required even if empty. Generate `base_config` via existing `_encode_runner_document` without LOD keys.
3. In `decode_runner_config`, parse the document once with duplicate-key rejection, validate the exact v64 envelope, and delegate the inner object to a private parsed-base decoder shared with unwrapped input. A malformed inner value, nested wrapper, unknown key, or unknown level raises `RunnerSerializationError`; remap base errors to `$.base_config…` only for v64 so existing errors stay stable. Decode the LOD spec with explicit shape/type checks, then use `dataclasses.replace(base, cognitive_lod=...)`. Enforce the aggregate limit of 16,384 transitions across the default and all overrides both while decoding and in the typed spec; the existing API payload-size limit still applies independently.
4. In `runner_models.py`, keep `SUPPORTED_RUNNER_SCHEMA_VERSIONS` as the domain/base set, introduce `SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS` as base plus v64, and add `SimulationRunnerConfig.wire_schema_version` as the single selector used by the encoder and `write_child_run_control_record`. In `compatibility.py`, extend `runner_config.accepted_restore` and the version pins with the wire value; `write_version` stays v4. Update the API manager's warning to recognize the wire set without changing its request shape or legacy warning behavior. Test stored config bytes, SHA-256 and metadata together through the child record builder. Verify the existing durable factory's `replace(..., persistence=...)` retains the spec; the posted hash still describes posted bytes. Observer replay and version-sensitive branches continue to read the base `schema_version`. Exercise the existing matrix and path-dependence config codec callers with a wrapped base to catch silent stripping.
5. Put the canonical schedule object into `cognition_fingerprint` only when LOD is configured, reusing the wire spec encoder; `runner_config_fingerprint` already sees the wrapper. Preserve all legacy hashes and keep scenario/provider fingerprints independent of the schedule. Verify that changing only the schedule affects exactly the config and cognition fingerprints.

**Failure and logging:** Malformed documents use `RunnerSerializationError` with safe codes and JSON paths; do not log config payloads. No schema guessing or fallback to HIGH on invalid configuration.

**Evidence and acceptance:** Golden v4 unchanged; wrap `generational_comparison_base`, the v56 fixture in `tests/unit/test_replication_real_runner.py`, and the v63 fixture in `tests/unit/test_resilience_capture.py` without changing canonical nested bytes or replay-pair selection. Assert strict keys, aggregate-cap rejection, duplicate/nested-wrapper rejection, metadata/fingerprint agreement and semantic round trips. Verify with `uv run pytest tests/unit/test_cognitive_lod_config.py tests/unit/test_v2_golden_runner_configs.py tests/unit/test_runner_config_v55.py tests/unit/test_compatibility_matrix.py`.

## Phase Risks and Mitigations

- Risk: v64 is accidentally treated as a newer physical feature family. Mitigation: keep base and wire version handling separate and test exact legacy acceptance and flags-off identity.

## Phase Completion Checklist

- The schedule is deterministic, bounded and validated before runner work.
- The envelope composes with supported base configs and passes codec regression checks.
- Update Tasks 1–2 in `index.md`.
