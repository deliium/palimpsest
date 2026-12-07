# Research UI

[← Research API](research-api.md) · [Back to README](../README.md) · [Godot observer →](godot-observer.md)

Researcher-oriented **V2 web UI** (Svelte + Vite + TypeScript) that answers *why did it happen, and what patterns emerged?* It complements the Godot World Observer, which answers *what happened in the graphical world?*

The SPA lives under `clients/research-ui/` (not a Python package). The API serves built `dist/` at **`/research/`** when `PALIMPSEST_RESEARCH_WEB_ROOT` points at a directory containing `index.html`. Mount order: `/research/` before the Godot catch-all `/`.

## Responsibility split

| Surface | Owns | Must not own |
| --- | --- | --- |
| Godot Observer (`/`) | Spatial world, timeline seek, compact Why? | Matrices, statistical dashboards, multi-graph chrome |
| Research UI (`/research/`) | Run list, matrices, graphs, ledgers, metrics, fork compare, traces, deep links | Authoritative world rendering, tick mutation, inventing emergence |

## Epistemic chrome

Every panel/node/metric chip carries exactly one presentation class:

| Class | Meaning |
| --- | --- |
| `objective_world` | Committed world / journal truth |
| `agent_observation` | Agent-visible projection |
| `agent_memory` | Owner episodic / reconstructed memory |
| `agent_belief` | Beliefs, self-model, goals, emotion, ToM |
| `agent_imagination` | Imagined futures |
| `counterfactual` | Agent CF **or** research fork (labeled which) |
| `research_inference` | Metrics, phenomenon panels, matrix stats, inferred groups/norms |

**Inferred groups, norms, conventions, and community structure are analytical results** (`research_inference` / “Analytical result”) — never unlabeled world facts on the objective timeline.

## Navigation

```text
/research/                      → inspect-scoped run list
/research/runs/:runId           → overview | graphs | agent | analytics | traces | compare
/research/matrix                → experiment-matrix-v1 overview (FS root)
/research/matrix/:matrixId      → cells + aggregate/summary keys
```

Deep-link query keys (credential-free): `run_id`, `tick`, `event_id`, `sequence`, `agent_id`, `view`. Secret-like keys are rejected. Tokens stay in headers / sessionStorage capability slots only.

## Auth

Four in-memory / sessionStorage slots — control, inspection, agent_visible, debug — injected as `x-palimpsest-token` matching the route capability. Open-local when secrets are unset.

## Data sources (high level)

- Run discovery: `GET /v1/research/runs` (`objective_inspection`) — not control `GET /v1/simulations`
- Subjective projections: goals, emotional-state, self-model **projection**, ToM, group/norms/conventions/narratives (`subjective_debug`)
- Graph summaries: `…/memories/summary`, `…/beliefs/summary` (metadata-safe ids only). Count-only `SubjectivePageOut` pages remain unchanged for older clients
- Relationships: observer relationship summaries; social delivery edges from Talked/Asked/Told observer events
- Analytics: metric catalog/documents + ledger summaries (visually separated)
- Traces: existing debugger GETs
- Matrix FS: `GET /v1/research/matrices…` under `PALIMPSEST_RESEARCH_MATRIX_ROOT` (allowlisted files; no `analysis` import)
- Fork compare: `POST /v1/simulations/branches/compare` (research-fork `counterfactual` chrome)

## Godot interoperability

- Research → Godot: `/?run_id&tick&event_id&agent_id` (+ `debugger=1` for Why?)
- Godot → Research: `ResearchUiLink.open` via `JavaScriptBridge` / `OS.shell_open` (Why? panel **Research UI** button)
- Optional same-origin iframe embed on overview; bootstrap failure → new tab

## Local build

```bash
cd clients/research-ui
pnpm install
pnpm test && pnpm build
export PALIMPSEST_RESEARCH_WEB_ROOT="$PWD/dist"
```

See [Development](development.md) and `compose.dev.yaml` for optional compose env passthrough.

## V2 benchmark artifacts

