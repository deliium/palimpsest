# Phase 4: Compatibility and qualification

Plan: [index.md](index.md)  
Tasks: 9  
Depends on: Phase 3

## Objective

Prove the new research workflow through its real entry point and document how to interpret and verify its artifacts.

## Current-Code Evidence and Files

| Path | Responsibility |
|---|---|
| `docs/historical-contingency.md` | Existing finalized fork, paired-seed and process-local owner-state semantics. Link the new protocol from here without changing BN's documented behavior. |
| `docs/statistical-experiments.md` | Existing matched experimental-design and denominator conventions. |
| `docs/causal-interventions.md` (new) | Reference, runnable example and limitations. |
| `README.md`, `docs/development.md`, `AGENTS.md`, `.ai-factory/ARCHITECTURE.md`, `.ai-factory/DESCRIPTION.md` | Discoverability, validation commands, authority/ownership, and actual version baseline. Scope edits to the owner documentation checkpoint. |
| `tests/architecture/test_causal_intervention_boundaries.py`, `tests/integration/test_causal_interventions.py` | Strengthen isolation, unsupported-mode rejection and repeatability proofs from prior phases. |

## Task 9: Qualify the feature and document interpretation

### Implementation Steps and Contracts

1. Extend architecture checks: no command decoder or API branch enum accepts intervention kinds; no cognition, memory, observer or API import of research orchestration/receipts; only the trusted engine preparation path uses private physical transformations. Assert compatibility for native event projection/writer selection, database and observer semantic types. For every shipped preset, use a fixed qualification seed and a real production CLI run with its native fixture to prove that the control and treatment reach the same `F`, produce the intended boundary receipts, and yield replay-verifiable endpoint coverage. Qualify both preservation/destruction and eligibility grant/revoke as distinct arms or preset variants.
2. Use the configured documentation checkpoint to add a runnable `list` → `run` → `inspect` → `verify` → `compare` example and recovery case from an actual preset. Include exact intervals `[0,F)` versus `[F,H)`, empty ticks, authoritative sealed prefix, researcher boundary receipt vs native suffix events, role/record semantics, treatment limitations, known-zero vs unavailable measurements, artifact permissions, and example lineage. Explain that verification replays objective evidence and recomputes the primary endpoint, while complete owner-state continuity is checked against the process-local checkpoint at execution/reconstruction. Explain intentional exclusions: arbitrary historical imports, nested forks, real/recorded provider carry, durable owner restart, HTTP/SQL fixture support, and global affiliation edits.
3. Publish qualification evidence in the plan's existing progress entry or verification output. Include focused checks, legacy parity, safe logging and static checks, and distinguish any unexecuted environment lane from a passing run. No new DB or browser certification claim is associated with the filesystem-only CLI.

### Error Handling and Logging

Exercise malformed args, replay tamper and one unsupported combination through production entry. Validate that success/error stdout/stderr and captured logs never expose marks, private owner evidence or raw config. Report failure by stable code and the command that failed.

### Tests, Acceptance and Verification

- `uv run pytest tests/unit/test_causal_intervention_*.py tests/architecture/test_causal_intervention_boundaries.py -q`
- `uv run pytest -m integration tests/integration/test_causal_interventions.py -q`
- `uv run pytest tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_compatibility_matrix.py tests/unit/test_alembic_head_pin.py tests/unit/test_simulation_branch_fork.py tests/unit/test_path_dependence_end_to_end.py tests/unit/test_statistical_experiment_cli.py tests/architecture/test_v4_architecture_invariants.py -q`
- `uv run ruff check src tests`, `uv run mypy src`, `uv run lint-imports`.
- From a clean artifact directory, execute the new documentation example and verify digest equality against the integration twin after removing path-dependent presentation fields only. Inspect representative preexisting BN and V4-64 CLI outputs for compatibility.

## Phase Risks and Completion

Names like “membership” or “technology survival” can obscure exactly what the fixture measures. Require the CLI and documentation to label physical access eligibility, record condition, downstream owner belief, and technique continuity independently. Only mark Task 9 after the mandatory documentation checkpoint and the qualification checks.
