# Phase 2: Objective projections from verified historical state

Plan: [index.md](index.md)  
Tasks: 3–4  
Depends on: Task 1

## Objective

Project infrastructure, route conditions, ecological stock and researcher-only aggregate disease state at the exact cursor, without mutating the live run or widening any existing observer frame.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/replay.py` | `ObserverReplayContext`, `_replay_request`, `scene_at_tick`, `scene_through_event`, `FoldedObjectiveHistory` | Existing folds validate committed history, apply effect-complete prefixes, and drop restored engine instances. Observer context currently copies only lifecycle/init/kinship. |
| `src/api/observer_replay_context.py`, `src/api/observer_service.py` | `PersistenceObserverReplayContextSource.read_context`, `_history`, `_history_through_event`, `resolve_objective_history` | Trusted fingerprint-checked config, wrong-target mapping and no fallback to a live scene. |
| `src/simulation/engine.py` | `detached_objective_facts`, `infrastructure_networks_active`, `travel_network_active` | Existing detached projection seam; none of the four new row families belong in `ObjectiveFacts`. |
| `src/world/infrastructure.py`, `src/world/travel_network.py`, `src/simulation/disease_checkpoint.py`, `src/simulation/ecological_resources_checkpoint.py` | `InfrastructureAsset`, `RouteCondition`, `DiseaseCheckpointRow`, `EcologicalResourcesCheckpointRow` | Typed fact sources; checkpoint payloads themselves are not public representations. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/observer_v4_facts.py` | Create | Frozen selector, four detached record types, and selected projection/availability. |
| `src/simulation/engine.py`, `src/simulation/replay.py` | Modify | Extract only selected facts from restored state after verified inclusive prefix or full-boundary fold. |
| `src/api/observer_service.py` | Modify | Pass the V4 replay selection through the existing context and error path; apply prefix visibility before returning the projection. |
| `src/api/observer_v4_schemas.py` | Modify | Map detached record types to strict objective row variants from Task 1. |
| `tests/unit/test_observer_v4_replay.py`, `tests/integration/test_observer_v4_replay.py` | Create | Fold parity, historical replay and bound-policy tests on in-memory and durable repositories. |

## Task 3: Extend the detached replay seam

### Implementation Steps

