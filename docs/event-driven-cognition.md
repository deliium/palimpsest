# Event-Driven Cognition

[← Cognitive level of detail](cognitive-lod.md) · [Back to README](../README.md)

Event-driven cognition is an opt-in experiment treatment. It screens each
live owner's ordinary, redacted observation before cognition preparation.
Quiet owners stay registered and produce no proposal, command, pending
finalization, or owner receipt for that tick. The engine still commits every
tick, including ticks with no submissions. Physiology, exposure, journeys,
population changes, and objective goal checks continue.

## Configure a run

```python
from dataclasses import replace

from experiments.matrix_factors import matrix_reference_fixture_base
from simulation.event_driven_cognition import EventDrivenCognitionSpec
from simulation.runner_serialization import decode_runner_config, encode_runner_config

base = matrix_reference_fixture_base(max_ticks=32)
config = replace(base, event_driven_cognition=EventDrivenCognitionSpec(max_idle_ticks=8))
payload = encode_runner_config(config)
assert decode_runner_config(payload).wire_schema_version == "runner-config-v65"
assert encode_runner_config(decode_runner_config(payload)) == payload
```

The v65 wire envelope has two exact JSON shapes. `"…"` below stands for the
entire canonical, unwrapped domain config object; use the encoder to populate
it. All three scheduler fields are required on the wire.

```json
{
  "schema_version": "runner-config-v65",
  "base_config": "…",
  "event_driven_cognition": {
    "max_idle_ticks": 16,
    "urgent_need_threshold": 75,
    "critical_health_threshold": 35
  }
}
```

With [cognitive LOD](cognitive-lod.md), add the existing LOD object as a
sibling:

```json
{
  "schema_version": "runner-config-v65",
  "base_config": "…",
  "event_driven_cognition": {
    "max_idle_ticks": 16,
    "urgent_need_threshold": 75,
    "critical_health_threshold": 35
  },
  "cognitive_lod": {
    "default_schedule": [{"start_tick": 0, "level": "low"}],
    "founder_overrides": []
  }
}
```

Neither v64 nor v65 can be nested as `base_config`. Omit `cognitive_lod` when
unused. Omit `event_driven_cognition` from the domain object by leaving the
Python option at `None`; the encoder then emits the existing bare or v64
format and keeps per-tick owner invocation. The domain config still selects
replay and subjective finalization versions. Opting in changes the config and
cognition fingerprints while retaining the supplied stochastic identity.
For `/v1` control requests, send the v65 wire label, the canonical payload,
and the SHA-256 of the posted bytes through the existing config fields.

## When an owner wakes

Every matching reason is counted once, and an owner invokes cognition at most
once on that observation. Transition comparisons use the preceding finalized
observation of that owner, including observations on idle ticks.

| Reason | Cue |
|---|---|
| First observation | A founder or a newly admitted owner is screened for the first time. |
| Threat | Fresh observed attack as target or witness, including a miss; own health fell by at least 5; or a local hazard kind became visible. |
| Urgent drive | Own hunger, thirst, or fatigue is at least `urgent_need_threshold`, or health is at most `critical_health_threshold`. Both thresholds are inclusive integers in `1`–`99`; urgency wakes the owner every tick while it holds. |
| Social interaction | Fresh communication addressed to the owner by someone else, or a fresh received give, help, feed, or transport that did not fail. |
| Important observation | Own observed journey arrival/end; fresh observed death as target or witness; symptoms first show `unwell`; or own location or lifecycle stage changes. |
| Goal transition | An owner goal is added or removed, or its status changes. Progress alone does not wake cognition. |
| Environmental change | Weather condition, season, temperature band, local hazard kinds, or visible resource kinds with positive quantity change. Day phase, exact stock quantities, and revision churn are excluded. |
| Scheduled reflection | The native elapsed trigger and minimum gap are due, and the current fidelity permits reflection. An elapsed probe is paced by the effective interval even when it produces no operations. |
| Maximum idle | `max_idle_ticks` have elapsed since the last finalized invocation. It is an integer in `1`–`1024`, measured in absolute ticks. |
| Self unavailable | An absent self body uses the ordinary runtime path; body comparisons resume when both adjacent observations have a self body. An observed death still terminates the runtime. |

Fresh projected delivery and occurrence cues are from the immediately
preceding committed tick. A command committed at tick N can wake an idle
recipient at N+1 when the cue is observable. There is one resolution round
per tick and no queue of make-up cognition.

## Fidelity, continuity, and recovery

- The scheduler checks the current LOD directive before starting cognition.
  Urgency, other event cues, and the idle backstop can wake at any level.
  Scheduled reflection can wake on HIGH or a due MEDIUM pass when the native
  policy allows it. The normal LOD limits then apply inside any invocation.
- Skipping preparation avoids work such as owner store snapshots, memory
  retrieval, and provider calls. Each tick still projects observations. Idle
  ticks retain the same owner identity, memories, beliefs, and runtime.
- The proposal-replacement intervention arbiter is incompatible with this
  treatment. Same-config process-local forks and complete runtime checkpoints
  at finalized boundaries retain wake state. Objective replay stays available
  independently and has no scheduler state.
- A fresh durable run is supported. Same-process recovery can continue an
  interrupted attempt when the exact applied result and acknowledgements can
  be established. After process loss, objective history and pending rows alone
  cannot resume event-driven execution; cold control requests return
  `finalization_recovery_required` rather than reset cadence.
- A finalized tick emits one DEBUG aggregate with the live, awake, and idle
  counts and counts by reason. An owner with multiple reasons contributes once
  to the awake count. LOD capture records actual invocations only. A finalized
  all-idle tick has an empty owner frame, contributes to tick coverage, and
  cannot imply a level transition across the gap in an owner's invocations.

## Controlled comparison

With eight quiet owners, 32 finalized ticks, and `max_idle_ticks=8`, native
execution made **256 preparations and recall-stage entries**. Event-driven
execution made **32 of each**, at ticks 0, 8, 16, and 24, with 28 all-idle
ticks. Both arms completed the same objective horizon. A separate addressed
delivery test woke an idle recipient on the next visible tick even at LOW
fidelity. An assisted-provider test observed provider calls on awake ticks
and none on idle ticks.

The quiet arms committed 768 and 544 objective events respectively, including
256 and 32 ordinary `Wait` actions. The opt-in arm recorded eight first
observations and 24 maximum-idle wakes; no other wake reason fired.

Run the controlled checks with
`uv run pytest tests/unit/test_event_driven_cognition_experiment.py`.
Skipped actions can change trajectories, and a busy world can wake every
owner. These counts measure work in the fixture; they establish neither
throughput nor population capacity.

## See Also

- [Configuration](configuration.md) — accepted runner versions and feature gates
- [Cognitive level of detail](cognitive-lod.md) — per-invocation work limits
- [Routine policies](routine-policies.md) — familiar-action shortcuts on eligible wakes
- [Persistence](persistence.md) — replay, checkpoints, and pending recovery
