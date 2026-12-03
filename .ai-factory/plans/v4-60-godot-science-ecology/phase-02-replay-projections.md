# Phase 2: Verified epidemic and ecology projections

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Phase 1 / Task 1; Task 4 uses Task 3's verified receipt window

## Objective

Read existing simulated disease and environment state and journals at accepted historical boundaries through closed, data-minimized projections.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `src/simulation/engine.py` | `WorldEngine.detached_observer_v4_facts` | Ecology snapshot and legacy aggregate disease projection; engine alone owns private state |
| `src/simulation/replay.py` | `scene_at_tick`, `scheduler_decisions`, `_iter_tick_event_pages` | Verified accepted boundary, anchored suffix checking and streamed event pages |
| `src/world/events.py` | `DiseaseStateChanged`, `DiseaseRowView`, `ResourceNodeDepleted`, `ResourceNodeRecovered`, `EcologicalResourceChanged`, `ResourcePressureRecorded`, `DisasterResolved` | Typed, committed transitions; disease receipts are net changes and have no source-to-target transmission edge |
| `src/observer/adapt.py`, `src/world/_perception.py` | `HIDDEN_OBSERVER_EVENT_TYPES`, `_symptom_cue_for` | Restricted receipts never become ordinary journal events; owner cue is only “unwell” |
| `src/api/routes/observer_v4.py`, `src/observer/v4_representations.py` | `get_observer_representation`, `ecological-state`, `disease-researcher-state` | Existing inspection stock/capacity path and deliberate exclusion of disease from ordinary presentation |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/engine.py`, `src/simulation/replay.py` | Modify | Detached body-phase extraction and verified, bounded researcher replay read |
| `src/simulation/observer_research_modes.py` | Modify | Typed epidemic/ecology variants and receipt projectors |
| `src/api/observer_research_modes.py`, `src/api/observer_service.py` | Modify | Dispatch authorized objective/restricted reads through a detached observer service method |
| `tests/unit/test_observer_research_modes.py`, `tests/architecture/test_observer_v4_isolation.py` | Modify | Authorization, redaction, projection and package isolation |
| `tests/integration/test_observer_v4_replay.py` | Modify | Verify reconstructed sidecars from existing real durable-run scenarios |

## Task 3: Read objective epidemic history behind the debug gate

### Intent
Give researchers the simulated latent/active/immune state and recorded symptom and spread changes without altering agent observations or general observer disclosures.

### Implementation Steps
1. Add `WorldEngine.detached_research_infections()` returning immutable body ID, phase, and nullable exact accepted location for existing disease rows in an eligible replay. Resolve the location from the same detached body placement as the frame; leave transit and unresolved bodies unplaced. Do not expose due tick, exposure parameters, or unrelated owner fields. A missing channel emits `disabled`; enabled with no rows is `available`. Do not populate a false “healthy” state from missing rows.
2. Add a dedicated simulation replay function, `project_research_mode_at_boundary`, with inputs `ReplayService`, typed run, family, exact boundary, nullable window start and resolved `ObserverReplayContext`. Resolve that context through `ObserverReadService._resolve_replay_context` and the existing replay error mapping. Resolve one committed replay outcome via the same request as `scene_at_tick`, verify exact accepted boundary and extract proof hashes. Return detached family data only; never return an engine, private world state, or hidden receipt to API. For history, verify a 32-tick maximum half-open suffix against the accepted predecessor commit using the existing journal/verifier. Start at the bootstrap base revision or exact same-run predecessor at `window_start - 1`, verify gap-free tick, run, revision, predecessor and all streamed typed event rows, and compare the final hash with the verified boundary. For a zero-window read return verified empty. If the range precedes an available fork/archive anchor, mark `boundary_unavailable`; a hash mismatch is an integrity error.
3. Stream the suffix via existing page readers and `StreamedTickCommitVerifier`; inspect at most 10,000 receipts including nonmatching kinds. A window with exactly 10,000 receipts can pass if all commits verify; a 10,001st receipt or a standard replay budget failure discards the whole projection and returns the neutral 503 specified in Task 1. Publish no data before all selected commits verify. Use existing replay limits and observer read admission; ensure exceptions and cancellation release the slot. Keep the accepted proof internal, with stable revisions for canonical window and authorized projection. A later head does not invalidate pagination. A zero-width or fully verified no-match window in an enabled channel is `available` with no rows.
4. `epidemic_symptoms`: from `DiseaseStateChanged.before/after`, emit `onset` on non-symptomatic to symptomatic; emit `end` on symptomatic to retained non-symptomatic phase; emit `state_removed` when a symptomatic row disappears. Emit one body-attributed net transition per source receipt, no cause. Position only if exact occurrence location is actually present; otherwise list unplaced. Never use current body position for a historical occurrence.
5. `epidemic_spread`: group verified transitions by tick with distinct counts for new latent (`before is None`, `after` latent), activation (`latent` to `active`), and immunity (`active` to `immune`). Show nonzero groups as the progression series; an enabled empty verified interval is explicit. Read recorded net states only; label “new latent records” and do not infer transmission pairs, source agents, routes or the cause of an introduction. State at tick zero comes from replayed bootstrap, not invented tick-zero receipts.
6. Retain the existing debug-only aggregate `disease-researcher-state` unchanged. Assert the new route denies inspection-only, agent-visible and control credentials and debug-off servers; never add the new families to ordinary frames, streams, event rows, v4 objective allowlists or owner-safe projections.

### Required Interfaces and Contracts
- `epidemic_infections`: `{row_id, body_id, phase, location_id}`. `epidemic_symptoms`: `{row_id, body_id, transition, receipt_tick, location_id}`. `epidemic_spread`: `{row_id, receipt_tick, new_latent_count, activation_count, immunity_count}`. Use closed enums, exact integers and stable ordering by body or `(receipt_tick, internal sequence, row_id)`; do not serialize source event IDs or private journal sequences. All three families are `restricted_objective`.
- No public event-detail link for these receipts. `Go to tick` can seek the accepted boundary `receipt_tick + 1` through the existing tick route.
- Agent perspective uses its existing sources. Its current Godot observation endpoint does not expose cues; keep the new workspace disabled there, without substituting aggregates or diagnoses. A missing cue never means healthy.

### Requirement Evidence
- Original Request — objective infection, symptom and spread history with agent-perspective privacy; `docs/disease-mechanics.md` — private infection and owner cues; `docs/observer.md` — debug-only aggregate and hidden-event behavior.

### Error Handling and Logging
- Fail closed on unverifiable windows, digest mismatch, missing auth or unknown variants. Log only boundary, family/reason and request timing; no restricted body IDs, counts by phase, or receipt payloads.

### Tests
- Include a durable `disease_mechanics@1` run, zero boundary/empty enabled interval, latent/active/immune snapshots, symptom onset/end vs removal, missing site, verified range versus latest head, corrupt/missing commits, and dry/disabled run. Verify exact budget, one over budget (503, no partial response or continuation), and admission release on timeout/cancellation. Compare ordinary frames, `/observer/events`, event lookup/stream, and selected owner projection for paired histories differing only in private disease state. Include existing disease-perception and redaction tests.

### Acceptance Criteria
- With debug, the exact accepted body state and historical transition series are available for supported runs. Without debug there is no access or distinguishable infection content through other projections; no hidden receipt becomes a public observer event.

### Verification
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_research_modes.py tests/unit/test_observer_v4_api.py tests/unit/test_disease_perception.py tests/unit/test_disease_observer_redaction.py tests/architecture/test_observer_v4_isolation.py -q`.
- `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_observer_v4_replay.py tests/integration/test_disease_durable_replay.py -q` against the validated test database. Both lanes pass.

