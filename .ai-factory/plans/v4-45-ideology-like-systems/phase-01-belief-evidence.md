# Phase 1: Belief evidence

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Produce bounded, detached evidence at finalized runner boundaries from native `Belief` and `SemanticBelief` records, with enough provenance to test exact transmission.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `src/memory/models.py` | `Belief`, `BeliefStore`, `MemoryProvenance`, `CommunicatedTransmissionMeta` | Legacy rows are snapshots without history. A communicated trace carries a separate objective-event correlation and declared lineage. |
| `src/memory/beliefs.py` | `SemanticClaim`, `canonical_claim_identity`, `SemanticBeliefHistory`, `project_legacy_belief` | Use complete typed identity, including value. The lossy legacy projection cannot recover it. |
| `src/memory/contracts.py` | `SemanticBeliefService.snapshot/history`, `MemoryService.get` | Existing scoped read methods, with no recall or access mutation. |
| `src/agents/cognition/communication.py` | `CommunicatedMemoryUpdateHook`, `_select_belief_utterance` | Receiver writes an owned trace; generic belief-grounded `Tell` carries an opaque reference rather than the original typed claim. |
| `src/agents/cognition/defaults.py` | `SubjectiveRevisionHook.propose_updates` | The production belief path consumes pending communicated traces and produces evidence-linked revisions. |
| `src/simulation/subjective_state.py` | `SubjectiveOwnerBundle.scope`, `.belief`, `.memory`, `.commit_service` | An injected bundle can supply the canonical owner reads and commit service independently of the factory's initial service handles. |
| `src/simulation/runner.py`, `src/simulation/agent_runtime.py` | `export_organization_politics_boundary`, `_assert_finalized_boundary_ready`, `_belief_reader` | Existing boundary guard and objective evidence pattern; live legacy reader is separate from the semantic service. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/ideology_belief_evidence.py` | Create | Neutral codebook, projectors, canonical immutable DTOs, coverage and quotas. |
| `src/simulation/agent_runtime.py` | Modify | Add private trusted inspection accessor for detached live legacy belief snapshots. |
| `src/simulation/runner.py` | Modify | Add one finalized-boundary inspector. Leave execution, decisions, stop rules and schemas unchanged. |
| `tests/unit/test_ideology_belief_evidence.py` | Create | Cover true source records, codebook validation and safe projection. |
| `tests/unit/test_ideology_belief_boundary.py` | Create | Boundary guard, ownership, provenance and quota regressions. |

## Task 1: Define exact claim coding and detached evidence

### Intent

Read beliefs agents actually hold; avoid inferring endorsement from possession, behavior, membership, testimony delivery, or substrings in labels.

### Implementation Steps

1. Define the closed analyst theme codes `legitimate_authority`, `resource_distribution`, `group_identity`, `acceptable_behavior`, `social_organization`. Define immutable `BeliefThemeCodebook` entries: `{theme, issue_id, value_id, semantic_claim?, legacy_proposition?}` with at least one source selector. Use exact `SemanticClaim` plus existing `canonical_claim_identity` for semantic selection; use literal, case-sensitive equality for legacy text. `issue_id` must qualify the referent/situation when relevant, and one issue has one theme. Require stable bounded identifiers, exact types, at most 128 entries and at least one entry. Reject duplicate atoms and source selectors; semantic and legacy selectors may share one atom only through the same entry. Set codebook version `belief-theme-codebook-v1` and derive its digest from SHA-256 of compact canonical UTF-8 JSON with sorted entries and exact canonical selectors.
2. Require an explicit codebook when capture is enabled. An input codebook may study a subset of the five themes. Codebook entries are analyst-defined interpretations of affirmative, textually/structurally explicit positions; they do not create predicates or populate a belief store. Document five example entries using study-authored structured relations representing acceptance of a decision role, a rule for allocating scarce resources, self-described affiliation, a norm expectation, and a procedure for organizing group work. Avoid preset political labels and general-purpose text classification. Reject exact semantic predicates `observed`, `experienced_concept`, `counterfactual_alternative`, and `cultural_narrative`. Also reject selectors with a concept subject or text value starting `claim:`. Reject legacy selectors beginning `claim:` or `v1|` (opaque reference or `canonical_subject_predicate_key` projection); count matching shapes in source records as opaque irrespective of native ID. Apply these checks only to the existing literal tokens/prefixes, with no free-text parsing or semantic inference. Do not construct a belief from an organization, office, or norm ledger.
3. Project active semantic heads and actual legacy `Belief` snapshots with confidence `>=0.60` into `CodedBeliefRow` containing owner, atom, source kind, native belief ID and (semantic only) revision ID; apply the threshold only to legacy rows because semantic heads already have native activation. Count unmatched, inactive, and opaque rows without returning their content. A projected semantic-as-legacy digest is not an independent observation: suppress duplicate `(owner, belief_id)` where a semantic head exists, even if inactive. Legacy evidence IDs do not distinguish support from contradiction or prove adoption. Unmapped evidence yields a known empty coded portfolio when the owner read succeeded.
4. Define frozen canonical DTOs: `IdeologyBeliefBoundary` (run ID, boundary tick, objective revision, codebook digest, living roster, observed owners, coded rows, activated-revision witness rows, preceding-delivery rows, coverage codes and counts); `IdeologyBeliefSeries` (prefix, end tick, capture coverage); and `CompleteBeliefWindow` (`s`, `e`, exact consecutive boundaries). Preserve exact claim equality in transmission with the codebook atom plus native revision/delivery witness; semantic selector uniqueness makes the semantic atom a lossless equality key within the codebook. A committed `Talked`/`Told` receipt retains event/tick/sequence, sender/recipient, communication ID, declared root, declared hop count, and sorted distinct matched atoms, including an empty set for social-contact analysis. Activation witness rows retain owner/belief/revision/atom, logical tick, successful support joins (event/speaker/communication/root IDs, source tick and native memory ID) and a per-activation unresolved-support count. Do not retain uncoded claim content, legacy proposition strings, raw event/memory bodies, or source-chain labels in detached rows.
5. Validate owner, run, order, uniqueness, tick bounds and codebook identity at projection or series assembly. Use canonical stable IDs, sealed tuples, and closed reason codes. A declared root is a deduplication key, not a verified chain. Cap each boundary at 256 living owners, 4,096 native belief heads (cumulative legacy and semantic, including unmatched) and 1,024 addressed deliveries; fail the whole boundary on overflow, never silently truncate. Use the native bounds of the existing history and evidence contracts; scope history reads to candidate activations as described in Task 2.

### Required Interfaces and Contracts

- Provide `project_owner_beliefs(owner_id, legacy_beliefs, semantic_heads, codebook)` and `project_addressed_deliveries(tick_result, registrations, *, run_id, codebook)` in the neutral module. Count validated unmapped deliveries for contacts but only exact codebook-matched semantic relations qualify as possible transmission. Use the same concept-subject/text-value shape as `_relation_claim` creates from an addressed structured relation; do not decode a topic label or an opaque sender belief ID.
- Native codebook/source objects are trusted in-process inputs and must have content-redacting `repr`. Data sent to `analysis` contains only DTOs. No `WorldEvent` or services are exported.

### Requirement Evidence

- Original Request: underlying Belief objects, five themes, no behavior-controlling Ideology type. The architecture permits neutral `simulation` contracts and detached `analysis`; no package dependency is reversed.

### Error Handling and Logging

- Reject invalid codebooks before execution with closed, safe errors. Missing or ambiguous source joins are counted separately from verified absence. Projectors do not log.

### Tests and Acceptance Criteria

- Construct actual `Belief`, `SemanticClaim`, `SemanticBelief`, and `Talked`/`Told` fixtures: all five themes, literal legacy match, active/candidate/retired, exact differing value or context, same native ID projected twice, and malformed/ambiguous selectors. Reordered entries produce the same digest; edited values or themes do not.
- Validate native limits, immutable DTOs and content redaction; evidence cannot enter through an unrelated observation, fabricated selector, bare `Communicate`, generic belief reference, rejected command or `Ask`.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_ideology_belief_evidence.py -q` — native evidence and validation cases pass.