1. Define `ObserverV4FactFamily`, four frozen row types and `ObserverV4Facts` containing one family, availability flag and ordered tuple. Introduce explicit opt-in V4 replay selection in `scene_at_tick` and `scene_through_event`, independent of the optional family: V4 cursor-only and V4 cursor-plus-facts are both supported. Add optional detached proof containing the resolved cursor and predecessor commit hash for full boundaries (from `ReplayOutcome.predecessor_commit_hash`, or the verified commit's hash on a last-event alias). An incomplete prefix has no full-boundary hash; a bootstrap boundary may have no predecessor. Construct proof from the same verified fold as the scene; do not look up a new head to infer proof after the read. Call the engine projector only after verification for cursor-plus-facts. Legacy callers continue receiving the same fields/behavior; only the public resolved tick/sequence, never the proof object or hash, enters the V4 envelope.
2. Add `WorldEngine.detached_observer_v4_facts(family)` adjacent to `detached_objective_facts`. Read restored state inside engine; no state object, event details, private type, raw snapshot, or engine reference leaves the seam. Distinguish channel-off from on-and-empty via restored channel metadata, never via truthiness of rows.
3. `ObserverReadService.resolve_v4_history` shares `_history`, `_history_through_event` and their high-water/error checks. Both V4 modes accept verified read-only replay without live disease, ecology or disaster policy specs; those specs are continuation inputs and V4-55 never continues a run. Keep the current validated lifecycle/init/kinship context and checkpoint/schema binding for infrastructure, travel and overexploitation. Do not add a new config dependency or call `open_durable`. Retained reads opt in to cursor-only proof, without selecting an objective family.
4. For the three ordinary inspection pairs, an inclusive event query must target an event already eligible for observer presentation. In `ObserverReadService`, check the exact `(tick, sequence)` event in the verified prefix with `observer.adapt.is_hidden_observer_event` and return the same not-found response for hidden and nonexistent targets. Reuse the fold's event prefix; do not do a second unpinned event lookup and do not leak visibility in the proof/response. Continue to apply prior hidden effects internally. Full tick boundaries always remain seekable. Debug research reads may use the verified raw prefix; retained publications still require a full boundary. Keep this visibility rule local to the extension.
5. Corrupt or unverifiable persisted state maps to the existing safe replay error, never to an empty or substituted head. A verified feature-off run returns `disabled/feature_disabled`. Keep snapshot cadence, hashes, checkpoints, migrations and schemas unchanged. Reuse existing replay log levels and closed reason codes; add no config payload, raw event or fact values to diagnostics.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_replay.py tests/unit/test_observer_replay.py tests/unit/test_replay_bounded_reads.py -q`. Cover boot tick and its proof, pinned head, backward/forward seek, first and last event prefix, hidden vs nonexistent event, above head, read-only replay without continuation policies, feature-off runs, restart and equality of last-event vs next-boundary facts and proof. Assert no writes and no change to v1 response/event/journal bytes; real stored versioned artifacts are exercised in Task 9.

## Task 4: Implement the four objective allowlists

| Family | Source | Row fields besides `key` |
|---|---|---|
| `infrastructure` | Restored infrastructure assets | `asset_id`, `kind`, `status`, `integrity`, `location_id`, nullable `endpoint_location_id`; key is asset ID. |
| `routes` | Restored travel-network conditions | `origin_id`, `destination_id`, `status`, `seasonal_availability`, `blockage_cause`, `duration_ticks`, `capacity`, `risk`, `infrastructure_quality`; key encodes sorted endpoint IDs. |
| `ecological-state` | Restored managed-stock rows joined to the same fold's resource nodes | `resource_id`, `location_id`, `minimum_capacity_tenths`, `damage_tenths`, `effective_capacity_tenths`; key is resource ID. Reuse authoritative effective-capacity arithmetic and unit conversion; a missing node is corrupt evidence, never zero. |
| `disease-researcher-state` | Restored private disease channel, reduced before leaving engine | One run-wide row keyed `totals`: `latent_count`, `active_count`, `immune_count`, `symptomatic_active_count`. Counts describe exactly the rows present in the restored channel. No breakdown by location, owner, agent, contacts, source, schedules, policy, lineage or explicit susceptible roster. |

### Implementation Steps

1. Build typed records from the table only. Preserve the domain enums and bounded numeric semantics; no derived labels, authority or inference. Validate output limits as in Task 1. With supported channels present but empty, retain empty infrastructure/routes pages or a zeroed disease totals row as appropriate.
2. Keep all four families `OBJECTIVE`. The first three are inspection reads; disease is research-restricted despite objective provenance, requiring `SUBJECTIVE_DEBUG` and excluded from Godot (Tasks 6–8). Do not read disease facts to decide how an agent appears, what it knows, or whether a frame is visible.
3. Build output only after the authorized family is selected. At event prefixes report the actual state after that committed event including prior events; do not interpolate ecological changes or infer disease from symptom cues. Feature-off responses contain no raw config, access heuristics or default values.

### Error Handling and Logging

Return safe closed codes on inconsistent row/projection or replay failure. Log only family, outcome, tick, duration and aggregate response row count; no raw row values, disease counts, observed cues, config or source bytes.

### Tests and Acceptance

`uv run --frozen --python 3.12.14 pytest tests/unit/test_observer_v4_replay.py tests/unit/test_ecological_resources_observer.py tests/unit/test_overexploitation_observer.py tests/architecture/test_observer_isolation.py -q`. Show changes at the next eligible observer cursor (or full boundary) after a hidden effect, the exact authorized debug disease prefix, and feature-off vs zero. Inspect field allowlists and ensure disease does not enter `ObjectiveFacts`, legacy frames/events, observation/perception, or any non-disease projection. Durable command in Task 9.

## Phase Risks and Mitigations

- A restored scene may be produced before a required policy is available. Validate the selected V4 slice and trusted stored spec; never guess or broaden a legacy response.
- An inclusive event request can end mid-tick. Anchor cursor semantics in the existing verified prefix fold and test the last-event boundary separately.

## Phase Completion Checklist

- Exact-prefix and boundary parity, engine detachment and privacy tests pass.
- Record verified completion only in `index.md`.