Allowlisted matrix trees under `PALIMPSEST_RESEARCH_MATRIX_ROOT` may include the example `v2-benchmark-suite` manifest plus runtime `aggregate.json` / `metric-summary.json` sidecars. See [V2 benchmark suite](v2-benchmark-suite.md). Unit acceptance: `tests/unit/test_benchmark_research_ui_artifacts.py`.

## V3 extension strategy

Keep `/research/` mount and `/v1` data origin. Prefer additive inspect views, optional query params, and existing epistemic chrome (`agent_belief` vs `research_inference`). Future lineage/settlement/institution/long-horizon compare surfaces consume existing inspection/matrix/branch APIs first; new HTTP shapes only when optional fields cannot express them. Research UI must not start batches, mutate world state, or treat analytical labels as agent-visible truth. Matrix FS schemas stay v1 unless a later plan needs a versioned bump.

Historical memory metric families (`historical_memory_layers`, `historical_memory_transitions`, `historical_memory_queries`) map through `ANALYTICAL_OVERLAYS` to `research_inference` only. AnalyticsPanel may surface layer histograms and query answers from the metric catalog; GraphsPanel provenance chrome for Assmann layers remains deferred. Never add Assmann layer labels to subjective ledger endpoints (`cultural_narratives`, norms, conventions, group formation).

## Historical paging controls

Research UI history views keep one buffered page suffix and drain it before
advancing a server cursor. Local item caps return an explicit `limited` state
with a continuation action; queue saturation is typed and bounded. Marker
discovery is explicit: the first boundary page is followed by a visible
"Load more generations" continuation, and incomplete discovery is labelled.
Refreshing markers re-fetches the run head before advancing high water. Lineage
snapshot discovery resolves the exact requested boundary within a bounded scan;
when the budget ends it shows `scan_limited` plus "Continue publication scan"
rather than substituting the first snapshot. Scope/credential changes abort
in-flight work, reject stale responses, and clear private cached rows. There is
no localStorage/IndexedDB historical cache. See
[Long-horizon scalability](long-horizon-scalability.md).

## See also

- [Research API](research-api.md)
- [Godot observer](godot-observer.md)
- [Research causal debugger](research-causal-debugger.md)
- [V2 benchmark suite](v2-benchmark-suite.md)

## Societies view

The run-scoped **Societies** tab reads the existing family-agnostic metric
catalog and document endpoints (`GET /v1/simulations/{run_id}/metrics` and
`.../metrics/{metric_set_id}/{metric_family}`). It renders
`society_emergence`, `society_divergence`, and `society_isolation` documents
under `research_inference` chrome with the `analytical_inference` epistemic
class. Candidate communities and isolation findings are never presented as
objective facts or agent-visible labels; no Godot/observer protocol change is
required.


## Contact view

The run-scoped `contact` view lists `society_contact`, `contact_cultural_change`,
`contact_hybrid_practice`, `contact_knowledge_transfer`,
`contact_lexical_borrowing`, and `contact_reputation_transfer` from the generic
metric endpoints under `research_inference` chrome. It never presents analytical
results as agent-visible facts and adds no backend route or content payload.

## Symbolic-language view

A researcher-only `SymbolicLanguagePanel` may read
`GET /v1/simulations/{run_id}/observer/agents/{agent_id}/symbolic-language`
under the existing `research_inference` / `analytical_inference` chrome. It
renders digests, bands, counts, and operator mix only; it never displays raw
tokens, message bodies, or prompts, and it does not claim semantic correctness
or convergence.

## Analytical institution panel

`InstitutionsPanel.svelte` reads `institution_emergence` and
`institutional_persistence` through the existing family-agnostic metric
endpoints. Both families map through `ANALYTICAL_OVERLAYS` to
`research_inference` chrome. No backend API, observer protocol, Godot semantic
type, or subjective endpoint changes. Candidates and persistence
classifications are never presented as agent-visible facts.

## Generational research surfaces (V3-42)

The run shell now groups Population, Lineage, Culture, Space, Institutions and
Economy without removing legacy tabs/routes. Every requested surface is
reachable with a populated or explicitly unavailable state.

