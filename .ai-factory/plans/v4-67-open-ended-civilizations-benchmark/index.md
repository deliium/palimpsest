<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-67 Open-Ended Civilizations Benchmark

Mode: ultra  
Branch: main  
Created: 2026-12-07  
Plan ID: `v4-67-open-ended-civilizations-benchmark`

## Original Request

v4-67 final open ended civilizations benchmark

Naming requirement:

Use `v4-67-open-ended-civilizations-benchmark`.

Create the complete V4 acceptance and research benchmark suite.

Run all V1, V2 and V3 regression suites.

Create multiple reproducible scenarios covering:

## Organizations and coordination

- emergent large organization
    
- collective decision with partial non-compliance
    
- disputed representation
    
- organization succession
    
- split/merger
    

## Rules and legal systems

- formalized norm
    
- disputed contract
    
- contradictory testimony
    
- inaccurate record used as evidence
    
- mediator/institutional resolution
    
- rule change across generations
    

## Inter-society dynamics

- diplomacy
    
- treaty
    
- treaty violation
    
- contested border
    
- organized conflict
    
- ceasefire
    
- mass migration
    
- cultural contact
    

Do not require war/statehood to emerge.

## Economy

- persistent trade route
    
- multi-stage supply chain
    
- market-like gathering
    
- subjective prices
    
- credit/default
    
- accounting records
    
- inequality development
    
- intergenerational mobility
    
- disruption cascade
    

## Science

- hypothesis
    
- experiment
    
- independent replication
    
- measurement error
    
- competing theories
    
- predictive model comparison
    
- knowledge diffusion
    
- science-like institution
    

## Disease

- hidden objective disease spread
    
- incorrect medical belief
    
- effective/ineffective interventions
    
- scientific learning about disease
    

## Ecology

- renewable resource use
    
- overexploitation
    
- commons dilemma
    
- governance attempt
    
- environmental recovery or continued degradation
    

## Shock and collapse

- disaster
    
- infrastructure loss
    
- knowledge loss
    
- institution failure
    
- resilience
    
- fragmentation
    
- recovery/successor society
    

Do NOT require collapse.

## Population scale

Benchmark:

- hundreds of agents
    
- higher target scale where measured performance permits
    
- cognitive LOD
    
- event-driven cognition
    
- routine policies
    
- model routing
    
- hierarchical scheduler
    

Compare cost and outcome distortion against smaller high-fidelity reference scenarios.

## Godot acceptance

Godot visualization must be considered a first-class V4 deliverable.

Verify zero-install use:

container runtime  
+  
browser

No user installation of Godot.

No manual Web export.

Validate:

- world loads
    
- live mode
    
- replay
    
- backwards/forwards event stepping
    
- historical seek
    
- generation seek
    
- multi-scale zoom
    
- agent view
    
- settlement view
    
- region/world view
    
- organization view
    
- institution lineage
    
- diplomacy overlay
    
- border/claim overlay
    
- organized conflict visualization
    
- migration visualization
    
- infrastructure visualization
    
- trade network
    
- supply chains
    
- science overlay
    
- epidemic researcher view
    
- agent-perspective disease view
    
- ecology/depletion overlay
    
- technology diffusion
    
- cultural/ideological analytical overlays
    
- societal collapse/recovery history
    
- forked-run navigation
    
- deep links to Research UI
    

Ensure visual aggregation/LOD never alters simulation state.

## Scientific invariants

Verify:

- WorldEngine remains sole objective physical authority.
    
- organization/civilization analytical IDs never control physics.
    
- organizations act only through agents/procedures.
    
- social rules are not physical laws.
    
- evidence can be false.
    
- written records can be false.
    
- representatives can lack legitimacy.
    
- treaties are socially enforced, not magically enforced.
    
- organized conflict requires actual agent actions.
    
- money/markets are not hard-coded necessities.
    
- scientific models may be wrong.
    
- agents cannot access objective infection state without valid observation.
    
- ecology responds only through explicit world mechanics.
    
