# Causal interventions (V4-65)

V4-65 adds a researcher-only boundary treatment on top of forked replay. One
deterministic-fake parent is finalized through a verified prefix `[0,F)`, then a
control child and one or more treatment siblings continue the ordinary suffix
`[F,H)` from the same checkpoint. The only difference between siblings is one
typed exogenous change applied by the trusted simulation authority at `F`.

This is not an in-world action. No researcher intervention is decoded as an
`AgentCommand`, written as testimony, or stored as an objective event in the
parent. The child's ordinary observations, actions, and events after `F` may
reflect the deliberately different child world.

## Authority boundaries

| Layer | Owner | Persists |
|---|---|---|
| Prefix replay and owner checkpoints | `simulation` / `WorldEngine` | Parent run history only |
| One boundary treatment | `world._causal_boundary` via `WorldEngine.prepare_causal_fork_boundary` | Child-local objective base and a metadata receipt |
| Fixtures, endpoints, comparison | `experiments.causal_intervention_*` | Detached evidence only |
| Local execution and publication | `research_runner.causal_intervention_*` | Immutable files under the artifact root |

The intervention payload is research metadata. Receipts and logs contain safe
IDs, codes, ticks, and digests, never record marks, owner evidence, or model
payloads. `verify` and `compare` never run cognition.

## Registered presets

`palimpsest-matrix causal-interventions list` is the source of truth. Presets
fix the fixture, `F`, `H`, endpoint, and the closed alias table:

| Preset | Treatment meaning | Primary endpoint |
|---|---|---|
| `archive-loss@1` | Destroy one founder-list knowledge repository and release its records at the same location. | Repository member retrievals after `F`. |
| `record-change@1` | Replace only the marks of one live durable record after canonical digest proof. | Whether the target record still carries the preset reference mark digest at `H`. |
| `technology-source@1` | Preserve one damaged technology-bearing record to `INTACT`, or tombstone it natively. | Target record intact at `H`. |
| `institution-membership@1` | Grant or revoke one physical access eligibility for a founder-list repository fixture. | Successful repository operations by the named agent. |
| `mediator-removal@1` | Apply terminal body state to one narrowly qualified fixture mediator. | Valid mediation speech acts in the suffix. |
| `route-closure@1` | Install one `CLOSED` row on an existing open undirected edge at `F`. | Journeys started on that edge at `F`. |
| `disease-introduction@1` | Seed one latent condition in the existing abstract epidemic channel. | Distinct agents entering the active phase in `[F,H)`. |
| `infrastructure-removal@1` | Destroy one live by-ID infrastructure asset through the native zero-integrity seam. | Journeys arrived on the asset's edge in `[F,H)`. |

Membership is **physical repository access eligibility**, not organization or
institution membership. Record marks are objective tokens, not meaning.
Technology survival does not imply retained knowledge or performability.
A measured zero is a real zero for complete evidence; it is not missing data.

## CLI

Every command writes machine-readable JSON on stdout and safe diagnostic codes
on stderr. Exit `0` is a valid operation (including scientific exclusions), `2`
is an invalid input or identifier, and `1` is failed technical execution,
failed verification, or a storage conflict.

```bash
uv run palimpsest-matrix causal-interventions list

uv run palimpsest-matrix causal-interventions run \
  --spec study.json \
  --artifact-root .research/causal \
  --code-revision "$(git rev-parse HEAD | cut -c1-12)"

uv run palimpsest-matrix causal-interventions inspect \
  --artifact-root .research/causal --ensemble-id <digest>
uv run palimpsest-matrix causal-interventions verify \
  --artifact-root .research/causal --ensemble-id <digest>
uv run palimpsest-matrix causal-interventions compare \
  --artifact-root .research/causal --ensemble-id <digest>
uv run palimpsest-matrix causal-interventions resume \
  --artifact-root .research/causal --ensemble-id <digest>
```

A minimal record-change study:

```json
{
  "schema": "causal-intervention-spec-v1",
  "preset_id": "record-change@1",
  "seeds": [23, 47],
  "arms": [
    {"arm_id": "control", "label_code": "CONTROL", "payload": null},
    {
      "arm_id": "change",
      "label_code": "CHANGE",
      "payload": {
        "kind": "replace_record_marks",
        "artifact_id": "record-source",
        "expected_marks_sha256": "<sha256 of the preset reference marks>",
        "replacement_marks": ["causal_alt_one"]
      }
    }
  ]
}
```

`run` freezes the ensemble identity before execution. The ensemble digest is
derived from the strict spec, preset revision, provenance, fixture fingerprint,
ticks, endpoint method, and payloads; parent and child run IDs are derived from
it with domain separation. `resume` re-executes only assignments that have no
terminal artifact under the same frozen identity. `verify` recomputes every
retained primary endpoint from objective events and terminal state; a changed
stored scalar fails even if its document is rehashed.

## Artifact layout

```text
<artifact-root>/<ensemble-id>/
  ensemble.json
  prefixes/<parent-id>/objective.json
  prefixes/<parent-id>/prefix.json
  branches/<child-id>/boundary.json
  branches/<child-id>/objective.json
  branches/<child-id>/completion.json | failure.json
  reports/<report-digest>.json
```

All writes are atomic no-clobber publishes under one POSIX lock. Identical
retries adopt existing bytes; different bytes fail closed. Prefix evidence is
sealed last, so an interrupted prefix is not a successful prefix. Reports are
immutable and addressable by their own digest. The default caps are 16 MiB per
objective artifact and 256 MiB per study.

## Interpretation

Each treatment-minus-control pair keeps one independent block per numeric seed.
`compare` reports the paired mean difference and pointwise 95% Student-t
interval when at least two seeds are retained, a descriptive value with one
seed, and no estimate with none. Excluded or failed assignments stay in the
denominator; they are never silently treated as zero. Reports are provisional
while any assignment lacks a settled terminal disposition.

Results are conditional on the preset's endpoint, coverage, and retained
matched seeds. They do not infer emergence, causal mediation, or an in-world
motive. A route closure is one tick of objective topology, not a policy; a
mediator death is body state, not institutional succession; a disease seed is
one private condition, not a diagnosis.

## Explicit exclusions

V1 intentionally does not support arbitrary existing historical runs, nested or
adaptive forks, multi-intervention arms, live or recorded provider carry, durable
owner restart, HTTP or SQL fixture mutation, global affiliation edits, or
organization-authored interventions. Owner continuity is checked against the
process-local checkpoint at execution and reconstruction; `verify` proves the
objective prefix, the single boundary derivation, the suffix, and the primary
endpoint from retained evidence.

## See also

- [Historical contingency](historical-contingency.md)
- [Statistical experiments](statistical-experiments.md)
- [Architecture](architecture.md)
- [Development](development.md)
