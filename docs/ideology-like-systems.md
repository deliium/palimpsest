# Ideology-like systems

[← Organization lineage](organization-lineage.md) · [Back to README](../README.md) · [Development →](development.md)

Detached analytical detection of coherent, socially transmitted belief clusters
over native owner-scoped `Belief` and `SemanticBelief` records. V4-45 adds no
`Ideology` domain type, behavior controller, registry, capability flag, command,
event, route, metric-catalog family, or migration. The report is an in-process
typed value, `ideology-like-systems-report-v1`.

An "ideology-like system" here is only a researcher interpretation of repeated
cross-theme co-endorsement. A shared core is not automatically socially
transmitted, and a run does not have to contain one.

## Native evidence and researcher coding

Analysis reads:

- active `SemanticBelief` heads with their append-only revision history;
- actual legacy `Belief` snapshots with confidence at least `0.60`;
- committed addressed `Talked`/`Told` events and exact support links to
  communicated memory traces.

Legacy rows are lossy snapshots without typed values or history. A legacy
projection of a semantic belief is suppressed when the semantic head exists, and
legacy-only evidence can never justify exact uptake.

The researcher supplies a versioned codebook. Each entry maps one exact selector
to one atom `(theme, issue_id, value_id)`:

| Theme | Example interpretation |
| --- | --- |
| `legitimate_authority` | accepting a decision role as binding |
| `resource_distribution` | a rule for allocating scarce resources |
| `group_identity` | self-described affiliation |
| `acceptable_behavior` | a norm expectation |
| `social_organization` | a procedure for organizing group work |

A semantic selector is an exact `SemanticClaim`; a legacy selector is literal,
case-sensitive proposition text. One `issue_id` has exactly one theme. Selectors
with `observed`, `experienced_concept`, `counterfactual_alternative`, or
`cultural_narrative` predicates are rejected, as are opaque `claim:` / `v1|`
references. Uncoded claims are counted, never inferred. Codebook entries are
analyst-defined positions, not predicates and not a belief store.

```python
from memory import BeliefValueKind, ClaimSubject, ClaimSubjectKind, ClaimValue
from memory import SemanticClaim
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
)

codebook = BeliefThemeCodebook(
    entries=(
        BeliefThemeSelector(
            theme="legitimate_authority",
            issue_id="study-authority",
            value_id="council-binding",
            semantic_claim=SemanticClaim(
                subject=ClaimSubject(
                    kind=ClaimSubjectKind.CONCEPT, concept="council"
                ),
                predicate="decision_scope",
                value=ClaimValue(
                    kind=BeliefValueKind.TEXT, text_value="binding"
                ),
            ),
        ),
    )
)
```

Five illustrative study-authored entries use the same structured relation shape:

| Theme | `issue_id` | `value_id` | Concept subject | Predicate | Text value |
| --- | --- | --- | --- | --- | --- |
| `legitimate_authority` | `study-authority` | `council-binding` | `council` | `decision_scope` | `binding` |
| `resource_distribution` | `study-allocation` | `shared-pool` | `harvest` | `allocation` | `shared` |
| `group_identity` | `study-affiliation` | `river-band` | `household` | `belongs_to` | `river-band` |
| `acceptable_behavior` | `study-norm` | `share-first` | `meal` | `expected_order` | `share-first` |
| `social_organization` | `study-procedure` | `rotate-convenor` | `work-group` | `procedure` | `rotate-convenor` |

Each row is one `BeliefThemeSelector` with a `SemanticClaim`; the labels are study
choices, not project-wide categories. The digest covers compact canonical JSON of
sorted entries and exact selectors.

## Capture

Capture is programmatic and off by default. The wrapper only inspects finalized
boundaries and builds a report after ordinary execution completes.

```python
from experiments.ideology_like_systems_capture import (
    run_with_ideology_like_systems_capture,
)

captured = await run_with_ideology_like_systems_capture(
    runner, capture=True, codebook=codebook
)
if captured.report is None:
    ...  # disabled, unsupported, unavailable, or report_error
```

`capture=False` delegates once to `runner.run()` without validating the unused
codebook. Supported capture requires a fresh empty-history runner with a
32–512 tick horizon and a valid codebook. Unsupported horizons or non-fresh
runners delegate to the ordinary run and return `unsupported`.

| Status | Meaning |
| --- | --- |
| `available` | At least one complete window; no cap or source loss |
| `partial` | A report exists, but a cap or unavailable source data removes evidence |
| `unavailable` | Aborted/fatal/cancelled science, short run, or no analyzable window |
| `report_error` | The sealed prefix built, but report construction failed |
| `disabled` / `unsupported` | Ordinary execution was used |

A returned `CANCELLED` stop reason preserves the native result and yields
`unavailable`; a raised `asyncio.CancelledError` propagates. Capture failure never
changes the scientific result.

## Windows and cores

Windows are fixed 32-tick intervals `[s, e)` on the absolute tick axis. A window
requires all 33 finalized boundaries `s..e`. A trailing fractional window is
reported separately and never bridged.

