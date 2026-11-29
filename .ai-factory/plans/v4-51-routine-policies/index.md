<!-- aif:plan-mode:ultra -->
# Ultra Implementation Plan: V4-51 Routine Policies

Mode: ultra  
Branch: main  
Created: 2026-11-29

## Original Request

v4-51 routine policies

Naming requirement:

Use `v4-51-routine-policies`.

Allow stable familiar behavior to execute through bounded deterministic/sub-LLM policies.

Examples:

known commute  
routine work  
repeated maintenance  
ordinary eating/sleeping

Escalate to richer cognition when:

unexpected result  
social conflict  
novel observation  
goal conflict  
danger

Do not make routines omniscient.

They use agent knowledge/state only.

## Settings

- Testing: yes
- Logging: verbose
- Docs: yes
- Verification: normal

## Roadmap Linkage

Milestone: "M8 — V4 Open-Ended Civilizations"  
Rationale: This is an opt-in cognition work-reduction treatment following V4-49 fidelity and V4-50 scheduling; it does not close M8.

## Requirements Reconciliation

Authority: The Original Request defines scope; `.ai-factory/RULES.md` and `.ai-factory/ARCHITECTURE.md` define ownership, deterministic admission and version boundaries. `docs/cognitive-lod.md` and `docs/event-driven-cognition.md` define the behavior of their existing modes. The roadmap links the milestone; current V4-50 code and its documented seam are the implementation dependency despite the older baseline table. No research artifact supplied additional requirements.

| Decision / supported combination | Source | Verification evidence |
|---|---|---|
| Routines off: native, LOD-only, scheduler-only and combined paths keep prior bytes, traces, scheduling and replay contracts. Routines on: flat v66 envelope with all four optional sibling combinations. | `.ai-factory/ARCHITECTURE.md` — Versioned Extension Contract and V4-50 seam | Tasks 1, 5–7: golden bytes, exact legacy base round trips, real reference config and treated twins. |
| Two or fewer successes, unavailable owner evidence, or an unsupported context uses rich cognition; three witnessed prior native successes plus current grounding may select one familiar command. Commute is a local hop, work is harvest, maintenance is repair, and eating/sleeping use native commands. | Original Request; `.ai-factory/RULES.md` — Axioms | Tasks 2, 4, 7: exact actor cue fields and real-runner training, execution and corroboration for all five command forms. |
| Unexpected results, social input, novelty, goal conflict and danger cancel the shortcut. Admission is not an outcome; actor receipt and redacted evidence remain separate. Private cues cannot affect another owner. | Original Request; `.ai-factory/ARCHITECTURE.md` — Objective authority and runtime; `src/world/observations.py` — `ObservedOccurrence` | Tasks 2–3, 5, 7: independent perturbations, redaction/noninterference, failed/unknown receipts, and recovery. |
| With LOD, the configured level still applies to the ordinary path. With V4-50, quiet owners idle; a routine can run on an eligible wake. A fresh disruption can add a rich wake; an unchanged veto only affects owners that already wake. | `docs/cognitive-lod.md` — Levels; `docs/event-driven-cognition.md` — When an owner wakes | Tasks 3–5, 7: LOW/MEDIUM/HIGH, reflection due, maximum idle, fresh versus held veto, unrelated idle owner. |
| Histories are finalized, bounded, owner-local and process-local; interrupted execution may resume only with matching live proof or complete supported checkpoints. Cold objective history still replays. | `.ai-factory/ARCHITECTURE.md` — V4-50 seam and Versioned Extension Contract | Tasks 5–6: mixed-tick receipt matching, lost append/ack, live API retry, no duplicate learning, fork digest, cold control and objective read tests. |

## Architecture and Decisions

