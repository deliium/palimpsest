# Phase 1: Evidence and attribution

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Capture enough evidence to show what passed between two institutional functions, who acted for each candidate, and what remains unproven.

## Current-Code Evidence

| Path | Symbols / seam | Why it matters |
|---|---|---|
| `src/analysis/organization_detection.py` | `detect_organization_candidates_with_contributors`, `OrganizationDetectionAttribution` | Supplies exact contributing `(window, candidate_key, owner, concept)` tuples. |
| `src/analysis/organization_identity.py` | `assign_organization_identities`, `OrganizationIdentityAssignment.candidate_ids` | Supplies existing analytical `org-` IDs; lineage does not transfer evidence. |
| `src/experiments/scientific_institutions_context.py` | `_organization_window`, `_candidate_contributors`, `_contributions`, `_build_links` | Precedent for fixed windows, exact actor/project/carrier joins, and excluding ambiguous attributions. |
| `src/analysis/organization_operations.py`, `src/analysis/organization_agency.py` | Candidate scoring based on overlap | Useful context but insufficient as exact event attribution. |
| `src/world/events.py` | `Given`, `RepositoryMemberDeposited`, `RepositoryMemberRetrieved`, `ItemCrafted`, `ProjectContributed`, `ProjectShortage`, `PublicGoodMaintained`, `InfrastructureRepaired`, `PublicGoodBenefit`, `Died` | Committed operation, custody, service, and loss witnesses. |
| `src/simulation/lifecycle.py`, `src/simulation/runner_models.py` | `TickResult.resolutions`, `BodyObjectiveFact.inventory` | Controlled repair evidence can bind a scheduled item to successful maintenance and exact inventory removal; maintenance receipt alone lacks item ID. |
| `src/analysis/organizations.py`, `src/analysis/organization_detection.py` | `OrganizationHarvestRows`, `_contributions` | Rows carry first/last ticks, but the detector gathers all members and anchors supplied for a concept. A window-end export alone cannot prove as-of attribution. |
| `src/simulation/runner.py`, `src/agents/cognition/practical_knowledge.py` | `set_intervention_arbiter`, `export_teaching_audits`, `apply_practical_knowledge_from_teaching` | The arbiter binds ordinary per-agent commands. Teaching audit export lacks an occurrence ID; the underlying acquisition entry retains teaching occurrence provenance. The broad `export_finalized_research_boundary` re-exports past events, so Task 5 supplies a narrow read-only projection. |
| `src/simulation/runner.py`, `src/agents/cognition/practical_knowledge.py` | `export_organization_concept_ledgers`, `export_representation_ledgers`, `export_teaching_audits`, `export_practical_knowledge_audits`, `PracticalKnowledgeAudit` | Existing time-scoped owner evidence; advice and audit confidence do not constitute objective skill transfer. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/institution_networks_evidence.py` | Create | Frozen normalized rows, validation, scope and coverage. |
| `src/experiments/institution_networks_evidence.py` | Create | Trusted prefix-based joins over existing exports and committed receipts. |
| `tests/unit/test_institution_networks_evidence.py` | Create | Exact positive and negative receipt joins and time/coverage checks. |

## Task 1: Define bounded dependency evidence

### Intent

Give the graph compiler a closed vocabulary of grounded uses, qualified necessity, and losses; avoid conflating ownership claims and objective facts.

### Implementation Steps

1. Add frozen `InstitutionNetworkEvidence`, `InstitutionUse`, `InstitutionRequirementWitness`, `InstitutionLoss`, `InstitutionLaneCoverage`, and `InstitutionNetworkEvidenceError` in `src/analysis/institution_networks_evidence.py`. Include run ID, config fingerprint, finalized high-water tick, source coverage intervals per lane, and immutable tuples of each row. Each use carries provider and consumer `org-` IDs, lane, opaque requirement key, ordered source witness tokens, and the last source tick. Requirement witnesses carry the exact slot, support class (`observed_missing_input` or `controlled_withholding`), compatible use key and typed denial or comparison reference; loss witnesses carry node, tick, basis and source tokens.
2. Validate exact enum values, nonnegative integral ticks, same-run references except paired-trial provenance, canonical sorted tuples, and turn all producer IDs into run-scoped opaque metadata tokens before report construction. Derive use keys from normalized lane, both endpoints, requirement key and source occurrence IDs; deduplicate identical projection retries; reject conflicting reuse of a witness key. Keep private members, actor IDs, concepts, raw record contents, speech, roles and embeddings out of the public report. Tokens establish correlation only.
3. Fix v1 caps at 512 completed ticks, 128 actors ever seen, 64 distinct nodes per baseline, 512 provider-slot incidences per baseline, 8,192 buffered committed event rows, 32,768 retained detached attribution rows across boundaries, 8,192 normalized use/requirement/loss witnesses combined (at most 4,096 uses), and 16 paired trials. Count by scientific tick rather than by callback arrival. Stage each boundary and accept it atomically after checking all caps; otherwise seal the last safe prefix. For graph caps return the affected baseline as unavailable rather than dropping an arbitrary edge or backup. Represent coverage as `complete`, `unavailable` or `partial` with canonical, sorted per-source reason codes (`channel_off`, `missing_source`, `ambiguous_attribution`, `history_truncated`, `budget`, `capture_failure`). Complete with zero uses means captured zero, never unknown zero.

### Required Interfaces and Contracts

- `validate_institution_network_evidence(evidence) -> None`; reject invalid contracts with `InstitutionNetworkEvidenceError` and a safe code. `requirement_key` identifies an exact input for a consumer operation, including scope/target and kind; never pool unlike services or records by display label. A slot is scoped to a single consumer and the selected baseline.
- Endpoints are existing time-qualified organizational candidates, which can represent institutional arrangements. A standalone owner belief or collapse episode is not a graph identity. Scientific institution episodes can corroborate exact carrier uses when joined internally to qualified `org-` endpoints; do not add duplicate episode nodes or use published opaque tokens as foreign keys.

### Requirement Evidence

Original Request → resources/records/roles/skills/services; `.ai-factory/RULES.md` axioms and `.ai-factory/ARCHITECTURE.md` → detached inputs and separation of authority. Validate available-empty, disabled, ambiguous, and capped inputs separately.

### Error Handling and Logging

Validation emits safe code only. No logging in pure analysis; trusted capture may log stable reason codes and aggregate counts, never witness payloads or private references.

### Tests

`tests/unit/test_institution_networks_evidence.py`: enum coverage, bool-as-tick rejection, wrong-run/future references, conflicts, retries, missing-versus-empty, cap at N and N+1, and stable tokens under reordered independent input.

### Acceptance Criteria

All five types are representable without synthetic world events, and malformed or over-budget input cannot yield apparently complete evidence.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_evidence.py -q` passes.

