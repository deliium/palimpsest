# Phase 1: Audit contracts

Plan: [index.md](index.md)  
Tasks: 1–3  
Depends on: none

## Objective

Define immutable, bounded audit records and a durable store for real inputs, dispositions, and artifact references. Keep the sidecar independent of objective replay and model behavior.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner_models.py`, `src/simulation/compatibility.py` | `SimulationRunnerConfig`, `OBSERVER_PROTOCOL_VERSION` | Record actual selected contracts, including opt-in runner envelopes, rather than a global latest version |
| `src/research_runner/composition.py` | `resolve_package_version`, `resolve_code_revision` | Reuse installed package and native revision resolution; a legacy revision string alone is not a build attestation |
| `src/llm/models.py`, `src/llm/routing.py`, `src/llm/recording/provider.py` | `PromptReference`, `resolve_effective_options`, `ModelRouter`, `RecordingLLMProvider.generate` | Resolve actual prompt/provider/model and distinguish lookup, live generation, and verified replay |
| `src/simulation/runner.py`, `src/llm/recording/factory.py` | `RunnerDependencyFactories.create_provider`, `with_generational_control`, `with_criterion_factory`, `_default_provider`, `wrap_recording_provider` | Canonical construction path, cloned factory paths, and the existing replay-usage callback |
| `src/llm/recording/{codec,models,store}.py` | `encode_exchange_record_bytes`, `LLMExchangeRecord`, `ReplayConsumption`, `FilesystemRecordingStore.put` | Cache-key objects reject conflicting bytes; correlation aliases can be replaced and are not archival addresses |
| `src/persistence/observer_comparison_filesystem.py` | Filesystem revision store | Existing atomic no-clobber publication and verified read pattern |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `src/simulation/research_audit.py` | Create | Strict frozen contracts, canonical codec, detached read/publication ports |
| `src/experiments/research_audit.py`, `src/research_runner/research_audit_build.py` | Create | Native-to-manifest mappings and build identity at composition |
| `src/llm/audit.py`, `src/llm/recording/provider.py`, `src/llm/__init__.py` | Create / modify | One run-scoped receipt sink and recording outcomes on the existing verified path |
| `src/simulation/runner.py`, `src/llm/recording/factory.py` | Modify | Carry the optional capture port through native provider construction and factory clones |
| `src/persistence/research_audit_filesystem.py` | Create | Immutable bytes, bounded discovery and exact reads |

## Task 1: Define the audit manifest and field coverage contract

### Intent

Give native workflows a common scientific record without changing their wire identities.

### Implementation Steps

1. Add `ResearchAuditStart`, `ResearchAuditDisposition`, `ResearchAuditReport`, and `ResearchAuditReference` in `src/simulation/research_audit.py`. Use explicit document markers `research-audit-start-v1`, `research-audit-disposition-v1`, and `research-audit-report-v1`. SHA-256 canonical JSON binds each record; a disposition references its start digest and a report references its native input/terminal digests. Separate run identity from provenance schema/version and record digest. A registered unit is keyed by `(workflow_kind, experiment_id, native_execution_id, unit_id)`; event or file basenames are never sufficient identity.
2. A start freezes plan/fixture identity, build, world/runner config, normalized seed and fallbacks, declared architecture, provider/routing/recording policy and known native lineage. Use one immutable attempt disposition keyed by `(unit, positive_native_attempt_ordinal)` with an outcome of `completed`, `failed`, or `interrupted`, and an explicit `retryable | native_terminal | unresolved` finality. Add actual selected schema markers, finalized coverage/anchor, provider/prompt/recording evidence, native artifact refs and results. Planned and protocol-excluded units are recorded on a frozen roster; they have no attempt receipt unless dispatched. Derive unit state from native disposition and latest attempt; never count attempts as independent replicates. Report records pin analysis implementation/method, dataset artifact identity, upstream evidence and native re-verification mechanism.
3. Explicitly type the following groups. Validate exact keys and enums, fixed SHA-256/ID representations, canonical stable ordering, finite values, and supported nested versions via native codecs. Optional values use `present | not_applicable | unavailable` plus a closed reason (e.g. legacy, no calls, no capture, interrupted, unrecorded, origin unknown). Reject an unavailable field carrying an invented value. Keep `integrity`/`replay_eligibility` computed at verification, not self-declared by writers.

   | Group | Required content when applicable |
   |---|---|
   | Code | Installed package version, full source revision and immutable build artifact digest/identifier from trusted build metadata, source state (`clean`, `dirty`, `unknown`), runtime/dependency build identity; a commit alone does not identify a dirty execution |
   | Schemas and observer | Exact runner/result, replay-event/codec, used detached artifact schemas, underlying observer protocol and representations/version metadata when applicable; capture client/export build only if it participates |
   | World | Exact native serialized world/runner input and SHA-256; store as a restricted artifact reference if not safe for API. Never substitute a default configuration or strip executable fields and call the result exact |
   | Seed hierarchy | Root numeric seed; study/arm/replicate and effective stochastic/comparison identities; native stream namespaces/derivation version; inherited prefix, branch and agent initialization origin where relevant |
   | Agent architecture | Named variant when declared; founder/per-agent resolved strategy and capability/mode configuration, entry initialization profile and scheduler/routing policies; injected implementations require a stable registered implementation ID or an explicit unavailable disposition |
   | Model and prompt | Adapter/provider and model identifiers, selected task routes and effective options identity, observed prompt ID/version/digest set or no-prompt disposition, declared vs observed coverage |
   | Recorded outputs/replay | Actual per-call capture/replay provenance and references to existing `LLMExchangeRecord` outputs (Task 2); requested mode cannot imply successful replay |
   | Interventions | Parent run, control/treatment IDs and roles, fork boundary and hash, native intervention/receipt fingerprint and lineage refs; explicit no intervention for single runs |
   | Dataset/analysis | Native source IDs/schema/digests, finalized checkpoint/window and coverage, method ID/version and implementation build, and report ID/digest; seed pairing and exclusions remain native |

4. Resolve build identity once per launch from installed package metadata and trusted packaging inputs in `src/research_runner/research_audit_build.py`. Reuse `resolve_package_version` and prefer the injected full revision through `resolve_code_revision`; add composition-only `PALIMPSEST_RESEARCH_BUILD_DIGEST` (SHA-256) and `PALIMPSEST_RESEARCH_SOURCE_STATE` (`clean`, `dirty`, `unknown`) inputs. Capture runtime/platform and a retained dependency build identity. A source checkout with unknown build or dirty code without an immutable source/build reference remains auditable with explicit gaps and ineligible for a full exact-reproduction claim. Never shell out from domain or API or infer code version from timestamps or branch names. Derive a separate science-input comparison digest from canonical executable fields only; native output/run IDs and timings do not masquerade as scientific differences.

### Error Handling and Logging

- Reject unknown schema versions/oversize payloads with stable codes. Log workflow/run identifiers, status, counts and reason codes at DEBUG, and publication failures at WARN; never log configs, payloads, local paths, raw exception text or digests of private prompt bodies.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_contract.py -q`
- Round-trip exact canonical bytes with permuted map order, older native runner input, a v68 envelope, unsupported keys, missing-vs-inapplicable distinctions, dirty/unknown builds, and mismatched start/disposition links. A native config and seed remain reconstructible without using current defaults.

