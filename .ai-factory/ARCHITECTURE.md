# Architecture: Structured Modules (Technical Layer / Bounded Packages)

## Overview

Palimpsest is a Python modular monolith for reproducible multi-agent society
experiments. Its technical concerns are bounded packages, not per-feature
Controllers/Services/Repositories folders. This document deliberately describes
the existing layout; it does not prescribe a package migration.

The Structured Modules label describes organization, not weaker dependency
rules. Palimpsest additionally enforces inward-facing ports, framework-free
domain policy, and machine-checked authority boundaries. `WorldEngine` alone
mutates objective state; cognition receives owner-safe observations; subjective
beliefs, analysis, and presentation never acquire world authority.

## Decision Rationale

- **Project type:** Contracts-first research simulation with complex objective
  and subjective state, deterministic replay, and optional cognitive channels.
- **Tech stack:** Python >=3.12, uv/Hatchling, FastAPI, async SQLAlchemy,
  PostgreSQL/pgvector; separate Godot observer and Svelte research clients.
- **Key factor:** Preserve enforceable trust boundaries and reproducibility
  without introducing distributed services or unrelated structural rewrites.
- **Selected organization:** Existing bounded packages by technical concern,
  with domain rules in their owning models/policies and orchestration in runtime
  services. Immutable DTOs do not need artificial behavior to fit a template.

## Folder Structure

```text
src/
  world/                 # public observations, commands, events, IDs, communication
                         # private _* state, perception, rules, operations, replay
  agents/                # identity and hierarchical goals
    cognition/           # CognitiveLoop, stage policies, owner-scoped ledgers
  memory/                # episodic traces, reconstructive recall, semantic beliefs
  social/                # communication envelopes and directed relationships
  llm/                   # validated provider-neutral output, prompts, recording
  simulation/            # WorldEngine, AgentRuntime, runner, codecs, replay, ports
  observer/              # detached frames, layouts, semantic event presentation
  experiments/           # trusted scenarios, collection, matrices, composition
  research_runner/       # palimpsest-matrix CLI composition; no HTTP
  persistence/           # SQLAlchemy adapters implementing inner ports
  analysis/              # detached metrics and retrospective evidence joins
  api/                   # FastAPI composition, control, inspection, streaming
  infrastructure/        # settings, logging, database resource lifecycle
clients/
  godot-observer/        # read-only Godot client; not a Python package
  research-ui/           # Svelte research SPA; not a Python package
alembic/versions/        # durable schema migrations
tests/                   # unit, architecture, integration, compose, typecheck, fakes
docs/                    # contributor-facing contracts and operational guidance
```

## Dependency Rules

The following are allowlists, not permissions to expose another agent's data or
private authority. Cross-package imports use declared public facades / `__all__`;
documented public submodules remain valid, private or transitive exports do not.

| Package | Allowed first-party dependencies |
| --- | --- |
| `world` | No other bounded package |
| base `agents` | Agent-facing `world`; never `agents.cognition` |
| `memory`, `social` | `world`, base `agents`; independent of each other |
| `llm` | No domain, simulation, API, persistence, or infrastructure package |
| `agents.cognition` | Public `agents`, `world`, `memory`, `social`, `llm` |
| `simulation` | Public domain/cognition/LLM contracts; no outer adapters |
| `observer` | Public `world` and detached `simulation` facts; not the engine |
| `experiments` | Public simulation/domain contracts and read-only analysis |
| `research_runner` | `experiments`, `simulation`, `persistence`, `infrastructure`, `analysis` |
| `persistence` | Public `simulation`, `memory`, `social`, `infrastructure`, `experiments.persistence` ports |
| `analysis` | Read-only `world`, `simulation`, `memory` contracts |
| `api` | `simulation`, `infrastructure`, `persistence`, `observer` |
| `infrastructure` | No domain policy |

- Only `simulation.engine`, `simulation.bootstrap`, and private `world._*`
  modules may import private world authority. Do not re-export those internals.
- `simulation` must not import `api`, `analysis`, `experiments`,
  `infrastructure`, `persistence`, or `observer`.
- `experiments` must not import API, infrastructure, or concrete persistence.
  `experiments.composition` maps neutral detached persistence snapshots into
  analysis-owned sources; adapters implement experiment ports, not the reverse.
- `research_runner` must not import `api` or start an HTTP server.
- `analysis` and `persistence` must not import each other; API must not import
  analysis. Analysis results never feed live cognition, prompts, or memory.
- Persistence obtains subjective identity types from `memory.models` (including
  re-exported `EntityId`), not by importing `world`.
- Domain packages import neither infrastructure nor FastAPI/Pydantic/ORM stacks.
  Pydantic structured-output validation belongs at the LLM boundary.
- Only infrastructure and persistence may import SQLAlchemy/Alembic/asyncpg.
  Vendor LLM SDKs are forbidden throughout `src/`; use the HTTP adapter.
- Python code never imports either client. API serves their prebuilt trees;
  research static routing mounts `/research/` before the Godot root.

Import-linter contracts in `pyproject.toml` and AST checks under
`tests/architecture/` enforce these boundaries. The reference architecture's
generic permission for modules to import infrastructure does **not** apply here.

## Layer/Module Communication

### Objective authority and runtime

```text
WorldEngine.observe() -> detached observations + engine-issued token
  -> AgentRuntime -> owner-safe perspective -> CognitiveLoop
  -> one AgentCommand -> ActionSubmission(token, actor, command)
  -> ordered engine admission/resolution -> atomic objective commit
  -> next observation window / detached exports / read-only consumers
```

Private perception uses tick-start state and prior committed events. Repeated
observation within an open tick is stable. Cognition never receives `WorldState`,
an engine snapshot, the token, another owner's observation, or an all-agent batch.
Ordered submissions resolve against evolving state; autonomous physical effects
follow. `AgentRuntime` owns invocation, command submission, and deferred
owner-scoped subjective finalization through `SubjectiveStateService`.

### Memory, testimony, and subjective concepts

- Perception does not itself form memories or beliefs. Recall reconstructs
  owner-scoped traces; reconsolidation appends lineage without overwriting sources.
- Agents, cognition, memory, and reconstructors may carry opaque `EventId`
  correlation, never `WorldEvent` bodies, event repositories, or replay services.
- `Talk`/`Ask`/`Tell` prove eligible delivery only. Declared source lineage is
  testimony. Every receiver creates a fresh communicated trace, not a copy of a
  sender's memory, belief, reconstruction, or relationship state.
- Reports sharing one root are not independent corroboration. Bare
  `COMMUNICATE` does not silently become belief-grounded `Tell`.
- Relationships are directed low-level assessments, not predefined friend,
  enemy, leader, group, morality, or culture labels. `SelfModel` is an emergent,
  revisable projection rather than a personality class or second belief store.
- Cultural features, terminology, narratives, translation, norms, offices,
  collective decisions, and mediation remain owner-scoped beliefs. Analytical
  classifications do not install global cultural or institutional registries.

### LLM and outer composition

`LLMProvider.generate(LLMRequest[T])` returns strict `StructuredOutput` plus safe
normalized metadata. Validation proves shape, not truth, identity, policy, or
authority. Cognition translates validated decision schemas into fresh commands;
ordinary admission still applies. The LLM package never performs that translation.
Use HTTP transport, versioned prompt resources, deterministic fakes, or recorded
exchanges; exact external-LLM reproduction requires recorded outputs or stubs.

API owns settings, database lifespan, recoverable simulation management, and
durable-outbox WebSocket catch-up. Provider construction remains standalone in
`llm.factory`; API provider lifecycle composition is deferred until owned by a
cognition consumer. Matrix batches compose through `research_runner`, not HTTP.

Research capabilities separate control, objective inspection, agent-visible
projection, and default-disabled subjective debug. Credentials use headers or
WebSocket subprotocols, never query strings. Observer coordinates and overlays
are presentation only; neither client advances the simulation.

## Key Principles

1. Objective state, owner-scoped belief, and retrospective analysis are different
   authorities; never collapse them into one truth model.
2. Deterministic seeds, namespaced IDs, and injected logical clocks define domain
   identity. No global RNG, Python `hash()`, wall-clock, or UUID defaults in domain
   behavior. Operational timestamps/request IDs remain infrastructure metadata.
3. Domain contracts are frozen or defensively detached; boundary schemas reject
   unknown fields and fail closed on unsupported modes or ambiguous targets.
4. Optional channels default off and must leave off-path behavior unchanged.
   Do not script civilization, kinship affection, caregiving, culture, leadership,
   or institutions into existence.
5. Operational logs contain safe IDs, counts, reason codes, and bounded metadata;
   never credentials, DSNs, prompts, messages, propositions, narratives, memories,
   embeddings, or fingerprints used as payload surrogates. LLM uses stdlib logging
   with a metadata allowlist, not payload-bearing exceptions or structlog.
6. Eleven drives, hierarchical goals, emotion, and multi-criteria selection remain
   distinct mechanisms, not a single reward scalar or permanent death penalty.

## Versioned Extension Contract

### Current baseline through V4-56

| Surface | Current contract |
| --- | --- |
| Default runner write | `runner-config-v4`; newer writes selected by enabled features |
| Latest feature runner | `runner-config-v63` for disasters (ecology family plus mandatory `disasters`); `runner-config-v62` remains commons governance; `runner-config-v61` remains overexploitation; `runner-config-v60` remains ecological resources; `runner-config-v59` remains medical beliefs; accepted `runner-config-v56` carries V4 capability flags; `runner-config-v64` is an accepted wire-only outer envelope for opt-in cognitive LOD; `runner-config-v65` adds event-driven scheduling; `runner-config-v66` adds routine policies; `runner-config-v67` adds the hierarchical scheduler; `runner-config-v68` adds mandatory `model_routing` with optional `cognitive_lod`, `event_driven_cognition`, `routine_policy`, and `hierarchical_scheduler` siblings, and remains a wire-only envelope |
| Closed commands / observer semantic types | 45 / 73 |
| Metric families | 275 (unchanged by V4-36–V4-44; programmatic commons/resilience/collapse/institution-network/organization-politics reports and organization-lineage snapshots only) |
| Latest replay / codec pair | Disaster-active runs use reserved event 26 / codec `v24`; active ecology / overexploitation keep event 29 / codec `v27` / projector `v2`; disease-active runs use reserved event 24 / codec `v22`; measurement instruments still select `EVENT_SCHEMA_REPLAY_V28` / `v26`; travel-network runs use replay-v27 / `v25`; infrastructure-only runs keep replay-v23 / `v21`; prior maxima remain accepted |
| Subjective pending codec | `finalization-command-v7` adds `commons-governance-state-v1` to the v6 medical/science/measurement state; `finalization-command-v6` remains medical beliefs; default is `finalization-command-v1`; this is not a world replay codec |
| Alembic head | `0018` (nullable bounded scheduler decision receipt on `tick_commits`) |
| Stable API / observer protocol | `/v1` / `observer-protocol-v1` |

These are a dated baseline, not grounds to rewrite legacy runs. V4-53 adds no
command, event, replay/codec pair, result schema, observer semantic, metric
family, HTTP route, or migration; `cognition-trace-v2` remains detached audit
data. V4-55 additively serves `observer-v4-representations-v1` through one
authenticated GET and `/version` metadata. V4-56 adds only client-side
multiscale presentation over accepted frames and existing GETs; it adds no
authority, writer, route, schema, replay/codec pair, observer semantic, metric
family, runner setting, or migration. V4-57 adds a client-side historical map
over accepted observer replay plus additive selectors on existing read routes:
paired event-window bounds on the observer event GET and exact anchors on three
research reads. It adds no new route, writer, capability flag, protocol,
science schema, or migration. `observer-protocol-v1`, `/v1`,
`palimpsest.v1`, v1 frames, writers, replay/codec selection, result schemas,
observer semantic types, metric families, and Alembic `0018` are unchanged. The executable version taxonomy is `simulation.compatibility`;
version-specific codecs and feature gates determine accepted inputs and actual
writes. Current catalog: 275 metric families. Older sections of
`docs/architecture.md` and the roadmap retain historical counts; do not treat
those as current pins or silently drop their legacy accepted versions.

### Capability ownership

- Owned V2 flags: `extended_self_model`, `predictive_world_model`,
  `short_term_emotional_state`, `advanced_social_inference`.
  `multi_hop_testimony_tracking` remains unowned and fails closed with
  `capability_unimplemented`.
- Owned V3 flags: `generational_population`, `kinship_inheritance`,
  `cultural_historical_memory`, `multi_polity_migration`.
  `institutional_economy` remains unowned and fails closed.
- Owned V4 flags: `organizations` (V4-03/V4-04/V4-05), `formal_rules`
  (V4-06), `legal_disputes` (V4-07), `diplomacy` (V4-10/V4-11),
  `organized_conflict` (V4-12), `infrastructure_networks` (V4-16),
  `supply_chains` (V4-19), `markets_credit` (V4-20/V4-21), `science`
  (V4-27/V4-28), `epidemics` (V4-34), `ecological_feedback` (V4-36),
  and `disasters` (V4-39).
  There are twelve owned V4 flags and zero unowned V4 flags.
- Per-agent modes and optional run-level specs are not automatically capability
  flags. New behavior must use its owned, versioned configuration seam.

### Important V3 seams

- Population entry is engine-admitted with blank-slate initialization. Development
  and objective stages do not auto-write identity or social authority. Dependency
  care permits shared/non-kin care and neglect; parenthood is not a care mandate.
- Kinship is objective genealogy, not affection, trust, inheritance rights, or
  automatic knowledge transfer. Kinship cultural handoff remains deferred.
- Physical records/repositories preserve marks, custody, access, and lineage,
  never guaranteed meaning or truth. Practical knowledge remains distinct from
  objective capability and retrospective research lineage; no global encyclopedia.
- Possession succession is corpse custody, not inheritance law. Commitments are
  speech, not enforced debt. Valuations are private; exchanges move named items.
- Collective projects and public goods record work and benefits, not leadership,
  moral roles, or automatic access grants. Regional journeys and cultural contact
  model movement/co-presence, not citizenship, borders, or polities.
- Symbolic composition, semantic drift, translation, and generational narratives
  use owner evidence. Historical alignment and cross-owner comparisons are
  analysis-only; agents never receive ground truth from those reports.
