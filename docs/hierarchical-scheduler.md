# Hierarchical scheduler

[← Previous Page](routine-policies.md) · [Back to README](../README.md) · [Next Page →](configuration.md)

V4-52 adds an opt-in, absolute-tick scheduler over the existing event-driven,
cognitive-LOD, and routine-policy treatments. It separates five lanes:

| Lane | Clock | Work |
| --- | --- | --- |
| Physical state | Every engine tick | Observation, admission, autonomous effects, one objective commit |
| Important cognition | Event-driven wake cues | Ordinary owner invocation exactly once |
| Routine cognition | Periodic `routine_interval_ticks` slots | Ordinary cognition, or the audited v66 shortcut when routine-only |
| Reflection | Less frequent `reflection_interval_ticks` slots | Native reflection planning when mode and LOD admit it |
| Heavy analytics | Coarse `analytics_interval_ticks` boundaries | Detached experiment workload over finalized windows |

`SimulationRunner` schedules; `WorldEngine` alone admits and commits. The
scheduler never mutates world state, adds an event or command, or grants
authority. Physical ticks run even when every owner is idle.

## Configuration

`runner-config-v67` is a wire-only envelope, never a domain base. It carries
exactly:

- mandatory `base_config` — any exact accepted domain config;
- mandatory `event_driven_cognition` — the V4-50 wake policy;
- mandatory `hierarchical_scheduler` — the V4-52 cadence document;
- optional `cognitive_lod` and `routine_policy` siblings.

The base keeps its own schema version for simulation, replay, and feature
selection. The scheduler document has no implicit fields:

```json
{
  "schema_version": "hierarchical-scheduler.v1",
  "routine_interval_ticks": 4,
  "reflection_interval_ticks": 16,
  "analytics_interval_ticks": 64
}
```

Intervals are exact integers satisfying
`1 <= routine < reflection < analytics <= 65536`. `routine_interval_ticks=1`
is valid. A missing wake policy, a nested envelope, booleans/strings used as
intervals, or a non-increasing ordering rejects before execution.

Example with a reflection-enabled base at `HIGH` (or no LOD) and the optional
routine policy:

```python
from dataclasses import replace
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.hierarchical_scheduler import HierarchicalSchedulerSpec
from simulation.routine_policy_config import RoutinePolicySpec

config = replace(
    base_config,
    event_driven_cognition=EventDrivenCognitionSpec(max_idle_ticks=16),
    hierarchical_scheduler=HierarchicalSchedulerSpec(4, 16, 64),
    routine_policy=RoutinePolicySpec(),
)
```

## Absolute slots and collisions

For observation tick `t`:

- routine slot: `(t + 1) % routine_interval_ticks == 0`;
- reflection slot: `(t + 1) % reflection_interval_ticks == 0`;
- analytics boundary: `B = t + 1` and `B % analytics_interval_ticks == 0`.

There is no wall-clock or run-local reset. A fork, checkpoint restore, or
process restart continues the same absolute cadence.

With `4/16/64`:

- ticks `3, 7, 11, ...` are routine slots;
- ticks `15, 31, 47, 63` are reflection slots (also routine slots because
  `16` is divisible by `4`);
- tick `63` is the first analytics boundary at `B=64`.

An idle owner on an ordinary tick records an idle row and submits nothing. On
a routine slot every screened live owner is invoked at least once. Important
cues, routine disruption cues, an idle-backstop wake, or a native scheduled
reflection take the ordinary path once. Only a routine-only invocation outside
an eligible reflection slot may try the audited v66 shortcut. A shortcut veto
or miss falls back to ordinary cognition with no second invocation.

## Reflection and LOD

Reflection is a calendar opportunity intersected with the owner's native
reflection mode and current fidelity. A disabled mode never reflects. A
`LOW` owner never reflects. A `MEDIUM` owner reflects only on expanded passes;
elapsed passes otherwise remain suppressed. A misaligned reflection slot never
queues catch-up work.

For a `MEDIUM` owner starting at tick `0`:

- reflection interval `16` admits no reflection because slots are odd and
  expanded `MEDIUM` passes are even;
- reflection interval `15` has its first eligible intersection at observation
  tick `14` (boundary `15`), subject to the native elapsed/contextual checks.

Off-slot events cannot run reflection. On-slot native reflection can still
decline because of elapsed interval, contextual triggers, minimum gap, or
budget.

## Decision receipt

Every committed v67 tick records one `scheduler-tick-decision-v1` document:

