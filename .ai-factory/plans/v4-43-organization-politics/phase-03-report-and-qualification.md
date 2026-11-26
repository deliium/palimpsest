# Phase 3: Report and qualification

Plan: [index.md](index.md)  
Tasks: 6–8  
Depends on: Tasks 2–5

## Objective

Expose a strict, bounded programmatic report and qualify the complete path from
an ordinary run to researcher-visible disagreement and faction-like patterns.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `docs/institution-networks.md` | Programmatic capture; Interpretation limits | Precedent for trusted opt-in, returned report bytes, and qualified claims |
| `docs/development.md` | Locked environment; Tests | Python pin and default verification with coverage |
| `.ai-factory/ARCHITECTURE.md` | Current baseline through V4-42; Requirements for later changes | Feature-selected codecs and permanent authority separation |
| `tests/unit/organization_agency_helpers.py`, `tests/unit/test_institution_networks_runner.py` | `concept_ledger`; `institutions-combined-v56` parity fixture | Controlled preconditions and representative existing run |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/analysis/organization_politics_report.py` | Create | Assemble, encode and decode the canonical detached report |
| `src/experiments/organization_politics_capture.py` | Modify Task 3 file | Return completed scientific result with optional report and safe report status |
| `tests/unit/test_organization_politics_report.py` | Create | Canonical report, validation and limits |
| `tests/unit/test_organization_politics_end_to_end.py` | Create | Controlled mechanism and ordinary-run compatibility |
| `tests/architecture/test_organization_politics_isolation.py` | Create | Analysis/capture leakage and unchanged authority surfaces |
| `docs/organization-politics.md`, `docs/development.md`, `README.md` | Create/modify through docs checkpoint | Document contract, interpretation, and focused verification |

## Task 6: Compose and encode the bounded report

### Implementation Steps
1. In `analysis.organization_politics_report`, define frozen `OrganizationPoliticsReport`,
   `build_organization_politics_report`, `encode_organization_politics_report`,
   and `decode_organization_politics_report`. Compose Task 4 issue rows and Task 5
   pattern rows from the same sealed input; emit every covered window, including
   known-empty windows.
2. Emit exactly the following keys, with closed enums, exact nonnegative
   integers, and immutable validated rows. Use half-open window bounds.

   | Row | Exact keys / invariant |
   |---|---|
   | Report | `schema_version` = `organization-politics-report-v1`, `policy_version` = `organization-politics.v1`, `run_id`, `evidence_basis` = `committed_receipts`, `ticks_committed`, `uncovered_tail_ticks`, `windows`; ordered windows start at zero and cover `ticks_committed - uncovered_tail_ticks`. |
   | Window | `start_tick`, `end_tick`, `coverage`, `witnesses`, `issues`, `patterns`; span exactly 32 ticks. `coverage` has one row per issue kind and `faction_patterns`. |
   | Coverage | `lane`, `status` (`complete` or `partial`), `eligible_count`, `excluded_by_reason` (sorted unique reason and positive count rows). Count distinct evaluated issue comparisons for issue lanes and evaluated actor pairs for patterns; count each rejected receipt once per affected lane, or skipped candidate/window once for work-limit gaps. Report alliance-only and alignment-only pairs as closed exclusions. Missing context or provenance yields partial; an observed denominator of zero with no gaps is covered-empty. |
   | Witness | `event_id`, `family` (`agency`, `operation`, `help`, `death`), `tick`, `actor_id`; family determines evidence class, and death uses the deceased person. Arrays reference a witness by `{event_id, family}`. |
   | Issue | `id`, `organization_id`, `kind`, `comparison_key`, `first_tick`, `last_tick`, `witness_refs`; use Task 4's closed per-kind canonical key. Witness refs are the earliest qualifying comparison's proof. |
   | Pattern | `id`, `organization_id`, `actor_ids`, `proposition_keys`, `pair_witnesses`; one pair row per unordered pair of actors, with `actor_ids`, `help_refs`, `position_refs`; references cover the exact common current revisions. |

   Excluded evidence has counters only. Use canonical opaque keys; emit no
   free text, private owner ledgers, confidence scores, inferred authority,
   or roster. Sort IDs, keys, windows, pairs and references canonically.
3. Adopt the V4-42 canonical JSON convention: strict UTF-8, sorted object keys,
   compact separators, finite exact types, stable row ordering, no trailing data.
   Decode against exact keys and enum values, reject duplicate object keys,
   duplicate identities, dangling references, out-of-window witnesses, malformed
   IDs, wrong policy/schema, and noncanonical byte variants. Recompute row IDs
   from canonical keys; verify witness families and actor membership by kind,
   distinct reciprocal-help witness IDs, exact pattern pair coverage, and
   `start_tick <= first_tick <= last_tick < end_tick`. A witness referenced
   by an issue cannot occur after its first qualifying tick. Reject duplicate
   and unused catalog entries. Reject more than 16 windows, more than 32,768
   witnesses cumulatively, more than 4,096 issue/pattern rows cumulatively,
   and patterns outside 2–128 people. Check arrays before constructing rows
   and enforce the same rules on the encoder path.
   Enforce a 2 MiB encoded limit both before decoding and before returning a
   report; a size breach invalidates the report rather than truncating rows.
4. Add public `run_with_organization_politics_capture(runner, *, capture: bool = False)`
   in `experiments.organization_politics_capture`. Return a frozen
   `OrganizationPoliticsCaptureResult(result, status, report, reason_code)` and
   call report construction only after `_run_and_collect` succeeds.
   Return `available` with no reason for both nonempty and supported-empty
   reports; use `disabled`, `unsupported`, `unavailable`, or `report_error` with
   a closed reason otherwise. No auto-persistence and no route or client
   changes. Do not swallow execution failures or cancellation.

### Requirement Evidence, Logging and Verification
- V4-42 precedent and `ARCHITECTURE.md` require delayed, isolated composition.
  Only the wrapper logs once per outcome: DEBUG with status, counts and cap
  codes, or WARNING with a closed code for unexpected report/collector errors.
  No raw exception text, claims, owner data, speech or report bytes.
- In `test_organization_politics_report.py` cover byte stability across reordered
  inputs and twins, strict round-trip, each malformed input class, exact-cap and
   overflow behavior, absent and unused links, impossible actor/family pair
   combinations, work-limit failure, and known-empty versus unavailable.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_report.py -q`.
  Accept only deterministic, strict round-trips with no partial success after a
  capture or report failure.