- V3-29 institution concepts (`v49`) carry six closed pattern channels under
  `institution-concepts.v1`, not predefined institution types or objective offices.
- V3-30 offices (`v50`, `offices-succession.v1`) maintain stable owner-local role
  identity and revisable occupant/support claims. Duties and expected authority
  are not permissions. Explicit `species_default_offices_v1` newborns start empty;
  existing species profiles remain office-disabled.
- V3-31 decisions (`v51`, `collective-decisions.v1`) carry proposals, positions,
  one-hop delegation, withdrawal, coordination, and claimed outcomes in existing
  speech. No objective electorate, quorum, majority, or binding resolution exists.
- V3-32 mediation (`v52`, `mediation.v1`) carries cases/accounts, six speech acts,
  responses, and recommendations in existing communication. No court, verdict,
  binding settlement, forced transfer, or global dispute registry exists.
  `mediation_actions` compiles only the acting owner's independently selected,
  exactly supported undertaking (initially `Give`).
- V3-28 through V3-32 add no world command, event, observer semantic type, replay
  marker, codec marker, or migration. Their experiments remain off the V1 gate.

### Requirements for later changes

Civilization presentation contracts live in `simulation.civilization_models`,
`civilization_rows`, and `civilization_ports`, with strict canonical encoding in
`civilization_codec` and pure bounded selection in `civilization_paging`. These
independent sidecars distinguish objective map sections, owner-scoped claims,
and detached analytical layers. Read and publication ports are separate; no
contract grants world authority or changes the legacy observer protocol.
The GET-only `/observer/civilization/map` API uses `api.civilization_service`,
independent strict schemas and purpose-specific HMAC cursors. It delegates
historical restoration to `ObserverReadService.resolve_objective_history`,
requires objective inspection before reads, and never publishes capture data.
`simulation.civilization_capture` strips committed events to closed metadata
receipts and projects bounded owner inventories plus exact observed grounding
witnesses; `simulation.civilization_owner_export` performs the metadata-only
ledger projection without private labels or raw content.
`experiments.civilization_capture` provides bounded event-lane retention
independent of snapshot cadence. `civilization_boundaries` builds physical-only
detached inputs and isolates callbacks installed through
`SimulationRunner.set_civilization_boundary_sink`. Initial and fully finalized
boundaries share one quota with event receipts. Recovered event evidence is
journal-proven under a fixed event/byte bound; a missing or mismatched commit is
an explicit gap, never a known-empty tick. Missing owner observations suppress
grounding witnesses rather than reconstructing them. Capture is not
automatically installed and cannot affect scientific execution when its sink
fails.

`persistence.civilization_filesystem` implements separate read/publication ports
with a single atomic `state.json` commit and child-first shard/manifest/
catalogue-index hashing. `research_runner.civilization_composition` is the
opt-in producer bridge; it installs capture before execution and publishes only
after successful scientific completion, recording publication readiness
separately from scientific status. The API never imports the producer or
analysis.

`analysis.civilization_overlays` contains the pure detached calculators for
settlements, completed-exchange trade, migration, culture, technology, groups,
institutions and boundary markers. `experiments.civilization_publication` is the
only composition bridge from retained capture to those calculators; it emits
exact finalized `CivilizationBoundaryPublication` values and never runs inside
simulation, API or persistence.

1. Use accepted-set and exact-key-set schema evolution. A new write version must
   preserve legacy decoding; never silently widen an existing schema identifier.
2. Command changes co-land admission, operation rules, event details, replay
   codecs, and tests. Observation changes require explicit versioned seams and
   live/restored canonical observation parity, including prior-event windows.
3. Keep `tests/unit/test_v1_regression_gate.py` and
   `tests/unit/test_v2_scientific_invariants.py` green with later flags off.
   Keep feature experiments reproducible and separate from the V1 A–E gate.
4. Subjective checkpoints, optional cognition traces, analytical rows, and
   control-plane branch lineage stay outside the objective event fold. Preserve
   append-only authoritative history and evidence high-water boundaries.
5. V3 flags remain runner JSON. Add SQL columns/migrations only for a proven
   persistence or indexed-inspection need, not automatically for each feature.
6. Preserve `prepare_parallel=False`, API/protocol identity, and observer
   read-only behavior unless an explicitly scoped plan changes the contract.
7. Register roadmap milestones through `/aif-roadmap`; architectural guidance
   does not independently create or close milestones. Later V3 plan stems use
   the `v3-` prefix. See the downstream checklists in `docs/architecture.md`.

## Code Organization Note

- **New features:** Follow these package boundaries and public interfaces; keep
  policy with its owning domain/cognitive module, not API or persistence glue.
- **Existing code:** Prefer these conventions when changing relevant code; do
  not refactor unrelated packages merely to match a textbook folder tree.
- **Interoperability:** Inject adapters through existing ports at composition
  roots. Do not allocate providers or open database connections at import time.
- **Tests:** Add focused tests with changes, including Hypothesis invariants when
  useful. Default unit tests are network-free and require neither Docker nor
  PostgreSQL. Integration tests use disposable database names containing
  `palimpsest_test` and fail closed on ambiguous migration targets. Keep coverage
  enabled when running the project's coverage checks.

## Code Examples

### Public facades and explicit public contracts

```python
from agents.cognition import CognitiveLoop
from llm import LLMProvider, LLMRequest, LLMResult, StructuredOutput
from memory import MemoryRecallRequest, MemoryService
from simulation import AgentRuntime, WorldEngine, build_perspective
from world import Observation, Talk, Tell, Wait
from world.communications import origin_utterance, retell_utterance
```

### Authority stays private

```python
# Forbidden outside simulation.engine/bootstrap and private world internals:
from world._state import WorldState
from world._perception import PerceptionService

# Persistence identity mapping uses the documented memory export:
from memory.models import EntityId
```

Cognition consumes `Observation` and owner-scoped recalled evidence; a memory
reconstructor does not accept `WorldEvent`. LLM results have no authoritative
`to_agent_command()` shortcut. Detached analysis may correlate events and
subjective exports after the run, never while forming the owner's beliefs.

## Anti-Patterns

- Passing structured LLM output directly to admission or world operations.
- Treating an `ActionRequest`, delivered testimony, cultural label, office claim,
  collective outcome, or mediation recommendation as world-verified authority.
- Sharing mutable or copied subjective state across owners, including newborns.
- Exposing private events, all-agent observations, objective collectors, or
  analysis truth specifications to cognition or reconstructive memory.
- Correcting recall against ground truth or overwriting source traces.
- Letting analysis/observer commit ticks, or client layout affect physics.
- Putting domain policy in HTTP handlers, SQLAlchemy adapters, or logging glue.
- Introducing vendor SDKs, global RNG, import-time secrets, or infrastructure
  dependencies into the domain.
- Introducing microservices, Kafka, Celery, or extra vector databases without an
  explicitly authorized architectural change.

## See Also

- `docs/architecture.md` — contributor contracts and downstream checklists
- `docs/configuration.md` — exact configuration versions and feature gates
- `docs/persistence.md` — event history, codecs, checkpoints, and migrations
- `docs/cognition-runtime.md` — runtime stages and subjective finalization
- `docs/memory-reconstruction.md` — recall, reconsolidation, and evidence
- `docs/social-communication.md` — delivery, testimony, and owner derivation
- `docs/mediation.md` — owner-scoped mediation and voluntary follow-through
- `docs/development.md` — verification commands and client checks


### V3-33 institutional memory seam

`runner-config-v53` adds only per-agent `institutional_memory_mode` on the exact
v52 cognition keyset. Each enabled owner requires its own office-succession or
institution-concept mode. Information is owner-local, learned only from a
current interpreted record or an actual addressed delivery, and carried in
bounded marks/speech. Declared roots are testimony, never lookup keys; occupant
succession never transfers entries. Runtime checkpoints preserve one owner's
ledger but do not constitute durable subjective restart. Detached
`institutional_memory_continuity@1` and `institutional_memory_provenance@1`
raise the catalog to 126. No new command, event, observer semantic, write-pair,
migration, or capability ownership exists; `institutional_economy` remains
unowned.


### V3-34 institutional decay seam

`runner-config-v54` adds only per-agent `institutional_decay_mode` on the exact
v53 cognition keyset. Each enabled owner requires its own institution concepts.
Decay is private cognition: it adjusts concept strengths/status before ordinary
office inference and planning and never creates an objective institution, command,
or permission. The sidecar carries bounded raw samples, receipts, and absolute
identity witnesses through the owner-safe perspective/snapshot path and supported
runtime checkpoints. Admission copies nothing; the v53 memory profile stays
decay-disabled.

Detached analysis owns four-tick windows, lifecycle classification, and lineage.
Collapse requires prior confirmed stability plus two complete low/no-renewal
windows; missing evidence is censored. Episode IDs use absolute activity-span and
structural-revision witnesses, never moving-history ordinals. Three families
raise the catalog to 129: `institutional_decay@1`, `institution_lifecycle@1`,
`institution_lineage@1`. Detailed graphs/trajectories are canonical JSON strings
inside scalar metric values; the shared metric model/codec is unchanged.
Experiment BK is off the V1 gate. No new command, event, observer semantic,
write-pair, migration, API route, or capability ownership exists;
`institutional_economy` remains unowned.

### V3-36 generational experiments seam

Experiment BM (`generational_comparison@1`) and the generational matrix factors
compose existing `runner-config-v55` fields into closed paired comparisons. They
add no v56, command, event, observer semantic, write-pair, API route, migration,
or capability flag, and they do not acquire simulation authority. A pair must
share seed, stochastic identity, world layout, founder roster, stop horizon,
generation schedule, and initialization; only the declared axis differs.
Contradictory matrix combinations fail with `incompatible_factor_combination`,
and generational factors on a non-v55 base fail with `generational_base_required`.

Detached `analysis.generational_cohort` folds finalized `PopulationProgress` into
`generational_cohort_comparison@1`, raising the metric catalog to 130. The
family is scalar-only, analysis-only, and absent for non-generational runs. Cross-
arm comparison remains `matrix-metric-summary-v1`; no paired statistical layer
exists.


### V3-37 cultural evolution metrics seam

Opt-in capture installs a bounded, immutable boundary recorder in the trusted
experiment layer. It stores normalized owner-local evidence after complete
finalization and never feeds commands, perception, world state, stop criteria,
memory, prompts, or observer semantics. Six additive analysis families cover
trait dynamics, transmission, population structure, narrative survival,
vocabulary differentiation, and technology continuity; each dimension keeps its
own estimand and denominator, and no composite culture score exists.

`cultural-capture` is composition-only and default off. Completed cells may
carry `cultural-evolution-evidence-v1` and `cultural-cell-metrics-v1` siblings;
`aggregate --cultural-summary` may add `cultural-metric-comparison-v1`. These
are sibling artifacts, not runner/archive schema changes. A capture-required
cell without a verified matching pair fails preflight without rerunning
objective history; sealed archives are never reopened to recover capture.
Repeated-seed inference uses a Student-t interval over distinct numeric-seed
blocks, with duplicate seeds/replicas averaged inside a block. Paired contrasts
require exactly one declared matrix factor and are re-materialized through the
registered applicators; actual channel selectors determine shared/mixed/unknown
stream alignment. Legacy metric-summary `p05`/`p95` values remain percentile
ranges.

V3-37 adds no capability flag, runner schema (no v56), command, event, observer
semantic type, write-pair, API route, or migration; default runner writes remain
v4/result v2, commands stay 43, observer semantic types stay 73, replay stays
`EVENT_SCHEMA_REPLAY_V22`/`v20` for feature-selected runs, and Alembic head stays
`0017`.


### V3-38 historical contingency seam

`historical_contingency@1` is an opt-in grouped experiment protocol, not a runner capability. `experiments` owns predeclared designs, treatment-blind slots, eligibility, ordinary-admission arbiters, bounded finalized evidence collection, detached outcome projection, and strict sibling artifacts. `analysis` owns selector calculators and paired seed-block comparison over detached rows and never imports experiments or live services. `research_runner` composes the CLI and read-only objective presence; it never starts HTTP. Common prefix state is process-local only: completed children may be adopted, but durable subjective restart is not claimed and an unused planned child requires exact deterministic prefix reconstruction. No runner v56, capability flag, command/event, observer semantic, write-pair, API route, migration, or metric family is added.


### V3-39 lineage explorer seam

`simulation.lineage_*` owns qualified eight-family DTOs, pure projections, bounded
traversal, canonical `lineage-snapshot-v1` artifacts, catalogue discovery and the
neutral capture session. Objective genealogy/record evidence uses
`OBJECTIVE_INSPECTION`; subjective and analytical evidence uses `SUBJECTIVE_DEBUG`.
`persistence.lineage_filesystem` implements separate reader/publisher ports with a
single atomic `state.json.committed_ref` publication point and cumulative per-run
quotas. `experiments.lineage_publication` is the trusted analytical composer;
`research_runner` owns the opt-in CLI producer. HTTP is GET-only under
`/v1/simulations/{run_id}/lineage`; API reads never build, repair or mutate
lineage artifacts and never import analysis. This feature adds no command, event,
observer semantic, metric family, runner/result version, SQL migration, capability
ownership or `/v2` route; Alembic stays `0017` and default writes stay v4/v2.

### V3-40 through V3-42 presentation seams

Godot generational observation, Godot civilization overlays, and the generational
Research UI are read-only presentation work over already-published evidence. They
add no command, event, observer semantic, metric family, runner/result schema,
replay/codec marker, SQL migration, capability ownership, or `/v2` route. Python
modules still never import either client; the API only serves their prebuilt
trees, and `/research/` mounts before the Godot root. The release image builds
both trees in pinned build stages (Godot export and Node/pnpm SPA build) and
runs them as static assets; the runtime image contains no editor, Node, pnpm, or
export templates. Presentation selection,
layout, overlays, focus, and deep links never mutate world state or obtain capture
or subjective authority beyond their existing inspection/debug credentials.

### V3-43 long-horizon scalability seam