| Surface | UI home | Source / evidence |
| --- | --- | --- |
| Population timeline | Population | Objective demographics at sampled finalized boundaries |
| Demographic charts | Population | Exact whole-population totals; stage/generation rows |
| Genealogy | Lineage (genealogy) | Objective lineage snapshots/traverse |
| Cohort comparison | Cohorts | Objective census; composite `(run, generation, entry tick, cohort id)` |
| Teacher/student networks | Teaching | Mentorship subjective/analytical participants + returned edges |
| Knowledge genealogy | Lineage (knowledge) | Owner-scoped/analytical knowledge lineage |
| Technology lineage | Technology · Lineage | Technology/knowledge lineage |
| Technology diffusion | Technology · Diffusion | Civilization technology overlays + objective anchors |
| Cultural trait timelines | Culture | Paged cultural evidence traits |
| Vocabulary evolution | Language · Vocabulary | Captured `vocabulary` inventory |
| Semantic drift | Language · Semantics | Retained owner checkpoint sense history |
| Migration flows | Migration | Civilization migration overlays + objective map rows |
| Society comparison | Societies | Candidate community lanes and stored society metrics |
| Narrative lineage | Narratives | Narrative metadata + narrative lineage family |
| Institution timeline | Institutions · Timeline | Concept/office/episode lanes |
| Office succession | Institutions · Office succession | Subjective `office_succession` lineage |
| Institution lineage | Institutions · Lineage | Analytical `institution` lineage |
| Economic exchange networks | Economy | Completed trade overlay hubs (no prices/balances) |
| Collective project history | Projects | Objective project state + retained receipts |
| Generation and tick navigation | Shared navigator | Markers discovered at high-water H; view tick T |
| Seven Godot focus dimensions | Share/open links | Run, tick, agent, location, institution, narrative, technology |
| Objective/subjective/analytical distinctions | Every series/node/edge/row | Per-item badges, owner and window text |

### Marker discovery H versus view tick T

Generation markers are discovered at the finalized high-water `H` from
`GET /observer/run`; viewing boundary `T` never lowers `H`. Selecting a marker
keeps `H` and seeks its server-provided `seek_tick`. Only an explicit Refresh
may advance `H`. A generation-only URL is resolved through actual admission
markers; an explicit tick takes precedence and a conflicting generation shows
`generation_tick_mismatch` rather than rewriting time.

### Cohorts, sampling and provenance

- Cohort identity always includes generation, entry tick and cohort ID. A reused
  ID across entries/generations is not merged; ID-only legacy selection resolves
  only when exactly one loaded row matches.
- Census `living / admitted` is descriptive; it is not Kaplan–Meier survival or a
  causal effect. Zero denominators show `—`.
- Full-history population sampling is explicit, bounded to 32 boundaries per
  load, and discloses omitted boundaries. Gaps are unknown, never zero, and
  sparse samples do not imply birth/death rates.
- Graphs use server budgets unless smaller local caps apply (500 nodes / 1500
  edges). Charts always include an accessible data table and keyboard-selectable
  points.
- Culture/vocabulary require an explicit matrix and cell; the app never scans all
  matrices to guess a run association. `runtime_bound` and `legacy_unverified`
  artifact binding remain visible and are independent of PRESENT/PARTIAL rows.
- Retained semantic history is as-of a checkpoint with `retained_only=true` and
  an unknown prefix. Current labels/symbolic/translation cards are current
  checkpoint metadata, not restored history.
- Capture-off, lifecycle-disabled, debug-denied, missing checkpoint and complete
  empty evidence have distinct notices. No client action starts capture, writes
  artifacts, or mutates the world.

### Deep links and embeds

Credential-free selection keys include the original run/tick/event/agent/view
keys plus `generation_index`, composite cohort keys, scope/identity owner,
evidence class, entity source, native kind, lineage family/node/publication,
civilization row/publication, and location/institution/narrative/technology IDs.
Credentials never enter URLs. The Godot embed is same-origin and isolated; its
explicit new-tab anchor is the fallback when bootstrap fails.

