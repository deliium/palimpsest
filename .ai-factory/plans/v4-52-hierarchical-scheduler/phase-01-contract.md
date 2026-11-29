# Phase 1: Configuration and decision contract

Plan: [index.md](index.md)  
Tasks: 1  
Depends on: V4-51 baseline

## Objective

Establish the opt-in wire contract, absolute clocks, and immutable decision vocabulary while preserving every existing config.

## Current-Code Evidence

| Path | Symbols / lines | Why it matters |
|---|---|---|
| `src/simulation/runner_models.py` | `SimulationRunnerConfig.wire_schema_version` | Separates wire envelope from domain config. |
| `src/simulation/runner_serialization.py` | `encode_runner_config`, `decode_runner_config` | Exact flat v64–v66 envelope key sets and canonical bytes. |
| `src/simulation/runner_serialization.py` | `runner_config_fingerprint`, `cognition_fingerprint` | Full config hashes canonical wire bytes; cognition builds its own document and needs an explicit conditional scheduler entry. |
| `src/api/simulation_manager.py` | `_STATEFUL_WIRE_VERSIONS`, `_validate_event_driven_wire` | Declared-vs-encoded validation, replacement checks and cold preflight depend on the explicit version set. |
| `src/simulation/event_driven_cognition.py` | `EventDrivenCognitionSpec`, `OwnerWakeState`, `plan_owner_wake` | Existing validated important cues and idle backstop. |
| `src/simulation/compatibility.py` | Accepted runner schemas | Add an envelope without changing result, event, or finalization selection. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/hierarchical_scheduler.py` | Create | Strict spec, cadence helpers, closed trigger and dispatch enums, canonical receipt. |
| `src/simulation/{runner_models,runner_serialization,compatibility,__init__}.py` | Modify | Expose and round-trip v67; validate composition. |
| `tests/unit/test_hierarchical_scheduler_config.py` | Create | Calendar, composition, golden parity, strict wire/receipt tests. |

## Task 1: Define the v67 schedule and receipt

### Intent

Give execution and replay the same immutable, bounded vocabulary; existing treatments retain their contracts.

### Implementation Steps

1. Add frozen `HierarchicalSchedulerSpec` (`schema_version="hierarchical-scheduler.v1"`). Require exact integer fields `routine_interval_ticks`, `reflection_interval_ticks`, `analytics_interval_ticks` with `1 <= routine < reflection < analytics <= 65536`; no implicit defaults in the document. Add pure observation-slot and analytics-boundary helpers. Example configuration: 4/16/64.
2. Add final optional `SimulationRunnerConfig.hierarchical_scheduler`. Encode `runner-config-v67` as one flat envelope with mandatory `base_config`, `event_driven_cognition`, and `hierarchical_scheduler`; `cognitive_lod` and `routine_policy` are independently optional and omitted when absent. Add v67 to `SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS`, the nested-envelope rejection and compatibility, never to the accepted domain base set. Reuse existing exact spec codecs and the audited v66 runtime shortcut eligibility. Retain the base's write selection. `runner_config_fingerprint` hashes the new wire bytes automatically; add a conditional `hierarchical_scheduler` entry to `cognition_fingerprint`. Preserve the other fingerprint domains and all legacy preimages. Phase 2 names the API checks; durable activation lands with Task 4.
3. Define frozen `SchedulerTickDecision` (document `scheduler-tick-decision-v1`), exact keys `schema_version`, `tick`, `schedule_sha256`, `analytics_due`, `owners`. Each row contains `owner_id`, canonical ordered `reasons`, `dispatch` (`idle`, `ordinary`, `routine_shortcut`), and `reflection_allowed`. `schedule_sha256` binds the canonical scheduler and wake policy (plus optional LOD/routine specs when present) independent of run ID; the containing journal commit binds run identity. Export strict encode/decode plus semantic validation against config. Use canonical UTF-8 JSON with sorted keys, compact separators, no duplicate keys, and strict round-trip byte verification. Closed reasons are existing `WakeReason` values, then `routine_due`, then `routine:<RoutineWakeCue.value>` in declaration order; prefixed reasons distinguish corroborated routine disruptions from native wake cues, and native `scheduled_reflection` identifies a due reflection wake. Sort rows by stable owner ID; keep runtime iteration order untouched. No raw observation, event, command argument, private memory or prompt in the receipt.

### Required Interfaces and Contracts

- Observation slots: `(t + 1) % interval == 0` at absolute observation tick `t`; analytics slots: positive finalized boundary `B = t + 1` divisible by the analytics interval. No elapsed wall time or run-local reset; no initial or partial terminal flush. Physical cadence is always one engine tick. `routine_interval_ticks=1` is valid.
- `reflection_allowed` means the scheduler admitted the native reflection stage, not that reflection produced a revision; it must be false when idle or shortcut. `idle` has no wake reasons; invoked rows require at least one. `routine_shortcut` requires exactly `routine_due` and false `reflection_allowed`. Rows include all screened live owners, including idle rows, and may be empty. Bound each decision at 4,096 rows and 1 MiB of canonical bytes; accept no truncated receipt. Use existing stable owner-ID types and limits.
- With the expected config, validate the schedule digest and analytics flag, require `routine_due` on all (and only) periodic-slot rows, and reject `scheduled_reflection` and `reflection_allowed` off the reflection slot. A `scheduled_reflection` reason also requires `reflection_allowed`; scope these checks to recorded facts without evaluating native trigger inputs again.
- Reflection is a calendar opportunity intersected with native mode and existing LOD eligibility. No deferred slot is queued when they do not overlap. With MEDIUM starting at tick 0, reflection interval 16 admits no reflection because slots are odd and expanded LOD passes are even; interval 15 has eligible intersections (first at observation tick 14, subject to native due checks). A later LOD transition can change the intersection.
- Scheduler missing → unchanged v4–v66 write and behavior. Scheduler present → wake spec required, each of four LOD/routine combinations accepted if the base/spec pair was already supported; optional reflection mode comes from the owner strategy; no global switch enabling it.

### Requirement Evidence

Original request: configurable deterministic frequencies and replay. `.ai-factory/ARCHITECTURE.md`, “Versioned Extension Contract” and V4-50/51 seams: exact key sets, base-selected codecs, owner-local policy. `docs/cognitive-lod.md`, `docs/event-driven-cognition.md`, and `docs/routine-policies.md`: existing treatment semantics outside v67.

### Error Handling and Logging

Reject invalid ranges, booleans used as integers, unknown/extra/missing keys, wrong order, oversized rows/bytes, unknown codes, inconsistent fields, and nested envelopes at the first boundary. Use bounded field paths and reason codes only. Leave pure decisions and codecs free of per-owner logging; DEBUG at the owning composition boundary records version and accepted cadence integers.

### Tests

In `tests/unit/test_hierarchical_scheduler_config.py`, exercise all four optional-treatment combinations, missing wake spec, nested envelopes (including v67 nested in v64–v67), strict integers/ranges, tick 0/3/15/63 for 4/16/64, slot continuation after a fork tick, receipt ordering, malformed/oversized input, and legacy byte fixtures. Show that changing only one cadence alters both runner and cognition fingerprints while scenario/provider fingerprints and the base-selected replay/finalization do not change. Round-trip and wrap the native config built by `experiments.reference_scenario.build_reference_scenario` as in `test_v1_regression_gate.py`; also wrap the reflection-enabled Experiment G arm exercised by `test_reflection_experiment.py`.

### Acceptance Criteria

Valid schedules encode canonically, decoding recovers the exact base and policies, old documents retain their bytes and selection, and no scheduler decision depends on wall time or noncanonical ordering.

### Verification

`uv run --frozen --python 3.12.14 pytest -q tests/unit/test_hierarchical_scheduler_config.py tests/unit/test_compatibility_matrix.py tests/unit/test_routine_policies_config.py tests/unit/test_v1_regression_gate.py` — passes with coverage enabled.

## Phase Risks and Mitigations

- An envelope changes a feature-selected write pair: assert legacy/current selection for both ordinary and opted-in copies of each representative fixture.

## Phase Completion Checklist

- Task 1 acceptance and verification pass; update its checkbox in `index.md`.