## Task 2: Export a narrow finalized-boundary witness

### Intent

Inspect one finalized boundary at a time through existing read methods, with no capture hooks in the execution path.

### Implementation Steps

1. Add `AgentRuntime._snapshot_legacy_beliefs_for_research()` returning `self._belief_reader.snapshot()` for a live resident runtime. Call it only inside the guarded runner inspector. Read `agent.bundle.belief.snapshot/history` and `agent.bundle.memory.get` from the `_AgentBundle.bundle` owner bundle used by commit, rather than `agent.belief_service`/`agent.memory_service`, which may be construction-time handles in injected bundles. Check bundle run and owner scope, and returned row ownership; fail the boundary on mismatch. Resolve agent/entity IDs using `ordered_registrations` and objective life status; dead/retired owners leave the living roster. Keep living owners with missing/terminal runtimes or unavailable portfolio reads in the roster with no observed portfolio. Preserve both entity and agent identity internally until the join: objective actor/recipient and trace speaker are entity IDs; beliefs and report ownership use agent IDs.
2. Add `SimulationRunner.export_ideology_belief_boundary(*, codebook: BeliefThemeCodebook) -> IdeologyBeliefBoundary`. Use `_assert_finalized_boundary_ready(allow_terminal=True)` and the organization-politics hash check. At zero emit no preceding batch. At `b>0` read only `_finalized_tick_receipts[-1]` and `_engine.last_tick_result`; verify receipt `tick == b-1`, `resulting_tick == b`, matching base/result revisions and event count, live objective hash, and event-level run/tick/revision and unique IDs. Reject inconsistent addressed participants as corrupt intake rather than produce an apparently empty contact lane. Do not scan earlier receipts/history. Verify cursor agreement after async reads; callers must serialize inspection with runner progression.
3. For each mapped active semantic head updated at `b-1`, read its `history()` once. Verify the exact head, ownership, immediate predecessor and ordered same-tick suffix. For each revision at `b-1` that newly affirms the active exact atom (previous revision is missing, inactive, or has different claim), compare support memory IDs to the predecessor for the same claim. Resolve only new positive supporting links through `memory.get`, with a per-boundary cache keyed by `(owner, memory_id)`. Require the trace's owner, explicit communicated provenance, no reconstruction/derived lineage, matching trace creation/logical tick, and exact typed relation; retain matching provenance fields, count missing links separately. Exclude direct, negative, reconstructed, and translated-to-a-different-claim witnesses from exact uptake. If more than one activation revision for the same atom is visible in the same owner/tick suffix, mark ambiguous rather than pick one. Detached analysis will check the earlier delivery batch against these witnesses.
4. Check the support link's native `lineage_root_id` against `transmission_root_for_trace`, not the raw declared root string; retain the declared root separately for delivery grouping. A returned soft-forgotten trace can still substantiate the historical link if its exact creation/observation timing matches. Separate missing owner-head coverage from missing activation history/evidence. Leakage, corrupt authoritative batch, cursor disagreement, or quota breach rejects the whole boundary. Local snapshot failure marks one owner missing; missing/failing history or memory lookup leaves the head usable for structure but emits incomplete coverage for that owner/atom/tick. Do not catch cancellation.
5. Before each read reserve one of at most 512 history calls or 4,096 distinct `(owner, memory_id)` lookups per boundary. Charge total revisions in the materialized histories to a 32,768 per-boundary cap before traversing them. These supplement Task 1's row caps and Task 5's retained-input caps; overflow rejects that boundary without reading the next owner/history. Existing snapshot/history calls return one fully materialized native result; do not claim the cap limits an individual adapter's allocation.