## Task 7: Prove the complete path and capture noninterference

### Implementation Steps
1. In `test_organization_politics_end_to_end.py`, drive the controlled witness
   scenario from Phases 1–2 through the ordinary runner and addressed
   communication. Install a test-only schedule using
   `SimulationRunner.set_intervention_arbiter` and its
   `maybe_replace(tick, agent_id, proposed_command)` seam before starting.
   Assert the final committed events actually contain the intended frames and
   physical receipts; never patch collector output or engine admission.
   Use existing agency fixture builders and `AgentRuntime.restore_runtime_checkpoint`
   for test-only initial owner scope (organization/office concepts only);
   let the detector assign IDs. Use an office-enabled configuration with
   recognized role links, an artifact-backed procedure and an item present at
   the opening boundary. In the same complete measured window:
   - Have A and C open rival proposals on the same anchored issue. Have A and B
     explicitly support A's proposal and oppose C's; C does the reverse.
     A and B each successfully `Help` the other on distinct ticks, with
     deficits sufficient for positive health effects.
   - On one aligned role, send independent A/B nominations plus a challenge
     by C. On a separate aligned role declare D assigned, observe D's
     deterministic lifecycle death, then have A and C nominate different
     successors. Send contradictory resource and procedure claims with the
     exact refs specified in Task 4. Use the existing operation frame encoder;
     add an authority-only procedure negative twin. Schedule enough ordinary ticks for all
     addressed receipts; derive life-span and physiology from fixture config.
   - Assert all five issue kinds and A/B as a pattern. Remove successful help
     in one twin and the concordant positions in another; both must lose the
     pattern. Assert no raw-label or party fields.
2. Exercise the existing `institutions-combined-v56` fixture with independent
   capture-off/capture-on runners and deterministic capture-on twins. Use the
   same run ID and seed with independent in-memory stores so identity-derived
   fields can be compared exactly. Compare
   finalized results, objective state hashes and committed history fingerprints;
   compare canonical report bytes for the twins. Require an available report in
   this unassisted lane, which can legitimately contain incomplete evidence or
   zero findings and has no emergence quota. Verify the ordinary
   no-organization baseline and one active-run capture failure preserve normal
   execution. Keep test-only forcing out of production modules.
3. In the architecture test, assert there is no dependency on the new report or
   detached findings from cognition, memory, world, LLM, stop selectors, API,
   persistence, or observer. For simulation, allow only the neutral export from
   Task 2 through the existing inspect seam. Verify the exact default config and
   flags-off V1/V2 gates; current V4 runner and schema are unchanged.

### Requirement Evidence, Logging and Verification
- Original Request requires all five disagreement kinds and evidence-derived
  factions. `RULES.md` and `ARCHITECTURE.md` require ordinary admission and
  isolation. Tests add no runtime logging; capture logging uses Task 6's safe
  contract, including on induced failure.
- Run `uv run --frozen --python 3.12.14 pytest tests/unit/test_organization_politics_end_to_end.py tests/architecture/test_organization_politics_isolation.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py -q`.
  Accept only all mechanic cases, unchanged committed execution, and no
  synthetic success in the unassisted case.

## Task 8: Document the research interface and run release gates

### Implementation Steps
1. Route docs through `$aif-docs`. Write `docs/organization-politics.md` with a
   runnable wrapper/encoder example, supported input and capture limits, issue
   comparison rules and reason codes, alliance qualification and clustering
   thresholds, epistemic limits, and known-empty versus unavailable examples.
   Link it from `README.md` and list the focused command in `docs/development.md`.
2. Run focused Ruff and mypy on the touched surfaces at each commit checkpoint
   so a bad boundary import or an un-narrowed event union fails before
   integration. Run the full default suite with coverage, Ruff, mypy, and import-linter from
   the locked environment. Do not disable coverage or count skipped lanes as
   verified. No migration, persistence, HTTP/UI or scale certification is
   implied by this programmatic feature.

### Requirement Evidence, Logging and Verification
- Source: configured `plan_docs`, `RULES.md`, and `docs/development.md`. Docs
  explain safe status codes; this task adds no operational logging.
- Run `uv run --frozen --python 3.12.14 pytest`, `uv run --frozen --python 3.12.14 ruff check src tests`, `uv run --frozen --python 3.12.14 mypy src tests`, and `uv run --frozen --python 3.12.14 lint-imports`.
  Accept only clean required gates, resolvable docs links, and public examples
  exercised by Task 7.

## Phase Risks and Mitigations

- Controlled observations can be confused with autonomous emergence: document
  and verify the two lanes separately; never count an injected command as an
  autonomous finding.
- Report errors can masquerade as zero disagreement: unavailable/error paths
  return no report, while covered-empty windows publish explicit denominators.

## Phase Completion Checklist

- Tasks 6–8 meet acceptance criteria and required commands pass.
- Mark verified task checkboxes only in `index.md`.