## Organizations panel

The Organizations view renders summary, candidates, operations, collective
agency, and lineage. V4-66 adds an as-of **Historical lineage** section backed by
`/organizations/historical-lineage`; node selection loads that node's native
transitions. A candidate-lineage graph is available behind an explicit
`Show lineage graph` control so canvas rendering stays opt-in. Historical
continuity never inherits legitimacy, and analytical edges stay separate from
owner operation claims.

Read-only summary, candidate table, candidate detail, lineage, and an operations
table from the five `/v1/simulations/{run_id}/organizations` routes
(`subjective_debug`). The operations view shows operation id, domain, act,
stance, authority basis, provenance code, tick, anchor kind, support, and
contest, with a domain filter and a `contested` badge. Disabled and empty states
are explicit; the client performs no candidate detection, identity minting,
lineage derivation, operation classification, or write call.

## Formal rules panel

The **Formal rules** tab renders the six read-only routes: summary counts and coverage, competing candidates, rule stage/constraint/authority/recognition, written representation status, expected sanctions, exceptions, versions with revision kind and supersedes, lineage edges, and declared response counts. The response section is explicitly labelled as declared responses, not objective compliance. `formal_rule_disabled` renders as a normal unavailable state; no client-side rule inference or write action exists.

## Disputes panel

The **Disputes** tab renders the six read-only
`/v1/simulations/{run_id}/disputes` routes (`subjective_debug`). The view has
explicit `loading`, `unavailable` (`dispute_disabled`), `empty`, `available`,
and `error` states, and shows summary counts and coverage, competing candidates,
claims, testimony, evidence and rule references, authority and mediation links,
resolution status, per-party declared responses, and lineage.

The panel presents owner beliefs only: claimed, reported, and declared
positions. Resolutions are labelled as proposals, and `apparently accepted`
requires every named party's active declaration. The client never derives or
displays a verdict, guilt, liability, winner, true owner, or binding
settlement, and it performs no candidate detection, identity minting, lineage
derivation, alignment classification, or write call.

## Evidence panel

The **Evidence** tab renders the six read-only
`/v1/simulations/{run_id}/evidence` routes (`subjective_debug`). It has explicit
`loading`, `unavailable` (`evidence_testimony_disabled`), `empty`, `available`,
and `error` states, and shows summary counts, candidates, sources, custody
status counts, retained contradictions, and lineage.

The panel labels objective alignment as **researcher-only** and presents owner
beliefs only. It never derives or displays truth, authenticity, guilt,
liability, a winning account, or a composite evidence-quality score, and it
performs no alignment classification, candidate detection, or write call.

## Representation panel

The **Representation** tab is read-only. It loads the run summary and mandate
list, then loads positions and revocations on selection. It renders
`representation_disabled` as an explicit unavailable state, shows `claimed`,
`recognized`, `contested`, `rejected`, `revoked`, `expired`, and `superseded`
as server-provided beliefs, and always shows the "owner belief — not legitimacy"
label. The panel computes no recognition, authority, winner, or legitimacy, and
never triggers publication or mutation.

## Diplomacy panel

The read-only Diplomacy panel consumes exactly the six diplomacy routes. It
renders summary counts, relations, parties, envoys, instruments, declarations,
misrepresentation observations, terminations, conflicts, and lineage. Envoy
standing is shown as a server status label, never as authority or legitimacy.
Misrepresentation rows are neutral retained observations. The panel shows
explicit loading, empty, unavailable (`diplomacy_disabled`), and error states,
and never aggregates lanes or invents a score.

### Treaties view (V4-11)

The read-only Diplomacy panel adds a Treaties section. It lists subject kind,
participant count, current version, derived status, and opened/last ticks;
selecting a treaty shows versions in order (change kind, status, acceptance
basis, participants, provision kinds, record and institutional-memory anchor
counts, parent links), declarations, recollections, and version lineage. Terms
digests are shown only as opaque values. The panel never computes authority,
recognition, alignment, legitimacy, enforcement, a score, or a winner.