At boundary `e`, each observed owner has an unambiguous coded atom set. An owner
holding conflicting values for one issue contributes neither value to a core for
that issue. Posting lists are formed per atom; every pair of atoms from different
themes supported by at least two owners seeds an extent. The core is the
intersection of the complete unambiguous portfolios of that extent. Identical
cores from different seed pairs are deduplicated. Overlapping and nested cores
are legal; bridge-linked groups are never unioned. Same-theme-only pairs never
form a core.

Cluster IDs are `ilc-` plus 32 lowercase hex characters of
`[run_id, codebook_digest, e, sorted_core]`. They identify analytical
observations and are never assigned to an agent.

## Five measures

1. **Coherence** — `sum(|core|)` over the extent divided by `sum(|P(owner)|)` over
   the same members, where `P` is that owner's unambiguous coded atom set.
   Reported in integer milli, rounded half up; zero denominator is `None`. This
   is shared coded content, not logical consistency or truth.
2. **Social clustering** — committed addressed `Talked`/`Told` dyads are
   deduplicated to unordered non-self pairs, including deliveries with no coded
   claim. For the complete-case cohort alive and observed at every boundary,
   report `within / (|M|·(|M|-1)/2)` and `cross / (|M|·|O|)`, plus a signed
   within-minus-cross milli contrast. Incomplete denominators return `None`.
3. **Transmission** — delivery is not uptake. Exact uptake requires the recipient
   to move from no active exact claim to an active `SemanticBelief` whose newly
   affirming revision has a positive support link to a communicated trace from
   that delivery. The trace must be communicated, not reconstructed or derived,
   must match creation/observation timing, and must carry the exact typed
   relation and transmission root. Competing roots or unresolved support
   downgrade to `unknown`. Deliveries are grouped by
   `(recipient, atom, declared_root)` after individual scoring; one representative
   per root is counted. The rate is
   `uptake_supported / (uptake_supported + delivery_only)`; `already_held`
   deliveries are excluded. `uptake_supported` describes one receiving tick and
   is not causal attribution.
4. **Persistence** — adjacent complete windows link when exact core Jaccard is at
   least `1/2` and the top match is unique and reciprocal. Ties and
   nonreciprocal conflicts are `ambiguous`. Unmatched rows are
   `newly_observed` / `no_matching_core`, never emergence or extinction.
   Episodes are forward-only chains of linked window observations; count and span
   (`32 × count`) describe observations, not uninterrupted belief holding.
   Stable content may persist through complete holder turnover. Gaps and
   incomplete structure censor lineage.
5. **Change** — for each linked pair: retained/added/dropped atoms, same-issue
   value replacements, atom and member Jaccard, joined holders, left holders, and
   separately, holders who left the observed population. An owner leaving the
   population is not the same as a continuing owner leaving the cluster. V1 does
   not infer split or merge.

A cluster is `transmission_observed` only with at least one supported intra-extent
uptake. Otherwise it is `unknown` when evidence is incomplete, right-censored, or
legacy-only, and `not_observed` otherwise. Shared content and delivered speech
alone remain `not_observed` / `delivery_only`.

## Bounds

Per boundary: 256 living owners, 4,096 native belief heads, 1,024 addressed
deliveries, 512 history reads, 4,096 distinct memory lookups, 32,768 materialized
revisions, and 4,096 activation witnesses. Overflow rejects that boundary rather
than truncating it. Across a report: 4,096 cluster observations and 65,536
owner–atom source references; adding a window that would exceed either cap omits
it and the rest and records `analysis_cap`. Capture retains at most 32,768
delivery rows, 131,072 atomic evidence rows, and 16 MiB of canonical evidence.

## Interpretation limits

- Coding is researcher-defined; a different codebook is a different study.
- Exact matching undercounts semantically similar expression, translation, and
  transferable beliefs not captured in a revision.
- Free-form speech, generic opaque sender belief references, descriptive events,
  organization/office/norm ledgers, and uncoded claims are outside the modality.
- A detectable core is a descriptive observation, not evidence of coordination,
  manipulation, or real-world political categories.
- Results are window- and cohort-sensitive; always read raw numerators,
  denominators, and coverage beside ratios.
- The report is in-process only. There is no store, route, client panel, or
  research-dashboard integration, and analysis never feeds cognition, prompts,
  memory, admission, or stop selectors.

## Verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_ideology_belief_evidence.py \
  tests/unit/test_ideology_belief_boundary.py \
  tests/unit/test_ideology_like_clusters.py \
  tests/unit/test_ideology_like_systems.py \
  tests/unit/test_ideology_like_systems_capture.py \
  tests/unit/test_ideology_like_systems_runner.py \
  tests/architecture/test_ideology_like_systems_boundaries.py
```

The reference-scenario twin covers the shipped 48-tick run, and the default
V1/V2 gates plus V4 pins and Alembic `0017` stay unchanged.
