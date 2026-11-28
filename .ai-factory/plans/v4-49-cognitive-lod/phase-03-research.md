# Phase 3: Track active fidelity as finalized research evidence

Plan: [index.md](index.md)  
Tasks: 5–6  
Depends on: Phases 1–2

## Objective

Researchers can recover the level actually used per finalized owner invocation, see coverage boundaries, and distinguish a scheduled expanded pass from proof that an optional stage ran.

## Current-Code Evidence

| Path | Symbols | Why it matters |
|---|---|---|
| `src/simulation/runner.py` | `run_tick`, `_finalize_and_acknowledge`, `_record_finalized_tick`, `recover_pending_finalizations`, `run`, `set_cultural_boundary_sink` | Capture needs the observation tick and a fully finalized barrier, including zero-owner commits and cancellation-at-boundary. |
| `src/experiments/ideology_like_systems_capture.py` | `run_with_ideology_like_systems_capture` | A neutral runner capture and an experiment-side report can wrap ordinary execution independently. |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/simulation/cognitive_lod_evidence.py`, `src/simulation/runner.py` | Create / modify | Metadata DTOs, typed bounded-capture sink and finalized publication. |
| `src/experiments/cognitive_lod_capture.py` | Create | Collector, coverage reporting, level and observed transition summaries, canonical report export. |
| `tests/unit/test_cognitive_lod_capture.py` | Create | Finalization, sparse/gap coverage, bounds and parity checks. |

## Task 5: Capture finalized owner level rows

1. Define immutable `CognitiveLodOwnerRow(agent_id, level, expanded_pass_due)` and `CognitiveLodFinalizedTick(observation_tick, resulting_tick, owners)` with explicit unique owner IDs and lexical row order. `expanded_pass_due` describes the applied schedule; native disabled stages, resource limits and policy triggers still determine work. Use the directive actually passed to a successfully prepared and bound owner; never reconstruct ownership from the configured roster or count the owner admitted at the resulting boundary before its first invocation.
2. Add `SimulationRunner.set_cognitive_lod_sink(...)`, for an LOD-enabled fresh runner before first tick only; guard against replacing an attached sink. In `run_tick`, stage rows only while a sink is attached, after successful bind, with a per-frame hard cap equal to the report owner-row limit. After `_finalize_and_acknowledge` returns, envelope and publish one complete frame before retirement or stop evaluation. Verify row/count/tick alignment inside the optional capture fault boundary: mismatch becomes `capture_mismatch`, never a runner assertion or an authority failure. A finalized tick with no invocations emits an empty frame. An abort or partial finalization drops the staged rows; recovery does not synthesize them.
3. Export a small detached coverage view from `SimulationRunner` for the collector: `committed_through_boundary = engine.tick.value`, which can advance before `ticks_committed`; native finalized receipt ticks bounded above by the runner's finalized progress cursor (`ticks_committed`), which advances after `_record_finalized_tick` succeeds. A provisional receipt appended before a failing `_apply_objective_goal_receipts` cannot establish completion by itself. `recover_pending_finalizations` may advance the finalized extent without producing a frame; subsequent normally finalized frames can still be published after the gap. Do not rebuild history from the roster or objective replay. Keep the capture fault code and first fault tick detached after disabling the sink. Provide a manual `run_tick`/recovery capture test in addition to the wrapper; preserve native raised crash and cancellation exceptions.

**Failure and logging:** Catch ordinary exceptions only around optional staging/publication and detached capture, never around scientific execution. A sink quota rejection yields `capture_quota_exceeded`; other capture callback errors yield `capture_sink_failed`. Detach once and keep the first fault. Emit one safe warning (run ID, observation tick, fixed code); exclude the exception body, owner data, prompts and evidence. Collector validation must precede insertion, so a rejection cannot expose half a frame. An absent sink allocates no capture rows.

**Evidence and acceptance:** A successful normal boundary has exactly one reported row per finalized invocation. Pre-commit, post-commit/pre-finalization, and mid-finalization crash injections never fabricate complete frames. Tests cover admission and death boundaries, zero owners, cancellation after commit, sink error, and recovery. Verify with `uv run pytest tests/unit/test_cognitive_lod_capture.py -k 'finalized or recovery or failure'`.

## Task 6: Expose a bounded detached fidelity report

1. Implement `run_with_cognitive_lod_capture(runner, *, capture=False)` in `experiments.cognitive_lod_capture`. Call the same native `runner.run()` once; return the unmodified result and an optional `cognitive-lod-report-v1`. Capture disabled returns `disabled`. Requested capture with no LOD config, or a runner already started, returns `unavailable` with a closed reason while following normal run semantics.
2. Retain verified frames in strictly increasing tick order under whole-frame limits: 100,000 owner rows, 10,000 frames and 32 MiB total canonical output. In the collector, count canonical frame bytes incrementally, allowing 1 MiB of the total for the bounded header, summaries, and ranges; in the encoder enforce the final byte cap as a defense. Check quotas before appending and retain all preceding verified frames on rejection. Summarize run ID, canonical config fingerprint, native stop reason, committed extent, finalized contiguous extent, compact half-open captured ranges, coverage status/reason, frames, per-level owner-tick counts, due counts and observed transition counts. Compute ranges from ordered verified frames; never scan unobserved ticks up to the configured horizon. A transition requires the same owner in adjacent captured ticks.
3. `complete` requires a nonempty set of verified frames covering `[0, committed_through_boundary)` with a matching native finalized extent and no fault. This includes one or more explicit empty frames but excludes a zero-commit run (`unavailable` / `no_finalized_frames`). With verified frames and any gap/fault report `partial`; without frames report `unavailable`. Use the first capture fault reason if present, otherwise `unfinalized_commit` when the finalized extent trails the engine, then `missing_finalized_frames` for a capture gap. Early normal completion can have complete coverage; native stop reason does not change coverage. Do not append phantom frames or count missing owners as zero. Encode the immutable report as sorted-key compact UTF-8 JSON in the experiment module, separate from the native result.

**Failure and logging:** Capture limits, prior-start requests and gaps are explicit research statuses. No report exception may substitute for native scientific output; catch only ordinary capture/report exceptions, use fixed reason codes, and retain cancellation propagation.

**Evidence and acceptance:** Test exact per-tick fidelity, upward/downward transitions, zero commits vs a finalized empty frame, quota equality and one-over for each bound, prior-start or duplicate sink registration, and callback or row-mismatch failure with unchanged scientific output. Inject a post-commit crash; assert the engine endpoint advances first, recovery advances finalization but leaves an evidence gap, later capture resumes, and no cross-gap transition is emitted. Verify canonical bytes and capture-on/off native result/evidence parity under fixed run identity with `uv run pytest tests/unit/test_cognitive_lod_capture.py`.

## Phase Risks and Mitigations

- Risk: A configured level is confused with observed completed work. Mitigation: report applied level and cadence separately from profiling counters; label missing frames.
- Risk: Research capture consumes unbounded memory. Mitigation: opt-in, fixed quotas and no partial frame publication.

## Phase Completion Checklist

- Applied fidelity, transition evidence and coverage are programmatically available.
- Capture and failures leave the scientific execution unchanged.
- Update Tasks 5–6 in `index.md`.
