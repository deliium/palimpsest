# V4-67 controlled cases were unwired and long runs aborted on bounded native ledgers

**Date:** 2026-12-10
**Files:** `src/research_runner/open_ended_benchmark_composition.py`, `src/experiments/open_ended_benchmark_{law,inter_society,economy,science,health,environment,suit}.py`, `src/agents/cognition/formal_rules.py`, `src/agents/cognition/evidence_testimony.py`, `src/agents/cognition/organization_concepts.py`, `src/agents/cognition/organization_agency.py`, `tests/unit/test_open_ended_benchmark_*_wiring.py`, `tests/unit/test_open_ended_benchmark_case_wiring.py`, `tests/unit/test_open_ended_benchmark_coverage_manifest.py`, `tests/architecture/test_v4_architecture_invariants.py`
**Severity:** high

## Problem

The sealed V4-67 mechanism profile executed 27/27 cells but reported all 81
controlled checks as `unavailable` with `case_fact_unavailable`.
`verify --require-complete` failed `incomplete_selection`. Only the four
organization cases and `open-ended-history` resolved case-specific fixtures.

Once the remaining cases were wired, four controlled runs aborted early with
`stop_reason=authority_failure`:

- `OrganizationConceptError: organization_invalid_lineage` (contested-border)
- `OrganizationAgencyError: organization_agency_cap_exceeded` (contested-border)
- `EvidenceError: evidence_duplicate_id` (contract-dispute, fallible-evidence)
- `ValueError: revisions: cap_exceeded` (theory-prediction)
- `commons-response` stopped at tick 21 with `all_agents_terminal`.

## Root Cause

- Production composition only special-cased organizations and history; no
  domain module owned its fixture/driver, so every other case fell through to
  the generic regional-migration config and recorded no facts.
- `formal_rules.py` used two consecutive `if` statements for written-record
  promotion, so `HABIT` jumped straight to `DOCUMENTED` and `EXPECTATION` was
  unreachable. Prior stages were also not folded before promotion.
- `apply_evidence_update` appended rows without id-level idempotency, so a
  communication still visible in a later window could duplicate a row and abort
  the whole runner.
- Concept and agency ledgers enforced hard caps in validation but did not trim
  consistently. Concept truncation dropped concepts while children and lineage
  still referenced them; agency trimming was per-family only, and the proposal
  generator bypassed the total cap.
- The commons fixture inherited a default
  `stop_on_all_agents_terminal=True`, and the controlled driver forced `Wait`
  after its authored proposal, so the run ended before the horizon.
- `theory-prediction` ran both competing-theory and scientific-model ledgers;
  the latter caps revision records, which the 192-tick control exceeded.

## Solution

- Added a production extension point: each domain module exports
  `resolve_case_fixture(assignment)` and `case_driver(assignment)`; composition
  dispatches to them and the driver replaces only ordinary agent commands.
  Facts are derived from committed events/ledgers only.
- Fixed formal-rule promotion to `elif` and folded the prior stage
  monotonically, making `HABIT -> EXPECTATION -> DOCUMENTED` reachable.
- Deduped evidence rows by content-addressed id inside
  `apply_evidence_update` while keeping direct ledger construction strict.
- Made concept truncation prune orphaned predecessor ids and lineage endpoints;
  made agency trimming enforce concept, family and total caps before every
  ledger construction.
- Set `stop_on_all_agents_terminal=False` for the controlled commons fixture and
  stopped overriding ordinary drinking after the authored proposal.
- Declared a 96-tick controlled horizon for `theory-prediction` to stay inside
  the native revision bound.

The resealed mechanism profile completes 27/27 cells with 79 passing checks and
two explicit `distribution-mobility` unavailable rows.

## Prevention

- Any new benchmark case must add a wiring test that fails when the generic
  fallback config or a missing driver is used.
- Every bounded native ledger must trim *before* constructing the frozen value;
  truncation must also prune references to dropped rows.
- Treat repeated ingestion of the same committed occurrence as idempotent, not
  as a fatal invariant violation.
- Controlled fixtures must declare their stop policy explicitly and must not
  override ordinary survival actions such as drinking.
- Add a parameterized per-overlay coverage registry so a removed control or
  endpoint fails a deterministic test.

## Tags

`#benchmark` `#benchmark-wiring` `#native-ledger` `#truncation` `#idempotency` `#stop-policy` `#v4-67`
