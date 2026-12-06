# Phase 3: Research evidence and UI

Plan: [index.md](index.md)  
Tasks: 7–9  
Depends on: Phases 1–2 as linked in the index

## Objective

Make audit provenance and all requested research areas discoverable in the existing run workspace. Reuse native reads where available and publish missing report views through finalized experiment composition.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `clients/research-ui/src/views/RunOverview.svelte`, `src/research/selection.ts` under that client | Tab dispatch, `RESEARCH_UI_VIEWS` | Existing run-scoped workspace and URL contract |
| `src/api/routes/{organization,dispute,diplomacy,organized_conflict,trade_networks,supply_chains,emergent_prices,credit_relationships,economic_inequality,social_mobility}.py` | Native family read surfaces | Rendering should reuse authorized evidence, windows and cursors |
| `src/api/routes/observer_research_modes.py` | `get_observer_research_modes`, `_capability` | Existing epidemic/ecology family read and per-family gate |
| `src/experiments/{resilience_capture,collapse_recovery_capture,institution_networks_capture,ideology_like_systems_capture,religion_like_systems_capture}.py` | `run_with_*_capture`, existing support checks, `_sample_boundary` and finalization | Each convenience wrapper drives its own run; only the collector operations can be composed together |
| `src/simulation/runner.py` | `_publish_boundary` | This generational hook can change stop evidence on publication failure; detached V4 view capture must stay outside it |
| `src/analysis/{resilience_report,collapse_recovery_report,institution_networks_report,ideology_like_systems,religion_like_systems}.py` | Existing `build_*_report` functions | Preserve domain-specific calculations and coverage; no new synthetic scores |
| `src/api/routes/inspection.py`, `src/api/routes/research_matrix.py` | `list_runs_for_inspection`, local matrix readers | The manager's run list excludes standalone outputs; local artifacts already have a separate authorized discovery pattern |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/simulation/research_report_views.py`, `src/experiments/research_report_publication.py`, `src/research_runner/research_report_composition.py` | Create | Detached view contract, native builder adapters and opt-in producer wiring |
| `src/experiments/{resilience_capture,collapse_recovery_capture,institution_networks_capture,ideology_like_systems_capture,religion_like_systems_capture}.py` | Modify | Extract composable collectors while preserving standalone behavior |
| `src/persistence/research_report_filesystem.py`, `src/api/routes/{research_audit,research_reports}.py` | Create | Verified immutable read model and authorized bounded GETs |
| `src/api/{app,dependencies}.py`, `src/infrastructure/settings.py` | Modify | Inject configured readers and existing capability/cursor machinery |
| `clients/research-ui/src/{api,views,research}/` | Extend files named in Tasks 8–9 | Audit, evidence panels, exact selection, and availability |

## Task 7: Publish missing evidence views and expose authorized reads

### Implementation Steps

1. Define `research-report-view-v1` with closed families `resilience`, `collapse-recovery`, `institution-networks`, `ideology-like`, and `religion-like`. Each immutable revision has `run_id`, exact finalized boundary/anchor, report schema and digest, source dataset versions/digests, audit report digest when published, and families of typed rows. Shared metadata per section is evidence class, method/version, units, eligible/observed/excluded counts when supplied, source window, and coverage reason. Native missing counts remain nullable with a reason; preserve valid zero.
2. Extract per-family preflight, baseline, finalized post-tick receipt handling and seal operations from the five existing capture loops without changing their standalone outputs. Use one driver in `experiments.research_report_publication` over the existing runner lifecycle: initialize boundary zero once, dispatch one `run_tick` per native step, feed opted-in collectors in fixed family order only at their native sampling boundaries, and build each result from the same finalized run. Use existing native stop/receipt/result handling; do not use the generational `boundary_observer`/`_publish_boundary` path, where observer errors affect stop evidence. Preserve each collector's terminal inclusion, caps, no-capture and error semantics; a collector failure seals its evidence only and never retries or drives another tick. Explicitly preflight each selected family against its existing support predicate before dispatch; deduplicate closed family IDs and reject unsupported selections rather than silently running a different experiment. Bind both the terminal head and each retained native sample/window anchor checked by the producer, then use the existing five `build_*_report` functions for stable projections. Offline publication accepts only retained complete inputs for that method, and may mark unproved coverage unavailable. No analysis, replay or capture on GET.
3. Wire `GET /v1/simulations/{run_id}/research/audit` (run-bound index or exact `digest`), `GET /v1/research/experiments` (bounded standalone summary catalogue), `GET /v1/research/experiments/{workflow_kind}/{experiment_id}/{execution_id}` (exact study summary or report projection by `report_digest`), and `GET /v1/simulations/{run_id}/research/reports/{family}` (latest or exact `revision`, optional `section`, `cursor`, and `limit`) through allowlisted DTOs. Standalone routes read only Task 6's published summaries; require `SUBJECTIVE_DEBUG` before store lookup, without creating or requiring a manager-run entry. Preserve capability and native visibility checks on existing simulation-backed routes. Study report sections expose native pairing, exclusions, sample sizes, estimates/intervals and provisional state without recalculating them. Return no absolute paths, config blobs, recording keys, prompts or content. Objective-only users retain existing objective reads without learning protected artifact presence.
4. Use `PALIMPSEST_RESEARCH_AUDIT_ROOT` for the promoted summary/index tree, `PALIMPSEST_RESEARCH_REPORT_ROOT` for detached report view documents, and `PALIMPSEST_RESEARCH_CURSOR_KEY` (secret, reusing the bounded cursor/read patterns in observer comparison). Use existing API lifecycle/composition for settings and read ports; offload bounded filesystem verification from the async request loop and limit concurrent reads. Fixed limits: 50 rows/page and 256 KiB encoded budget, including nested collections. Study details expose a bounded header and independently paginated sections for planned cells, arms and contrasts; never return the full roster inside one row. A signed continuation binds purpose, full run or study identity, family/section, index generation, pinned source revision, ordering and cutoff. Reject duplicate/unknown selectors or conflicts between explicit selectors and cursor. On absent revision report explicit `disabled`, `not_published`, or proven `capture_off`; a missing pinned revision is unavailable, invalid artifact is a safe server error. Do not cache errors or debug responses. Preserve separate existing GETs and authorization gates unchanged.