## Organized conflict panel (V4-12)

The Research UI adds a read-only Organized conflict panel reachable from the
Institutions tab and a direct `conflict` view URL. It renders published episode
classifications, participant counts, plans, interpretations, alignment, and
coverage. It derives no authority, legitimacy, enforcement, score, winner, or
war status.

## Borders and claims panel (V4-13)

The read-only **Borders and claims** run tab renders four epistemic sections:
physical control (objective), claims (subjective), agreements (subjective), and
control patterns (analytical). It fetches the six border GET routes, maps
`borders_disabled`/503 to an explicit unavailable state, and derives no
authority, legitimacy, enforcement, score, winner, or sovereignty wording.

## Migration and displacement panel (V4-14)

The read-only **Migration and displacement** run tab renders four epistemic
sections with badges:

1. Movement and routes (`objective`)
2. Cause evidence (`subjective`)
3. Waves and clusters (`analytical`)
4. Integration outcomes (`integration`)

It fetches the six migration GET routes, maps
`migration_displacement_disabled`/503 to an explicit unavailable state, and
labels `displacement_like` as analytical with the caveat that it is a
researcher-only classification from independent causal evidence, not a legal or
social status. The panel never renders `Refugee`, `Asylum`, `Forced`, or
`Displaced person` as a status label, and it derives no wellbeing,
assimilation, score, winner, or sovereignty wording.

## Inter-society relations panel (V4-15)

The read-only **Inter-society relations** run tab (view id
`inter-society-relations`) renders eight domain panels, windowed time series,
and vectorial pair/window comparison for published `isr-` pairs. It fetches the
six inter-society-relations GET routes, maps
`inter_society_relations_disabled`/503 to an explicit unavailable state, and
never invents a composite civilization relationship score, alliance/enmity
score, trust score, or rank chrome.

## Infrastructure networks panel (V4-16)

The read-only **Infrastructure networks** run tab (view id
`infrastructure-networks`) renders published objective asset inventory, edges,
and condition counts. It fetches the seven infrastructure-networks GET routes
(including the objective route-condition page),
maps `infrastructure_networks_disabled`/503 to an explicit unavailable state,
and never invents an infrastructure health score or civilization score.

## Travel network (V4-17)

The Infrastructure networks panel adds an objective Routes table fed by
`GET .../infrastructure-networks/routes`. It shows status, seasonal
availability, blockage cause, duration, capacity, risk, quality, and as-of tick.
The panel maps 503 to the existing disabled state and never renders a score or
action control.

## Trade networks panel (V4-18)

The read-only Trade networks view lists corridors, flow composition, exchange
locations (including major and trade-post flags), observed dependence,
cross-society flows, and analytical network lineage. It provides a
`window_index` selector and shows an explicit disabled message on
`trade_networks_disabled` plus an empty state without inventing a network. It
never displays price, money, a composite trade score, or a planned route.

Current catalog: 275 metric families; 45 commands; 73 observer semantic types; Alembic `0017`.


V4-24 appends eight economic-inequality families (220 -> 228) and adds seven GET-only dual-gated economic-inequality routes plus a read-only Research UI panel; see [Economic inequality](economic-inequality.md).

V4-25 adds a read-only Social mobility panel showing domains, generations, generation lags, and coverage with honest `unavailable` and `insufficient_samples` states. See [Social mobility](social-mobility.md).

V4-26 adds a read-only Economic cascades panel with summary, disruptions,
dependencies, chains, propagation, and coverage sections. Chain state is rendered
as the literal `linked`, `unlinked`, `unresolved`, or `unavailable` token; no
severity, ranking, or causal badge is shown. See
[Economic cascades](economic-cascades.md).


V4-27 adds a read-only Scientific hypotheses panel: summary, hypotheses,
evidence, tests, revisions, sources, and coverage. Status and source tokens are
rendered literally and confidence is shown as `n/1000`; no truth, proof,
accuracy, ranking, or score vocabulary is used.