- collapse is analytical, not a magical state transition.
    
- cognitive LOD preserves agent historical identity.
    
- Godot remains read-only.
    
- researcher overlays never become agent knowledge.
    
- all experiments remain auditable and replayable where configured.
    

V4 is complete when the project can support long-running, multi-society experiments in which organizations, economic networks, formal rules, knowledge systems, conflict/cooperation and environment feedback may emerge, transform or disappear without those macro outcomes being explicitly scripted.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes
- Git: remain on `main` (`git.create_branches: false`); no branch or worktree created.

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"

Rationale: V4-67 is the integrated qualification gate for M8. It does not absorb the remaining M6 or M7 capability work.

## Requirements Reconciliation

Authority: The Original Request sets scope and completion criteria. `.ai-factory/RULES.md`, `.ai-factory/rules/base.md`, and `.ai-factory/ARCHITECTURE.md` define authority and engineering boundaries; executable native codecs, gates and clients determine compatible inputs. The roadmap sets milestone direction. Existing evidence documents inform reuse and baselines, not proof of new results.

| Decision or supported combination | Source | Verification |
|---|---|---|
| 27 reproducible controlled case groups across eight domains, plus one integrated autonomous case; authored opportunities prove mechanisms only | Original Request — domain sections and completion; `.ai-factory/ARCHITECTURE.md` — Key Principles; `docs/v3-benchmark-suite.md` — Qualification | Tasks 4–11 and 19; native receipts and negative controls, autonomous fixed-horizon evidence with legal nulls |
| Autonomous runs, matched declared treatments, verified grouped forks and a long multi-region history retain distinct scientific and audit identities | Original Request — reproducibility and scientific invariants; `docs/{statistical-experiments,causal-interventions,research-reproducibility}.md`; `src/experiments/research_audit_registry.py` | Tasks 1–3, 10–11 and 19; full vs diagnostic rosters, audited flags-off controls, single-run capture, paired seeds, resume/tamper checks and exact twins |
| Fidelity treatment on a legal exact config, vs same-size matched and smaller high-fidelity references; generational capacity and flags-off fidelity use distinct workloads | Original Request — Population scale; `docs/{v4-population-scale,cognitive-lod,event-driven-cognition,routine-policies,hierarchical-scheduler}.md`; architecture — V4-53 | Tasks 12–13; arm preflights, cost/distortion, independent replay/owner identity, and 200+ live owners across the full required window on all three durable seeds |
| Positive browser coverage on the shipped image; explicit absent or denied with capture off/wrong perspective; raw disease remains researcher-only, selected agent sees only allowed self cue | Original Request — Godot acceptance and scientific invariants; `docs/{observer,disease-mechanics}.md`; `ObservedSelf.symptom_cue`; `src/experiments/research_report_publication.py` | Tasks 14–16; native collapse report publication, exact boundary/permission matching, exact occurrence proof, and zero viewer writes |
| All old suites execute against the source under qualification; existing codecs, flags-off and legacy artifact reads stay compatible | Original Request — legacy regression and invariant gates; `docs/{development,v2-benchmark-suite,v3-benchmark-suite}.md`; `simulation.compatibility` | Tasks 17–19; version-specific collection and terminal receipts, full default/integration/Compose and pinned client suites, separate new V4 acceptance rows |
| M8 passes when capability, durability, observable long-horizon trajectories, hundreds-scale and zero-install acceptance are measured; war, statehood and collapse are optional observations | Original Request — V4 completion and domain non-goals; `.ai-factory/ROADMAP.md` — M8 | Tasks 19–20; immutable qualification with unambiguous coverage and candid capacity limits |

## Architecture and Decisions