Benchmark-only helpers under `tests/benchmarks` own workload definitions,
measurement/supervision artifacts, the `v3-scale-envelope-v1` report and
composition trials. They never participate in runner configuration, capability
negotiation or scientific schema validation. Optional `RuntimeRetentionPolicy`
is composition-only and default off: terminal, objectively dead and fully
finalized fork-capable owners may release live cognition/service graphs into a
complete frozen process-local record. Historical objective/captured evidence
remains queryable; durable subjective restart is still not claimed.

Optional cold history archives, append-only evidence spools and physical
`lineage-store-index-v2` / `civilization-store-index-v2` layouts are separate
versioned siblings. Old publications remain readable, source rows stay
append-only, and derived analytical views never feed cognition. No command,
event, observer semantic, metric family, runner/result schema, replay/codec
marker, SQL migration, capability ownership or `/v2` route is added. The
verified scale envelope stops at 10k for measured lanes; 100k attempts remain
incomplete and real-browser playback is unverified.

### V3-44 generational civilization benchmark seam

`experiments.civilization_benchmark_*` owns the immutable thirty-case registry,
domain fixtures, evidence checks and the thin seed-block comparison composer.
`research_runner.civilization_benchmark_{cli,composition}` owns the bounded CLI,
domain builder/arbiter dispatch, supervised execution, isolated artifact roots
and immutable publication. Simulation still imports none of these modules and
the benchmark never grants world authority, installs a global culture/technology/
office registry or feeds research comparisons into cognition, prompts or stop
selectors.

Artifacts are sibling `civilization-benchmark-run-v1`/`suite-v1` documents with
canonical hashes; they do not alter runner/result/archive schemas. The controlled
mechanism lane may schedule normally admitted commands and must pass its declared
checks. The unassisted research lane records legal nulls as explicit
`unexecuted` checks with complete/partial evidence; a strict suite verification
therefore fails for an honest null, while integrity verification succeeds.
Founder-roster effects stay founder-scoped, initializer differences are composite
treatments with every changed mode declared, and grouped forks delegate to the
existing path-dependence estimator.

V3-44 adds no capability flag, runner schema, command, event, observer semantic,
metric family, write-pair, API route, SQL migration or `/v2` route. Pins remain
runner v4/result v2, latest feature runner v55, 43 commands, 73 observer semantic
types, 136 metric families, replay-v22/codec v20 when selected, Alembic `0017`,
`/v1` and `observer-protocol-v1`. `institutional_economy` and
`multi_hop_testimony_tracking` remain unowned.

### V4-01 open-ended civilizations architecture seam

`simulation.v4_architecture`, `simulation.versioning`, `simulation.migration_plan`,
`simulation.scale`, and `observer.capabilities` publish the V4 vocabulary without
implementing behavior. V4-01 initially declared thirteen contexts: twelve closed
capability flags plus analysis-only `societal_resilience`. Later analysis-only
additions raised the registry to sixteen contexts (`societal_resilience`,
`macro_society_identity`, `economic_inequality`, `social_mobility`); the current
revision is `v4-context-map-v4`. Every context names one authority
(`objective_world`, `owner_scoped`, `detached_analysis`, `presentation_only`),
owning packages, prerequisites, and non-goals; no context declares an
organization, market, polity, institution, or civilization actor, and no global
registry exists.

`V4CapabilityFlags` is closed and unowned: enabling any flag requires
`runner-config-v56` (the active v55 family keyset plus one exact
`v4_capability_flags` sibling; generational siblings follow the selected family)
and then fails closed at `SimulationRunner.from_config` with
`capability_unimplemented` and `stage="v4_capability_flags"`. Default write stays
`runner-config-v4`, the latest feature runner stays `runner-config-v55`, and
feature selection never emits v56. Decoding v1–v55 synthesizes all-off V4 flags.

Four write pairs are reserved (events 23–26, codecs `v21`–`v24`) for
`infrastructure_networks`, `epidemics`, `ecological_feedback`, and `disasters`;
the other nine contexts must reuse existing events. Six migration stages are
ordered and evidence-gated; head stays `0017` and no `0018` file exists. Scale
partitioning is a pure function of a versioned namespace and agent id, with
declarative budgets and an opt-in measurement lane that makes no capacity claim.

`GET /version` additively advertises supported protocols, layout, and
advertised/reserved capability **names**; it never exposes capability-flag values
or configuration payloads, and `observer-protocol-v1` remains the only served
protocol. Both clients stay read-only.

V4-01 adds no command, event, observer semantic type, metric family, write-pair
activation, API route, migration, or behavior. Historical "no v56" sentences
inside the V3 seam sections are scoped to those plans and are not current pins;
the pin table above is unchanged.

### V4-02 macro-society identity seam

`analysis.macro_society_*` owns the closed vocabulary, evidence adapters,
deterministic per-lane and cross-lane detection, stable `msoc-` identity,
forward-only split/merge lineage, three-layer projection, and four metric
families (catalog 136 -> 140). `simulation.macro_society_*` owns the bounded
`macro-society-snapshot-v1` contract, canonical codec, paging, and read/
publication ports. `experiments.macro_society_publication` is the only bridge
from analysis to artifact; `persistence.macro_society_filesystem` stores snapshots
atomically with quotas; `api.routes.macro_society` serves four GET-only `/v1`
routes under `SUBJECTIVE_DEBUG`; the Svelte client adds a read-only panel.

Candidates may overlap, be disputed, be fragmented, or lack self-identification.
Membership is never a partition, and no country, nation, polity, civilization,
government, or organization entity or registry exists. `WorldEngine` authority,
observer protocol, Godot, commands (43), observer semantic types (73), replay
`EVENT_SCHEMA_REPLAY_V22`, codec `v20`, runner v4/v55/v56, and Alembic `0017`
are unchanged. No capability flag is claimed.


### V4-03 organizations seam

`organizations` is the first owned V4 capability flag and requires the accepted
`runner-config-v56` seam; there is no v57 and no per-agent runner key.
`agents.cognition.organization_*` owns a closed owner-scoped ledger of nine
aspects (perceived members, roles, goals, referenced resources, procedures,
records, internal commitments, identity concepts, bounded history) under
`organization-concepts.v1`. Roles reference owner-local offices; goals reference
collective proposals/projects; resources and records reference objective anchors;
commitments reference owner interpretations. Membership is never a partition:
`explicit`, `perceived`, `disputed`, `unknown`, and `former` coexist, overlap is
legal, and temporary claims expire explicitly. Bounded `org_v1` claims travel
inside existing `Talk`/`Tell`; no command, event, observer semantic type, or
write pair is added.

`analysis.organization_*` is detached and read-only: harvest from exported
ledgers, overlapping candidate detection, stable creation-evidence `org-`
identities, three strictly separated layers (objective counts, owner claims,
analytical candidates), forward-only `continued/transformed/split/merge/
dissolved/emerged` lineage, and four metric families (catalog 140 -> 144).
`simulation.organization_*` owns the bounded canonical
`organization-snapshot-v1` and separate read/publication ports;
`experiments.organization_*` is the only bridge from analysis to artifact;
`persistence.organization_filesystem` stores publications atomically with locks
and quotas; four GET-only `/v1` routes require `SUBJECTIVE_DEBUG`; the Svelte
client adds a read-only Organizations panel. No organization actor, objective
roster, treasury, resource pool, global registry, peer-ledger read, or
independent cognition engine exists. No capability flag beyond `organizations`,
command, event, observer semantic type, write pair, API version, or migration is
added; `institutional_economy` and `multi_hop_testimony_tracking` remain unowned.

### V4-04 organizations operations seam

V4-04 deepens the single owned V4 flag `organizations`; it adds no flag, runner
schema, root field, or per-agent mode. `agents.cognition.organization_operations`
owns a second owner-scoped ledger keyed by existing `orgc-` concept ids under
`organization-operations.v1`. Eight domains — resource control, storage, record
keeping, membership admission, membership departure, role assignment, procedure
action, and internal commitment — are beliefs with provenance, never objective
state or permissions. Objective custody and storage remain `holder_id`,
`location_id`, `custodian_repository_id`, and `stored_quantity`.

No operation helper returns, constructs, submits, or resolves an `AgentCommand`;
every physical effect is an ordinary command admitted by `WorldEngine`. Owner
disagreement about membership, authority, resource legitimacy, or procedures is
retained as `disputed` with `contest_count`; no consensus gate exists.
Owner-local `orgd-` decisions and `orga-` actions carry authority basis,
evidence refs, and closed provenance codes; publication mints `orgop-` records
from publication-visible content only.

`analysis.organization_*` harvests operation rows, joins them to existing `org-`
candidates without creating or changing identity/lineage, keeps objective
counts, owner claims, and analytical summaries in three separated types, and
adds two families (catalog 144 -> 146). `simulation.organization_*` adds
canonical `organization-snapshot-v2` while v1 stays decodable and
byte-verifiable; `experiments.organization_*` upgrades and composes v2;
`persistence.organization_filesystem` serves v1/v2; five GET-only `/v1` routes
require `SUBJECTIVE_DEBUG`; the Svelte client adds a read-only operations view.
No command, event, observer semantic type, write pair, `/v2` route, or migration
is added.

### V4-05 organization collective-agency seam

V4-05 deepens the single owned V4 flag `organizations`; it adds no flag, runner
schema, root field, or per-agent mode. `agents.cognition.organization_agency`
owns a third owner-scoped sidecar keyed by existing `orgc-` concept ids under
`organization-agency.v1`: proposals, positions, abstention, amendments,
recognized procedures, collective decision records, and per-actor
implementation/compliance/refusal/owner-attributed sabotage. A collective
decision is an owner belief about a recognized process, never an organization
will, quorum, binding resolution, permission, or global OrganizationLLM.
Bounded `org_ca_v1` claims travel inside existing `Talk`/`Tell`; no organization
object constructs, submits, or executes a command, and silence is never refusal
or sabotage.

`analysis.organization_agency` harvests exported ledgers into detached rows,
joins them to existing `org-` candidates without creating or changing identity,
and adds two families (`organization_collective_agency@1`,
`organization_collective_implementation@1`; metric families 148).
`simulation.organization_*` adds canonical `organization-snapshot-v3` while v1
and v2 remain decodable; six GET-only `/v1` routes require `SUBJECTIVE_DEBUG`;
the Svelte client adds a read-only collective-agency view. No command, event,
observer semantic type, write pair, `/v2` route, or migration is added.

### V4-06 formal rules seam

V4-06 owns the second V4 capability flag, `formal_rules`, on the accepted
`runner-config-v56` seam. It adds no `runner-config-v57`, root field, per-agent
runner key, command, event, observer semantic type, write pair, `/v2` route, or
migration. `agents.cognition.formal_rules` owns a closed owner-scoped ledger
under `formal-rules.v1`: scope, proponents, recognized authority, written
representation anchors, expected sanctions, exceptions, historical versions,
and status. The progression `habit -> expectation -> norm -> documented ->
recognized_enforcement` is monotone per owner rule and versioned.

A rule is one owner's belief about a socially recognized constraint, not an
objective law, permission, prohibition, court order, or enforcement engine.
`WorldEngine`, perception, admission, stop selectors, and memory never read the
ledger; a socially prohibited but physically possible command is still admitted,
and a physically impossible command is still rejected by existing world rules.
Expected sanctions remain beliefs, and exceptions never grant world permission.
Bounded `fr_v1` claims travel inside existing `Talk`/`Tell`; `follow`, `violate`,
`challenge`, `reinterpret`, and `ignore` are declarations, never objective
compliance findings. Competing systems remain separate and mutually linked with
no precedence, majority, quorum, or consensus gate.

`analysis.formal_rule_*` harvests exported ledgers into detached rows and
windows, detects overlapping candidates with stable `frule-` identities,
derives forward-only lineage, projects objective counts, owner claims, and
analytical summaries into three separated layers, and appends
`formal_rule_development@1`, `formal_rule_authority@1`, and
`formal_rule_response@1` (metric families 148 -> 151). `simulation.formal_rule_*`
owns canonical `formal-rule-snapshot-v1`; `experiments.formal_rule_*` is the
only composition bridge; `persistence.formal_rule_filesystem` stores
publications atomically with quotas; six GET-only `/v1` formal-rule routes
require `SUBJECTIVE_DEBUG` and return `formal_rule_disabled` when unconfigured;
the Svelte client adds a read-only formal-rules view.

Pins at V4-06 remained runner v4/v55/v56, result v2/v3, 43 commands, 73 observer
semantic types, 151 metric families, replay-v22/codec v20, `/v1`,
`observer-protocol-v1`, and Alembic `0017`. At that point two V4 flags were owned
(`organizations`, `formal_rules`).

### V4-07 dispute resolution seam

V4-07 owns the third V4 capability flag, `legal_disputes`, on the accepted
`runner-config-v56` seam. It adds no `runner-config-v57`, root field, per-agent
runner key, command, event, observer semantic type, write pair, `/v2` route, or
migration. A dispute is one owner's belief about attributed claims,
counterclaims, testimony, evidence references, rule references, mediation and
authority references, and proposed or declared resolutions. It is never a shared
case file, objective truth, court, judge, jury, verdict, judgment, or binding
settlement; no objective justice oracle or global dispute registry exists.
`WorldEngine`, perception, admission, stop selectors, memory, prompts, and
observer semantics never read a dispute ledger. A socially disputed but
physically possible command is still admitted, and a physically impossible
command is still rejected by existing world rules.

Claims and counterclaims stay separately attributed; opposing claims and
conflicting remembered evidence coexist without reconciliation. Direct and
communicated testimony are distinct, and shared roots are never independent
corroboration. Rule references resolve only against the owner's own formal-rule
ledger: missing or mismatched rules stay `orphaned` or `version_mismatch`, and
`legal_disputes` may run without `formal_rules`. Mediation cases,
recommendations, responses, and outcomes are linked as owner beliefs; the only
undertaking path reuses the existing mediation compiler, and every physical
effect remains an ordinary admitted command. Resolutions are proposals with
`proposed`, `partially_accepted`, `apparently_accepted`, `contested`,
`withdrawn`, `expired`, and `superseded` states. `apparently_accepted` requires
every named party's active declaration and still binds nobody; acceptance
requires a proposal observed in a prior committed tick.

