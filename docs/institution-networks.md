# Institution networks

[← Collapse and recovery](collapse-recovery.md) · [Back to README](../README.md) · [Organization politics →](organization-politics.md)

Detached analysis-only composition owned by V4-42. Opt-in capture over an
ordinary finalized run produces a programmatic `institution-network-report-v1`
with evidence-qualified provider → consumer edges across five lanes, structural
exposure summaries, and labeled cascade projections. There is no organization
mortality flag, composite severity score, or world authority.

## Lanes

| Lane | Grounding |
| --- | --- |
| `resources` | Exact material transfer / contribution receipts |
| `records` | Repository deposit then retrieval by distinct actors |
| `roles` | Recognized representation mandate plus scoped implementation |
| `skills` | Teaching provenance then recipe use by a learner |
| `services` | Attributable benefit / maintenance service receipts |

Edges point **provider → consumer** and are keyed by exact
`(consumer_id, lane, requirement_key)` demand slots. Several providers for one
slot are alternatives. Self-provision is retained as fallback, not as an
inter-node edge.

## Qualification

| Class | Meaning |
| --- | --- |
| `used` | Receipt-backed delivery without matching necessity |
| `required` | Ordinary missing-input failure then later success with that input |
| `controlled_required` | Audited paired withholding only |
| `closed` alternatives | Complete lane coverage plus exhaustive study inventory |
| `open` / `unknown` | Gaps that could hide substitutes; never assert projected loss |

Structural exposure counts latest-window inter-node reachability. Projected
loss requires a necessary slot and a closed exhausted provider set. Unknown
substitutes yield `unresolved_exposure` without downstream propagation. Bundle
input→output bindings are explicit study workflow assumptions.

## Programmatic capture

Capture is off by default. Trusted research code opts in once:

```python
from experiments.institution_networks_capture import (
    run_with_institution_network_capture,
)
from analysis.institution_networks_report import encode_institution_network_report

captured = await run_with_institution_network_capture(
    runner,
    capture=True,
    # optional: baseline_end=96, seed_ids=(...), study=InstitutionStudySpec(...)
)
if captured.report is None:
    # disabled, unsupported, unavailable, or report failure
    ...
else:
    payload = encode_institution_network_report(captured.report)
    # callers may save bytes; nothing is auto-persisted
```

Requires a fresh empty-history runner with organizations enabled and horizon in
`1..512`. Capture never installs an arbiter, stop selector, or observer mode,
and never calls full-history `export_events()`. Capture-off and capture-on
preserve committed execution and `objective_state_hash` parity on the
`institutions-combined-v56` fixture.

Schema: `institution-network-report-v1`. Policy: `institution-networks.v1`.
Baselines use non-overlapping 32-tick windows; version 1 examines
`[end-64, end)` with `baseline_end >= 64`. Hypothetical seeds and observed
interruptions remain separately labeled. At most sixteen observed scenarios
fit under a 2 MiB report budget.

## Interpretation limits

- Transfer is not necessity: use-only rows stay inspectable.
- Observed interruption evidence is not the same as a hypothetical cascade.
- Surviving alternate or self providers block projected waves.
- Study workflow assumptions never masquerade as empirically verified gates.
- Empty or unsupported capture cannot invent zero-risk resilience.
- No claim of irreversible institutional death or historical causality.

## Verification

Focused commands live in [Development](development.md). Pins remain runner
default v4 / latest opt-in v63, result v2, 45 commands, 73 observer semantics,
275 metric families, Alembic `0017`, `/v1`, `observer-protocol-v1`.