- Benchmark-only adapters compose ordinary runner, finalized capture, verified fork, audit and read-only analytics. `WorldEngine` remains the sole objective mutator; owner beliefs, institutional records, analyzed candidates and renderer aggregation have their native separate authorities.
- Freeze assignments and case checks before executing. In composite cases, native exact-version compatibility wins: represent incompatible combinations as separate verified cells of the same case. Never exchange a controlled signal for unassisted evidence or replay verification for exact owner/provider reproduction.
- Keep existing runner, replay, event, result, observer base protocol, migration and default writer versions intact. The benchmark ID is unrelated to scheduler wire schema `runner-config-v67`. New benchmark artifacts are siblings; the Godot symptom and collapse surfaces are capability-gated reads only.
- V4-48 did not qualify hundreds of live agents; V3's 10k/100k measures were ticks, not simultaneous population. The measured target is a new gate. An unqualified upper capacity tier or legal macro null is retained, rather than silently discarded.
- Track current version acceptance in `simulation.compatibility`. Roadmap counts and mentions of v63 reflect dated feature landings; v64–v68 are separate wire-only envelopes, not alternative defaults.

## Phase Index

1. [Phase 1: Benchmark contracts and execution](phase-01-contracts.md) — Tasks 1–3
2. [Phase 2: Coordination, law, and inter-society cases](phase-02-social.md) — Tasks 4–6
3. [Phase 3: Economy and scientific practice](phase-03-economy-science.md) — Tasks 7–8
4. [Phase 4: Disease, ecology, shocks, and integrated history](phase-04-world-history.md) — Tasks 9–11
5. [Phase 5: Population scale, cost, and distortion](phase-05-scale.md) — Tasks 12–13
6. [Phase 6: Published-image Godot acceptance](phase-06-godot.md) — Tasks 14–16
7. [Phase 7: Scientific invariants and legacy regressions](phase-07-invariants-regressions.md) — Tasks 17–18
8. [Phase 8: Final qualification and release evidence](phase-08-qualification.md) — Tasks 19–20

## Cross-Phase Dependencies

- Task 2 consumes Task 1 contracts; Task 3 consumes Tasks 1–2 and owns publication.
- Tasks 4–10 consume Task 2; Task 11 consumes the verified stepping/audit/CLI path from Tasks 2–3 and the fixture and evidence contracts from Tasks 4–10.
- Task 12 consumes Tasks 2–3; Task 13 consumes Task 12's validated treatment matrix.
- Task 14 consumes benchmark data and fixture identities from Tasks 3–11. Task 15 adds native report publication and the symptom cases to Task 14's producer (using Task 10's capture). Task 16 qualifies the resulting image and fixtures using both tasks.
- Tasks 17–18 require the completed implementation through Task 16; Task 19 aggregates production verification plus Tasks 11, 13 and 16–18, then Task 20 updates docs and milestone status from that evidence.

## Tasks

### Phase 1: Benchmark contracts and execution