`analysis.dispute_*` harvests exported ledgers, detects overlapping candidates
with stable `disp-` analytical ids, derives forward-only lineage, and appends
`dispute_claim_structure@1`, `dispute_testimony_independence@1`, and
`dispute_resolution_alignment@1` (metric families 151 -> 154). Researcher-only
objective alignment classifies claims as `supported`, `unresolved`,
`inconsistent`, or `not_applicable`; it never reaches cognition, prompts,
memory, world state, observer semantics, or stop selectors. `simulation` owns
canonical `dispute-resolution-snapshot-v1`; `experiments` is the composition
bridge; `persistence.dispute_filesystem` stores `dispute-resolution-store-v1`
atomically with quotas; six GET-only `/v1` dispute routes require
`SUBJECTIVE_DEBUG` and return `dispute_disabled` when unconfigured; the Svelte
client adds a read-only disputes view.

Pins remain runner v4/v55/v56, result v2/v3, 43 commands, 73 observer semantic
types, 157 metric families, 15 V4 contexts, 12 V4 flags, replay-v22/codec v20,
`/v1`, `observer-protocol-v1`, and Alembic `0017` with no `0018`. Four V4 flags
are owned (`organizations`, `formal_rules`, `legal_disputes`, `diplomacy`) and
eight remain unowned.

### V4-08 evidence and testimony seam

V4-08 deepens the owned `legal_disputes` context; it adds no flag, context,
`runner-config-v57`, root field, per-agent runner key, command, event, observer
semantic type, write pair, `/v2` route, or migration. `agents.cognition
.evidence_testimony` owns one owner's general evidence ledger under
`evidence-testimony.v1`: seven requested source kinds plus closed `unknown`,
mandatory provenance (a visible reference anchor plus an opaque correlation
token), an optional chain-of-custody belief limited to artifact, written-record,
and physical-state sources, quantized confidence, closed interpretation,
retained contradictions, and owner-relative evaluation. Evidence is never truth:
witnesses may misremember, records may be wrong, artifacts may be misinterpreted,
and no truth, authenticity, verdict, guilt, liability, winner, oracle, registry,
or global trust score exists. Direct and communicated testimony are distinct;
shared roots are never independent corroboration; a speaker cannot attribute
testimony to another party. Bounded `ev_v1` claims travel inside existing
`Talk`/`Ask`/`Tell`, and no evidence helper constructs, submits, resolves, or
executes an `AgentCommand`.

`WorldEngine`, perception, admission, stop selectors, memory, prompts, and
observer semantics never read the ledger. `apply_evidence_update` accepts only
owner-scoped DTOs and frames; `evaluate_evidence` receives only an
`EvidenceOwnerContext`. `analysis.evidence_testimony_*` harvests exported
ledgers, derives stable `evid-` candidates and forward-only lineage, keeps
objective counts, owner rows, and analytical candidates in three separated
layers with a hard leakage guard, and classifies
`consistent`/`unresolved`/`inconsistent`/`not_applicable` objective alignment for
researchers only. That alignment never reaches cognition, prompts, memory, world
state, stop selectors, or observer semantics. `simulation.evidence_testimony_*`
owns canonical bounded `evidence-testimony-snapshot-v1`; `experiments
.evidence_testimony_*` is the only bridge from analysis to artifact;
`persistence.evidence_testimony_filesystem` stores
`evidence-testimony-store-v1` atomically with quotas; six GET-only `/v1` evidence
routes require `SUBJECTIVE_DEBUG` and return `evidence_testimony_disabled` when
unconfigured; the Svelte client adds a read-only Evidence panel. Three metric
families (`evidence_source_structure@1`, `evidence_provenance_continuity@1`,
`evidence_objective_alignment@1`) raise the catalog from 154 to 157 while the
first 154 keep their ids, order, versions, and value keys.

Pins remain runner v4/v55/v56, result v2/v3, 43 commands, 73 observer semantic
types, 157 metric families, 15 V4 contexts, 12 V4 flags, replay-v22/codec v20,
`/v1`, `observer-protocol-v1`, and Alembic `0017` with no `0018`. Four V4 flags
are owned (`organizations`, `formal_rules`, `legal_disputes`, `diplomacy`) and
eight remain unowned. See `docs/evidence-testimony.md`.

### V4-09 delegation and representation seam

V4-09 deepens the owned `organizations` context on the accepted
`runner-config-v56` seam. It adds no capability flag, `runner-config-v57`, root
field, per-agent runner key, command, event, observer semantic type, write pair,
`/v2` route, or migration. `agents.cognition.delegation_representation` owns a
closed owner-scoped ledger under `delegation-representation.v1`: principals
(`agent`, `organization`, `settlement`, `coalition`, `unknown`), scope, duration,
provenance, support, opposition, revocation, conflicts, and derived recognition.
Recognition is never automatic: a self-claim stays `claimed`; principal acts,
independent support, or office/decision/written bases are required; same-root
retellings never count as independent, and the owner's own support is excluded.
Bounded `rep_v1` frames travel inside existing `Talk`/`Ask`/`Tell`; a verified
speaker cannot attribute a mandate to another party. `WorldEngine`, perception,
admission, stop selectors, memory, prompts, and observer semantics never read the
ledger, and no representation helper returns, constructs, submits, or resolves an
`AgentCommand`. Detached `analysis.delegation_representation_*` harvests exported
ledgers into three separated layers, derives stable `rep-` candidates and
forward-only lineage, and classifies researcher-only scope alignment
(`consistent`, `unresolved`, `inconsistent`, `not_applicable`) that never reaches
cognition. `simulation.delegation_representation_*` owns canonical
`delegation-representation-snapshot-v1`; `experiments` and `persistence` publish
`delegation-representation-store-v1` atomically; six GET-only `/v1` routes require
`SUBJECTIVE_DEBUG`; the Svelte client adds a read-only Representation panel.
Three families append (`representation_mandate_structure@1`,
`representation_recognition_support@1`, `representation_scope_alignment@1`),
raising the catalog 157 -> 160. Pins: runner v4/v55/v56, result v2/v3, 43
commands, 73 observer semantic types, 184 metric families, 15 V4 contexts, 12 V4
flags, replay-v22/codec v20, `/v1`, `observer-protocol-v1`, Alembic `0017`;
`institutional_economy` and `multi_hop_testimony_tracking` remain unowned.

### V4-10 diplomacy seam

V4-10 owns the fourth V4 capability flag, `diplomacy`, on the accepted
`runner-config-v56` seam and adds no `runner-config-v57`, root field, per-agent
runner key, command, event, observer semantic type, write pair, `/v2` route, or
migration. `agents.cognition.diplomacy` keeps one owner's retained relations,
parties, contacts, envoys, negotiations, instruments, declarations,
misrepresentation observations, terminations, and conflicts under `diplomacy.v1`.
Parties are closed to `agent`, `organization`, `settlement`, `coalition`, and
`unknown`; the owner self-party is retained first. Organization/coalition anchors
resolve only against the owner's `orgc-` concepts, settlement anchors only against
visible regions, and missing anchors stay unresolved. Envoy standing derives from
the owner's representation ledger and is recomputed at read time; accreditation
status is only a snapshot. Agreement acceptance requires every party's own
declaration, with an envoy needing recognized standing and covering scope, and
`apparently_accepted` binds nobody. Bounded `dip_v1` frames travel in existing
`Talk`/`Ask`/`Tell`; `WorldEngine`, perception, admission, stop selectors, memory,
prompts, and observer semantics never read the ledger. Detached
`analysis.diplomacy_*` derives six independent inter-society lanes, stable
`dip-` candidates, read-only `org-`/`msoc-` joins, three separated layers, and
researcher-only envoy alignment. Four families append (catalog 160 -> 164).
`simulation.diplomacy_*` owns canonical `diplomacy-snapshot-v1`;
`experiments.diplomacy_*` and `persistence.diplomacy_filesystem` publish
`diplomacy-store-v1` atomically; six V4-10 GET-only
`/v1/simulations/{run_id}/diplomacy` routes require `SUBJECTIVE_DEBUG`; V4-11
adds two treaty routes for eight total; the Research UI adds a read-only panel.
Pins:
runner v4/v55/v56, result v2/v3, 43 commands, 73 observer semantic types, 180
metric families, 15 V4 contexts, 12 V4 flags, replay-v22/codec v20, `/v1`,
`observer-protocol-v1`, and Alembic `0017`; five V4 flags are owned
(`organizations`, `formal_rules`, `legal_disputes`, `diplomacy`,
`organized_conflict`) and seven remain unowned.

### V4-11 treaties and ceasefires seam

V4-11 deepens the owned `diplomacy` context on `runner-config-v56` and adds no
flag, context, runner schema/root field, per-agent key, command, event, observer
semantic type, write pair, `/v2` route, or migration. `agents.cognition
.diplomacy` retains multi-party treaty anchors, immutable parent-linked versions,
participant declarations, later-generation recollections, misrepresentation
observations, terminations, and conflicts under `diplomacy-treaties-v1` /
`treaty.v1`. Parties reuse the five V4-10 kinds and keep the owner self-party
first. Recognition derives from the owner representation ledger; a principal
counts directly, a recognized envoy needs covering `negotiate`/`decide` scope,
`single_act`/`occasion` never cover a treaty, and `apparently_accepted` binds
nobody. Durable records and institutional memory appear only as opaque anchors.
`trt_v1` travels inside existing `Talk`/`Ask`/`Tell` as at most four ordered
chunks (22 fields, 832 characters); `dip_v1` is unchanged. Detached
`analysis.diplomacy_*` harvests token-only treaty rows, derives `dip-edge-`
version lineage, joins `org-`/`msoc-` read-only, keeps three separated layers,
and classifies recollection alignment for researchers only. Four families
append (catalog 164 -> 168). `simulation.diplomacy_*` makes
`diplomacy-snapshot-v2` canonical while v1 stays decodable; `experiments` and
`persistence` keep `diplomacy-store-v1`; eight GET-only `/v1` routes require
`SUBJECTIVE_DEBUG`; the Svelte client adds a read-only treaties view.
`WorldEngine`, perception, admission, stop selectors, memory, prompts, observer
semantics, and Godot never read a treaty ledger.

### V4-12 organized conflict seam

`organized_conflict` is the fifth owned V4 capability flag on the accepted
`runner-config-v56` seam and requires `diplomacy`. It adds no flag, context,
runner schema/root field, per-agent key, command, event, observer semantic type,
write pair, `/v2` route, or migration. `agents.cognition.organized_conflict`
keeps one owner's plans, participations, observations, interpretations,
outcomes, contradictions, terminations, and local episodes under
`organized-conflict.v1`. Eight closed operations (`coordinated_attack`,
`defense`, `movement_group`, `resource_capture`, `structure_attack`,
`route_blocking`, `retreat`, `assistance`) compile only to existing command
names. The deterministic `Wait` replacement is the only command-producing path;
it returns one existing command and never submits or resolves it. Defense grants
no mitigation, resource capture is ground/corpse custody or voluntary `Give`,
structure attack is completed-public-good opposition, route blocking never
closes a route, movement groups are independent `Move`/`Transport`, retreat is
`Flee`, and assistance is `Help`/`Feed`/`Transport`. Bounded `ocf_v1` frames
(12 fields, 256 characters) travel as at most one relation inside existing
`Talk`/`Ask`/`Tell`.

Detached `analysis.organized_conflict_*` consumes committed events only, keeps
objective counts, owner-token rows, and analytical candidates in three separated
layers, detects `individual_violence`, `coordinated_conflict`, and
`persistent_inter_group_conflict` with the locked
`organized-conflict-analysis.v1` thresholds, derives forward-only `oc-` lineage,
joins `org-`/`msoc-` read-only, and classifies researcher-only interpretation
alignment (`consistent`, `unresolved`, `inconsistent`, `not_applicable`). Four
families append (catalog 168 -> 172). `simulation.organized_conflict_*` owns
canonical `organized-conflict-snapshot-v1`; `experiments` and `persistence`
publish `organized-conflict-store-v1` atomically; six GET-only
`/v1/simulations/{run_id}/organized-conflict` routes require `SUBJECTIVE_DEBUG`
and return `organized_conflict_disabled` when unconfigured; the Svelte client
adds a read-only conflict view. `WorldEngine`, perception, admission, stop
selectors, memory, prompts, observer semantics, and Godot never read a conflict
ledger. See `docs/organized-conflict.md`.


V4-13 deepens the fifth owned V4 capability flag `organizations`; it adds no
flag, context, `runner-config-v57`, runner root field, or per-agent runner key.
On `runner-config-v56` with deterministic territorial claims, one owner keeps a
private `borders-claims.v1` ledger over 1-8 sorted logical locations: domain
claims, boundary recognitions over observed adjacency, access expectations in
closed modes, border agreements with closed acts/provisions/status, and retained
disputes. Overlap is legal; recognition is belief; agreements and access
expectations bind no command. Bounded `bdr_v1` relations (256 characters, at most
eight per group) travel inside existing `Talk`/`Ask`/`Tell` and drop malformed,
oversize, or speaker-mismatched groups. Detached `analysis.borders_*` harvests
committed physical-use rows and exported owner rows, keeps physical control,
subjective claim, agreement, and analytical control pattern in four separated
layers with a hard leakage guard, derives forward-only `bord-` lineage, joins
`org-`/`msoc-` read-only, and classifies researcher-only alignment. Four families
append (catalog 172 -> 176). `simulation.borders_*` owns canonical
`borders-snapshot-v1`; `experiments` and `persistence` publish `borders-store-v1`
atomically with quotas; six GET-only `/v1/simulations/{run_id}/borders` routes
require `SUBJECTIVE_DEBUG` and fail closed with `borders_disabled`; the Research
UI adds a four-section read-only border view; the presentation client adds four
border overlay kinds on the existing three evidence classes. `WorldEngine`,
perception, admission, stop selectors, memory, prompts, observer semantics, and
Godot never read a border ledger. See `docs/borders-and-claims.md`.

### V4-14 migration-displacement seam

