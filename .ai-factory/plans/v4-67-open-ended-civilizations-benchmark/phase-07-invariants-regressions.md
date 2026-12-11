# Phase 7: Scientific invariants and legacy regressions

Plan: [index.md](index.md)  
Tasks: 17–18  
Depends on: Tasks 4–16

## Objective

Prove scientific boundaries under actual data flow and execute all V1–V3 regression families on the same source that advances to final V4 qualification.

## Current-Code Evidence

`tests/unit/test_v1_regression_gate.py`, `tests/unit/test_v2_scientific_invariants.py`, `tests/unit/test_v3_generational_scientific_invariants.py`, `tests/unit/test_v3_v2_replay_compat.py`, `tests/architecture/test_v4_architecture_invariants.py`, and `docs/{development,v2-benchmark-suite,v3-benchmark-suite}.md`. V4-66: `src/experiments/research_audit_registry.py` and `src/research_runner/research_audit_cli.py`.

## Task 17: Add the V4 traceable invariant gate

Create `tests/architecture/test_open_ended_benchmark_invariants.py` and `tests/integration/test_open_ended_benchmark_invariants.py`. Create separately selectable test IDs for each row, using existing focused tests as corroboration, and output the positive/negative native witness refs into the qualification manifest:

| Invariant IDs | Required evidence |
|---|---|
| `engine-authority`, `analytical-id-isolation`, `agent-mediated-organizations` | Only Engine performs objective mutations; AST/import guard plus ordinary engine approval trace. Passing `org-`, `msoc-` or `civ-` analytical IDs as physical actor/target never executes. Collective procedure without submitted agent work leaves objective state unchanged. |
| `social-not-physics`, `false-testimony`, `false-records` | Physically legal act can contradict a rule; impossible act stays impossible. Conflicting and shared-root testimony is retained. An inaccurate written mark can be cited, yet neither changes the underlying fact. |
| `fallible-representation`, `nonmagical-treaty`, `action-backed-conflict` | Native unsupported legitimacy case; declaration alone provides no physical authority. Valid conflicting signatory action remains admitted; ceasefire is an attributed social claim. Conflict requires committed actions and rejects speech-only evidence. |
| `no-economic-necessity`, `wrong-science` | Physical barter/exchange proceeds under market-disabled configuration; no required world currency. Same-case competing forecasts include real misses; later observations do not rewrite frozen predictions. |
| `hidden-infection`, `explicit-ecology` | Compare owner projections, prompts and perspective UI for equal allowed cues with different hidden states; only self-symptom disclosure after native perception. Replay stock changes against explicit objective effects and no-change controls. |
| `analytical-collapse`, `owner-identity`, `readonly-godot`, `overlay-isolation` | A changed analytical report never mutates objective hash or controls policy. Scale treatment transitions keep each historical owner identity; browser tests include no writes and exact concurrent control parity. Capture off/on with otherwise matched source has identical admitted trajectory for detached overlays. |
| `audit-replay` | Every planned assignment maps one-to-one to retained disposition and native sources; verified replay and strict recorded provider coverage only where configured. Correlation-only provider receipt does not certify exact reproduction. |

Add exact old default writer result and lifecycle compatibility tests via existing corpus; no new writer defaults, closed world command or observer semantic count changes. Include tampered artifact rehash rejection and source identity mismatch. Log digest/authority/reason metadata only.

**Verification:** `uv run --frozen --python 3.12.14 pytest -q tests/architecture/test_open_ended_benchmark_invariants.py` and `uv run --frozen --python 3.12.14 pytest -m integration -q tests/integration/test_open_ended_benchmark_invariants.py`. Acceptance: all 18 separately reported invariant rows pass with trace or boundary evidence, not a claim inferred from catalog presence.

## Task 18: Execute all legacy suites and record receipts