- [x] Task 1: Freeze the case, assignment, and evidence contracts ([details](phase-01-contracts.md#task-1-freeze-the-case-assignment-and-evidence-contracts)).
- [x] Task 2: Execute ordinary runs and verify native evidence ([details](phase-01-contracts.md#task-2-execute-ordinary-runs-and-verify-native-evidence)).
- [x] Task 3: Publish and verify resumable benchmark runs ([details](phase-01-contracts.md#task-3-publish-and-verify-resumable-benchmark-runs)).

### Phase 2: Coordination, law, and inter-society cases

- [x] Task 4: Implement organization and coordination cases ([details](phase-02-social.md#task-4-implement-organization-and-coordination-cases)).
- [x] Task 5: Implement formal rules, law, and evidence cases ([details](phase-02-social.md#task-5-implement-formal-rules-law-and-evidence-cases)).
- [x] Task 6: Implement inter-society dynamics cases ([details](phase-02-social.md#task-6-implement-inter-society-dynamics-cases)).

### Phase 3: Economy and scientific practice

- [x] Task 7: Implement economic cases and residual controls ([details](phase-03-economy-science.md#task-7-implement-economic-cases-and-residual-controls)).
- [x] Task 8: Implement science cases and independent evidence checks ([details](phase-03-economy-science.md#task-8-implement-science-cases-and-independent-evidence-checks)).

### Phase 4: Disease, ecology, shocks, and integrated history

- [x] Task 9: Implement abstract epidemic and medical-learning cases ([details](phase-04-world-history.md#task-9-implement-abstract-epidemic-and-medical-learning-cases)).
- [x] Task 10: Implement ecology, disruption, and continuity cases ([details](phase-04-world-history.md#task-10-implement-ecology-disruption-and-continuity-cases)).
- [x] Task 11: Run a long-horizon multi-society composition ([details](phase-04-world-history.md#task-11-run-a-long-horizon-multi-society-composition)).

### Phase 5: Population scale, cost, and distortion

- [x] Task 12: Build the frozen fidelity-treatment matrix ([details](phase-05-scale.md#task-12-build-the-frozen-fidelity-treatment-matrix)).
- [x] Task 13: Measure the scale envelope and report distortion ([details](phase-05-scale.md#task-13-measure-the-scale-envelope-and-report-distortion)).

### Phase 6: Published-image Godot acceptance

- [x] Task 14: Seed and exercise the shipped observer and replay controls ([details](phase-06-godot.md#task-14-seed-and-exercise-the-shipped-observer-and-replay-controls)).
- [x] Task 15: Close the selected-agent and collapse/recovery presentation gaps ([details](phase-06-godot.md#task-15-close-the-selected-agent-and-collapserecovery-presentation-gaps)).
- [ ] Task 16: Exercise every overlay and linked view in a real browser ([details](phase-06-godot.md#task-16-exercise-every-overlay-and-linked-view-in-a-real-browser)).

### Phase 7: Scientific invariants and legacy regressions

- [x] Task 17: Add the V4 traceable invariant gate ([details](phase-07-invariants-regressions.md#task-17-add-the-v4-traceable-invariant-gate)).
- [ ] Task 18: Execute all legacy suites and record receipts ([details](phase-07-invariants-regressions.md#task-18-execute-all-legacy-suites-and-record-receipts)).

### Phase 8: Final qualification and release evidence

- [ ] Task 19: Execute V4 qualification and seal the evidence ([details](phase-08-qualification.md#task-19-execute-v4-qualification-and-seal-the-evidence)).
- [ ] Task 20: Document the release and gate M8 completion ([details](phase-08-qualification.md#task-20-document-the-release-and-gate-m8-completion)).

## Commit Plan

- After Tasks 1–3: `feat: add V4 benchmark execution and artifact contracts`
- After Tasks 4–8: `feat: add V4 social, economic, and science benchmark cases`
- After Tasks 9–13: `feat: qualify V4 environmental history and fidelity workloads`
- After Tasks 14–17: `test: qualify the V4 observer and scientific invariants`
- After Tasks 18–20: `test: seal V4 acceptance and legacy regression evidence`

## Definition of Done

- Every controlled check has native positive and negative evidence; all autonomous assignments, including long history, have reproducible manifests and adequate observable coverage with legal nulls distinguished from missing data.
- The 256-founder durable lane sustains at least 200 live owners at every committed boundary 1–256 on all three required seeds. Each of the five treatments has measured cost/work, matched distortion, replay coverage and identity evidence. Publish only qualified higher tiers.
- A source-matched runtime image and real browser prove every Godot control and the Research UI round trip, without a host editor or manual export; objective behavior and authority are unchanged by the viewer.
- All 18 invariant rows and the actual full V1, V2 and V3 regression gates pass with source-bound evidence. The qualifier and docs reproduce the result. M8 remains open if a required gate is missing or fails.

## Verification Guards

- `tests/unit/test_open_ended_benchmark_case_wiring.py` fails whenever any controlled case resolves the generic regional-migration fallback or lacks a controlled driver. This is the regression guard for the sealed `case_fact_unavailable` outcome.
- `tests/unit/test_open_ended_benchmark_coverage_manifest.py` reports one parameterized Task 16 check per required overlay/linked-view row and binds it to the real Godot control, client source and API endpoint. Real-canvas execution remains the Compose lane.