V4-14 deepens the owned `organizations` context and the V3
`multi_polity_migration` / `regions_migration` seam; it adds no flag, context,
`runner-config-v57`, runner root field, or per-agent runner key. On
`runner-config-v56` with `organizations`, `multi_polity_migration`, and
deterministic regional migration cognition, one owner keeps a private
`migration-displacement.v1` ledger: intents, route beliefs, cause evidence,
social clusters, integration beliefs, and wave observations. Routes are ordered
sequences of two to four logical locations. Physical movement remains ordinary
`Move`/`Transport`/`Flee` admission; beliefs never bind commands, never mint
refugee or asylum status, and never control permission, enforcement,
legitimacy, score, or sovereignty. Bounded `mdp_v1` relations (256 characters,
at most four per group, thirteen semantic fields / fourteen parts) travel inside
existing `Talk`/`Ask`/`Tell` and drop malformed, oversize, or speaker-mismatched
groups. Detached `analysis.migration_displacement_*` harvests committed movement
rows and exported owner rows, keeps objective movement, subjective cause,
analytical wave, and integration outcome in four separated layers with a hard
leakage guard, derives forward-only `mig-` candidates, joins `org-`/`msoc-`
read-only, and classifies researcher-only alignment plus closed
`displacement_like` labels. Four families append (catalog 176 -> 180).
`simulation.migration_displacement_*` owns canonical
`migration-displacement-snapshot-v1`; `experiments` and `persistence` publish
`migration-displacement-store-v1` atomically with quotas; six GET-only
`/v1/simulations/{run_id}/migration` routes require `SUBJECTIVE_DEBUG` and fail
closed with `migration_displacement_disabled`; the Research UI adds a
four-section read-only migration view; the presentation client adds four
migration overlay kinds on the existing three evidence classes. `WorldEngine`,
perception, admission, stop selectors, memory, prompts, observer semantics, and
Godot never read a migration-displacement ledger. See
`docs/migration-displacement.md`.

### V4-15 inter-society relations seam

V4-15 deepens analysis-only `macro_society_identity` without a new flag,
context, `runner-config-v57`, runner root field, per-agent key, command, event,
observer semantic type, write pair, `/v2` route, Godot overlay kind, or
migration. Detached `analysis.inter_society_relations_*` harvests read-only
evidence over contemporaneous `msoc-` candidates, mints ordered content-addressed
`isr-` pairs, keeps objective evidence, analytical pairs, and comparison views
in three separated layers, and appends four metric families (catalog 180 ->
184) beside the existing `inter_society_relation_lanes@1` family. Domain panels
expose counts/coverage/availability only; cultural similarity uses Jaccard and
count keys, never `score`. `simulation.inter_society_relations_*` owns canonical
`inter-society-relations-snapshot-v1`; `experiments` and `persistence` publish
`inter-society-relations-store-v1` atomically with quotas; six GET-only
`/v1/simulations/{run_id}/inter-society-relations` routes require
`SUBJECTIVE_DEBUG` and fail closed with `inter_society_relations_disabled` unless
both `PALIMPSEST_INTER_SOCIETY_RELATIONS_ROOT` and
`PALIMPSEST_INTER_SOCIETY_RELATIONS_CURSOR_KEY` (≥32 UTF-8 bytes) are set; the
Research UI adds a read-only panel. No authoritative civilization relationship
score exists anywhere. See `docs/inter-society-relations.md`.

### V4-17 travel-network seam

V4-17 deepens the owned `infrastructure_networks` context and the V3
`multi_polity_migration` / `regions_migration` seam; it adds no V4 context or
flag and no `runner-config-v57`. `world.travel_network` owns the locked
`travel-network.v1` route-condition contract and derivation;
`world._travel_network` owns private transition and rule-facing helpers and is
allowlisted only for simulation and private-world importers. `WorldState`
stores a bounded ordered `travel_network` tuple seeded at bootstrap and
recomputed at tick boundaries; `Move`, `Transport`, and `Flee` enforce closed,
restricted, capacity, and risk through one condition. Adjacent `VisibleExit`
rows expose local route facts only. Owner-scoped route-quality beliefs reuse
destination memories and existing `regional_migration` biases; they remain
fallible and never become objective truth.

Travel-network runs write event **27** / codec **`v25`**; infrastructure-only
runs keep 23/`v21` and regions-only runs keep 21/`v19`. Infrastructure snapshot
v2 carries bounded route rows while v1 stays decodable. Four detached metric
families raise the catalog to 192 metric families; observer semantics stay **73**,
commands **43**, and Alembic **0017**. The off-gate experiment is `travel_network@1`.


### V4-18 trade-network seam

V4-18 deepens the owned `infrastructure_networks` context, the V3
`multi_polity_migration` / `regions_migration` seam, and the V3 exchange seam;
it adds no V4 context or flag and no `runner-config-v57`. `analysis.trade_networks_*`
reconstructs transfer and local-supply evidence from committed events only,
derives directed corridors, flow composition, observed dependence, major
exchange locations, cross-society flows over contemporaneous `msoc-`
candidates, and forward-only network lineage. No centralized routing, planner,
quota, allocation, price, money, currency, global registry, or composite score
exists.

`simulation.trade_networks_*` owns canonical `trade-networks-snapshot-v1`,
purpose-bound paging, and read/publication ports; `experiments.trade_networks_*`
is the only analysis-to-artifact bridge; `persistence.trade_networks_filesystem`
stores `trade-networks-store-v1` atomically; seven GET-only
`/v1/simulations/{run_id}/trade-networks` routes require `SUBJECTIVE_DEBUG` and
fail closed with `trade_networks_disabled`; the Research UI and Godot observer
render read-only analytical rows. Six trade-network metric families append the
catalog to **198 metric families**; observer semantics stay **73**, commands
**43**, replay-v27/codec **`v25`**, and Alembic **`0017`**. The off-gate
experiment is `trade_networks@1`. See `docs/trade-networks.md`.


### V4-19 supply-chain seam

V4-19 owns the declared `supply_chains` V4 context on the accepted
`runner-config-v56` seam; it adds no V4 context, flag slot, `runner-config-v57`,
root field, or per-agent key. Counts are 15 contexts / 12 flags / seven owned /
five unowned. `world.supply_chain` owns the locked `supply-chains.v1` stage
contract, `SUPPLY_CHAIN_RECIPES`, catalog validation, and the `STRIKE` harvest
probability helper. The legacy six-recipe `example_production_catalog()` and its
digest remain byte-identical; the chain catalog is appended only by
`supply_chain_production_catalog()`.

`analysis.supply_chain_*` reconstructs bounded stage evidence from committed
events only, pairs multi-tick craft starts with completions, derives ten closed
dependency edge kinds over resources, items, structures, storage, transport,
locations, infrastructure, organizations, tools, and skills, enumerates
depth-bounded chains, links forward-only lineage including empty windows, and
reports seven descriptive bottleneck kinds with counts and integer ratios. No
central planner, optimizer, quota, automatic allocation, price, money, currency,
score, ranking, severity, or recommendation exists.

`simulation.supply_chain_*` owns canonical `supply-chains-snapshot-v1`,
purpose-bound paging, and read/publication ports; `experiments.supply_chain_*`
is the only analysis-to-artifact bridge; `persistence.supply_chain_filesystem`
stores `supply-chains-store-v1` atomically; seven GET-only
`/v1/simulations/{run_id}/supply-chains` routes require `SUBJECTIVE_DEBUG` and
fail closed with `supply_chains_disabled`; the Research UI adds a read-only
panel and no Godot overlay. Six supply-chain metric families append the catalog
to **204 metric families**; observer semantics stay **73**, commands **43**,
replay-v27/codec **`v25`**, and Alembic **`0017`**. The off-gate experiment is
`supply_chains@1`. See `docs/supply-chains.md`.

### V4-20 market-like institution seam

`markets_credit` is the eighth owned V4 capability flag on the accepted
`runner-config-v56` seam; no `runner-config-v57`, root field, per-agent key,
command, event, observer semantic type, write pair, `/v2` route, or migration is
added. One owner keeps a bounded `market-institutions.v1` ledger of own-observed
exchange venues, meeting expectations, schedules, emergent broker-like role
claims, and opaque record anchors. Exchange primitives are unchanged. Bounded
`mkt_v1` frames travel inside existing speech; the only command-producing path
replaces `Wait` with one observed adjacent `Move`. Detached
`analysis.market_institutions_*` reconstructs gatherings, venues, market
candidates, participation, owner joins, researcher-only alignment, and
forward-only lineage from committed events only. Four families append the catalog
to 208. `market-institutions-snapshot-v1` and `market-institutions-store-v1`
publish opt-in and atomically; seven GET-only routes require `SUBJECTIVE_DEBUG`.
No global Market object, authoritative price, money, credit, debt, planner,
quota, or allocation exists. See `docs/market-like-institutions.md`.

### V4-21 emergent price seam

V4-21 deepens the same owned `markets_credit` context and adds no context, flag
slot, `runner-config-v57`, root field, per-agent runner key, command, event,
observer semantic type, write pair, `/v2` route, or migration. Price cognition
activates only when `markets_credit` and the V3-18 `subjective_valuation` spec
are both present; otherwise no price ledger is allocated. One owner keeps a
bounded `emergent-prices.v1` ledger of item-kind expectations, unit sources,
observed exchange ratios, quotes, confidence, and notices. Bounded `prc_v1`
relations travel only inside existing `Talk`/`Tell`; no command is created or
replaced, and expectations never alter exchange admission. Detached
`analysis.emergent_prices_*` reconstructs paired ratios, completed and quoted
distributions, owner joins, market distributions through detached V4-20
membership rows, and pairwise convergence from committed events and token-only
exports. Four families append the catalog to **212 metric families**; observer
semantics stay **73**, commands **43**, replay-v27/codec **`v25`**, and Alembic
**`0017`**. `emergent-prices-snapshot-v1` and `emergent-prices-store-v1` publish
programmatically and atomically; seven GET-only
`/v1/simulations/{run_id}/emergent-prices` routes require `SUBJECTIVE_DEBUG` and
both gated settings. No canonical price, global price table, money, currency,
credit, debt, planner, quota, or allocation exists. See
`docs/emergent-prices.md`.

### V4-22 credit-relationship seam

V4-22 deepens the same owned `markets_credit` context and adds no context, flag
slot, `runner-config-v57`, root field, per-agent runner key, command, event,
observer semantic type, write pair, `/v2` route, migration, or Godot overlay.
Credit cognition activates only when `markets_credit` and the V3-17
`structured_commitments` spec are both present; V4-21 price expectations are an
optional input to willingness. One owner keeps a bounded
`CreditRelationshipLedger` under `credit-relationships.v1` with direction,
item-kind principal/repayment terms, conditions, deadlines, collateral-like
claims, revisions, acts, status, trust, willingness, confidence, and notices.
Bounded `crd_v1` frames (16 parts, 320 characters, one relation per
`Talk`/`Tell`) carry `propose`, `accept`, `decline`, `repay`, `default`,
`renegotiate`, `forgive`, `dispute`, and `withdraw`; every act is a declaration
and no command is created or replaced. Physical principal and repayment remain
ordinary `Give`/`ExchangeCompleted`. Detached `analysis.credit_relationships_*`
reconstructs committed claims and `Given` transfers, descriptive performances,
separate `proposed`/`agreed` repayment distributions, counterparty aggregates,
and researcher-only alignment that never reaches cognition. Four families append
the catalog to **216 metric families**; commands stay **43**, observer semantics
**73**, replay-v27/codec **`v25`**, and Alembic **`0017`**.
`credit-relationships-snapshot-v1` and `credit-relationships-store-v1` publish
programmatically and atomically; seven GET-only
`/v1/simulations/{run_id}/credit-relationships` routes require
`SUBJECTIVE_DEBUG`. No bank, money, interest, enforceable debt, credit score, or
canonical credit exists. See `docs/credit-relationships.md`.

`ecological_feedback` is owned by V4-36; `disasters` is owned by V4-39;
`markets_credit` is owned by V4-20/V4-21/V4-22.


### V4-23 accounting-ledger seam

V4-23 deepens the owned `organizations` context and the V3-11 durable-records
seam. Accounting cognition activates only when `organizations` and the
`durable_records` spec are both present; the durable channel keeps its existing
cultural/provenance prerequisites. `agents.cognition.accounting_ledgers` keeps
one bounded owner ledger of entries, claims, revisions, evidence refs, counts,
and notices under `accounting-ledgers.v1`. Five descriptive entry kinds
(`exchange`, `debt`, `inventory`, `organizational_resource`, `contribution`),
six directions, and six owner appraisals exist; `consistent` is not truth and
`suspected_fraudulent` is not proven fraud. Accounting-like records are existing
durable-capable artifacts carrying `acc_v1` relation triples; no new genre,
kind, command, event, observer semantic type, write pair, `/v2` route, or
migration is added. Bounded `acc_v1` frames travel inside existing `Talk`/
`Tell`; accounting content may extend an already-selected `Inscribe` without
changing its verb, kind, or recipient. The evidence bridge is a pure candidate
projection into the existing V4-08 ledger. `analysis.accounting_ledgers_*`
reconstructs committed record/transfer/contribution/speech evidence, keeps
objective, owner, and analytical layers separate, and reports counts, claim
sums, and milli shares only. Four families append the catalog 216 -> 220.
`accounting-ledgers-snapshot-v1` and `accounting-ledgers-store-v1` publish
programmatically after completion; seven GET-only dual-gated
`/v1/simulations/{run_id}/accounting-ledgers` routes fail closed with
`accounting_ledgers_disabled`; the Research UI adds a read-only panel and Godot
adds no overlay. Off-gate `accounting_ledgers@1` is registered. Pins remain 14
V4 contexts, 12 flags, eight owned, 43 commands, 73 observer semantic types,
replay-v27/codec `v25`, `/v1`, `observer-protocol-v1`, and Alembic `0017`.

### V4-24 economic-inequality seam

