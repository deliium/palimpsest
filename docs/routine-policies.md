# Routine Policies

[← Event-driven cognition](event-driven-cognition.md) · [Back to README](../README.md)

Routine policies are an opt-in cognition work-reduction treatment. When an
owner repeats an ordinary familiar action successfully three times inside the
bounded window, a matching observation may select that action directly instead
of running imagination, motivation, intention selection, and planning. The
owner still runs perception, recall, self/goal/emotion preparation, normal
proposal binding, effective-command finalization, and ordinary engine
admission. A routine is never omniscient: it uses only the owner's own earlier
witnessed actions and the current redacted observation.

## Configure a run

```python
from dataclasses import replace

from experiments.matrix_factors import matrix_reference_fixture_base
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner_serialization import decode_runner_config, encode_runner_config

base = matrix_reference_fixture_base(max_ticks=32)
config = replace(base, routine_policy=RoutinePolicySpec())
payload = encode_runner_config(config)
assert decode_runner_config(payload).wire_schema_version == "runner-config-v66"
assert encode_runner_config(decode_runner_config(payload)) == payload
```

`RoutinePolicySpec` is fixed to `routine-policies.v1`; it exposes no targets,
preferences, seeds, or tuning controls. The domain `schema_version` stays
whatever accepted base the caller supplied (normally `runner-config-v4`).

The v66 wire envelope always carries `routine_policy` and may independently
carry `cognitive_lod` and `event_driven_cognition`. `"…"` stands for the same
canonical, unwrapped base object produced by the encoder:

```json
{
  "schema_version": "runner-config-v66",
  "base_config": "…",
  "routine_policy": {"policy_id": "routine-policies.v1"}
}
```

```json
{
  "schema_version": "runner-config-v66",
  "base_config": "…",
  "routine_policy": {"policy_id": "routine-policies.v1"},
  "cognitive_lod": {
    "default_schedule": [{"start_tick": 0, "level": "low"}],
    "founder_overrides": []
  },
  "event_driven_cognition": {
    "max_idle_ticks": 16,
    "urgent_need_threshold": 75,
    "critical_health_threshold": 35
  }
}
```

v64/v65/v66 cannot be nested as `base_config`. Leaving `routine_policy` at
`None` preserves the previous bare/v64/v65 selection and bytes. No capability
flag, command, event, replay/codec pair, result schema, observer semantic,
metric family, API route, or SQL migration is added.

Shortcuts execute only on audited base versions `v4`, `v5`, `v6`, `v7`, `v13`,
and `v22` with V2/V3/V4 capability flags off and reviewed per-agent strategy
defaults. The envelope remains valid on other bases; those bases keep the rich
path. Explicit proposal-replacement arbiters fail closed when routines are
enabled. Specialized social, science, and decision strategies keep the rich
path in this version.

## Supported actions

A key is the action class, exact origin location, and action selector. A key
qualifies after three confirmations with source ticks in the last 128 ticks,
including at least one observation with the current structural context and
goal focus. Confirmations require the owner's own `APPLIED` admission plus the
next consecutive observation; admission is not proof of success.

| Action | Grounding | Next-observation confirmation |
|---|---|---|
| Commute `Move(destination)` | Observed adjacent exit, no active journey, no advertised duration, route absent/open. | Actor `move` to that destination and the owner's observed location is the destination. |
| Routine work `Harvest(recipe, resource)` | Supported owner recipe belief and fresh positive visible stock. | Actor `resource_harvested` with matching recipe/resource and `success=True`. |
| Maintenance `Repair(recipe, structure)` | Supported recipe belief, damaged visible target, held inputs. | Actor `structure_repaired` with matching recipe/structure, `success=True`, and rising integrity. |
| Ordinary eating `Eat(item)` | Hunger at least 35; a held visible FOOD item. | Actor `eat` for that item and the item is absent from inventory afterwards. |
| Ordinary sleeping `Sleep()` | Fatigue at least 35 and not traveling. | Actor `sleep` and observed fatigue decreased. |