## Task 4: Read stock change and disaster effects

### Intent
Show current renewable levels, depletion and recovery, environmental degradation and recorded disaster effects without inferring causation.

### Implementation Steps
1. Reuse inspection-only `OBJECTIVE/ecological-state` through `ObserverV4ReadService` for managed capacity and damage. In Godot (Task 7), start from quantities and units in the accepted `ObserverResource` frame, then join managed facts by exact resource ID, same boundary and agreeing location. Display frame-verified levels even with the managed lane disabled, pending, unavailable or incomplete. The base resource contract has no renewable bit; label these rows “resource quantity / renewability unverified” until matching managed facts prove renewable status. Zero stock stays visible. Keep quantity, effective capacity and damage separate; never substitute a maximum or zero for missing managed values.
2. Add `ecology_changes` through Task 3's window projector. Project `ResourceNodeDepleted` and `ResourceNodeRecovered` with exact resulting quantity; `EcologicalResourceChanged` with before/after capacity damage in tenths; `ResourcePressureRecorded` with start, post-action and regenerated tenths. Keep different evidence kinds distinct even for the same stock/tick, and use exact occurrence location only where stored. When the older overexploitation channel is off, do not synthesize pressure rows.
3. Add `ecology_disasters` from `DisasterResolved` with allowed physical stock or infrastructure targets. Show native kind/outcome and typed stock quantity/damage before/after or infrastructure asset ref when an effect is recorded. Keep no-effect outcomes labeled and separate. Exclude epidemic-surge kind, target, counts and related metadata entirely from the ecology response (including cursor keys and coverage counts). Derive location from explicit typed journal placement/target only; absent placement is an unplaced row. Public weather receipts or neighboring stock declines do not prove a disaster effect.
4. In each ecology family, filter to allowed physical receipts, project sanitized public fields, then assign stable per-tick ordinals among emitted rows only (order by receipt order, with no exposed raw journal sequence). Derive `row_id`, `after_key` and revision from that sanitized lane and request scope; never include source event IDs, global sequence or count, filtered receipts, or commit hashes. A hidden disease or surge receipt inserted between two identical ecology receipts must not change either ecology projection or continuation within a verified read. Ordinary hidden-event filtering remains in force and neither family returns event detail links.