```json
{
  "schema_version": "scheduler-tick-decision-v1",
  "tick": 3,
  "schedule_sha256": "<canonical schedule digest>",
  "analytics_due": false,
  "owners": [
    {
      "owner_id": "agent-1",
      "reasons": ["routine_due"],
      "dispatch": "ordinary",
      "reflection_allowed": false
    }
  ]
}
```

Rows include every screened live owner, including idle rows, sorted by stable
owner ID. Dispatch is `idle`, `ordinary`, or `routine_shortcut`. Reasons use the
existing wake vocabulary, then `routine_due`, then prefixed
`routine:<cue>` values in declaration order. `scheduled_reflection` is the
native reflection wake. `reflection_allowed` means the scheduler admitted the
native reflection stage; it does not claim reflection produced a revision.

The receipt contains no observation, command, memory, prompt, provider, or
world payload. It is bounded to 4,096 rows and 1 MiB.

In-memory runs expose the receipt as `RunnerAttemptReceipt.scheduler_decision`.
The serialized runner-result envelope remains summary-only.

## Durable commits and replay

An opted-in durable commit stores the canonical receipt in the same transaction
as the objective tick and its commit row. The journal tag is
`tick_commit_scheduler_v1`; legacy commits keep the exact old
`tick_commit` bytes and hash preimage. The scheduler digest participates in
`compute_commit_hash` only when a receipt is present.

Alembic `0018` adds the nullable bounded `tick_commits.scheduler_decision`
column. There is no default, no backfill, and historical `0017` data is not
rewritten. Order of rollout: migrate to `0018`, deploy the mapping code, then
enable durable v67 runs. Downgrade refuses while any non-null receipt exists.

Verified replay is programmatic and read-only:

```python
service = ReplayService(runs, journal, snapshots)
async for commit_hash, decision in service.scheduler_decisions(
    run_id,
    start_tick=0,
    end_tick_exclusive=64,
    config=v67_config,
):
    ...
```

The range is half-open and anchored at the verified bootstrap for tick zero or
at the exact same-run commit for `start_tick - 1`. A head-aligned range checks
the pinned head hash; an interior range checks the immediate successor's
back-link and base revision. Missing, corrupt, wrong-schedule, gap, or
out-of-range records fail closed. Replay never reruns cognition, providers,
reflection, or analytics.

Durable v67 seeds a normal live runner and its complete checkpoint state.
Objective-only replay remains inspection; it is not a cold subjective
continuation.

## Detached coarse analytics

The heavy lane executes only when an experiment composition installs it:

```python
from experiments.hierarchical_scheduler_capture import (
    run_with_hierarchical_scheduler_analytics,
)

captured = await run_with_hierarchical_scheduler_analytics(runner)
summary = captured.report.rows[0].summary
```

The composition follows initialize → `run_tick()` → `finish_run()` and
buffers only the current analytics window. At each due boundary it requires
exact continuous coverage, the expected schedule digest, and the recorded
`analytics_due` bit. Due markers exist without the composition; only the
installed workload consumes them.

Rows are `computed`, `unavailable`, `input_limit`, or `workload_failed`.
Missing coverage or a conflicting duplicate reports `unavailable`; the 8 MiB
canonical input budget reports `input_limit`. Workload exceptions, cancellation
handling, or an altered result range report `workload_failed` without changing
the simulation result, decisions, stop selectors, or later windows.

The pure workload is `analysis.hierarchical_scheduler.build_scheduler_window_summary`.
It counts dispatch classes, closed reasons, distinct owners, quiet ticks, and
reflection-allowed rows. The report retains at most 1,024 latest due-window
rows and reports evictions. It is process-local and is not registered in the
metric catalog or serialized into a scientific result. A boundary that is
committed but not finalized is not evidence.

## Limits and operational notes

- Scheduler receipt: 4,096 owner rows; 1 MiB canonical bytes.
- Analytics buffer: 8 MiB canonical decision bytes per window.
- Analytics report: 1,024 retained rows; evictions reported.
- Default history-archive commit segment: 2 MiB, enough for a maximum receipt
  plus the tagged commit envelope. An undersized explicit limit rejects that
  segment atomically; sealed legacy archives stay readable.
- No capacity, throughput, or timing certification is implied. Qualification
  covers correctness, persistence, replay, and fault handling only.

See [Configuration](configuration.md) for the envelope keys,
[Development](development.md) for verification commands, and
[Event-driven cognition](event-driven-cognition.md),
[Cognitive level of detail](cognitive-lod.md), and
[Routine policies](routine-policies.md) for the composed treatments.