### Acceptance Criteria

- Each original provenance item is present with a validated typed value or explicit, machine-readable reason. No existing runner/result/event/observer writer is changed.

## Task 2: Capture resolved provider and recording provenance

### Intent

Bind actual model requests to their recorded outputs without duplicating payloads or changing LLM selection, caching or replay semantics.

### Implementation Steps

1. Add `LLMAuditReceipt` and a run-scoped optional sink in `src/llm/audit.py`, exported through the LLM facade. Bind by `LLMRequestContext` with a non-secret occurrence identifier and attempt ordinal; preserve recorded origin and consuming run as distinct roles on cache/replay hits. Capture declared mode independently from `fake`, `live_recorded`, `live_unrecorded`, `cache_hit`, `replay_hit`, `replay_miss`, `failure`, and `capture_incomplete` outcomes.
2. Emit actual provider/model/options and safe prompt metadata at resolved-call boundaries. Reuse native resolution on routed and unrouted calls. In `RecordingLLMProvider`, produce a reference only after successful store put or verified get/reconstructed-key match. Freeze recording artifact ID/namespace and stable cache object key, codec, canonical record digest, lookup mode and validated consuming request binding; preserve source and consuming correlation separately. A mutable correlation alias is evidence of lookup, not the verifier's byte address. If the original cache object cannot be bound to the exact consumed bytes (including a correlation-only alias hit), mark `recording_reference_unavailable`; retain the observation without an exact claim. Leave raw outputs in the protected recorder and accept explicitly resolved recording artifact roots offline; never locate them from paths in audit JSON. Observe deterministic fake and non-recorded use via an outer composition wrapper; do not double-count recorded invocations or substitute sampled `cognition-trace-v2` for complete coverage.
3. Inject an optional per-attempt LLM audit sink into `RunnerDependencyFactories`; preserve it through `with_generational_control`, `with_criterion_factory` and any other factory clones. `create_provider` passes it through `_default_provider` and `wrap_recording_provider` alongside the existing generational replay-usage callback. Use one emitter for each built-in provider path: recorder emits for wrapped providers; a delegating wrapper emits for fake/live/disabled paths. If a custom factory cannot attest effective selection or context, keep its native behavior and mark the affected fields unavailable. Preserve provider close, cancellation, deadlines, model routing, replay guards and concurrency wrappers. Child executions get their own sink and consuming run identity; never place the sink in serialized config, prompts, or pending finalization.
4. Bind receipts to the actual consuming `LLMRequestContext` and original native attempt, with distinct invocation ordinals only where necessary; do not key by cache key or provider retry number. A sealed receipt stream records whether instrumentation was attached, per-attempt counts and ordered page digests. Flush bounded pages as calls finish rather than buffering the run; only claim zero calls when the whole attempt was observed and sealed. Mark any cap, duplicate conflict, lost page or missing stable context incomplete. A failed request records a closed reason, not exception content.