### Required Interfaces and Contracts
- `ecology_changes` common row: `{row_id, receipt_tick, resource_id, location_id, change_kind}` plus exactly the fields in step 2 for each variant. `ecology_disasters` common row: `{row_id, receipt_tick, disaster_kind, outcome, target_kind, location_id}` with `resource_id` for stock and typed infrastructure kind for infrastructure; include only the applicable effect fields above, null when no effect. Both families are `objective` and use inspection authorization.
- Render objective stock state and ecologically recorded effects independently. A run can have disaster effects with no managed ecological evidence; `ecology_disasters` does not require `ecological_feedback`.

### Requirement Evidence
- `docs/ecological-resources.md`, `docs/overexploitation.md`, `docs/disasters.md` — exact independent stock/capacity/damage/effect contracts. `docs/observer.md` — historical vs hidden ordinary evidence. Original Request — renewable resource levels, depletion, recovery, degradation and disaster effects.

### Error Handling and Logging
- A gap or broken join stays unavailable or unplaced; other verified lanes remain usable. Safe DEBUG availability and timings only. Omit raw disaster receipts and configuration details.

### Tests
- Include a real managed-stock run and `disasters@1` scheduled-shock plus control. Assert zero stock, recovery quantity, damage vs capacity, no-effect, typed infrastructure or stock impact, old runs/optional channels, healthy stock with nonzero damage, independent window/feature flags, absent sites and duplicate-tick paging. Use a paired verified journal fixture containing identical ecology rows with hidden disease/surge receipts interleaved in one variant and compare rows, keys, revision and continuation at the same scope. Assert ordinary event list/detail continue to hide the private events.

### Acceptance Criteria
- The accepted quantity and verified change/effect rows are exact, independently scoped and visibly distinct. Ecology's inspection response contains no disease information.

### Verification
- `uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_research_modes.py tests/unit/test_ecological_resources_observer.py tests/unit/test_overexploitation_observer.py tests/unit/test_disaster_privacy.py -q`.
- `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_observer_v4_replay.py tests/integration/test_ecological_resources_durable_replay.py tests/integration/test_overexploitation_durable_replay.py -q`. Both lanes pass.

## Phase Risks and Mitigations
- A retained tail may be missing despite an available accepted frame. Verify each complete window before publishing and distinguish unavailable from zero rows.
- Changes to hidden receipt handling could disclose evidence through existing paths. Keep the projection families closed and run the ordinary-event redaction tests alongside the new authorization cases.

## Phase Completion Checklist
- Verified epidemic/ecology projections and maintained ordinary observer redaction are covered by unit, architecture and durable-run tests.
- Mark Tasks 3–4 in [index.md](index.md) after verification.
