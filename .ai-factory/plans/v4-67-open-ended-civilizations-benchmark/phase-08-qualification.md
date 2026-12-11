# Phase 8: Final qualification and release evidence

Plan: [index.md](index.md)  
Tasks: 19–20  
Depends on: Tasks 3, 11, 13, 16–18; Task 20 also depends on Task 19

## Objective

Produce a reproducible, source-bound V4 result and decide M8 completion from actually executed gates.

## Current-Code Evidence

`tests/benchmarks/test_v3_civilization_benchmark.py::qualification` emits the previous qualification matrix; `tests/compose/source_identity.py` and `docs/development.md` define source attestations. `docs/research-reproducibility.md` describes immutable start, disposition, report and replay status. Use `.ai-factory/ROADMAP.md` M8 as a milestone, not as current writer/schema taxonomy.

## Task 19: Execute V4 qualification and seal the evidence

1. Add `tests/benchmarks/test_v4_open_ended_civilizations.py` and `src/experiments/open_ended_benchmark_qualification.py`. Freeze a requirement-to-gate table with distinct rows for every phase 2–4 check, five fidelity treatments, capacity, every browser control, 18 invariants, and separate V1/V2/V3 and static checks. Collect actual native manifests, benchmark audit, scope-specific capacity envelope, browser evidence, and regression receipts from the same attested source. Use the production verifier from Task 3; no inferred pass from a sibling lane or from filename presence. Missing environment/config, incomplete or mixed identity evidence, check failure and genuine measured absence are all distinguishable.
2. Execute full `--profile mechanism` and all-case research smoke (`--profile research --seed 23`) in separate roots before the unfiltered five-seed research profile. Execute exact-identity twins for representative independent, grouped/forked, durable and long-history cell types in clean roots with the same case filters, seed 23, exact configs, source and fixture identifiers. Smoke and twin roots satisfy their own qualification rows only; the evaluator checks the full-profile manifest for exact roster membership separately. Include each declared matched perturbation arm without classing it as an autonomous emergence result. Verify objective replay where configured and the no-payload V4-66 audit. Retain completed fixed horizons and coverage; log seeds, boundary counts and bounded failures. For long history allow up to 4 h supervised wall time per seed and 4 GiB worker RSS hard limit; diagnostic extension can be unqualified. Compare native structure, assignments, objective/provenance digests; keep performance/operational timestamps out of deterministic comparisons.
3. Use a caller-owned output root with immutable, canonical qualification output and a no-clobber evidence index; never commit native artifacts. Give Task 19 an explicit receipt-roster input that binds the required legacy lane IDs from Task 18, scale profiles from Task 13, and browser acceptance rows from Task 16 to the expected executable-source attestation and, where applicable, runtime image digest. The qualification document maps each requirement to evidence refs plus statuses `passed`, `failed`, `blocked`, `unexecuted`, or `diagnostic`, and embeds capabilities/machine/source identity. Reopen the produced roots and verify their exact roster membership and native receipts. A covered research null is a completed observation; an uncovered null cannot meet eligibility. Emit nonzero exit for any blocking required row. Verify the matrix offline by opening native evidence and receipts through their corresponding validators.
4. Test the qualification evaluator against skipped/stale/rehashed artifacts and an actual existing V3 suite JSON produced in Task 18; prove no accidental requalification of old V3/V4 artifacts under the new source. Test a full matrix containing legitimate autonomous absences without prescribing war, statehood, collapse, or directional effects.

**Verification:** `PALIMPSEST_V4_BENCHMARK_ROOT="$OUT/v4" PALIMPSEST_V4_BENCHMARK_RECEIPTS="$OUT/receipt-roster.json" uv run --frozen --python 3.12.14 pytest -m 'integration and scale' -q tests/benchmarks/test_v4_open_ended_civilizations.py` with same-source receipts from Tasks 13, 16 and 18; run `palimpsest-matrix open-ended-benchmark verify --require-complete --root "$OUT/v4/mechanism"` and verify research artifacts and qualification separately. Acceptance: all required outcomes are readable and independently verified, not merely written.

## Task 20: Document the release and gate M8 completion

1. Run the mandatory `$aif-docs` checkpoint. Create `docs/v4-open-ended-civilizations-benchmark.md`, update `docs/development.md` and link from `README.md`. Include exact reproducibility commands, case/check/checkpoint mapping, build/source policy, zero-install launch, authority legend, browser evidence and qualitative/quantitative results. Document scientific nulls, scale cost/distortion and honest coverage/exclusions, including eligibility limits for exact LLM reproduction. Include one immutable reference (`path` as generated plus digest, revision, environment) for each qualification lane; write measured values only after running.
2. Update `.ai-factory/ROADMAP.md` with the V4-67 fact of implementation and measured qualification status. Close M8 only if every required gate passes, including hundreds-scale evidence, browser verification, full V1–V3 execution and an adequately observed long-running multi-society lane. Do not require any particular macro outcome to close M8. If a gate is blocked or failed, leave M8 open, list the exact reproduction evidence/command and restrict claims to passing lanes.
3. Update `.ai-factory/{DESCRIPTION,ARCHITECTURE}.md` only with new shipped seam, scope and verified compatibility. Independent audit/replay statuses and exact versus descriptive distortion language must match the report. No plan progress marked complete on the basis of a pending run.

**Verification:** Walk each documented CLI command against the qualification output, verify links/labels and compare every published count and status with the sealed matrix. Run applicable docs/parity tests and `git diff --check`. Acceptance: another operator can reproduce the assessment, including the limits, using the pinned source, published image/browser and disclosed measurement host.

## Phase Risks and Mitigations

- Two sound reports from different images are not one qualification. Require common executable-source/release attestation and record separate host characteristics.

## Phase Completion Checklist

- [x] Task 19 qualification matrix resealed with honest blocked capacity and unexecuted release research profile (`/tmp/palimpsest/v4-67-task18/task19/reseal/`).
- [x] Task 20 documentation / ROADMAP / M8 gate (capacity remains blocked and the five-seed release research profile is unexecuted; M8 stays open).
