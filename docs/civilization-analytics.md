# Civilization analytics

V4-47 adds a read-only, opt-in historical view over five detached evidence
lanes from a single ordinary finalized run. It composes macro-society,
institutional, economic, cultural and demographic history into researcher-facing
**analytical candidates** that support emergence, expansion, fragmentation,
merger, successor lineage and regional variation.

These candidates are not countries, states, governments, nations, polities, or
world identities. They carry no legitimacy, sovereignty, permission, causal
finding, prevalence claim, or composite score. `WorldEngine` never reads,
stores, emits, or depends on an analytical civilization ID.

| Surface | Contract |
| --- | --- |
| Capture | `experiments.civilization_analytics_capture.run_with_civilization_analytics_capture` |
| Alignment | `experiments.civilization_analytics_sources.align_civilization_evidence` |
| Detection | `analysis.civilization_candidates.detect_window` |
| Lineage | `analysis.civilization_transitions.build_civilization_history` |
| Snapshot | `civilization-analytics-snapshot-v1` (8 MiB ceiling) |
| Store | `civilization-analytics-store-v1` (16 revisions/run, 8 MiB each) |
| Read API | `GET /v1/simulations/{run_id}/civilization-analytics…` |
| Client | Research UI → Institutions → **Civilization analytics** |

## Workflow

1. Run one **fresh** ordinary simulation with `organizations=True`, a configured
   `regions_migration` geography, and `32 <= max_ticks <= 512`.
2. Optionally capture detached evidence with an explicit study:

   ```python
   from experiments.civilization_analytics_capture import (
       CivilizationAnalyticsStudy,
       run_with_civilization_analytics_capture,
   )

   study = CivilizationAnalyticsStudy("study-1", ("east", "west"))
   captured = await run_with_civilization_analytics_capture(runner, study=study)
   # captured.status: off | complete | partial | unavailable
   # captured.result is the unchanged scientific result.
   ```

3. Build and explicitly publish an immutable revision:

   ```python
   from experiments.civilization_analytics_publication import (
       publish_civilization_analytics,
   )
   from persistence.civilization_analytics_filesystem import (
       create_civilization_analytics_publisher,
   )

   publisher = create_civilization_analytics_publisher("/var/lib/palimpsest/analytics")
   ref = publish_civilization_analytics(captured, publisher)
   print(ref.run_id, ref.digest)
   ```

4. Configure both API settings and paste the digest into the Research UI.

Capture is never installed automatically. Capture-on and capture-off runs
produce the same scientific result, committed events, and objective state hash.
A failed or unsupported capture returns an explicit status and reason code; it
never retries the run or rewrites results.

## Five aligned lanes

Each 32-tick window uses an exact finalized endpoint:

| Lane | Source | Coverage semantics |
| --- | --- | --- |
| Demography | exact boundary registrations, body bindings, journeys, lifecycle cohorts | complete when the boundary is present |
| Macro-society | committed speech, interaction, exchange and migration edges plus institution/culture tokens | complete even when the detector returns no candidate |
| Institutions | endpoint owner `organization_concepts` harvested into native `(owner, concept)` roots | partial when an expected owner bundle is absent |
| Economy | committed `ExchangeCompleted` receipts only | directional item-kind counts; no offers, balances or prices |
| Culture | exact practical-knowledge inventories and `teach:<event>` provenance | requires complete expected-owner coverage at each boundary |

Missing middle windows are preserved as unavailable slots. Missing evidence is
never a zero, an emergence, an extinction, or a cross-gap lineage. A terminal
short slot is coverage-only.

## Candidate qualification

For each complete window:

- A vertex is `(macro-society anchor, region)` with at least two living
  attributed members at the cutoff.
- A pair of vertices in distinct regions qualifies when institutional, exchange
  or cultural witnesses include at least two lanes with disjoint native roots
  and distinct endpoint owners.
- A connected component becomes a candidate only with a three-lane proof:
  institutions + economy + culture with pairwise disjoint root sets.
- Same-region corroboration, a shared label, a shared macro ID, shared members
  alone, or a shared root across lanes never form a qualifying link.

Detection is integer-only and deterministic. It stops with
`insufficient_coverage`/`budget_exceeded` rather than returning a truncated
graph (512 vertices, 16,384 pair associations, 65,536 witness comparisons per
window).

Regional panels report occupants and cohort counts, institution counts with
owner denominators, directional exchange receipt counts with a receipt
denominator, and cultural key counts with owner denominators. Values are
side-by-side measures, not ranks.

## Historical transitions

The fold is forward-only and adjacent-window only:

