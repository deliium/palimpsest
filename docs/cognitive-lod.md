# Cognitive Level of Detail

[← Persistence](persistence.md) · [Back to README](../README.md) · [Event-driven cognition →](event-driven-cognition.md)

Cognitive level-of-detail (LOD) is an opt-in experimental treatment that changes
how much optional cognition an owner invocation performs. It never replaces the
owner, its identity, its memories, or its beliefs. With LOD alone, every live
eligible owner still observes, interprets, submits an ordinary command, and
finalizes ordinary evidence on every tick. With
[event-driven cognition](event-driven-cognition.md), the scheduler selects
which owners invoke; LOD then applies to those invocations. The combined
`runner-config-v65` envelope carries both options as siblings. A finalized
all-idle tick has an empty LOD frame, and an owner absent on an intervening
tick has no observed level transition across it.

## Levels

| Level | Expanded cadence | Recall cap (due / between) | Prospective branches × depth | ToM | Reflection | Provider |
|---|---|---|---|---|---|---|
| `high` | Every tick | Native | Native | Native | Native | Native |
| `medium` | Every second tick | 4 / 2 | 4 × 2 | First two new cue subjects when due; held between | Deterministic when due; skipped between | Off |
| `low` | Every fourth tick | 1 / 1 | 2 × 1 | Held | Skipped | Off |

Caps are upper bounds intersected with the run's native policy, budget, and
request limits. Lower levels suppress retrospective counterfactual generation
and non-prospective imagination remains available between expanded passes.
Native-disabled stages are never re-enabled.

## Versioning

LOD uses `runner-config-v64` as an outer wire envelope only:

```json
{
  "schema_version": "runner-config-v64",
  "base_config": {"schema_version": "runner-config-v55", "...": "..."},
  "cognitive_lod": {
    "default_schedule": [
      {"start_tick": 0, "level": "high"},
      {"start_tick": 24, "level": "low"}
    ],
    "founder_overrides": [
      {
        "agent_id": "agent-founder-1",
        "transitions": [
          {"start_tick": 0, "level": "medium"},
          {"start_tick": 12, "level": "high"}
        ]
      }
    ]
  }
}
```

- `base_config` is any exact accepted domain runner config. Keep its schema
  version: simulation, replay selection, and feature gates read the base value.
- Child run-control records and API schema diagnostics use the wire value
  `runner-config-v64`.
- A schedule is nonempty, starts at tick `0`, uses strictly increasing exact
  nonnegative ticks, and never repeats adjacent levels.
- An override replaces the entire default schedule for one configured founder.
  Later admissions use the default schedule and inherit no owner history.
- Ticks are absolute observation ticks; schedules do not adapt to load,
  proximity, or previous calls.

## Programmatic construction

```python
from dataclasses import replace

from agents.cognition.fidelity import CognitiveFidelityLevel
from simulation.cognitive_lod import (
    CognitiveLodSpec,
    CognitiveLodTransition,
)
from simulation.runner_serialization import encode_runner_config

config = replace(
    base_config,
    cognitive_lod=CognitiveLodSpec(
        default_schedule=(
            CognitiveLodTransition(0, CognitiveFidelityLevel.HIGH),
            CognitiveLodTransition(24, CognitiveFidelityLevel.LOW),
        )
    ),
)
payload = encode_runner_config(config)  # canonical runner-config-v64 bytes
```

An absent `cognitive_lod` field keeps legacy bytes, fingerprints, and native
execution exactly unchanged. Explicit `high` is native execution with a
distinct config and cognition fingerprint.

## Continuity

- The same owner runtime, memory service, belief store, and identity survive
  every transition in either direction.
- Held ToM models and epistemic attributions are not rewritten or evicted.
- Suppressed work is not a provider failure and never silently demotes a run.
- Pending finalizations recover without recomputing cognition. Existing
  checkpoint and fork support continues at the absolute tick.
- There is no catch-up invocation, no forced `Wait`, and no replay of missed
  deliveries.

## Research evidence

`experiments.cognitive_lod_capture.run_with_cognitive_lod_capture` runs the
native runner once and optionally returns a bounded
`cognitive-lod-report-v1` document:

- applied level per finalized owner invocation;
- expanded-due counts (a schedule marker, not proof that an optional stage ran);
- observed transitions only between adjacent captured ticks;
- committed and finalized extents, compact captured ranges, and explicit
  coverage status (`complete`, `partial`, or `unavailable`).

Capture is metadata-only and default off. Limits: 100,000 owner rows, 10,000
frames, 32 MiB canonical output. A sink failure yields `capture_sink_failed`;
quota rejection yields `capture_quota_exceeded`; row/count/tick mismatches yield
`capture_mismatch`. Capture never changes the native scientific result and
never reconstructs missing owner rows from the configured roster.

## Scope

- No adaptive scheduling, no per-tier model-price claim, and no second provider
  or model tier.
- LOD cannot grant a disabled stage.
- No full subjective restart guarantee beyond existing checkpoint support.
- No new API, persistence, event, replay, result, metric-catalog, observer, or
  migration authority.

V4-48's measured population baseline remains unchanged and capacity stays
unqualified. LOD results are treatment comparisons, not throughput or scientific
equivalence claims.

## See Also

- [Configuration](configuration.md) — exact runner versions and feature gates
- [Event-driven cognition](event-driven-cognition.md) — owner wake scheduling
- [Routine policies](routine-policies.md) — familiar-action shortcuts and escalation
- [Experiments](experiments.md) — trusted scenario and comparison composition
- [Persistence](persistence.md) — replay, checkpoints, and pending recovery
