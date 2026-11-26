# Phase 2: Dependency graph and cascades

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1

## Objective

Build a historical directed multigraph from verified exchanges of capabilities and compute reproducible loss propagation on a frozen baseline.

## Current-Code Evidence

| Path | Symbols / seam | Why it matters |
|---|---|---|
| `src/experiments/organization_harvest.py` | `OrganizationHarvest`, `build_completed_run_organization_harvest` | Supplies existing qualified organization assignments rather than a new registry. |
| `src/analysis/supply_chain_graph.py` | Detached graph reduction | Existing physical flows are useful evidence; unqualified physical links cannot become organization dependencies. |
| `src/analysis/economic_cascades_chains.py` | `link_economic_cascade_chains` | Reuse bounded-traversal precedent, not its production-specific rule that requires downstream observed shortfall. |
| `src/experiments/collapse_recovery_capture.py` | Sealed inputs and post-run report | Lifecycle observations remain detached and do not mark world actors as failed. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/institution_networks.py` | Create | Fold evidence into coverage-aware graphs and compute cascade waves. |
| `tests/unit/test_institution_networks_graph.py` | Create | Evidence classification, chronology, graph determinism. |
| `tests/unit/test_institution_networks_cascades.py` | Create | Frozen baseline, redundancy, cycles, multiple shocks, unknowns. |

## Task 3: Build evidence qualified dependency graphs

### Intent

Expose provider → consumer dependencies and their support, including where only delivery, use, or incomplete information is available.

### Implementation Steps

1. Implement `build_institution_network(evidence, *, baseline_end) -> InstitutionNetworkBaseline` in `src/analysis/institution_networks.py`. Build non-overlapping absolute 32-tick windows `[start,end)`; the baseline end must be a multiple of 32 and within the finalized high-water mark (last finalized occurrence tick is at least `end - 1`). Version 1 examines `[end - 64,end)`, requires `baseline_end >= 64`, and never consumes later data. Composition enumerates candidate baselines chronologically and tracks rejected baselines with bounded reason metadata. Missing sources degrade the affected lanes; a missing occurrence batch prevents claiming a complete two-window prefix.
2. Key demand slots by `(consumer_id, lane, requirement_key)` and edges by `(provider_id, consumer_id, lane, requirement_key)`. Sort canonically by IDs, lane enum value and requirement key. Several exact observed providers for the same slot are alternatives; edges for different slots remain separate. Do not count self-provision as an inter-node edge but retain a verified self-provider as a fallback for its own slot.
3. Preserve all supported observations. Classify a slot as `required` only when an evidenced ordinary attempt previously failed for lack of its exact input and the same operation class/consumer subsequently succeeded using that input, with explicit typed failure/use witnesses and no competing reason. Known attempted use that proves receipt but lacks a matching missing-input failure is `used`; provider availability claims, unmatched receipts, or unresolvable attribution cannot promote a slot. For roles/skills and other lanes lacking an exact objective denial discriminator, allow an audited paired controlled run with only the input withheld, the same ordinary operation attempted, matching task/actor/target, and known outcome; keep controlled requirement evidence labeled separately and scoped to the bound run/fixture profile. Never infer a required slot from repeated use alone.
4. Each eligible edge retains distinct source IDs, first/last ticks, use count, support and lane coverage. An exact use in the latest window qualifies a provider only if the candidate is still uniquely resolved there and there is no known loss before `end`. Older-only uses remain historical evidence; durable coverage already held by the consumer is evaluated separately. Missing or ambiguous evidence is surfaced by lane and window. A closed alternative set requires complete relevant coverage and an exhaustive study inventory for that slot. Any gap that could hide an alternative or invalidate its eligibility reopens the set, regardless of an earlier complete inventory.

### Required Interfaces and Contracts

- `InstitutionNetworkBaseline` is frozen and contains the selected bounds, node refs, slots, edges and coverage. Use existing qualified IDs, not prose labels. No analytical identity aliasing across splits/merges. A row used to qualify a baseline must have a unique time-valid assignment at its witness tick. Do not silently reassign a historical row to a surviving institution.
- A covered slot with an eligible provider can still have unknown alternatives. Unsupported or unknown lanes cannot qualify a downstream failure; a known failed alternative cannot satisfy a slot.
- Witness identities follow Phase 1. Distinct headlines/retellings sharing one root never multiply uses.

### Requirement Evidence

The Original Request specifies five actual dependency lanes. `.ai-factory/ARCHITECTURE.md` → Memory, testimony, and subjective concepts supplies the grounding rule. Exercise two providers in a common slot, two different same-lane slots, self-fallback, use-only rows, and gaps separately.

### Error Handling and Logging

Reject malformed range/identity and conflicting duplicates with safe codes. Missing, ambiguous and budget-incomplete lanes remain typed partial coverage. Pure analysis does not log; composition reports aggregate counts.

### Tests

`tests/unit/test_institution_networks_graph.py`: five positive lane fixtures, unmatched claims, time reversal/future evidence, duplicated and conflicting receipts, alternative slot identity, self-fallback, late split ambiguity, historical-only edge, ordinary and controlled qualification, and equal output under shuffled input.

### Acceptance Criteria

A researcher can inspect exactly which input was used by which consumer, who delivered it and when, which requirements were qualified, and which alternatives are unknown.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_graph.py -q` passes.