The Scientific hypotheses panel is read-only and shows status/source tokens literally with no truth or score vocabulary.

## Scientific models panel

A read-only **Scientific models** panel renders published owner-scoped
predictive snapshots: summary counts, models, prior predictions, observed
outcomes, calibration groups, revisions, paired comparisons and coverage. It
labels predictive probability, owner-observed outcome, retained-cohort
calibration, lower loss on paired observations and net resource change (not
isolated regeneration). It never edits models, revises forecasts, triggers
experiments or advances ticks. See [Scientific models](scientific-models.md).

## Competing theories panel

A read-only **Competing theories** panel renders published owner-scoped theory
snapshots through the eight `competing-theories` routes (`subjective_debug`).
Summary counts show claims and declared support edges; section tabs cover
theories, declared support, citations, predictions, failures, transmission and
coverage. Declared support and observed predictive performance are presented on
separate axes with separate denominators, and citations/teaching are labelled as
testimony rather than verified evidence. `competing_theories_disabled` renders as
a disabled state and a missing run or publication renders separately. The panel
pins the selected publication and cursor, ignores stale responses, exposes no
champion/rank/score badge, performs no mutation and never advances ticks. See
[Competing theories](competing-theories.md).

## Science diffusion view

The read-only `science-diffusion` view shows coverage, versions, transmissions, changes, and knowledge-genealogy links for a pinned publication. Carrier occurrences, owner uptake, and analytical joins are labeled separately; cursor expiry reloads the same publication.

## Research audit and reproducibility views

The `research-audit` run view reads
`/v1/simulations/{run_id}/research/audit` under `SUBJECTIVE_DEBUG`. It renders
the immutable unit summaries: workflow, experiment, execution, unit, derived
state, attempt count, roster state, coverage, and report identity. It does not
display prompts, messages, recording keys, or raw configuration. Integrity,
endpoint verification, objective replay, and exact-reproduction eligibility are
separate concepts; use the CLI in
[Research reproducibility](research-reproducibility.md) to verify them.

The standalone **Experiments** screen (`/research/experiments`) lists
filesystem-only studies from `/v1/research/experiments` without requiring a
manager-backed simulation run. Expanding an execution reads the exact
workflow/experiment/execution audit rows, including attempt counts, derived
state, coverage, and pinned report digest, without inventing a manager-run row.

## Macro-pattern views

The `macro-patterns` run view reads
`/v1/simulations/{run_id}/research/reports/{family}` under `SUBJECTIVE_DEBUG`.
Families are `resilience`, `collapse-recovery`, `institution-networks`,
`ideology-like`, and `religion-like`. Each section reports its evidence class,
method/version, native unit, window, eligible/observed/excluded counts, coverage
reason, and bounded rows. A partial page is labeled; no composite score,
ranking, or client-side classification is computed. A run-scoped `section`
selection is accepted only on this view and is forwarded to the report read.
Signed `next_cursor` continuations bind the run, family, report revision, and
section; a cursor cannot be replayed against another section or revision.

## Epidemic and ecology views

The `epidemics` view reads `epidemic_infections`, `epidemic_symptoms`, and
`epidemic_spread` from the existing
`/v1/simulations/{run_id}/observer/research-modes` route under
`SUBJECTIVE_DEBUG`. The `ecology` view reads `ecology_changes` and
`ecology_disasters` under `OBJECTIVE_INSPECTION`. Pages bind to the same
native boundary/revision; objective ecology series and symptom-visible
epidemic channels stay separate. Missing evidence, capture-off, and partial
coverage render as distinct states.

## Evidence context strip

`ResearchEvidenceContext.svelte` presents evidence class, method, unit, native
window, pinned revision, eligible/observed/excluded denominators, coverage
reason, and an anchor link only when a proved target exists. The governance,
conflict, economy, science, environment, epidemiology, and macro-pattern views
all reuse this strip; a descriptive analytical row without a proved spatial
occurrence stays in the Research UI and does not fabricate a Godot event.
