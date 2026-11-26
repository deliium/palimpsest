# Phase 1: Owner lineage and committed evidence

Plan: [index.md](index.md)  
Tasks: 1–2  
Depends on: none

## Objective

Make all five lifecycle acts expressible by agents and project enough finalized evidence to reconstruct their organization history without creating an organization actor.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/agents/cognition/organization_concepts.py` | `apply_organization_concept_update`, `OrganizationConceptLedger`, `OrganizationLineageRecord` | Owner-local split, merge and dissolution already occur; row IDs, endpoints and creation ticks already exist. Split/merge can carry structural beliefs, which must not be counted as new authorization. |
| `src/agents/cognition/organization_agency_communication.py` | `organization_agency_claim_relation`, `parse_organization_agency_claim_relation` | Existing bounded structured speech convention. |
| `src/world/communications.py` | `CommunicationRelation`, `MAX_COMMUNICATION_RELATIONS` | Existing carrier and bounds. |
| `src/simulation/runner.py` | `export_organization_politics_boundary`, `export_institution_network_boundary` | Finalization proof, owner-safe inspection export, committed event and physical evidence access. |
| `src/simulation/organization_politics_evidence.py` | `project_organization_politics_receipts` | Maps actual `Talked`/`Told` deliveries to attributed receipt rows. |
| `src/simulation/engine.py`, `src/simulation/observer_facts.py` | `WorldEngine.detached_objective_facts`, `ObjectiveFacts` | Typed artifact and repository facts are available without exporting private world state. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/agents/cognition/organization_lineage_communication.py` | Create | Immutable declaration and codec for an existing speech relation. |
| `src/simulation/organization_lineage_evidence.py` | Create | Bounded, detached projection of native lineage, assertions, four kinds of claim evidence, and physical facts. |
| `src/simulation/runner.py` | Modify | Add an explicit finalized-boundary exporter called only by opt-in capture. |
| `tests/unit/test_organization_lineage_communication.py`, `tests/unit/test_organization_lineage_evidence.py` | Create | Frame, evidence, attribution, and coverage tests. |

## Task 1: Add structured lifecycle declarations

### Intent

Agents can express lifecycle acts including naming a successor or absorbing other organizations via existing commands. Existing cognitive policies can still recognize split, merge, and dissolution without declarations.

### Implementation Steps