## Task 2: Project operating evidence across organizations

### Intent

Produce edges from actual operations and qualified attribution, including usable evidence for the archive → teaching → skilled production → maintenance chain.

### Implementation Steps

1. In `src/experiments/institution_networks_evidence.py`, add `project_institution_network_evidence` over verified tick batches, normalized owner evidence snapshots, and an optional bounded study specification. At boundary `t` retain the normalized owner organization/role evidence visible before occurrence tick `t`, including current membership, concept status and typed anchors. Resolve attribution using `OrganizationWindowEvidence` and `detect_organization_candidates_with_contributors` on that as-of snapshot; an after-action row cannot establish standing for the same action. Use `assign_organization_identities` over sealed 32-tick windows as the public `org-` mapping. Map each as-of candidate only when its complete contributor set maps unchanged to one sealed candidate at that window; a later within-window split, merge, or changed contributor set makes the use unresolved rather than backdating a new attribution. Evaluate both endpoints at their own witness ticks. Reuse the scientific-institutions project/carrier pattern, without its same-candidate teaching filter or organization sidecar overlap joins. Later sealed windows cannot rewrite earlier graphs.
2. Resolve both endpoints independently: event actor is the owner or an eligible participant explicitly grounded by that contributing concept, and that concept names the exact typed operation anchor (carrier, item/input, project, procedure or role). A unique candidate must survive those checks in the operation's window; if more than one qualifies, withhold the edge. A study selector may narrow which operation to examine; it cannot override candidate ambiguity or substitute its claimed screen label for evidence. Validate all role/procedure/skill crosswalks supplied by a study against the exact owner evidence row and operation occurrence; where an export lacks an exact usable association leave the join unresolved.
3. Implement the five positive adapters below. Match exact entity and occurrence IDs and strict chronology for paired receipts. An earlier provider and a later user do not imply dependency unless the intervening continuity and required exact use match. Keep an objective operation separate from its owner-scoped attribution and detached inference.

| Lane | Grounding required for a `used` observation |
|---|---|
| `resources` | Committed `Given` or exact transfer in `ExchangeCompleted` and later successful use of that same item as an explicit material in accepted `ProjectContributed`. For the controlled repair fixture, allow the exact scheduled `MaintainPublicGood(project_id, item_id)` bound to one actor/tick resolution, accepted `PublicGoodMaintained`, linked `InfrastructureRepaired`, and removal of that exact item from the actor's immediately preceding inventory; reject competing same-tick flows. Uninstrumented `PublicGoodMaintained` alone has no item identity. In both cases reject interrupted custody or ambiguous handoff. Key by the consumer project/asset and its material requirement, not the individual item used as witness. |
| `records` | Exact `RepositoryMemberDeposited` followed by `RepositoryMemberRetrieved` for the same record and repository by a different qualified candidate; validate uninterrupted repository membership from the captured receipts. Retrieval is use of access service, not proof that the contents were understood. Key by repository and record/member identity. |
| `roles` | Existing recognized, unrevoked owner mandate for the named representative and exact command/domain scope, followed by an actual committed in-scope action by that person for the beneficiary's objective operation. Start with accepted `ProjectContributed` on the matching project; require an independently anchored provider concept for the actor and consumer concept for the project. Self-claim, membership overlap, and delegation alone give no edge. Key by consumer project and scoped function. |
| `skills` | Delivered teacher→learner advice, a finalized active acquisition with matching teacher and capability anchor, and later successful `ItemCrafted` in an exact configured recipe for that capability. Use the narrow Task 5 projection of the underlying finalized practical-knowledge entry and match its `teach:<occurrence>` provenance to the delivery; `TeachingAudit` alone has no occurrence ID. If the entry or recipe association is missing or ambiguous, retain unavailable. Key by consumer recipe and capability; continuing teacher dependence does not follow from a retained skill. |
| `services` | Positive accepted `ProjectContributed` on the contributing concept's exact goal followed by actual `PublicGoodBenefit` for a separate, contemporaneously qualified beneficiary candidate on that exact completed project. Key by beneficiary's function/project and benefit code. Preserve multiple contributors only when independent delivery can be verified; if the service is jointly produced and alternatives cannot be verified, keep alternative coverage open. |