| Situation | Result |
| --- | --- |
| known-empty → observed | new ID, `emergence` annotation |
| initial complete slot | new ID, `first_observed` |
| complete slot after incomplete history | new ID, `observed_after_gap`; no cross-gap edge |
| one-to-one link, exact anchor survives | same ID, `continuation` (+ `expansion` when prior regions are a strict subset) |
| one-to-one link, no exact anchor survives | fresh ID, `successor` |
| prior has multiple children | fresh IDs, `fragmentation` on affected edges |
| current has multiple parents | fresh IDs, `merger` on affected edges |
| known-empty window | no candidate rows; no inferred death |
| incomplete window | coverage only; no incoming or outgoing edges |

An eligible link requires at least two shared owners,
`2 * shared >= min(previous, current)`, and an exact shared native organization
contributor or cultural source-entry continuity key at both endpoints. Complete
turnover without that overlap is not linked. A shared `org-`, `msoc-`, trade
count, geographic overlap, or demographic total is not continuity evidence.

`civ-` IDs are scoped to `(run, study, policy)` and are minted from the birth
window and sorted birth vertices. They cannot be used as world, agent,
organization, or cross-run identifiers.

## HTTP contract

All routes are GET-only, require `SUBJECTIVE_DEBUG`, require an exact 64-character
lowercase `snapshot` digest, set `Cache-Control: no-store` on success **and**
problem responses, and never read scientific state or publish.

| Route | Result |
| --- | --- |
| base path | snapshot summary and source manifest |
| `/windows` | coverage page, optional `through_tick` |
| `/candidates` | as-of candidate page; optional `as_of_tick`, `region_id`; no fallback behind an incomplete slot |
| `/candidates/{civilization_id}/history` | exact entity history; unknown ID is `404` |
| `/transitions` | transition page; optional `civilization_id`, `through_tick` |
| `/witnesses/{witness_id}` | safe witness summary at the same digest |

Page size defaults to 25 (1–50). Cursors are HMAC-signed and bound to run,
digest, purpose, normalized filters, path ID, page size and offset. Missing or
corrupt storage is `503`; an absent revision or unknown history entity is `404`;
malformed selectors or invalid cursors are `400`; expired cursors are `410`.

## Configuration

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_CIVILIZATION_ANALYTICS_ROOT` | Reader-only root for the revision store. Absent disables the routes with `503 civilization_analytics_disabled`. |
| `PALIMPSEST_CIVILIZATION_ANALYTICS_CURSOR_KEY` | Optional `SecretStr` of at least 32 UTF-8 bytes for restart-stable cursors. A reader is attached only when both settings are present. |

Both are composition-only. They are not runner settings and never start
capture, analysis, or publication.

## Known limits (v1)

- No reconstruction of owner evidence for historical runs without prior capture.
- No cross-run identity comparison and no population-wide prevalence claim.
- No empirical calibration of thresholds: they are fixed conventions of
  `civilization-analytics-policy-v1`.
- Dense long-horizon capacity is not claimed. Capture is bounded to 512 ticks,
  65,536 retained rows, 513 cultural frames and 32,768 cultural rows.
- The existing objective civilization map, legacy endpoints, Godot observer and
  observer protocol are separate and unchanged.

## Verification

```bash
uv run --frozen --python 3.12.14 pytest \
  tests/unit/test_civilization_analytics_capture.py \
  tests/unit/test_civilization_analytics_sources.py \
  tests/unit/test_civilization_analytics_positive_run.py \
  tests/unit/test_civilization_analytics_snapshot.py \
  tests/unit/test_civilization_analytics_store.py \
  tests/unit/test_civilization_analytics_api.py \
  tests/unit/test_civilization_candidates.py \
  tests/unit/test_civilization_transitions.py \
  tests/architecture/test_civilization_analytics_boundaries.py -q
```

## V4-57 target-window selector

`GET .../civilization-analytics/transitions` accepts optional
`target_window_start`, which must be a nonnegative 32-aligned tick, no later
than the pinned artifact and no later than `through_tick` when that is supplied.
Rows from other target windows are filtered before paging, so a preceding page
of unrelated transitions cannot hide the requested window. Ordering, digest,
output schema, and `through_tick` semantics are unchanged. The selector enters
the purpose-bound cursor fingerprint only when supplied; legacy queries keep
their existing bytes and cursors.

## See also

- [Macro-societies](macro-societies.md)
- [Inter-society relations](inter-society-relations.md)
- [Trade networks](trade-networks.md)
- [Cultural evolution metrics](cultural-evolution-metrics.md)
- [Organization lineage](organization-lineage.md)
- [Architecture](architecture.md)