### Error Handling and Logging

- Missing recordings or receipt publication failure cannot become exact replay. Preserve existing fail-closed required replay guard and the native provider response; mark the audit outcome separately. Never emit prompt text, messages, structured outputs, headers, endpoint URLs, secrets or a recording path in logs or browser DTOs.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_llm.py tests/unit/test_llm_*.py tests/architecture/test_llm_provider_isolation.py -q`
- Exercise fake/no-call vs missing instrumentation, record success and store failure, cache hit and miss, exact-replay correlation mismatch, correlation alias overwrite after a valid hit, missing immutable cache object, routed and unrouted default model selection, multiple concurrent occurrences, truncation and cancellation. Test both factory clones and the generational usage callback alongside the audit sink. Prove cache keys, provider result bytes, resource close and required replay error codes are unchanged.

### Acceptance Criteria

- Completed output references match verified recorder bytes, with separate configured and observed coverage. No recording payload crosses the LLM/storage boundary into a research view.

## Task 3: Store and read immutable audit records

### Intent

Make publication recoverable and queryable without requiring a schema migration or a second experiment journal.

### Implementation Steps

1. Implement the ports in `src/persistence/research_audit_filesystem.py`. Use a trusted configured root, safe encoded unit IDs, content-addressed immutable filenames, one publication lock per experiment, bounded file sizes (1 MiB start/disposition/report record and 4 MiB receipt page; larger exact inputs in restricted artifacts with a separate digest), and atomic no-clobber writes. Byte-identical duplicate writes succeed; different bytes for the same immutable slot are rejected. Verify canonical form, digest and cross-links before exposing a record.
2. Persist the start before the native mechanism runs; seal LLM receipt pages before publishing the attempt disposition. Freeze a roster entry for a planned unit before dispatch and make a validated start discoverable even without a disposition. A native success whose audit publication is interrupted remains an incomplete audit, not a failed science run. On resume, reconcile already sealed objects and rebuild missing index revisions from verified records without re-executing native terminal work. Native artifacts lacking proof get explicit missing evidence; do not reconstruct receipt bytes that were never sealed. Take the audit lock only inside an already-held native POSIX lock, never in reverse order. For interrupted writes validate exact scratch target names, file kinds and sizes; never skip whole filename prefixes.
3. Expose `list_for_run`, `read_for_run`, `list_experiments` and `read_experiment` over a revision-pinned summary index. Keep detailed config and recording references in the restricted native sidecar. A deployment reader root contains only redacted view documents promoted by Task 6 and indexes that name them. Validate summaries at their own revision and compare exact workflow/experiment/execution identity before touching referenced bytes. If a native run ID is shared by different executions, its index lists the matching summaries by qualified execution/digest; never choose a result from a different execution on run ID alone.
4. Under one publication lock per destination root, stage no-clobber summary and run/experiment index pages, then atomically replace one current-generation pointer that names both index views. Validate and merge against the currently published generation while still holding the lock; revision-pinned requests keep using the older pages or receive an explicit unavailable response if removed. Treat staged objects as undiscovered until that pointer moves. Enforce bounded keyed/index reads without directory crawling, no symlink following, and a max page size of 50. Authorization and signed cursors are added in Task 7.

### Error Handling and Logging

- Distinguish absent/unconfigured, interrupted, unsupported version, corrupt and digest conflict. Map errors to safe status/reason codes; never expose raw OS errors or paths.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/unit/test_research_audit_filesystem.py tests/architecture/test_research_audit_boundaries.py -q`
- Cover concurrent identical and conflicting publication, two independent publishers merging into the same root without a lost update, crash after staging before index visibility, start-only and protocol-excluded discovery, failed attempt followed by successful retry, orphan detection, index rebuild, stale pointers, duplicate native run IDs across executions, cross-run reads, symlink/traversal and size bounds. Verify the API cannot reach raw store artifacts and simulation/analysis have no concrete store imports.

### Acceptance Criteria

- No authoritative file is overwritten. Interrupted publication can recover prior verified evidence without rerunning a finished unit, and wrong/corrupt evidence is never returned as verified.

## Phase Risks and Mitigations

- Build or prompt identity can be unknown on older deployments: report explicit gaps and qualify positive claims only from retained evidence.
- The record store can contain sensitive LLM data: restrict byte reads to local verification, expose only authorized summary DTOs, and reuse the existing recorder.

## Phase Completion Checklist

- Tasks 1–3 meet their acceptance criteria and listed tests pass.
- Mark the corresponding tasks in `index.md` after verification.