V4-24 adds the fifteenth V4 context, `economic_inequality`, as analysis-only on
the accepted `runner-config-v56` seam. It owns no capability flag, world state, or
owner state; the registry revision is `v4-context-map-v3` (15 contexts / 12
flags / eight owned / four unowned). Detached `analysis.economic_inequality_*`
measures six independent dimensions (resource possession, productive-tool
access, infrastructure access, storage access, credit relationships, and
organizational resource control) over committed events and detached claims. It
keeps objective possession/access, owner claims, and analytical comparisons in
separated layers with a hard leakage guard, reports per-window distributions and
quantized Gini/Theil/Atkinson/top-share, and compares generation cohorts and
detached `msoc-` societies without ranking or a composite score. Eight families
append the catalog 220 -> 228. `economic-inequality-snapshot-v1` and
`economic-inequality-store-v1` publish programmatically after completion; seven
GET-only dual-gated routes fail closed with `economic_inequality_disabled`; the
Research UI adds a read-only panel and Godot adds no overlay. No command, event,
observer semantic type, write pair, `/v2` route, migration, runner root field, or
per-agent key is added. Pins remain runner v4/v55/v56, result v2/v3, 43 commands,
73 observer semantic types, 228 metric families, replay-v27/codec `v25`, `/v1`,
`observer-protocol-v1`, and Alembic `0017`. See
`docs/economic-inequality.md`.

### V4-26 economic-cascades seam

V4-26 adds the seventeenth V4 context, `economic_cascades`, as analysis-only on
the accepted `runner-config-v56` seam. It owns no capability flag, world state, or
owner state; the registry revision is `v4-context-map-v5` (17 contexts / 12 flags
/ eight owned / four unowned) and the context is reuse-only with prerequisite
`supply_chains`. Detached `analysis.economic_cascades_*` harvests five committed
disruption classes (`resource_loss`, `route_closure`,
`infrastructure_destruction`, `population_loss`, and a documented
tool-production-decline proxy), derives five observable dependency edge kinds
from detached recipe facts plus infrastructure and route topology, and links
bounded chains with `linked`, `unlinked`, `unresolved`, or `unavailable` states.
Objective disruptions and stage facts, dependency structure, and analytical
chains stay in three separated layers with a hard leakage guard. No chain row
asserts an objective cause, severity, impact, priority, blame, or composite
score; a dependency-conditioned observation is not proof of cause. Eight families
append the catalog 236 -> **244** while the first 236 keep their ids, order,
versions, and value keys. `economic-cascades-snapshot-v1` and
`economic-cascades-store-v1` publish programmatically and atomically after
completion; seven GET-only dual-gated
`/v1/simulations/{run_id}/economic-cascades` routes fail closed with
`economic_cascades_disabled`; the Research UI adds a read-only panel and Godot
adds no overlay. No command, event, observer semantic type, write pair, `/v2`
route, migration, runner root field, or per-agent key is added. Pins remain
runner v4/v55/v56, result v2/v3, 43 commands, 73 observer semantic types, 244
metric families, replay-v27/codec `v25`, `/v1`, `observer-protocol-v1`, and
Alembic `0017`. See `docs/economic-cascades.md`.

### V4-25 social-mobility seam

V4-25 adds the sixteenth V4 context, `social_mobility`, as analysis-only on the
accepted `runner-config-v56` seam. It owns no capability flag, world state, or
owner state; the registry revision is `v4-context-map-v4` (16 contexts / 12
flags / eight owned / four unowned). Detached `analysis.social_mobility_*`
harvests committed `KinshipEdgeRecorded` and `AgentCreated.generation_index`
evidence plus six observed outcome domains, translates agent-id-keyed audits
through one identity map, pairs ancestors and descendants at the same window
boundary, and reports 5-bin persistence, upward/downward shares, mean absolute
rank change, and quantized Spearman milli. Each lag 1-4 recomputes its own
statistics. It keeps objective outcomes, owner outcomes, and analytical rows in
separated layers with a hard leakage guard and appends eight families (228 ->
236). `social-mobility-snapshot-v1` and `social-mobility-store-v1` publish
programmatically after completion; seven GET-only dual-gated routes fail closed
with `social_mobility_disabled`; the Research UI adds a read-only panel and Godot
adds no overlay. No command, event, observer semantic type, write pair, `/v2`
route, migration, runner root field, or per-agent key is added. Pins remain
runner v4/v55/v56, result v2/v3, 43 commands, 73 observer semantic types, 236
metric families, replay-v27/codec `v25`, `/v1`, `observer-protocol-v1`, and
Alembic `0017`. No social class, caste, stratum, elite, underclass, merit,
prestige, inheritance right, or composite mobility score exists. See
`docs/social-mobility.md`.


### V4-27 scientific-hypotheses seam

`science` is owned on the accepted `runner-config-v56` seam and adds no context,
flag slot, runner schema, command, event, observer semantic type, write pair,
`/v2` route, or migration. Activation requires `predictive_world_model` and a
`bounded_experimentation` spec. The owner `ExperimentLedger` records claim,
conditions, predicted result, confidence milli, support/contradiction evidence,
source, and append-only revisions; `hyp_v1` claims travel in existing
`Talk`/`Tell` as testimony only. Detached analysis keeps objective evidence,
owner rows, and analytical summaries separate and appends six families (244 ->
250). `scientific-hypotheses-snapshot-v1` / `scientific-hypotheses-store-v1`
publish programmatically; seven GET-only dual-gated routes serve them; the
Research UI adds a read-only panel and Godot adds no overlay. Pins: 17 contexts /
12 flags / 9 owned / 3 unowned, 250 families, 43 commands, 73 observer semantic
types, replay-v27/codec `v25`, Alembic `0017`, `/v1`, `observer-protocol-v1`.

### V4-28 scientific-replication seam

`science` is deepened on the accepted `runner-config-v56` seam. `replication.py`,
`replication_designs.py`, `replication_codec.py`, `replication_communication.py`,
`replication_interpretation.py`, and `replication_actions.py` own frozen designs,
owner attempts/reports/interpretations, bounded `rep_v1` testimony, and one
ordinary `Experiment` compiler. Design identity covers the full payload; exact
and same-kind selectors bind only observed own materials. Automatic execution
requires a delivered design, delivered invitation, and local acceptance.
Detached `analysis.replication_*` preserves executions and owner reports as a
tagged union and appends six families (250 -> 256);
`experiments.replication_completed_run` is the trusted bridge;
`scientific-replication-snapshot-v1` / `-store-v1` publish programmatically;
eight GET-only dual-gated routes and a read-only Research UI panel serve them.
Pending science transitions use `finalization-command-v2` with nested
`replication-state-v1` / `scientific-experiment-state-v1`; v1 is unchanged.
Pins: 256 families, 17 contexts, 12 flags, nine owned / three unowned, 43
commands, 73 observer semantic types, replay-v27/codec `v25`, Alembic `0017`,
`/v1`, `observer-protocol-v1`. No truth, consensus, N-count promotion, group
executor, or analytical feedback into cognition exists.

### V4-29 measurement-instruments seam

`world.measurement` owns frozen physical/read contracts;
`world._measurement` owns engine-only sampling, deterministic bounded display
error, wear and calibration; `simulation.measurement_config` owns the exact v57
spec; `simulation.measurement_serialization` and
`simulation.measurement_checkpoint` own strict leaf/state codecs.
`agents.cognition.measurement*` owns evidence, testimony, appraisal and one
conservative command compiler. `Measure`/`CalibrateInstrument` are ordinary
commands; only `WorldEngine` changes instrument condition. Readings are actor
displays, never target truth. Active runs use event 28 / codec `v26`, domain
envelope 2 and pending v3; absent-spec runs retain every previous pair.

### V4-30 scientific-models seam

`world` retains authority; predictive models are owner-scoped cognition.
`agents.cognition.scientific_models` owns frozen physical/forecast contracts;
`scientific_model_derivation`, `_prediction`, `_scoring`, `_observation`,
`_lifecycle` and `_binding` own pure owner transitions. `simulation
.scientific_model_checkpoint` owns `scientific-model-state-v1`; pending
transitions use `finalization-command-v4` with predictive state mandatory and
replication/experiment correlated. `analysis.scientific_models_*` is detached
and recomputes scoring without importing cognition; it appends exactly six
families (catalog 262). `experiments.scientific_models_*` is the trusted
completed-run and publication bridge. `persistence.scientific_models_filesystem`
implements separate read/publication ports with atomic quota-bounded writes;
`api.routes.scientific_models` serves eight GET-only `SUBJECTIVE_DEBUG` routes.
Readings are owner observations, never target truth; disease is unavailable.
No new flag/context, command, event, replay pair, migration or Godot overlay is
added. Pins: 268 families, 17 contexts, 12 flags (nine owned), `v4-context-map-v6`,
45 commands, 73 observer semantic types, runner v4/v55/v56 with latest opt-in
v57, pending v1 default/v4 predictive, replay 27/`v25` and 28/`v26`,
`/v1`, `observer-protocol-v1`, Alembic `0017`. See `docs/scientific-models.md`.


### V4-31 competing-theories seam

`competition` is not a new V4 context. V4-31 deepens owned `science` with
owner-scoped `competing-theories.v1` ledgers: content-addressed season or net
visible resource-change explanations (`continuity` / `recurrence`), attributed
citations, explicit stances, addressed `thy_v1` speech and teaching receipts,
and frozen same-case forecasts. Support and predictive accuracy remain
independent; no global registry, winner, truth inference or command path is
added. `competing-theory-state-v1` is an owner-only checkpoint leaf and
`finalization-command-v5` is pending-only. Detached analysis appends six
families (262 -> **268**) and publishes `competing-theories-snapshot-v1` /
`-store-v1` with GET-only routes. Pins: 268 families, 17 contexts, 12 flags
(nine owned), `v4-context-map-v6`, 45 commands, 73 observer semantic types,
runner v4/v55/v56 with latest opt-in v57, pending v1 default/v5 competing,
replay 27/`v25` and 28/`v26`, `/v1`, `observer-protocol-v1`, Alembic `0017`.


### V4-32 scientific-institutions seam

V4-32 composes the owned `science` and `organizations` contexts through existing
primitives; it adds no capability flag, context, runner/result schema, command,
event, observer semantic type, write pair, `/v2` route, migration, or Godot
overlay. `analysis.scientific_institutions_*` owns the closed detached
vocabulary, exact contributor detection, window classification, forward-only
`sci-inst-` episode lineage, and three metric families (catalog 268 -> **271**).
`experiments.scientific_institutions_*` owns bounded completion projection,
owner-context joins, explicit capture, scenario composition, and the only
analysis-to-artifact bridge. `simulation.scientific_institutions_*` owns the
canonical bounded `scientific-institutions-snapshot-v1`, codec, paging, and
separate read/publication ports; `persistence.scientific_institutions_filesystem`
implements `scientific-institutions-store-v1` with a single atomic `state.json`
index and content-addressed blobs; five GET-only
`/v1/simulations/{run_id}/scientific-institutions` routes require
`SUBJECTIVE_DEBUG` and fail closed with `scientific_institutions_disabled`; the
Research UI adds a read-only panel.

Stability is analytical and non-backdated: it requires two adjacent complete
windows, the same organization and activity key, a shared surviving typed
carrier, and at least two distinct committed actors. Handoffs and split/merge
edges require exact carriers, an upstream organization transition, and
confirmation at `w+2`. No gap bridging, cross-run identity, predefined
University/Academy class, profession, permission, or global registry exists.
`WorldEngine`, perception, admission, stop selectors, memory, prompts, observer
semantics, and clients never read the read model or its publications.

Pins: 271 metric families, 17 V4 contexts, 12 V4 flags (nine owned / three
unowned), `v4-context-map-v6`, 45 commands, 73 observer semantic types, runner
v4/v55/v56 with latest opt-in v57, replay 27/`v25` and 28/`v26`, `/v1`,
`observer-protocol-v1`, Alembic `0017`; default runner/result v4/v2.

### V4-33 scientific-diffusion seam

V4-33 composes the owned `science` and `organizations` contexts without a new
flag, context, runner/result schema, command, event, observer semantic type,
write pair, `/v2` route, migration, or Godot overlay.
`analysis.science_diffusion_*` owns the closed detached vocabulary, canonical
version fingerprints, forward evidence edges, change/loss/rediscovery
classification, and four metric families (catalog 271 -> **275**).
`experiments.science_diffusion_*` owns explicit finalized-boundary capture,
structural projection of checkpoint rows, carrier markers, context joins, the
only analysis-to-artifact bridge, and the off-gate scenario.
`simulation.science_diffusion_*` owns the canonical bounded
`science-diffusion-snapshot-v1`, strict codec, paging, and separate read/
publication ports; `persistence.science_diffusion_filesystem` implements
`science-diffusion-store-v1` atomically; `api.routes.science_diffusion` serves
six GET-only routes requiring `SUBJECTIVE_DEBUG`; the Research UI adds a
read-only panel.

Delivery is not uptake; a model reference or record read installs no model.
Loss requires explicit closure and two adjacent complete windows; death,
eviction, gaps, and shared roots never confirm loss or independent
rediscovery. `WorldEngine`, perception, admission, stop selectors, memory,
prompts, observer semantics, and clients never read the read model.

Pins: 275 metric families, 17 V4 contexts, 12 V4 flags (nine owned / three
unowned), `v4-context-map-v6`, 45 commands, 73 observer semantic types, runner
v4/v55/v56 with latest opt-in v57, replay 27/`v25` and 28/`v26`, `/v1`,
`observer-protocol-v1`, Alembic `0017`; default runner/result v4/v2.

### V4-34 disease-mechanics seam

V4-34 owns the declared `epidemics` capability and activates the reserved write
pair event 24 / codec `v22` for disease-active runs. `simulation.disease_config`
owns the exact `DiseaseMechanicsSpec` (policy id, sorted founder ids, four
milli thresholds, latent/active durations, recovery immunity) and
`runner-config-v58`; `simulation.disease_checkpoint` owns neutral canonical rows
and the policy digest. `world._disease` owns private sparse `latent` / `active` /
`immune` rows, the simultaneous candidate pass, dead-body reconciliation, and
recorded-effect projection; only `simulation.engine` and `simulation.bootstrap`
import it outside private world modules. Founder latent rows are composed in
`simulation.bootstrap`, never in the runner.

Exposure, transmission, symptom, and terminal draws use one private generator per
`StreamScope("disease-mechanics.v1", (tick, entity, draw_kind))`; disabled runs
never draw. Disease mortality precedes lifespan mortality and reuses ordinary
death, corpse custody, and journey cleanup. `ObservedSelf.symptom_cue` exposes
only the present token `unwell` to the living owner; perception, prompts, memory,
agent-visible API schemas, and observer frames never receive phase, immunity,
source attribution, or transmission confirmation. The ordinary death projection
carries no diagnostic payload, and `DiseaseStateChanged` is excluded before
observer pagination, ticks, detail reads, and stream publication while the
`OBJECTIVE_INSPECTION` raw lanes stay unfiltered. Replay folds recorded net
effects without policy; objective continuation requires a trusted typed spec
whose digest matches the checkpoint.