### Error Handling and Logging

- Reject cross-run and cross-layer binding, invalid method metadata, and revision/window mismatch. Sample DEBUG wins, row counts, status, method IDs and safe rejection codes; no content, hidden IDs, credentials or physical paths. Authorization and corruption must not collapse into a successful empty list.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_report_publication.py tests/unit/test_research_audit_api.py tests/unit/test_research_reports_api.py tests/architecture/test_research_audit_boundaries.py -q`
- Exercise all five native adapters, two compatible families on the same single run, incompatible family preflight, collector failure with unaffected sibling and native stop/count parity, and valid terminal heads with a wrong sample anchor. Also cover a published study with no manager-run row, a roster too large for one response, objective/debug/denied credentials, duplicate selectors and cross-run/cross-family/cross-study cursors, oversized/corrupt data, stale continuation with a new latest revision, no report when capture is off, reproducible native zeros and report/audit revision binding.

### Acceptance Criteria

- A permitted user can inspect the exact report version and its source coverage; a denied request cannot distinguish artifact absence from presence. Routes do not import or call analysis.

## Task 8: Extend governance, conflict, and economy views

### Implementation Steps

1. Add `clients/research-ui/src/api/researchAudit.ts`, `views/ResearchAuditPanel.svelte` and a top-level Experiments screen (`views/ResearchExperimentsPanel.svelte`, `router.ts`, `App.svelte`) backed by the published catalogue. Keep the `audit` tab in `RunOverview.svelte` for manager-backed runs. Both show field coverage, run and report identities, seed hierarchy, provider/recording status, lineage and separate integrity, endpoint, objective replay and exact eligibility indicators. The standalone screen reads native statistical and causal report summaries by execution ID and pinned digest, including pending/excluded arms and suppressed intervals. Keep older provisional results labeled with their original ledger revision after resume. Offer a run/Godot link only when an existing visible destination or verified occurrence is available; otherwise the experiment remains inspectable as a standalone study. Where no verification result was published show unknown and display the local command name. Add `ResearchEvidenceContext.svelte` for evidence class, window/revision, method/units, denominator/coverage and available anchor links. Retain native panel details; fetch only the active panel and necessary metadata.
2. Make the following changes in `clients/research-ui/src/views/`, keeping native sections and buttons. Use existing API adapters rather than cloning endpoints.

   | UI area and file | Exact extension and source |
   |---|---|
   | Organizations — `OrganizationsPanel.svelte`, `api/organizations.ts` | Read `/organizations/historical-lineage[/{node_id}]` and render its bounded node/edge projection with `graphs/LineageGraph.svelte`; select node details and native lineage transition status. Keep candidate support and owner operation rows distinct from analytical edges. Provide a keyboard-accessible list equivalent. |
   | Disputes and diplomacy — `DisputesPanel.svelte`, `DiplomacyPanel.svelte` | Show native claims/counterclaims, competing roots, declared vs apparent resolutions and their cutoff; instruments/treaties and lineage with their witness and role. Native owner testimony is labeled; absent coverage is not a resolved case or agreement. |
   | Conflict — `OrganizedConflictPanel.svelte` | Timeline over episodes with visible interval, scope and actual verified event occurrence only where returned. Display plans and interpretations in separate lanes; ordering is native boundary then occurrence order, never infer physical closures or timelines from claimed outcomes. |
   | Trade and supply — `TradeNetworksPanel.svelte`, `SupplyChainsPanel.svelte` | Show directional corridor/stage/dependency data with native quantities/windows, covered/excluded links and evidenced bottlenecks. Pass exact selection window to supply as for trade; do not merge claim links with objective transfers. |
   | Prices and credit — `EmergentPricesPanel.svelte`, `CreditRelationshipsPanel.svelte` | Show completed exchanges/price distributions separately from expectations/quotes, and stated debt separately from performance/alignment, with denominations and counts. Do not average across incompatible units or infer repayment. |
   | Inequality and mobility — `EconomicInequalityPanel.svelte`, `SocialMobilityPanel.svelte` | Show native dimensions, cohort eligibility, population denominators and attrition/coverage. Keep claim-based measures separate from possession/access and keep mobility domains separate. |

3. For paged tables/graphs, show only authorized retained rows and label a partial page; no “all” totals from a single page. Cancel requests where supported and always guard adoption on complete run/view/selection/credential/revision identity. Synchronously clear rows, details and links on any of those changes. Preserve native unavailable/denied/empty/loading states.

### Error Handling and Logging

- Use the existing client safe error vocabulary and bench-sized row limits. No console payload logging or credentials in URLs. Missing location or unproven evidence yields a disabled link with a reason.

### Tests and Verification

- Use the client's existing test runner (`package.json` `test` script) for `clients/research-ui/src/research/v4GovernanceEconomy.test.ts`: native DTO wiring, standalone study selection and older pinned report, provisional suppression, node selection/list parity, conflict tie ordering, distinct evidence types, supply window, mixed units and honest denominators. Test denied views and held-response adoption, including same run but changed window or auth. `pnpm --dir clients/research-ui test` and `pnpm --dir clients/research-ui check` must pass.

### Acceptance Criteria

- The run workspace can answer governance, conflict and economy questions with native versioned evidence, and distinguish observed transfer or action from related owner claims and analytical inference.

## Task 9: Extend science, environment, and macro-pattern views

### Implementation Steps

1. Reuse `ScientificHypothesesPanel.svelte`, `ReplicationPanel.svelte`, `ScientificModelsPanel.svelte`, `CompetingTheoriesPanel.svelte`, `ScienceDiffusionPanel.svelte`, and `ScientificInstitutionsPanel.svelte`. Add the shared evidence strip; show prospective predictions vs subsequent observations, failures, revision lineage, competing evidence roots and replay/capture limits. Label research inferences by native protocol; an owner hypothesis/support claim is neither a true explanation nor a verified causal result.
2. Add `api/environmentalResearch.ts` with allowlisted calls to the existing `/observer/research-modes` (`family`, required `boundary`, supported `window_start`, and `revision` with `after_key`). Add `EpidemicAnalysisPanel.svelte` for `epidemic_infections`, `epidemic_symptoms`, `epidemic_spread` (all `SUBJECTIVE_DEBUG`) and `EcologyAnalysisPanel.svelte` for `ecology_changes`, `ecology_disasters` (`OBJECTIVE_INSPECTION`). Bind subsequent pages to the same native revision/boundary. Use bounded windows, show retained population or exposure denominators only if observed, and keep objective aggregation and symptom-visible channels separate. For ecology show native stock/capacity/shock windows and distinguish temporal association from paired effects. No new per-agent infection disclosure or client-side inferred case registry.
3. Add `api/researchReports.ts` and `MacroPatternsPanel.svelte` for the five Task 7 families. Add `epidemics`, `ecology`, and `macro-patterns` to `RunOverview.svelte` and `research/selection.ts`; expose all five family choices in the last workspace. Present resilience's native response panels and collapse/recovery axes/succession separately; institution dependence edges keep lane, direction and cascade labels; ideology/religion clusters show method, evidence coverage and analytical status without implying state membership, conviction, doctrine or a single composite ranking. Reuse accessible lists alongside any graph. Use Task 8's shared context, stale-response protection, and explicit gaps; never compute these classifications in TypeScript.

### Error Handling and Logging

- Suppress inferred rates for missing or zero eligible denominators according to native status; show true reported zero as zero. Label capture-off, partial and unavailable separately. Changing scope or leaving the panel clears sensitive data immediately.

### Tests and Verification

- Add `clients/research-ui/src/research/v4ScienceMacro.test.ts` cases for theory failure and later observation ordering, family-gated epidemic visibility, separate ecological and disaster series, all five report tabs, no interpolation/composite scores, stale revocation and close/reopen. `pnpm --dir clients/research-ui test`, `pnpm --dir clients/research-ui check`, and `pnpm --dir clients/research-ui build` must pass.

### Acceptance Criteria

- Science, epidemics, ecology, resilience/collapse, institution networks, ideology-like and religion-like questions have discoverable views, each with precise availability and evidence status.

## Phase Risks and Mitigations

- A common UI can hide incompatible evidence. Reuse only display structure; native units, authority, coverage and window meaning remain per family.
- Mixed credentials can retain old privileged DOM. Guard before adoption and clear rendered state synchronously on auth changes.

## Phase Completion Checklist

- Tasks 7–9 pass Python, TypeScript and build checks.
- Mark the corresponding tasks in `index.md` after verification.