### Required Interfaces and Contracts

- No added `run_tick` branches, sinks, runner config fields, pending codec changes or subjective store writes. Existing legacy semantic writes, admissions and snapshot paths remain authoritative. Use only safe failure codes and counts; do not log exceptions capable of containing payloads.

### Requirement Evidence

- `.ai-factory/ARCHITECTURE.md` — objective authority, owner-wise finalization, no analysis-to-runtime flow, append-only truth/evidence separation.

### Error Handling and Logging

- Propagate closed `IdeologyBeliefEvidenceError` codes for the wrapper to seal a prefix. Mark unsupported scope, missing history, missing trace and ambiguous attribution distinctly in detached status. No log on the disabled path beyond existing runner logs; sparse DEBUG summaries are owned by Phase 3.

### Tests and Acceptance Criteria

- Exercise boundary zero, post-finalization, terminal after `finish_run`, before start, pending finalizations and a mismatched last batch. Inject a valid owner bundle with different construction-time handles, and separately a foreign-scope bundle. Verify birth/death/retirement, same-tick revision suffixes, missing history vs empty portfolio, root encoding, corrupt batch count, and cumulative history/read caps. Assert repeated inspection is equivalent and leaves native state unchanged.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_ideology_belief_evidence.py tests/unit/test_ideology_belief_boundary.py -q` — complete/partial source and native invariants pass.

## Phase Risks and Mitigations

- Generic belief references and current autonomous producers may yield sparse exact evidence. The experiment codebook records only explicit observable meanings; coverage and honest nulls are deliverables.
- Existing read ports materialize native snapshots and histories. Bound admitted rows and retained evidence, use only relevant `get` calls, and make no large-population throughput claim.

## Phase Completion Checklist

- Verify Tasks 1 and 2, including separate missing-owner and missing-provenance cases.
- Update only the progress ledger in [index.md](index.md).