No command, cognition mode, ledger, metric family, public disease route,
observer semantic type, overlay, or SQL migration is added. Pins: 275 metric
families, 17 V4 contexts, 12 V4 flags (ten owned / two unowned),
`v4-context-map-v6`, 45 commands, 73 observer semantic types, runner v4/v55/v56
with latest opt-in v58, replay 24/`v22` for disease, 27/`v25`, and 28/`v26`,
`/v1`, `observer-protocol-v1`, Alembic `0017`; default runner/result v4/v2. See
`docs/disease-mechanics.md`.

### V4-35 medical-beliefs seam

V4-35 deepens the owned `epidemics` context with an owner-scoped subjective
ledger on the accepted `runner-config-v59` seam (the exact v58 disease family
plus mandatory `medical_beliefs: {"policy_id":"medical-beliefs.v1"}`). The
objective disease model, replay pair 24/`v22`, commands, event schemas, observer
semantics, metric families, routes, and Alembic head are unchanged.
`agents.cognition.medical_beliefs` keeps five cause slots, bounded practice
support, observation frames, chronology-bounded transition rows, seen testimony
roots, cooldowns, and relay anchors. Only consecutive owner observations and
actually delivered `mb_v1` testimony contribute; absence, gaps, and
malformed/oversized frames establish no evidence. No association is a diagnosis
or confirmed cause.

`medical_beliefs_actions` compiles a supported pair into one existing `Move`,
`Sleep`, or `Wait` after science and measurement priority, subject to ordinary
admission and a three-tick cooldown. `medical_beliefs_communication` attaches at
most one bounded `mb_v1` relation to existing `Talk`/`Tell` or, on an eligible
remaining `Wait`, synthesizes ordinary belief-basis speech. A hop-4 root is not
relayed and testimony alone mints no root. An explicit effective-command
override suppresses medical command/speech changes while retaining owner
evidence. Pending medical transitions use `finalization-command-v6` with
`medical-beliefs-state-v1`; v1-v5 bytes stay unchanged. Runtime checkpoints carry
the owner ledger and fork integrity includes its digest only when present.

`experiments.medical_beliefs_capture` runs once and returns detached
`medical-beliefs-evidence-v1` evidence with five lanes: belief, attempt,
owner-observed cue outcome, interpretation, and receiver transmission. Objective
resolutions join by `(owner, tick, command kind)`; `APPLIED` is not relief.
Capture is programmatic and default off, reports `partial` for gaps/caps/
omissions, and never feeds cognition, prompts, world state, observer semantics,
or stop selectors. Off-gate `medical_beliefs@1` pairs v58 and v59 contact-enabled
disease arms. Pins: 275 metric families, 17 V4 contexts, 12 V4 flags (ten owned
/ two unowned), `v4-context-map-v6`, 45 commands, 73 observer semantic types,
runner v4/v55/v56 with latest opt-in v59, pending default v1/latest v6, replay
24/`v22` for disease, 27/`v25`, and 28/`v26`, `/v1`, `observer-protocol-v1`,
Alembic `0017`; default runner/result v4/v2. See `docs/medical-beliefs.md`.

### V4-36 ecological-resources seam

V4-36 owns `ecological_feedback` on exact `runner-config-v60` with mandatory
`ecological_resources`. Ordinary renewable stocks carry local damage, recovery,
and seasonal renewal under an effective capacity; no species, disasters, or new
command surface. Active ecology selects event 29 / codec `v27` / projector
`v2`. From this landing the owned V4 flag count is eleven; only `disasters`
remains unowned. See `docs/ecological-resources.md`.

### V4-37 overexploitation seam

V4-37 deepens owned ecology on exact `runner-config-v61` with mandatory
`overexploitation` (`overexploitation.v1`). Pressure and fallible owner
inference stay local; the physical pair remains 29/`v27`. See
`docs/overexploitation.md`.

### V4-38 commons-governance seam

V4-38 adds voluntary owner-scoped commons evidence on exact `runner-config-v62`
(the v61 overexploitation family plus mandatory `commons_governance` with
`commons-governance.v1` and sorted WATER `stock_ids`). Prerequisites keep
formal rules plus deterministic founder social-norm and institution-concept
modes. Agents fold visible stock-quantity monitoring and bounded `cgo_v1`
speech into owner-local evidence; uncontested accepted rest/out-of-turn may
voluntarily replace `Drink` with `Wait` when thirst is below 0.65. Claims,
turns, sanctions, and access never enter physical admission. Pending uses
`finalization-command-v7` with `commons-governance-state-v1`; world event 29 /
`v27` / projector `v2`, commands, observer semantics, `/v1`, metric catalog,
and Alembic `0017` stay unchanged. Detached programmatic
`commons-governance-report-v1` and off-gate paired experiments
`commons_governance@1` / `commons_governance_two_pools@1` stay research-only.
Pins at that landing stayed eleven owned V4 flags / one unowned (`disasters`).
V4-39 later owns `disasters`. See `docs/commons-governance.md`.

### V4-39 disasters seam

V4-39 owns `disasters` on exact `runner-config-v63` with mandatory
`disasters` (`disasters.v1`). Bounded one-tick pulses cover flood-like, fire,
drought, resource collapse, infrastructure destruction, and epidemic surge
against configured physical targets. Disaster-active runs select reserved
event 26 / codec `v24`. No new command, route, metric-catalog append, or SQL
migration. From this landing all twelve V4 flags are owned. See
`docs/disasters.md`.

### V4-40 societal resilience seam

V4-40 delivers detached analysis-only `societal_resilience`: opt-in finalized
boundary capture over disasters-active v63 runs, ten independent shock-aligned
panels, and programmatic `societal-resilience-report-v1` with no composite
score, route, metric-catalog append, or SQL migration. Trusted
`experiments.resilience_capture.run_with_resilience_capture` builds the report
after ordinary execution; sealed inputs stay internal. Pins unchanged from
V4-39: 275 metric families, 45/73, v63 latest opt-in, disaster 26/`v24`,
`/v1`, `observer-protocol-v1`, Alembic `0017`. See
`docs/societal-resilience.md`.

### V4-41 collapse and recovery seam

V4-41 delivers detached analysis-only collapse/recovery composition adjacent to
`societal_resilience`: opt-in finalized capture without a disasters
prerequisite, eight independent 32-tick indicator axes, frozen-baseline episode
annotations, forward-only succession with continuity/branch-loss notes, and
programmatic `collapse-recovery-report-v1`. No `CivilizationCollapsed`
boolean, composite score, route, metric-catalog append, or SQL migration.
Trusted `experiments.collapse_recovery_capture.run_with_collapse_recovery_capture`
builds the report after ordinary execution; sealed inputs stay internal. Pins
unchanged from V4-40. See `docs/collapse-recovery.md`.

### V4-42 institution networks seam

V4-42 delivers detached analysis-only institutional dependence and cascade
composition over existing organization operating evidence: five lanes
(resources, records, roles, skills, services), evidence-qualified provider →
consumer graphs on 32-tick baselines, labeled hypothetical/observed cascades,
and programmatic `institution-network-report-v1` via opt-in
`experiments.institution_networks_capture.run_with_institution_network_capture`.
Neutral `simulation.institution_networks_evidence` DTOs stay inspect-only.
No organization mortality flag, composite severity, route, metric-catalog
append, or SQL migration. Pins unchanged from V4-41. See
`docs/institution-networks.md`.

### V4-43 organization politics seam

V4-43 delivers detached analysis-only organization-politics composition over
existing organization agency/operation speech plus physical help and death
receipts: five disagreement kinds, reciprocal-help plus aligned-position
faction-like patterns, and programmatic `organization-politics-report-v1` via
opt-in `experiments.organization_politics_capture.run_with_organization_politics_capture`.
Neutral `simulation.organization_politics_evidence` DTOs stay inspect-only.
No political-party types, binding vote, organization actor, route,
metric-catalog append, or SQL migration. Supporting cognition ledger
correctness for stance-less procedure merges and agency `first_tick` seeding
stays local to existing owner ledgers and never feeds analysis findings back
into cognition, admission, or stop selectors. Pins unchanged from V4-42. See
`docs/organization-politics.md`.

### V4-44 organization lineage seam

V4-44 delivers detached historical organization continuity over owner-native
lineage edges and attributed `org_ln_v1` lifecycle declarations
(`split`/`merge`/`dissolve`/`create_successor`/`absorb`). Neutral
`simulation.organization_lineage_evidence` boundary DTOs stay inspect-only.
`analysis.organization_history` builds immutable
`organization-lineage-snapshot-v1` rows; opt-in
`experiments.organization_lineage_capture.run_with_organization_lineage_capture`
never feeds cognition. Explicit publication lands under
`organization-lineage-store-v1`, and GET-only
`/v1/simulations/{run_id}/organizations/historical-lineage` serves authorized
as-of queries. Continuity never inherits legitimacy. Legacy
`/organizations/lineage` and Lineage Explorer contracts remain unchanged. No
new capability flag, metric-catalog append, or SQL migration. Pins unchanged
from V4-43. See `docs/organization-lineage.md`.

### V4-45 ideology-like systems seam

V4-45 adds detached analysis-only ideology-like belief composition; it adds no
capability flag, context, runner/result schema, command, event, observer semantic
type, write pair, API route, metric-catalog family, SQL migration, or Godot
overlay. `simulation.ideology_belief_evidence` projects native `Belief` and
`SemanticBelief` records, committed addressed deliveries, and exact
revision/support witnesses at guarded finalized boundaries. An explicit
versioned researcher codebook maps exact semantic claims or literal legacy
propositions to five theme atoms; there is no `Ideology` domain type, behavior
controller, global registry, or label taxonomy. `analysis.ideology_like_clusters`
and `analysis.ideology_like_systems` derive overlapping 32-tick cross-theme
cores, coherence, complete-case structured-contact concentration, exact
evidence-linked uptake, adjacent-window persistence, and change panels.
`experiments.ideology_like_systems_capture.run_with_ideology_like_systems_capture`
is the only opt-in producer and builds the programmatic
`ideology-like-systems-report-v1` after ordinary execution. The report is
in-process only and never feeds cognition, memory, prompts, admission, observer
semantics, or stop selectors. Pins unchanged from V4-44. See
`docs/ideology-like-systems.md`.

### V4-46 religion-like systems seam

V4-46 adds detached analysis-only religion-like composition over eight native
owner-scoped lanes (myths, rituals, symbols, norms, institutions, identity,
historical narratives, authority roles). It adds no capability flag, context,
runner/result schema, command, event, observer semantic type, write pair, API
route, metric-catalog family, SQL migration, or Godot overlay.
`simulation.religion_like_evidence` projects exact researcher-coded rows and
closed coverage markers at guarded finalized boundaries; a versioned
`religion-like-study-v1` declares selectors and contrastive profiles. No native
label, testimony, authority belief, or shared byproduct becomes proof.
`analysis.religion_like_systems` evaluates fixed non-overlapping 32-tick
windows, retains exact endpoint signatures and separate per-atom support, and
distinguishes `matched`, `insufficient_coverage`, and complete no-match.
`analysis.religion_like_lineage` links adjacent nodes only through an exact
same-owner native row or explicit narrative parent→child witness in a declared
anchor lane, keeping composition changes separate from same-row symbol
revisions. Opt-in
`experiments.religion_like_systems_capture.run_with_religion_like_systems_capture`
builds the in-process `religion-like-systems-report-v1` after ordinary
execution and never changes the scientific result. There is no `Religion`
domain type, gameplay mechanic, behavior controller, universal score,
population label, or global registry. Pins unchanged from V4-45. See
`docs/religion-like-systems.md`.

### V4-49 cognitive level-of-detail seam

`simulation.cognitive_lod` owns immutable absolute-tick level schedules and a
pure owner/tick resolver; `agents.cognition.fidelity` owns the closed
`high`/`medium`/`low` levels and their per-invocation caps and channel gates.
`runner-config-v64` is a wire-only envelope around an exact accepted base
config. The decoded domain config keeps the base `schema_version` for replay,
feature selection, and version-sensitive branches; child run-control metadata
and API schema diagnostics use `wire_schema_version`.

A lower level reduces real work at existing boundaries: recall source caps in
both reference and scoped reconstructors (including destination capacity),
forced deterministic reconstruction, provider-assisted selector suppression,
reduced prospective branches/depth/horizon, held ToM/epistemic state, skipped
reflection, disabled retrospective counterfactuals, and deterministic sleep
consolidation. The same owner runtime, stores, identity, ordinary observation,
command admission, and subjective finalization survive every transition in
either direction. No level, command, memory, or checkpoint payload is rewritten.

Optional `simulation.cognitive_lod_evidence` metadata frames are published only
after a completely finalized tick. `experiments.cognitive_lod_capture` is the
only opt-in report bridge and emits bounded `cognitive-lod-report-v1` evidence
with explicit ranges and coverage limits. Capture failure never changes the
native result. No command, event, replay/codec pair, result version, observer
semantic, metric family, API route, or migration is added; schema, metric, and
capability pins are unchanged from V4-47/V4-48.

### V4-47 civilization-analytics seam

