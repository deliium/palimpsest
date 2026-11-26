# Phase 1: Evidence and capture

Plan: [index.md](index.md)  
Tasks: 1–3  
Depends on: none

## Objective

Capture independently attributable, contemporaneous disagreement evidence from
ordinary finalized runs, preserving the existing cognition and world contracts.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/agents/cognition/organization_agency_communication.py`, `organization_operations_communication.py` (same package) | `parse_organization_agency_claim_relation`, `parse_organization_operation_claim_relation` | Existing closed speech frames; no new command or frame necessary |
| `src/world/events.py`, `src/world/communications.py` | `Talked`, `Told`, `Helped`, `Died`, `DeclaredTransmission` | Delivery, independent benefit and transition receipts |
| `src/simulation/runner.py` | `_assert_finalized_boundary_ready`, `export_institution_network_boundary`, `run`, `finish_run` | Finalized inspection and existing run lifecycle |
| `src/experiments/institution_networks_capture.py` | `_sample_boundary`, `run_with_institution_network_capture` | Committed tick/revision checks and opt-in orchestration |
| `src/analysis/organization_detection.py` | `detect_organization_candidates_with_contributors` | Exact organization attribution in Task 4 |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/organization_politics_evidence.py` | Create | Neutral frozen inspect-only facts and boundary projector |
| `src/simulation/runner.py` | Modify | Add one finalized inspect export |
| `src/experiments/organization_politics_capture.py` | Create | Bounded capture over the existing run lifecycle |
| `tests/unit/test_organization_politics_evidence.py`, `tests/unit/test_organization_politics_capture.py` | Create | Receipt, attribution inputs, lifecycle, and cap tests |

## Task 1: Define and project politics evidence

### Implementation Steps and Contracts
1. In `simulation.organization_politics_evidence` define frozen
   `OrganizationPoliticsBoundary`, `PoliticsScopeRow`, and closed receipt
   variants for agency declarations, operation declarations, benefit, and
   death. Keep envelope fields
   `(run_id, tick, revision, batch_ordinal, event_id, actor_id)`;
   declarations also carry recipient, declared root and first-person flag,
   closed act/stance and only the exact proposal/revision/domain/target/terms/
   procedure or operation label/anchor/authority refs required by Task 4.
   No raw utterances, LLM content, label prose or owner ledger in a receipt.
2. Define `project_organization_politics_receipts(tick_result, registrations, *, run_id)`.
   Validate every event against the expected run, batch tick and resulting revision
   and reject duplicate event IDs in a batch. Iterate only `Talked`/`Told`
   with mapped actors and addressees; use the existing frame parsers, reject
   ambiguous duplicate frames in the same family, and retain at most one frame
   of each family per occurrence. Key witnesses by `(event_id, family)`.
   A first-person declaration requires `hop_count == 0`, root equals
   communication ID, no parent, immediate source equals actual event speaker,
   and a sole chain entry equal to that speaker. Treat ancestry as a declaration
   even then. Keep relay/missing-root counters; exclude those rows as support.
   Before analysis, group eligible direct receipts by `(root, family)` over
   the captured run. Identical normalized speaker/recipient/claim repetitions
   use the first occurrence; conflicting reuse quarantines the entire root
   in that family and marks affected windows partial. Relays cannot invalidate
   a direct declaration or supply independent support. Different evidentiary
   sides in any predicate require distinct actors and distinct roots.
   Do not map owner-local evidence IDs to independent speakers.
3. Use only successful committed `Helped` with positive `health_delta`, distinct normalized
   giver and recipient, and a real `event_id` for alliance inputs. `Died` records
   normalized deceased person from `Died.body_id` (not the event actor) and
   commit tick for succession. Exclude failed
   actions, proximity, communications, exchanges, and nominal/no-effect help
   from alliance evidence. An unresolved person mapping is missing evidence.
4. Validate exact int/bool types, deterministic sorting by tick, ordinal and family,
   and no duplicate scope/receipt keys. Expose closed gap codes for corrupt
   batches; ignore unrelated event/claim kinds rather than failing the capture.

### Requirement Evidence, Logging and Verification
- Original Request requires independent alliance and issue evidence;
  `ARCHITECTURE.md` distinguishes committed facts and claims. The projector is
  pure and silent; closed counters/failures are emitted only by the wrapper.