1. Add frozen `OrganizationLifecycleDeclaration(kind, predecessor_ids, successor_ids, effective_tick)` and public `organization_lifecycle_relation(declaration)` / `parse_organization_lifecycle_relation(relation)` in the new cognition module, with `__all__`. Reuse `require_organization_concept_id`. Define one atom: subject `org_ln_v1`, predicate one of `split`, `merge`, `dissolve`, `create_successor`, `absorb`, object `<comma-separated predecessors>|<comma-separated successors>|<effective tick>`; empty list or unspecified tick encodes as `-`. Otherwise require canonical decimal `0..2**63-1` (exact `int` in Python; no sign, padding or boolean). `None` means the declaration's occurrence tick. Only accept exact canonical re-encoding, sorted unique tuples and disjoint sides. At most four refs; no labels, free text, authority keys, or analyst `org-` IDs. This lets an agent name a successor whose ID only became available after the transition.
2. Apply the endpoint cardinalities in the [index](index.md#architecture-and-decisions). For `absorb`, the predecessor list names absorbed concepts only; the sole successor names the surviving concept. The survivor is never represented as its own predecessor. For `dissolve`, terminate the declared line with no successor.
3. Expose the builder for agent policies and controlled experiments to place on an ordinary `Talk` or `Tell`; leave default command selection, cognition stages, structured output schemas and existing utterance enrichment untouched. No permission or state mutation follows from building or hearing the relation.

### Required Interfaces and Contracts

- Codec owns structural shape only. Evidence qualification happens at capture/report time; it does not validate peer concepts or consult any analyst data.
- Existing utterance and event validators remain authoritative for physical admission and actual delivery. No new command, event, utterance schema or replay codec.

### Requirement Evidence

- Original request: five acts and no automatic inheritance of legitimacy.
- `.ai-factory/ARCHITECTURE.md`, “Memory, testimony, and subjective concepts”: delivered speech is attributed testimony.

### Error Handling and Logging

- A bad declaration raises `ValueError("organization_lifecycle_invalid_declaration")`; parser returns `None` for other namespaces or malformed atoms without logging their data. Evidence projection counts only malformed atoms in this namespace.

### Tests

- Parametrize all five canonical forms and maximum cardinality; reject self-links, duplicates, noncanonical order, invalid references, extra fields, wrong arity, oversize payloads, noncanonical effective ticks and non-lineage relations. Verify `Talk` and `Tell` can carry retrospective and immediate atoms through existing communication DTOs.

### Acceptance Criteria

- A scenario/agent can emit every act through existing speech; parsing built atoms recovers exactly the canonical declaration. No inference or claim of legitimacy follows from serialization.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_communication.py tests/unit/test_organization_owner_lineage.py -q` — codec and legacy owner lineage tests pass.

## Task 2: Project finalized lineage evidence

### Intent

Capture both native owner transitions and actual declarations, plus concrete historical evidence about records, resources, roles, and membership claims.

### Implementation Steps

1. Add `SimulationRunner.export_organization_lineage_boundary()` with a typed return and a narrow projector in the new simulation module. Follow the V4-43 exporter's `_assert_finalized_boundary_ready(allow_terminal=True)`, preceding finalized receipt, projection-hash and tick/revision checks. At boundary zero project owner claims with no event receipts; at boundary `b > 0` project only committed receipts from occurrence tick `b - 1`. Run this inspection path only when explicitly called.
2. Iterate ordered registrations and runtime checkpoints as in the V4-43 exporter. Project `organization_id`, `creation_tick`, ledger `lineage` and a lifecycle-only marker: `dissolved`/`retired` preserve their enum value; all other statuses map to `other`. Project the four claim families: record `(record_kind, anchor_id, custody_belief)`, resource `(resource_kind, anchor_id, access_belief)`, role `(office_id, status, occupants)`, membership `(member_id, status, basis, independently_evidenced, expires_tick)`. Carry the source span and digests of `evidence_refs`; encode claim text tokens as opaque references rather than exposing their strings. Never export raw labels, ledger objects, strengths, recognition scores or proposed authority. Use SHA-256 over canonical tuples with the run ID and a distinct fixed namespace label; concept keys also include the owner. A present, valid ledger with zero concepts is `captured`; unavailable runtime, terminal runtime and missing ledger are `owner_missing`, `owner_terminal`, and `owner_ledger_unavailable`. Invalid or foreign owner state fails the boundary. `captured` describes the bounded ledger and does not prove a pruned row ceased to exist.
3. Project one declaration per successful committed `Talked`/`Told` utterance, after resolving `WorldEvent.actor_id` through the verified registrations. A hop-zero root with no parent, immediate source equal to the actor and singleton actor chain is `direct_delivery` (same conditions as V4-43 `_is_first_person`); a valid hop-positive envelope is `forwarded_testimony`. Retain opaque utterance ID, root ID, event ID, carrier token, observed boundary and declared effective tick. Store the canonical atom digest plus direct speaker-qualified or, for a forward, unbound opaque endpoint tokens; Phase 2 resolves forwards using the captured prefix. More than one lineage atom rejects just that utterance; unrelated relations can coexist. Reject a future effective tick at direct delivery.
4. Build a read-only index over `WorldEngine.detached_objective_facts()` only during this export. For exact `artifact` anchors join `InformationArtifact.artifact_id` to its `holder_id` or `custodian_repository_id`; for exact `repository` anchors join `KnowledgeRepository.repository_id` to `member_artifact_ids`. The institution-network exporter is a pattern, not a source of artifact rows. Other declared anchor kinds remain claims only. Emit facts only for matching anchor kinds/IDs with an observation boundary and a closed fact kind (`artifact_holder`, `artifact_repository`, `repository_member`). Include opaque holder/repository/member refs as appropriate. No inference of organizational ownership, transfer, or access.
5. Freeze and canonically sort `OrganizationLineageBoundary` with run/config identity, boundary tick, revision, coverage, concepts, native edges, declarations, four claim families and physical rows. Validate exact run/owner identity, nonnegative ticks, canonical rows and unique keys, and disallow future evidence. Cap each full boundary at 4,096 projected rows and 1 MiB canonical bytes; reject the whole boundary on overflow.

### Required Interfaces and Contracts

- Simulation exports neutral inspection DTOs only; experiments adapt them into the detached calculator. No simulation import of experiments/analysis/persistence; no changes to pending finalization, replay, subjective checkpoints or the existing politics exporter.
- Native ledger edge tick remains a provenance field; the report exposes when it was first observed at a finalized boundary, so a later sample cannot backfill an earlier query.

### Requirement Evidence

- Original request: retain all four evidence families and both lineage directions.
- `.ai-factory/ARCHITECTURE.md`, “Versioned Extension Contract”: append-only events, finalized evidence high-water boundaries and separate objective/subjective layers.

### Error Handling and Logging

- Closed reason codes for invalid boundary, invalid receipt, unavailable owner and budget overflow. Emit DEBUG counts, tick and revision; WARN once per capture degradation at the caller. Never log raw speeches, claim contents, ledger/event payloads or credentials.

### Tests

- Use a finalized tick with an admitted utterance and an otherwise identical undelivered attempt; test wrong speaker/run/tick/revision, repeat deliveries versus distinct forwards, forwarded origin absent/mismatched, malformed or multiple atoms, missing ledger versus empty ledger, terminal/missing owner, boundary zero, over-budget rejection, token namespace separation, typed artifact/repository positive and wrong-kind same-ID negative. Assert the exporter never calls whole-history event export.

### Acceptance Criteria

- Exactly the finalized evidence appears in the correct lane; no undeclared physical transfer or peer identity is inferred. A blocked inspection cannot backfill or partially expose a failed boundary.

### Verification

- `uv run --frozen --python 3.12.14 pytest --cov=src --cov-report=term tests/unit/test_organization_lineage_evidence.py tests/unit/test_organization_politics_evidence.py -q` — focused projection and existing evidence tests pass.

## Phase Risks and Mitigations

- Native lineage uses a dissolution self-marker. Preserve it in raw provenance; normalize it to a terminal event with no traversal target in Phase 2.
- Owner snapshots may contain carried beliefs. Preserve their origin, but never treat a copied row or repeated speech root as independent evidence.

## Phase Completion Checklist

- Tasks 1–2 meet their acceptance criteria and focused verification passes.
- Run `uv run --frozen --python 3.12.14 ruff check` and `uv run --frozen --python 3.12.14 mypy` with the phase's changed Python paths before recording its receipt.
- Mark Tasks 1–2 in `index.md` after verification.