V4-47 adds a detached, read-only historical composition over five lanes from one
ordinary finalized run. It adds no capability flag, V4 context, runner/result
schema, command, event, observer semantic type, write pair, API version, metric
family, or SQL migration. `experiments.civilization_analytics_capture` installs
bounded physical and cultural sinks on a fresh runner only when an explicit
study is supplied; capture-on/off runs share scientific results and objective
state. `experiments.civilization_analytics_sources` joins exact boundaries into
32-tick windows with explicit lane coverage; missing middle evidence stays
unavailable and is never zero or a cross-gap edge. `analysis.civilization_*`
owns pure deterministic detection and forward-only lineage; a multi-region
candidate requires institutional, economic and cultural witnesses with
disjoint native roots, and same-region/co-located similarity never becomes an
edge. `simulation.civilization_analytics_*` owns only neutral snapshot DTOs,
codec and read/publication ports; `experiments.civilization_analytics_publication`
is the sole analysis-to-artifact bridge; `persistence.civilization_analytics_filesystem`
stores 16 bounded immutable revisions per run with a per-run POSIX lock and
no-clobber commit. Six GET-only `/v1/simulations/{run_id}/civilization-analytics`
routes require `SUBJECTIVE_DEBUG`, a 64-hex snapshot digest and no-store
responses. The Research UI adds a read-only panel using explicit digest
selection. No analytical `civ-` ID is readable by `WorldEngine`, admission,
stop selectors, cognition, memory, prompts, observer semantics, replay, or
either client's write path. Pins are unchanged from V4-46.

### V4-50 event-driven cognition seam

`simulation.event_driven_cognition` owns the immutable wake policy and compact,
owner-local screening cursors. `SimulationRunner` screens the existing redacted
observation before preparation, and applies the current LOD directive only to
owners that wake. Idle owners submit nothing; the normal engine still commits the
tick and its autonomous effects. Scheduled reflection uses the native due query.

`runner-config-v65` is a wire-only envelope around an accepted domain config,
with mandatory `event_driven_cognition` and optional sibling `cognitive_lod`.
The base schema still selects physical replay and subjective finalization codecs.
Wake cursors publish at a finalized boundary and travel only in complete
process-local runtime and fork checkpoints. If an interrupted durable commit
cannot be matched to the live applied result, or a cold runner has only objective
history, execution fails closed without disabling objective replay.

### V4-51 routine-policies seam

`agents.cognition.routine_policies` owns the immutable owner-local routine
state, action evidence, deterministic candidate resolution, and escalation
screen. `SimulationRunner` stages a copy of committed owner history, screens
the existing redacted observation before the idle decision, and folds
next-observation corroboration only after an exact applied result and a
successful finalized boundary. A shortcut supplies one ordinary immutable
command; perception, recall, native owner state, proposal binding, subjective
finalization, objective admission, and engine commits are unchanged.

Only FUTURES, MOTIVATION, INTENTION, and PLANNING are bypassed, and the trace
marks those stages unavailable with `routine_policy`. `runner-config-v66` is a
wire-only envelope around an accepted domain config, with mandatory
`routine_policy` and independently optional `cognitive_lod` and
`event_driven_cognition`. Shortcuts execute only on audited exact base versions
with reviewed strategy defaults and no V2/V3/V4 flags. Routine history travels
only in complete process-local runtime and fork checkpoints; cold objective
history fails closed rather than inventing subjective scheduling. No command,
event, replay/codec pair, result schema, observer semantic, metric family,
API version, or migration is added.

### V4-52 hierarchical-scheduler seam

`simulation.hierarchical_scheduler` owns the immutable
`hierarchical-scheduler.v1` cadence document, closed scheduler reasons and
dispatch classes, and the canonical `scheduler-tick-decision-v1` receipt.
`SimulationRunner` computes absolute routine/reflection/analytics slots and
stages one receipt before the existing single commit path; `WorldEngine` keeps
physical authority and commits every tick, including idle ticks.
`runner-config-v67` is a wire-only envelope around an accepted domain base with
mandatory `event_driven_cognition` and `hierarchical_scheduler`, plus optional
`cognitive_lod` and `routine_policy`. Reflection is a calendar opportunity
intersected with native mode, elapsed/contextual checks, and LOD; off-slot
events cannot run it. Durable commits bind the canonical receipt in the same
journal transaction under tag `tick_commit_scheduler_v1` and Alembic `0018`.
`ReplayService.scheduler_decisions` verifies a half-open range against pinned
journal anchors without rerunning cognition or analytics. Detached coarse work
lives only in `experiments.hierarchical_scheduler_capture` and
`analysis.hierarchical_scheduler`; it never feeds decisions, stop selectors,
checkpoints, or authority. No command, event, result/pending codec, observer
semantic, metric family, HTTP surface, or catalog entry is added.

### V4-53 model-routing seam

`llm.routing` owns the closed `model-routing.v1` task vocabulary, immutable
`ModelRoutingSpec`, one pure resolver, bounded invocation-local selection
capture, and a routing decorator that records receipts without changing
results. The LLM request, options, and upstream schemas are unchanged; routing
selects only one configured model name from trusted local component identity.
`runner-config-v68` is a wire-only outer envelope around an accepted domain
base with mandatory `model_routing` and optional `cognitive_lod`,
`event_driven_cognition`, `routine_policy`, and `hierarchical_scheduler`
siblings. It is accepted, never a domain base, and never selects a physical or
pending codec. No command, event, replay/codec pair, result schema, observer
semantic, metric family, HTTP route, or migration is added; Alembic stays
`0018` and default writes stay runner v4 / result v2.

`SimulationRunner` enables the existing ToM and teaching provider policies only
when the routine-social route is configured, routes the existing prospective
selector as `prospective` or the severe fresh-target variant as
`critical_prospective`, and passes the same wrapped provider to native
reflection. The institutional-memory seam reuses active owner-local candidates,
submits only per-call ordinals and closed channel facts, and maps one validated
ordinal back to an existing deterministic selection; all decorators, receipts,
admission, and owner scope remain downstream.

Recording derives transport and cache identity from the same effective model
and provider defaults. Correlation entries are verified by reconstructing the
stored key; an incompatible correlation may fall through to the requested key,
while corruption under that key fails closed. In required exact routed replay,
`llm.ReplayIntegrityGuard` is marked by the recorder and the runtime maps it to
its existing pre-commit cognition failure, independent of trace sampling.

`cognition-trace-v2` adds bounded `model_selections` rows and
`model_selections_truncated`; v1 keys, bytes, and hashes are unchanged. The rows
are detached audit data and never enter pending finalization, snapshots,
scheduling receipts, replay identity, or authority. Detached
`model-routing-report-v1` is produced only by
`experiments.model_routing_experiment` through the `palimpsest-matrix
model-routing` CLI; it separates structural, acceptance, rubric, cost, and
latency measures and never feeds cognition, prompts, stop selectors, or a
composite score.

### V4-63 observer-comparison seam

`simulation.observer_comparison` owns the closed eight-family indicator
registry, frozen scope/sample/shock DTOs, canonical codec, independent objective
and researcher catalogues, and read/publication ports. The objective projection
is derived only from objective evidence and cannot be relabeled or invalidated by
private capture; qualified candidate scopes are minted by the native
macro-society identity algorithm and pinned to one run revision. No composite
score or cross-run identity match exists.

`experiments.observer_comparison_capture` samples finalized boundaries and typed
batch receipts; `experiments.observer_comparison_publication` performs the pure
fixed-window fold and emits both projections; `research_runner
.observer_comparison_composition` is the opt-in verified producer;
`persistence.observer_comparison_filesystem` stores atomic no-clobber revisions
with separate view-specific latest pointers. `api.routes.observer_comparison`
and `api.observer_comparison_service` serve bounded authorized reads without
replay or analysis on GET. The Godot `ComparisonSource` uses one request per
pane and the `ComparisonPanel` shares an absolute time block without seeking.

Presentation LOD lives under `scripts/presentation/render_lod.gd` and
`scripts/view/render_icon_batch.gd`. It aggregates distant agents, edits
accepted-frame indexes only through the reducer, clusters post-reducer events,
and budgets labels and animations. Accepted frames, reducer order, history
navigation, perspective restrictions, and simulation authority remain
independent. V4-63 adds no command, event, replay/codec pair, result schema,
observer semantic type, metric family, capability flag, runner schema, `/v2`
route, or SQL migration; Alembic stays `0018` and `observer-protocol-v1` remains
the only base protocol.

### V4-64 statistical-experiments seam

`experiments.statistical_design`, `statistical_presets`,
`statistical_execution`, `statistical_ledger`, and `statistical_report` own the
trusted matched-study registry, native fixture adapters, scalar mapping, and
report composition. `analysis.statistical_experiments` is pure detached numeric
code over one paired scalar per independent seed and reuses
`analysis.seed_block_statistics` for pointwise Student-t intervals.
`research_runner.statistical_experiment_{store,composition,cli}` owns the local
immutable manifest/cell/report layout, POSIX-locked resume policy, and the
`palimpsest-matrix statistical` sibling command family. Existing matrix-v1
schemas and readers are unchanged.

One study freezes a trusted control and ordered levels of one registered factor,
requires full normalized config equality apart from that factor, and retains a
reasoned disposition for every planned `(arm, seed)`. Reports are conditional on
matched retained coverage, suppress inference while any row is pending or
interrupted, and never classify emergence. Results never feed cognition,
prompts, admission, stop selectors, observer semantics, or clients. V4-64 adds no
simulation capability, command, event, replay/runner/result schema, metric
family, API route, observer pane, external dependency, or migration; Alembic
stays `0018`, default writes remain runner v4/result v2, and all existing pins
are unchanged. See `docs/statistical-experiments.md`.

### V4-65 causal-interventions seam

`simulation.causal_interventions` owns the closed researcher payload catalog,
canonical fingerprints, stable rejection codes, and the
`causal-intervention-boundary-v1` receipt. `world._causal_boundary` owns the pure
private physical transformations, and `WorldEngine.prepare_causal_fork_boundary`
is the only caller. It runs on a freshly restored child at a verified `F`,
before observation or `from_fork_checkpoint`; it never emits an event, runs an
action, edits owner state, or accepts an `AgentCommand`.

`experiments.causal_intervention_design` freezes the strict spec, ensemble
identity, derived parent/child IDs, and roster; `causal_intervention_presets`
owns native fixtures, aliases, fixed ticks, and endpoint registration;
`causal_intervention_runner` builds one verified parent per seed and independent
children through `CaptureForkCheckpoint`; `causal_intervention_report` folds
objective endpoints and paired treatment-minus-control comparisons.
`research_runner.causal_intervention_{store,composition,cli}` owns the immutable
prefix/branch/report layout, POSIX-locked resume, and the
`palimpsest-matrix causal-interventions` sibling command family. Stored evidence
is never read by cognition, prompts, admission, stop selectors, observer
semantics, or clients.

V4-65 adds no capability flag, command, event, replay/codec pair, result schema,
metric family, API route, observer pane, external dependency, or migration;
Alembic stays `0018`, default writes remain runner v4/result v2, and all existing
pins are unchanged. See `docs/causal-interventions.md`.

### V4-66 research reproducibility seam

`simulation.research_audit` owns the versioned start/disposition/report/summary
contracts, canonical codec, detached read/publication ports, and build-identity
types. `llm.audit` owns payload-free invocation receipts; `simulation.runner`
carries one optional run-scoped sink through provider construction and factory
clones without serializing it. `experiments.research_audit_registry` maps the
public V4 catalog and trusted workflow families to immutable starts and native
attempt dispositions; `research_runner.research_audit_composition` owns the
filesystem attempt writer, launcher lock, and detached report publication.
`persistence.research_audit_filesystem` stores canonical no-clobber records,
restricted native artifacts, receipt pages, a single generation pointer, and
redacted revision-pinned indexes. `persistence.research_report_filesystem`
stores immutable `research-report-view-v1` revisions and latest pointers.
`simulation.research_report_views` owns the five closed detached families.

API reads are GET-only under `SUBJECTIVE_DEBUG`: run audit and report views,
standalone experiment catalogue/detail, and exact report revisions. Routes
never serve prompts, messages, recording keys, configs, or report bodies; the
UI receives redacted summaries and explicitly labeled sections. The Research UI
adds audit, standalone experiment catalogue/detail, macro-pattern, epidemic, and
ecology views plus a shared evidence-context strip across governance, conflict,
economy, science, and environment panels; the organizations view adds an as-of
historical-lineage section. Report continuations are signed and bound to the run,
family, revision, and section.
`research_runner.research_audit_cli` provides offline `inspect|verify` with
separate integrity, endpoint, objective replay, and exact-reproduction status.

V4-66 adds no command, event, replay/runner/result schema, observer semantic
type, metric family, capability flag, default writer, base observer protocol,
or SQL migration. Alembic stays `0018`, `/v1` and `observer-protocol-v1` remain
stable, and existing native artifacts stay readable.

### V4-67 open-ended benchmark seam

`experiments.open_ended_benchmark_models` and
`experiments.open_ended_benchmark_suite` own the closed case/variant/check
registry and canonical `open-ended-benchmark-{manifest,cell,report,qualification}-v1`
documents. `experiments.open_ended_benchmark_execution` only constructs ordinary
`SimulationRunner` instances from frozen native configs and samples public
committed boundaries; `experiments.open_ended_benchmark_evidence` folds detached
facts into typed receipts and explicit unavailable rows. Domain extractor
modules under `open_ended_benchmark_{organizations,law,inter_society,economy,
science,health,environment,long_history}.py` never import private world
authority, never mutate a runner and never feed a result back into cognition.

`research_runner.open_ended_benchmark_{store,composition,cli}` own the single
POSIX-locked, no-clobber filesystem publication and the
`palimpsest-matrix open-ended-benchmark` sibling command family. A strict subset
is diagnostic; `--require-complete` refuses missing or incomplete required rows
while retaining legal research nulls. The selected-agent
`GET /v1/simulations/{run_id}/agents/{agent_id}/observation/symptom-cue` read
uses the existing `AGENT_VISIBLE` capability and exposes only `unwell` or null
after exact tick/agent/body checks; it never reads raw disease storage.
`experiments.open_ended_benchmark_collapse_view` maps a native
`CollapseRecoveryReport` to the detached analytical report-view contract.

The benchmark adds no capability flag, command, event, replay/codec pair,
runner/result schema, observer semantic type, metric family, API version,
default writer or SQL migration. The fidelity-treatment design matrix is
test-only (`tests/benchmarks/v4_open_ended_fidelity.py`) and freezes reviewed-v4
`v64`/`v65`/`v66`/`v67` arms and provider-capable `v68` routing arms without
claiming capacity. The 256-founder capacity matrix, full V1/V2/V3 execution,
published-image browser/Godot acceptance and final qualification remain
unexecuted; M8 stays open. See
`docs/v4-open-ended-civilizations-benchmark.md`.
