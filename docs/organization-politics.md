# Organization politics

[← Institution networks](institution-networks.md) · [Back to README](../README.md) · [Organization lineage →](organization-lineage.md)

Detached analysis-only composition owned by V4-43. Opt-in capture over an
ordinary finalized run produces a programmatic
`organization-politics-report-v1` with five disagreement kinds and
faction-like patterns. There is no political-party type, binding vote,
organization actor, or feedback into cognition.

## Issue kinds

| Kind | Qualifying evidence |
| --- | --- |
| `competing_proposals` | Distinct open proposal refs on the same anchored issue with cross-opposed current-revision positions |
| `role_competition` | Distinct nominees for one aligned role plus an independent challenge |
| `resource_dispute` | Authorize vs revoke (or equivalent oppose) on the same scoped item/resource anchor |
| `succession_dispute` | Uncontested incumbent, objective death of that person, then distinct post-death nominees |
| `procedural_conflict` | Opposed invoke-procedure stances on the same artifact procedure ref |

Coverage reasons are closed: `ambiguous_organization`, `unresolved_anchor`,
`unresolved_revision`, `shared_or_relayed_root`, `pruned_context`,
`insufficient_evidence`, and `analysis_work_limit`. Missing or excluded
evidence never invents agreement.

## Faction-like patterns

A pair qualifies only when both lanes hold in the same window:

1. Reciprocal positive `Helped` receipts between the two actors.
2. Aligned, active, explicit positions on at least one shared open proposal
   revision.

Either lane alone is insufficient. Patterns are analytical clusters, never
parties, rosters, or actors with authority. Alliance-only and alignment-only
pairs appear as coverage exclusions, not findings.

## Programmatic capture

Capture is off by default. Trusted research code opts in once:

```python
from experiments.organization_politics_capture import (
    run_with_organization_politics_capture,
)
from analysis.organization_politics_report import (
    encode_organization_politics_report,
)

captured = await run_with_organization_politics_capture(runner, capture=True)
if captured.report is None:
    # disabled, unsupported, unavailable, or report_error
    ...
else:
    payload = encode_organization_politics_report(captured.report)
    # callers may save bytes; nothing is auto-persisted
```

Requires a fresh empty-history runner with organizations enabled and horizon in
`32..512`. Capture never installs an arbiter, stop selector, or observer mode,
and never calls full-history `export_events()`. Capture-off and capture-on
preserve committed execution and `objective_state_hash` parity on the
`institutions-combined-v56` fixture.

| Status | Meaning |
| --- | --- |
| `available` | Sealed inputs produced a validated report (including covered-empty) |
| `disabled` | Caller left `capture=False` |
| `unsupported` | Runner/config cannot host politics capture |
| `unavailable` | Short run, scientific abort, or sealed intake failure |
| `report_error` | Composition/encoding failed; no partial report bytes |

Schema: `organization-politics-report-v1`. Policy: `organization-politics.v1`.
Windows are half-open 32-tick spans from tick 0. Intake caps: 32,768 receipts,
65,536 scope rows, 16 MiB sealed input, 2 MiB encoded report. At most sixteen
windows.

## Interpretation limits

- Controlled injected schedules prove the mechanism; they are not autonomous
  emergence quotas.
- Testimony and physical receipts stay separately typed; speech alone never
  grants permission or office occupancy.
- Shared or relayed declaration roots are excluded, not treated as independent
  camps.
- Covered-empty windows publish denominators; unavailable/error paths return no
  report.
- No claim of party identity, winner, legitimate succession, or irreversible
  political rupture.

## Verification

Focused commands live in [Development](development.md). Pins remain runner
default v4 / latest opt-in v63, result v2, 45 commands, 73 observer semantics,
275 metric families, Alembic `0017`, `/v1`, `observer-protocol-v1`.

## See Also

- [Institution networks](institution-networks.md)
- [Organization lineage](organization-lineage.md)
- [Development](development.md)
