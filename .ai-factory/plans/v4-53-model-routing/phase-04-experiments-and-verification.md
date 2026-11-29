# Phase 4: Experiments and verification

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Tasks 1–3 for Task 5; Tasks 1–5 for Task 6

## Objective

Make paired cost, latency and structured-selection quality comparisons repeatable, with clear coverage and a network-free verification path.

## Current-Code Evidence

| Path | Seam |
|---|---|
| `src/research_runner/cli.py` | `build_parser` and existing recording root/namespace composition, safe output and status conventions. |
| `src/experiments/matrix_factors.py` | `matrix_reference_fixture_base` is an existing deterministic runner fixture; use it for an end-to-end compatibility case. |
| `src/simulation/runner.py`, `src/llm/recording/provider.py` | Actual dependency factory, configured recording and typed results. Legacy selectors may fall back when replay produces an error. |
| `src/llm/recording/store.py`, `src/llm/recording/models.py` | Different record bytes at an existing key are a conflict; a verified hit can carry normalized token usage but is not a live measurement. |
| `docs/llm-providers.md`, `docs/experiments.md`, `docs/development.md` | Provider lifecycle, recording controls, research workflows and verification commands. |

## Files to Change

| Path | Action |
|---|---|
| `src/experiments/model_routing_experiment.py` | Define paired fixtures invoking production selectors, strict input and report values, and pure comparison calculation. |
| `src/research_runner/model_routing_composition.py`, `src/research_runner/cli.py` | Add `model-routing` subcommand and wire provider, recordings, metering, and atomic artifact output. |
| `tests/unit/test_model_routing_experiment.py`, `tests/unit/test_model_routing_cli.py`, `tests/integration/test_llm_recording_replay.py` | Verify pairing, quality, recording completeness, and runner parity. |
| `docs/llm-providers.md`, `docs/experiments.md`, `docs/development.md`, `.ai-factory/{ARCHITECTURE,DESCRIPTION}.md` | Docs checkpoint: document exact scope, reproducible commands and version baseline; preserve existing edits. |

## Task 5: Add a paired model-routing experiment workflow

### Intent

Compare a one-model baseline and a task-routed treatment on identical case inputs, with objective coverage and explicit quality criteria.

### Implementation Steps

1. Add `palimpsest-matrix model-routing --spec PATH --output PATH [--recording-root PATH]`. `model-routing-experiment-v1` is a JSON input (at most 4 MiB) with exact keys `schema_version`, `runner_config`, `comparison_id`, `treatment_models`, `seeds`, and `prices`; reject duplicate keys. The runner config is one accepted unrouted domain config containing provider settings; `treatment_models` has all five known tasks, `seeds` has 1–32 distinct valid simulation seeds, and `comparison_id` is a 1–48 character lowercase slug. `prices` maps configured model ID to an exact pair of integer `input_microunits_per_million`/`output_microunits_per_million`, each in `[0, 10^12]` USD microdollars per million tokens. Reject extraneous price entries and booleans in integer fields. Accept fake, `record`, and `replay`; record/replay require a recording root and fake rejects one. In record mode only, adapt existing `Settings.llm_base_url`/`llm_api_key` to injected `ProviderCredentials`. The runner config owns adapter/model and generation settings; environment model settings never override them. Inject `asyncio.sleep` and a monotonic clock into provider composition; replay skips credential resolution and never touches the network. Validate before allocating providers. This is a controlled selector benchmark.
2. For each seed, prebuild one immutable two-candidate case per task and pass the same instances to the production selectors in both arms. Define one rubric match per pair using inputs the production prompts actually expose: high over low `confidence_band` for the same social aspect; depth 1 over depth 2 for the same need-relief direction; count 3 over count 1 for the same provenanced reflection pattern/kind; acquisition age 1 over age 4 for the same eligible institutional binding/use; and depth 1 over depth 2 for a recovery direction in a severe fresh-target prospective context. Test that the sanitized prompt distinguishes each pair. Seed-derived identities and alternating candidate placement must not change the rubric. Pin fixture version, per-case digest and rubric before dispatch. In the baseline map all five tasks to the configured base model; in treatment use the supplied map. Keep logical requests, policy, candidates and prompt/schema identity equal between arms (including the critical component); the selected outbound model differs. Alternate arm order by seed ordinal. Use actual runner provider construction over the same adapter/options, run serially, and keep disjoint bounded namespaces derived from comparison ID, arm, seed and case (same namespace in record/replay; BY_CACHE_KEY). Call the same cognitive selector helper used in production, not a benchmark-only generated response schema. Include a separate end-to-end test starting from `matrix_reference_fixture_base`, enabling explicit assisted cognition through accepted config, and checking actual finalized runner outputs.
3. Define `model-routing-report-v1` as an atomic canonical JSON result with pinned route/profile and fixture digests, at most 320 seed/arm/task rows, completeness status, and summaries. Cap the serialized report at 1 MiB. For each case include configured model, requested/attempted counts, structured success, selector acceptance, fallback, normalized input/output tokens or null, live elapsed microseconds or null (the logical provider call wall time including retries and recording overhead; no fixture construction), estimated USD microdollars or null, and rubric outcome. With complete successful-response usage and known rates, compute `(input_tokens * input_rate + output_tokens * output_rate + 500_000) // 1_000_000`; any unknown component makes the estimate null. Label this successful-response cost, excluding unreported retries/failures and actual billing. Fake and replay emit no new cost/latency; replay usage is labelled recorded. Keep duration on failed live calls in separate summaries.
4. Report 0/1 structural, selector-acceptance and rubric-hit indicators against attempted cases, with skipped cases tracked separately against expected cases. Score the first validated returned ID for ranking/select-many and the validated ID for single selection. A fallback or empty output cannot score a hit. Report coverage per arm/task. For each metric form pairs within `(seed, task)` where both arms have a known value for that metric; report the complete-pair count and treatment-minus-baseline mean (null if none). Quality failure is a zero for an attempted case; missing price or usage is unknown, never zero. Publish descriptive nearest-rank p50/p95 for per-arm known live durations. Do not pool live, fake and replay performance measures; fake rubric outcomes are smoke diagnostics only.
5. Use a detached per-case provider wrapper to observe return/error and time; verify the actual recorder callback through the injected recording usage sink, independently of candidate acceptance. Require exactly one verified hit per expected call for replay completeness. Emit an incomplete report and exit nonzero on replay or record coverage failure; fake may show unsupported synthetic responses as explicit fallback. Derive a bounded namespace from a canonical digest of comparison ID, arm, seed and task, independent of record/replay mode. Reserve the comparison ID under the recording root using exclusive creation before any record-mode request. Preserve reservations after interruption; use a fresh comparison ID for a new attempt. Replay never reserves or writes a recording directory. Do not overwrite a different report; publish canonical bytes atomically with no-clobber semantics, treating identical existing bytes as idempotent. Use separate output paths for recording and replay. Publish no prompts, raw outputs, credentials, private reasoning or candidate labels.