Multiple eligible keys escalate as ambiguous. Multiple held FOOD items resolve
by stable item id. A shortcut hit never adds training evidence; only native
successes train. Over time, at most eight keys are retained per owner, with at
most three confirmations each; the least-recently confirmed key is evicted
first.

## Escalate to richer cognition

A hard veto runs the ordinary configured decision path exactly once on that
observation. Escalation reasons are evaluated in fixed order:
`unexpected_result`, `danger`, `social_input`, `novel_observation`,
`goal_conflict`, `reflection_due`, `refresh_due`, then need pressure.

- **Unexpected result**: an unresolved prior routine outcome, or a rejected
  admission, retires the key and vetoes the current tick.
- **Danger**: a fresh observed attack or death, any visible hazard, a new
  `unwell` cue, critical health, or a health drop of at least five.
- **Social input**: a fresh addressed communication, or fresh visible
  hostility. Incoming speech is a reason to inspect, not a truth oracle.
- **Novel observation**: a changed bounded structural signature at a known
  location, or input that overflows the bounded signature. Quantity,
  integrity, day phase, revisions, cheap physiology, own inventory ids, and
  travel between already learned origins are not novelty.
- **Goal conflict**: changed active/suspended goal set, changed focus, multiple
  foci, or explicit `COMPETES_WITH` relations.
- **Reflection/refresh**: a native scheduled-reflection due tick, or four
  consecutive routine invocations.
- **Need pressure**: any hunger/thirst/fatigue at 75, or a non-addressed need
  at 35 (eating addresses hunger, sleeping addresses fatigue; no shortcut
  addresses thirst).

With [event-driven cognition](event-driven-cognition.md), a relevant routine
may add a fresh wake cue for a new result, threat, social input, novelty,
goal transition, or environmental change. A steady veto still blocks a
shortcut for an owner who is awake but does not itself wake an idle owner.
With [cognitive level of detail](cognitive-lod.md), a shortcut runs at any
level and the ordinary LOD directive still applies to fallback invocations.

## Continuity and limits

Routine history is finalized, bounded, owner-local, and process-local. A
partially staged tick never publishes history; an aborted tick is neither a
success nor avoided work. Export of a runtime or fork checkpoint is refused
while an attempt is unresolved. Supported checkpoints carry an exact policy
identity and sorted owner rows; same-config forks change run identity, never
owner evidence or ticks. Cold objective-only continuation fails closed because
subjective routine history cannot be reconstructed from objective history.

This version supports immediate, local actions only. Delayed travel,
multi-tick production, and specialized cognition strategies use the ordinary
path. Routines do not transfer between owners, are not seeded by configuration,
and never bypass admission or finalization.

## Measured evidence

The controlled commute comparison (one owner, two adjacent locations, stable
low needs, twelve finalized ticks) ran the same seed and world for a native
arm and a routine-enabled arm:

| Measure | Native | Routine-enabled |
|---|---|---|
| Finalized ticks | 12 | 12 |
| Cognition invocations | 12 | 12 |
| Imagination-stage entries | 12 | 7 |
| Routine shortcuts | 0 | 5 |

Both arms produced the same finalized objective state hash on this fixture; the
treatment changed how the same command was selected, not the committed world.

Policy-level tests cover all five action forms, rejected admissions, stale or
witness-only receipts, context and focus mismatch, bounded eviction, and the
five disruption classes. Real-runner coverage in this landing exercises
commute, harvest, repair, eat, and sleep shortcuts, combined LOD and scheduler
composition, and danger, social-input, and goal-conflict escalation against
trained owner state. Unexpected-result and novelty escalation are verified at
the policy boundary; a provider-call spy for assisted prospective ranking had
no usable rollout in the controlled fixture, and cold-restart integration plus
Compose/Godot lanes remain unexecuted. None of those unexecuted lanes is
claimed.

## See also

- [Configuration](configuration.md)
- [Cognitive level of detail](cognitive-lod.md)
- [Event-driven cognition](event-driven-cognition.md)
- [Architecture](architecture.md)