4. Separate durable one-shot delivery from recurring dependency. Future reliance on access to a retained record, an institutional role, or an acquisition/production service needs its own required slot and anchor; an already retained item, copied record or durable skill is independent coverage if it still satisfies the same requirement. A single old teaching receipt never supports perpetual teacher dependence.
5. Generate `observed_missing_input` only when failure identifies the exact missing input and a later use matches actor/function/target. `ProjectShortage` supplies a project and count, not a material ID or type: match the same actor/project and its unambiguous configured material requirement before binding the later accepted material use. Add `InstitutionStudySpec` with a finite slot inventory and optional paired trials from the trusted harness. Compare same seed/config, canonical prefix evidence, horizon, and actual finalized effective commands (actor/tick/command; canonicalize away run-specific request IDs), with exactly one supplying act replaced by `Wait`. Bind each operation via `TickResult.resolutions` and its event/count/revision checks, including rejected attempts that emit no event; keep the exact command and target until matching, then extract tokens. Resolution enums can collapse denials into `STRUCTURAL_REJECTION`: correlate the same rejected record retrieval with verified absent repository membership, and the same rejected material repair with verified absent custody. Match the other admission preconditions in the two arms. For acquisition compare exact new entry state under complete owner capture. Exclude alternative explanations such as unrelated denials, conflicting delivery, collateral scheduled replacements, or incomplete capture. Bind only the available arm's slot. Verify declared substitutes from matching use receipts and account for all candidate sources in the bounded study; otherwise leave alternatives open. Accept no arbitrary user edge or failure flag.
6. Store one declared operating bundle per node in a study: indispensable slot keys and outgoing provider-slot incidences that the same operation or workflow produces. Validate every listed output against its own producing operation/use witnesses. For each input→output binding require either a paired-trial output check or an explicit `study_workflow_assumption` recorded separately; the assumption cannot create a use, necessity witness, or historical interruption. Noninventoried outputs are never withdrawn from an impacted node. Recognize one conservative observed loss basis: finalized terminal death of the last verified executor for an inventoried operating function with complete actor coverage. Match committed death and prior verified executor/delivery set. Emit an organization-wide seed only when every function in the closed inventory for that node has lost its executor set; otherwise record a scoped interruption for follow-up only. Missing ticks, contention, split, and quiet windows are not organizational failure.

### Required Interfaces and Contracts

- Evidence adapters consume only finalized source data from trusted composition; no changes to objective resolution, permissions, or researcher-facing routes. No fallback from ambiguous association to lexical ordering. Ordinary projection can report used slots with unknown alternatives even without a study specification.
- Gaps in a lane taint affected slots/windows only; unrelated lanes still report. Qualification cannot depend on rows after the baseline cutoff.

### Requirement Evidence

Original Request → actual institutional operation dependencies. Roadmap M8 and architecture → no institution actor or objective authority from beliefs. Real science carrier evidence and organization contributor exports supply the integration precedent. Verify positive exact joins and matched near-misses for each lane, plus unproven supply loss.

### Error Handling and Logging

Invalid study configuration fails report generation with a safe reason without mutating the run. Unverified joins and trials remain unavailable or use-only as appropriate. Log source availability and aggregate counts, never private evidence content.

### Tests

Use purpose-built data exercising real `WorldEvent` detail types plus owner exports in `tests/unit/test_institution_networks_evidence.py`: mismatched record/repository, broken custody, nonparticipating actors, older/wrong/expired mandate, advice without acquisition or with wrong occurrence, unrelated recipe, prospective benefit without receipt, joint service, incorrect controls including a second effective-command change, co-membership ambiguity, within-window future anchor or contributor merge, and scoped versus all-function observed loss.

### Acceptance Criteria

Every emitted dependency use is traceable to exact participating actors and source facts. A purely asserted relationship, a same-owner retelling, or a generic operation failure cannot qualify it.

### Verification

`uv run --frozen --python 3.12.14 pytest tests/unit/test_institution_networks_evidence.py -q` passes; normalized fixtures exercise all five lanes.

## Phase Risks and Mitigations

- End-of-run ledgers can introduce hindsight: capture prefix exports and validate effective ticks.
- Cap and retention gaps can hide substitutes: downgrade alternative coverage rather than setting provider count to zero.

## Phase Completion Checklist

- Both task acceptance criteria and verification commands pass.
- Record completion only in `index.md`.
