# Phase 1: Add the opt-in wire contract

Plan: [index.md](index.md)  
Tasks: 1  
Depends on: V4-50 wire and wake contract

## Objective

Make routine selection a separately reproducible treatment without changing any base configuration or feature-off artifact.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/simulation/runner_models.py` | `SimulationRunnerConfig.schema_version`, `wire_schema_version` | Domain and transport versions have separate roles. |
| `src/simulation/runner_serialization.py` | v64/v65 envelope dispatch, config and cognition fingerprints | One flat wrapper composes optional runtime features around canonical base bytes. |
| `src/simulation/compatibility.py` | Restore version set | Accepted transport identities flow from the central version set. |
| `src/simulation/branch_service.py`, `src/api/observer_replay_context.py` | Child metadata and replay identity | Both verify canonical wire identity without selecting physical codecs from it. |
| `src/experiments/matrix_serialization.py`, `src/experiments/path_dependence_serialization.py` | Embedded runner config codecs | These use the shared codec; do not add an experiment-specific envelope. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/routine_policy_config.py` | Create | Frozen `RoutinePolicySpec` with strict `policy_id`. |
| `src/simulation/runner_models.py`, `src/simulation/runner_serialization.py`, `src/simulation/compatibility.py`, `src/simulation/__init__.py` | Modify | Opt-in field, exact v66 envelope, identity and public export. |
| `tests/unit/test_routine_policies_config.py`, `tests/unit/test_compatibility_matrix.py` | Create / modify | Round-trip, legacy goldens, malformed input, compatibility pins. |

## Task 1: Add the routine policy envelope

### Intent

Carry a fixed, versioned policy choice without exposing targets, preferences, learning seeds, or tuning controls.

### Implementation Steps

1. Add `SimulationRunnerConfig.routine_policy: RoutinePolicySpec | None = None`. `RoutinePolicySpec` is frozen, with exact string `routine-policies.v1`; reject other IDs/types. Export the spec through `simulation`.
2. Add wire-only `runner-config-v66`. The root is exactly `schema_version`, `base_config`, `routine_policy`, plus independently optional `cognitive_lod` and `event_driven_cognition`. `routine_policy` is exactly `{"policy_id":"routine-policies.v1"}`. Encode using the native canonical base with all three wrapper options cleared and existing leaf codecs for the other two. Decode the base with existing strict validation; reject v64/v65/v66 nested envelopes, missing/null leaves, unknown keys, and duplicate keys. Only v66 accepts the new field. Use v66 when the spec is present; otherwise keep v65/v64/base selection verbatim.
3. Leave the domain `schema_version`, base prerequisites, replay and finalization selection alone. Include enabled routine policy in canonical config and cognition identity, without changing scenario/provider/stochastic identities or the feature-off identity shape; inspect canonical fingerprint payloads directly in tests. Register v66 only in the accepted wire/restore set. Keep default write v4 and result v2.
4. Exercise canonical encoder/decoder and actual result construction in tests. Defer API cold control and branch/restore verification to Task 6; no API-only or matrix-only codec.

### Contracts, errors, and logging

- All four v66 sibling combinations are valid. A v66 wrapper may store a base outside the shortcut's eligibility set; that base executes its rich path under Task 4. Canonical re-encode must retain the chosen wire version and exact base bytes.
- Match existing config validation codes and field paths (`$.routine_policy`, `$.base_config`); no raw configuration in logs.

### Tests, acceptance, and verification

- `uv run pytest -q tests/unit/test_routine_policies_config.py tests/unit/test_event_driven_cognition_config.py tests/unit/test_cognitive_lod_config.py tests/unit/test_compatibility_matrix.py`
- Include v4 and a feature-selected base, all four v66 shapes, pre-v66 byte/hash fixtures, changed/unknown policy IDs, duplicate keys, nulls, nested wrappers, and mixed siblings on an older wire version.
- Acceptance: exact round-trips, no version widening, legacy defaults unchanged, and composed runs still choose their original base replay and finalization versions.

## Phase Risks and Mitigations

- A transport-version branch can silently skip feature validation. Keep policy and replay selection on decoded specs and domain schema; test both historical and composed envelopes.

## Phase Completion Checklist

- Task 1 codec, identity, and pin tests pass.
- Update Task 1 in [index.md](index.md).