- `test_organization_politics_evidence.py` covers direct/rooted, forged immediate
  speaker, relay/shared root, duplicate relation, ambiguous actor, positive vs
  failure/zero help, unrelated events, wrong run/revision and deterministic order.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_evidence.py -q`.
  Accept only detached receipts with no raw content and no duplicate witnesses.

## Task 2: Export finalized organization scope and office context

### Implementation Steps and Contracts
1. Add `SimulationRunner.export_organization_politics_boundary()` using
   `_assert_finalized_boundary_ready(allow_terminal=True)`. Return boundary
   tick, revision, run identity, normalized registrations and frozen minimal
   scope facts from finalized organization concepts and office concepts. Use
   the current committed result only when its resulting tick/revision match
   the boundary. Boundary zero has no batch. Never use pending proposals or
   `export_events()`; sample each completed tick, including the final one.
2. Project per owner/concept the existing canonical organization detection
   inputs (members, stable anchors, evidence intervals and statuses); for
   command scope retain a token-to-concept match internally using the existing
   operation label-token rule. Project office `(owner, office ID, function,
   context, recognized status)` and organization role links. Project both
   existing role-ref forms: the digest of the local office ID
   (`_claim_for_assignment`) and the digest of `office_role_signature` with
   function/context/duties (`_role_authority_match`). Project procedure anchors
   and known physical-target ref mappings. Never export raw labels.
   Use the public detached office alignment contract in Task 4; do not put
   `analysis` imports in `simulation`. Maintain versioned report-local references
   only; do not touch organization snapshots or finalization codecs.
3. Never count a repeated or frozen runtime export as a fresh declaration.
   On retirement preserve scope already sampled before retirement and do not
   reconstruct missed scopes. If a preceding boundary has no live attributable
   context for a receipt, classify it as unresolved. Mark pruning/missing
   owner context with lane coverage reason codes. Report a failed boundary
   proof as unavailable evidence, leaving normal recovery behavior alone.

### Requirement Evidence, Logging and Verification
- `ARCHITECTURE.md` → Objective authority and runtime and Versioned Extension
  Contract. Inspect-only, no runner defaults, writes or checkpoint changes.
  No per-owner logging.
- In `test_organization_politics_capture.py`, verify boundary zero,
  pending refusal, final successful boundary, retirement, no full-history
    calls, and immutable scoped export. Patch `WorldEngine.export_events` on
    the class, since the engine is slotted. Run
  `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_capture.py -q`.

## Task 3: Collect bounded finalized windows

### Implementation Steps and Contracts
1. In `experiments.organization_politics_capture`, implement the internal
   `_run_and_collect(runner, *, capture: bool)` seam; Task 6 is responsible for
   the public wrapper. Return the scientific result, sealed inputs or `None`,
   and a closed collection status/reason. No import of unimplemented analysis.
   For `False`, call `runner.run()` once and never export. Capture requires the
   owned `organizations` flag, a fresh zero-history runner, and configured
   horizon in `32..512`. Unsupported capture still runs normally and returns
   its result with `unsupported`; non-bool arguments are caller errors.
2. For enabled supported runs follow the exact `SimulationRunner.run` receipt
   and stop-reason rules with `initialize_finalized_boundary`, `run_tick` and
   `finish_run`. Save boundary zero and each successful nonterminal committed
   boundary as it becomes available. On a successful stop call `finish_run`
   once **before** inspecting the final batch: `_assert_finalized_boundary_ready`
   rejects `_terminal_receipt` while `_finished_result` is absent. Inspect the
   final tick only if `ticks_committed` advanced beyond the last sample, and
   verify that the batch matches the finished tick and revision. Never sample a
   failed or aborted stop. No stop or timing policy changes. Pass only sealed
   facts and result identity into Task 6 composition.
3. Retain chronological 32-tick windows `[0, 32)`, `[32, 64)`, etc., with a
   separate incomplete-tail counter. Seal capture at first sequence mismatch,
   missing batch, hard cap or collector exception. A hard failure yields
   `unavailable` and no report; a successful early stop can yield its complete
   windows with tail coverage, or `unavailable` if fewer than 32 ticks.
   Enforce cumulative caps before append: 32,768 relevant receipts, 65,536
   scope rows (one per owner/concept/boundary), and 16 MiB canonical projected
   input including nested arrays, references and counters. Count each encoded
   detached row once as captured; stop before retaining the overflowing
   boundary. Candidate and comparison budgets apply separately in Phase 2.
   Keep independent counts of excluded, missing and observed sources. No
   automatic file output or retention of full raw events.
4. Catch only research-side failures; let simulation failures and cancellation
   follow existing runner semantics. Do not publish a report for an aborted
   attempt or failure stop reason. Call Task 6 only after `finish_run`.

### Requirement Evidence, Logging and Verification
- V4-42 capture precedent and M8 research isolation. DEBUG bounded counts and
  final status, WARN once for unexpected collector failure with stage and closed
  code only. Never log run content or exceptions that can embed it.
- `test_organization_politics_capture.py`: cap edges, max-tick and actual
  successful terminal receipt on an exact 32-tick boundary, final-tick-only
  witness, no duplicate final sample,
  unsupported/off, aborted, short successful stop, missing sequence, thrown
  collector and cancelled run. Check no additional `run_tick`/`finish_run` calls
  and unchanged scientific fingerprint.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_capture.py -q`.

## Phase Risks and Mitigations

- Final-window summaries lose exact roots, proposal terms and stance revisions:
  project accepted live batches and preceding finalized scope instead.
- Research inspection can leak owner data: DTOs are neutral and private to the
  trusted path; only qualified rows are encoded.

## Phase Completion Checklist

- Tasks 1–3 meet acceptance criteria and required commands pass.
- Mark verified task checkboxes only in `index.md`.