## Task 4: Propagate bounded provider loss

### Intent

Detect systemic dependence and provide an explainable trace when one or more nodes fail in a study.

### Implementation Steps

1. Implement `simulate_institution_cascade(baseline, *, seed_ids) -> InstitutionCascade`. Validate a nonempty unique set of baseline node IDs; initialize wave 0 with those IDs in canonical order. This is an analytical input to a frozen graph, never a command.
2. Build reverse indexes from each active provider incidence to its demand slot and from each indispensable slot to the bundle outputs it gates. Wave zero withdraws all modeled supply by the failed organization. At each round apply all pending withdrawals together; an exhausted `required` slot with a previously nonempty closed provider set records its consumer's first impact wave and schedules its bound output withdrawals. Slots are AND across a bundle's indispensable requirements and OR across providers for each slot. Preserve unrelated supply and recognize surviving alternate/self providers. Emit slot witnesses with lost providers and qualifying evidence IDs; later exhaustion can withdraw other outputs without recording a second node impact. Unknown alternatives and unavailable evidence produce `unresolved_exposure` when all observed providers are lost, without downstream propagation. Cycles terminate because each incidence withdraws at most once.
3. Implement `summarize_institution_dependence(baseline) -> InstitutionDependenceSummary` with two explicitly different results per eligible provider. On latest-window grounded inter-node uses, compute distinct direct consumers and distinct reachable non-seed nodes excluding direct consumers (`observed_network_exposure`); count each once using shortest-path distance and exclude historical-only edges and self-loops. This is structural exposure even in ordinary runs with no study, and neither substitutes nor viability are inferred from it. Separately evaluate conditional loss and report wave 1, later waves, max wave and unresolved exposure counts with covered slot/node denominators. Mark `systemic_exposure` when the observed graph reaches at least two non-seed nodes including a distance ≥2; mark `systemic_projected_loss` only under the analogous wave test. For an unevaluable projection, use an explicit unavailable/unknown status rather than `false` or a zero-risk interpretation. Canonicalize provider ordering and show how much source coverage each result used.
4. Accept an explicit hypothetical seed and a separately tagged observed interruption for reconstruction. The pure evaluator takes node IDs against one frozen baseline; trusted composition wraps the result with mode and provenance. Observed mode accepts only Phase 1 qualified organization-wide losses for nodes eligible in that baseline, at `tick >= baseline_end`, grouped by the same occurrence tick. When a newer eligible baseline exists for the same seed group no later than loss, use that baseline. Downstream results remain projections; later receipts may annotate independent interruption or continued service without changing the frozen graph. For each affected output use the first later matching witness of each kind within captured follow-up; missing coverage is unavailable, and complete coverage with neither witness is `no_matching_observation`.

### Required Interfaces and Contracts

- `InstitutionCascade` carries baseline identity, mode, ordered seed IDs and wave rows, witnesses and coverage; observed comparison happens in experiments composition. No persisted failure state. Work per simulation is linear in visited nodes, provider-slot incidences and emitted witnesses (sort canonical output once); the all-seed summary is bounded by the node and incidence caps from Phase 1. Do not compute all paths or minimal cut sets.
- Report `study_workflow_assumption` on each withdrawal that uses a declared input→output binding. Hypothetical and all-seed projections may use these explicit study assumptions; observed-seed comparison must never present them as observed or empirically verified. If multiple slots cause impact, remove only the outputs bound to one or more exhausted slots; process newly exhausted slots for an already-impacted node to withdraw any newly affected output, without a second node wave. Keep processed slots and withdrawn incidences as separate visited sets to preserve linear work.
- Rejected seed sets yield `institution_networks_invalid_seed`. For projected exposure from incomplete study scope, keep the observed-provider list and unresolved reason. No composite severity or claim of organization mortality.

### Requirement Evidence

Original Request → systemic institutional dependence and cascade support; roadmap M8 next steps prohibit feeding analysis into cognition. Verify the example chain, provider replacement, two seeds jointly exhausting alternatives, and unmatched real-world interruption.

### Error Handling and Logging

No implicit seed fallback. Do not treat a baseline with no eligible providers as proof of resilience. Keep range and evidence validation at the public entry point; pure functions emit no logs.

### Tests

`tests/unit/test_institution_networks_cascades.py`: 4-node ordered chain, 2-hop fan-out, diamond, redundant/self provider, disjoint AND slots, cycle with and without a challenged member, simultaneous seeds, partial coverage reopens a set and stops propagation, ordinary evidence with nonzero systemic exposure and unavailable failure projection, shortest-path counting across direct and indirect routes, jittered order, excluded post-baseline inputs, observed versus hypothetical labels, and highest permitted graph size without path enumeration.

### Acceptance Criteria

The same eligible evidence yields identical waves, critical-provider ordering and witnesses regardless of presentation order. Qualifying backup capacity blocks propagation; unknown alternatives are visible without asserting downstream failure.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_{graph,cascades}.py -q` passes.

## Phase Risks and Mitigations

- Transfer is not necessity: use-only rows stay inspectable; only qualified slots advance failure waves.
- Empty windows can hide evidence gaps: require explicit coverage and expose unknowns alongside counts.

## Phase Completion Checklist

- Both task acceptance criteria and verification commands pass.
- Record completion only in `index.md`.