### Required Interfaces and Contracts

- The comparison changes model assignment only. Router presence and cognitive eligibility are held constant; selection validity, task quality, cost and latency are different measures.
- Reports are detached experiment artifacts, not core metric families, runner result fields, stop selectors, or inputs to cognition. No cost-based automatic switching.

### Error Handling and Logging

At DEBUG use comparison ID, case/task, arm, counts and closed statuses; INFO summarizes completed coverage. Reject invalid inputs with safe paths and codes; distinguish meter unavailability, replay miss and selector fallback. Never attach raw errors or payloads.

### Tests and Verification

`uv run pytest tests/unit/test_model_routing_experiment.py tests/unit/test_model_routing_cli.py -q`

Use deterministic fake for CLI smoke; use injected HTTP and monotonic clock for record/replay tests. Verify identical paired inputs and different configured wire models, all five task rows, exact cost rounding, null pricing/usage and replay timing, frozen rubric including bad IDs and empty result, isolated namespaces, missing or changed recordings, report no-clobber, and no network during replay. Run two record invocations against one comparison ID and show that the losing attempt issues zero requests. Check per-metric pair counts with one incomplete seed, one transport failure and one missing price.

### Acceptance Criteria

A user can compare deployment-provided model profiles under paired, reproducible inputs and tell exactly which performance/quality measurements were observed or unavailable.

## Task 6: Verify end-to-end compatibility and document usage

### Intent

Prove the feature at the runner and replay boundaries, and give researchers a concrete configuration and reproduction workflow.

### Implementation Steps

1. Extend the existing record/replay integration harness with a routed run using at least two distinct effective models, with the same explicit seed and stochastic identity. For byte comparisons use the same explicit run ID in separate stores, since run and invocation identities enter serialization. Switch only recording policy/exactness between record and replay; compare accepted selector outputs and committed objective events, canonical state and route receipts, not the distinct provider/config fingerprints. Assert zero replay transport and no new journal commit on a missing/mismatched record. Use an unmodified existing V1 reference fixture and mixed-version archive trace through existing decode/export paths to protect old artifacts.
2. Verify route configuration with v67 schedule, restrictive LOD, native reflection cadence, budget, idle and routine gates. Exercise deterministic fake fork and new-owner construction; external fork/resume behavior retains its existing restrictions. Verify that disabling tracing or changing the trace sink has no authority or replay impact.
3. Run the mandatory docs checkpoint through `$aif-docs`. Document partial and complete mappings, the supported social/critical/institutional triggers and fallback, strict `record` versus `replay` caveats, trace v1/v2 and export boundaries, the command input/output and pricing semantics, and the controlled nature of the result. Update AI architecture/description version guidance for v68 and trace v2; retain the v67 scheduler as an independent option. Do not close M8.

### Required Interfaces and Contracts

Keep current public HTTP/client contracts, default write versions, Alembic `0018`, V1 A–E gate, and physical/subjective authority boundaries. Existing user edits in docs must survive the later documentation changes.

### Error Handling and Logging

Use safe summary codes for skipped optional environments and capture actual test failures verbatim only where output is already sanitized. Report live or infrastructure lanes as unexecuted if unavailable.

### Tests and Verification

- `uv run pytest tests/unit/test_*model_routing*.py tests/unit/test_hierarchical_scheduler_checkpoints.py tests/unit/test_runner_serialization.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/architecture -q`
- `uv run pytest -m integration tests/integration/test_llm_recording_replay.py -q`
- `uv run ruff check src/llm src/simulation src/agents/cognition src/api src/experiments src/research_runner`, `uv run --frozen --python 3.12.14 mypy src tests`, and `uv run lint-imports`. Keep coverage enabled.
- Run the documented fake CLI example with recordings/transport absent; verify report and exit semantics. Run `git diff --check`.

### Acceptance Criteria

Focused and baseline regressions pass; the docs include a usable routed configuration, an experiment example, and exact replay and trace semantics.

## Phase Risks and Mitigations

- Model quality can be confused with parse success or hidden fallback. Use a frozen rubric with explicit structured, selection, and coverage denominators.
- Missing recordings can appear successful after cognitive fallback. Verify recorder consumption independently and mark incomplete results.

## Phase Completion Checklist

- Verify both tasks and update their checkboxes in `index.md`. Record any unexecuted optional lanes at verification time.
