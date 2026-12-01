# Organization lineage

[← Organization politics](organization-politics.md) · [Back to README](../README.md) · [Development →](development.md)

Detached historical organization continuity owned by V4-44. Agents may attribute
`split`, `merge`, `dissolve`, `create_successor`, and `absorb` acts through
ordinary `Talk`/`Tell` (`org_ln_v1`). Opt-in capture seals finalized owner
evidence into an immutable `organization-lineage-snapshot-v1`. Continuity never
copies legitimacy, mandates, recognized authority, permissions, or physical
holdings, and never feeds cognition.

## Lifecycle declarations

| Act | Cardinality | Historical reading |
| --- | --- | --- |
| `split` | 1 predecessor → 2–3 successors | Branching into later distinct concepts |
| `merge` | 2–3 predecessors → 1 successor | Convergence into a later distinct concept |
| `dissolve` | 1 predecessor → 0 successors | Attributed cessation (not aging or missing coverage) |
| `create_successor` | 1 predecessor → 1 later successor | Continuation claim; predecessor may remain |
| `absorb` | 1–3 absorbed → 1 existing survivor | Absorber keeps its identity |

Build one relation atom with
`agents.cognition.organization_lineage_communication.organization_lifecycle_relation`.
Speech visibility uses finalized boundary `t+1` for occurrence `t`. A
retrospective declaration may set effective tick `e <= t` for evidence matching
without backdating visibility.

## Capture and publication

Capture is off by default. Trusted research code opts in once:

```python
from experiments.organization_lineage_capture import (
    run_with_organization_lineage_capture,
)
from experiments.organization_lineage_publication import (
    publish_organization_lineage,
)
from persistence.organization_lineage_filesystem import (
    create_organization_lineage_publisher,
)

captured = await run_with_organization_lineage_capture(runner, capture=True)
if captured.snapshot is None:
    # disabled, unavailable, or calculator failure
    ...
else:
    publisher = create_organization_lineage_publisher(organization_root)
    publish_organization_lineage(captured, publisher)
```

Requires a fresh empty-history runner with `organizations=True` and horizon
`1..512`. Capture never installs an arbiter, stop selector, or observer mode.
Capture-off and capture-on preserve committed execution digests on the
representative organization configuration.

| Status | Meaning |
| --- | --- |
| `complete` | Contiguous sealed prefix through the committed horizon |
| `partial` | Surviving contiguous prefix after a sealed gap or cap |
| `disabled` | Caller left `capture=False` |
| `unavailable` | Unsupported runner, scientific abort, missing baseline, or snapshot failure |

Schema: `organization-lineage-snapshot-v1`. Store:
`organization-lineage-store-v1` under
`<organization_root>/organization-lineage-v1/<sha256(run_id)>/snapshot.json`.
One immutable publication per run; identical retries succeed, conflicting bytes
fail closed. Legacy `organization-snapshot-v3` remains byte-identical and
separate.

## Historical queries

Authorized researchers with `SUBJECTIVE_DEBUG` may read:

- `GET /v1/simulations/{run_id}/organizations/historical-lineage`
- `GET /v1/simulations/{run_id}/organizations/historical-lineage/{node_id}`

Both accept `as_of` (finalized boundary; default last covered), `limit`, and
`cursor`. Node history also accepts
`view=transitions|records|resources|roles|membership_claims|physical_facts`
plus transition-only `direction`, `kind`, and `depth`. Responses separate
`ticks_committed` from `last_covered_boundary`. Coverage folds owner status
deltas only through `as_of`.

Node IDs are opaque `orgln-` digests qualified by owner. Report statuses
(`owner_observed`, `evidenced`, `declared`, `unresolved`) describe evidentiary
footing only. Legacy `/organizations/lineage` and Lineage Explorer contracts
are unchanged.

## Continuity versus legitimacy

- Structural predecessor/successor edges do not transfer legitimacy or office.
- Carried membership/resource/record evidence stays attributed as
  `carried_or_unverified` unless independently evidenced.
- Objective physical associations are separate observations; copies are not
  transfers.
- Ending a run or losing owner coverage never invents dissolution.

## V4-57 first-observation selector

`GET .../organizations/historical-lineage` accepts an optional
`first_seen_boundary` (nonnegative, no later than the resolved `as_of`). It is
applied before slicing and returns only nodes whose first observation is exactly
that boundary. The coverage fold and `as_of` semantics are unchanged. The
selector joins the cursor fingerprint only when supplied, so legacy queries and
cursors remain byte-compatible. Cursors cannot be replayed under a different
boundary.

## Verification

Focused commands live in [Development](development.md). Pins remain runner
default v4 / latest opt-in v63, result v2, 45 commands, 73 observer semantics,
275 metric families, Alembic `0017`, `/v1`, `observer-protocol-v1`.

## See Also

- [Organization politics](organization-politics.md)
- [Lineage explorer](lineage-explorer.md)
- [Development](development.md)