- Learn only from an owner’s own earlier native actions and witnessed outcomes. Use a deterministic, bounded policy with no provider, world internals, hidden hazards or targets, other owners' data, or analysis. A shortcut supplies one ordinary command; the engine retains physical admission and resolution.
- Keep perception, recall, native state/goals/emotion updates, and effective-command finalization. A hit bypasses only FUTURES, MOTIVATION, INTENTION and PLANNING. Shared stages can still do provider work if configured. Rich fallback runs the ordinary configured stages once at the current LOD. No same-tick retry, scripted route, global routine registry, or routine state inheritance.
- V1 is deliberately conservative: fixed `routine-policies.v1`, bounded learning and periodic reappraisal; shortcuts run only on audited base schemas and compatible owner modes. Specialized cognition, delayed travel and multi-tick production use the ordinary path. No new capability flag, command, event, metric family, observer semantic, result/pending codec, SQL migration, API endpoint or timing/capacity claim.
- Use the existing V4-50 live attempt and recovery path for the new state. Keep changes scoped to this plan and build on the V4-50 working-tree baseline.

## Phase Index

1. [Phase 1: Wire contract](phase-01-wire-contract.md) — Task 1
2. [Phase 2: Owner policy and cognition path](phase-02-owner-policy.md) — Tasks 2–4
3. [Phase 3: Runner staging and continuity](phase-03-runner-continuity.md) — Tasks 5–6
4. [Phase 4: Qualification and documentation](phase-04-qualification.md) — Tasks 7–8

## Cross-Phase Dependencies

- Task 2 uses Task 1's fixed policy identity. Task 3 defines vetoes over Task 2's state and candidate set.
- Task 4 uses Tasks 2–3's decisions to supply ordinary proposals; Task 5 owns their staged admission/outcome state and scheduler precedence.
- Task 6 verifies the Task 5 boundary through supported entry points and checkpoints. Task 7 measures actual work and fallback after those paths work. Task 8 records observed results and the final compatibility contract.

## Tasks

### Phase 1: Wire contract

- [x] Task 1: Add the routine policy envelope ([details](phase-01-wire-contract.md#task-1-add-the-routine-policy-envelope))

### Phase 2: Owner policy and cognition path

- [x] Task 2: Recognize familiar actions from owner evidence ([details](phase-02-owner-policy.md#task-2-recognize-familiar-actions-from-owner-evidence)) (depends on 1)
- [x] Task 3: Escalate on disruption ([details](phase-02-owner-policy.md#task-3-escalate-on-disruption)) (depends on 2)
- [x] Task 4: Run the shortcut inside native cognition ([details](phase-02-owner-policy.md#task-4-run-the-shortcut-inside-native-cognition)) (depends on 1, 2, 3)

### Phase 3: Runner staging and continuity

- [x] Task 5: Stage routine state at the tick boundary ([details](phase-03-runner-continuity.md#task-5-stage-routine-state-at-the-tick-boundary)) (depends on 4)
- [x] Task 6: Verify checkpoints, durable control, and entry points ([details](phase-03-runner-continuity.md#task-6-verify-checkpoints-durable-control-and-entry-points)) (depends on 5)

### Phase 4: Qualification and documentation

- [x] Task 7: Measure avoided work and escalation ([details](phase-04-qualification.md#task-7-measure-avoided-work-and-escalation)) (depends on 5, 6)
- [x] Task 8: Document the supported treatment ([details](phase-04-qualification.md#task-8-document-the-supported-treatment)) (depends on 6, 7)

## Commit Plan

- **Commit 1** (after Tasks 1–3): `feat: define the routine policy wire and owner evidence`
- **Commit 2** (after Tasks 4–6): `feat: integrate routine decisions with finalized runner execution`
- **Commit 3** (after Tasks 7–8): `test: qualify and document routine policy execution`

## Definition of Done

- The opt-in feature runs each supported familiar action from bounded, previously witnessed owner evidence and escalates on the next eligible observation for all five requested disruption classes.
- No admission bypass, cross-owner state leak, hidden-world dependency, fake stage record, or stale fallback submission is possible in supported paths.
- Legacy wire/trace/authority behavior and safe continuity are verified. The controlled comparison demonstrates reduced real deliberation work and deterministic treatment twins; docs identify limits and unexecuted gates.