1. Add `tests/benchmarks/v4_open_ended_regression.py` with a closed command inventory and an opt-in pytest receipt plugin `tests/benchmarks/v4_open_ended_pytest_receipt.py`. Run preflight `--collect-only` on the selected source using the exact lane arguments, then record collected/selected/deselected node IDs during actual execution and bind terminal reports to exact node IDs (including parametrizations). Compare the preflight and execution selections against the lane's required suites/case IDs and positive counts; an empty preflight, lost required suite or node, `xfail`/unexpected skip, or a matching zero-test JUnit is not success. Bind inventory revision, sanitized args, selectors, expected/actual node counts, exit, coverage, durations, JUnit digest and source identity to each receipt. Do not log DSNs or capability credentials. Use separate caller-owned roots, disposable `palimpsest_test` pgvector, exact source-attested image, pinned Python/client versions and installed Playwright Chromium for test automation. Missing environment is blocked with a reason; bring up the existing Compose and DB infrastructure and retry where possible.
2. Run the **full default test collection** (`uv run --frozen --python 3.12.14 pytest --junitxml="$OUT/default.xml"`); this includes V1 contracts/API-independent behavior, golden configs, V2 defaults/replay/benchmark, V3 generational suites and compatibility. Run the explicitly named gates below as well so release receipts retain separate V1/V2/V3 statuses:

| Gate | Command or exact referenced existing procedure |
|---|---|
| V1 gate + durable API/replay | `uv run --frozen --python 3.12.14 pytest -q tests/unit/test_v1_regression_gate.py`; full `pytest -m integration` (same prefix), including `tests/integration/test_v1_api_e2e.py` and SQL/replay coverage. |
| V2 gate, 16-case research matrix and replay | Run the full `## Tests` selection in `docs/v2-benchmark-suite.md` plus `tests/unit/test_v2_v1_replay_compat.py` and `tests/integration/test_llm_recording_replay.py` with `-m integration` for the latter. Run installed `palimpsest-matrix run --matrix tests/fixtures/matrices/v2-benchmark-suite.json --manifest-root "$OUT/v2-matrix"` and verify all 16 cases and manifest evidence; execute the V2 published startup/browser cases. |
| V3 scientific, compatibility and 30-case certification | Run `tests/unit/test_v3_generational_scientific_invariants.py` and `tests/unit/test_v3_v2_replay_compat.py`; run existing `test_v3_civilization_benchmark.py` with `-m 'integration and scale'`, caller-supplied source attestation and root documented in `docs/development.md`; require full controlled and 150 research assignments, exact twins and truthful legal nulls. |
| V3 long-horizon, historical reads and stress | Run `tests/benchmarks/test_v3_long_horizon.py`, `tests/benchmarks/test_v3_historical_queries.py`, `tests/integration/test_generational_scale.py` with `-m 'integration and scale'` and documented prereqs, plus separate publication-RSS and incremental-history probes from `docs/development.md`. Retain attempts/envelopes for optional capacity targets; compare honest semantics and evidence rather than backfilling legacy throughput or lifespan claims. |
| Published stack, both clients | `PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --with playwright --python 3.12.14 pytest -m compose` on the source-matched image. Classify the legacy V2/V3 release/browser nodes and retained wiring separately from Task 16's V4-67 real-browser nodes and V4-63 hardware performance nodes. Run hardware/dense and other environment-gated cases with their documented prerequisite modes rather than interpreting an aggregate Compose skip as a pass. Execute pinned Godot protocol and Research UI test/type/build using the pinned container toolchain; no host editor or manual export. |

3. Keep coverage enabled. Classify conditional scale probes by requested profile before execution and run their documented dedicated lanes; explicit diagnostic status applies to capacity attempts, not to safeguards in the harness. Share a genuine exact-source execution receipt across gates only when the inventory proves the same node/config/environment satisfies both. A legacy pass cannot satisfy Task 13 or 16, and the converse also holds. For required tests, unexpected skip, failed, unresolved baseline defect, deselection against inventory, or source drift blocks qualification. If the known durable overexploitation or live/replay observation issues reproduce, preserve the exact failure evidence and fix/re-run the smallest in-scope regression where possible; no `xfail`, masking, rebaseline or scope omission to pass the release.
4. Run `uv run --frozen --python 3.12.14 ruff check src tests`, `uv run --frozen --python 3.12.14 mypy src tests`, `uv run --frozen --python 3.12.14 lint-imports`, and `git diff --check`. Keep classifier and proof sources available for final aggregation. Re-run proof on final source when a fix changes code or the image.

**Verification:** Require a new receipt for each version gate and source-matched build. Unit-test the inventory evaluator in `tests/unit/test_open_ended_benchmark_regression.py` (missing, failed, partial, disguised skip, allowed documented diagnostic, exact source binding).

## Phase Risks and Mitigations

- Prior releases or passing individual focused tests cannot substitute for the current full regression run. Missing infrastructure is an explicit release blocker, not a passing skip.

## Phase Completion Checklist

- [x] Scientific rows and legacy inventories have fresh qualification evidence; existing published formats remain readable. Update `index.md`.
