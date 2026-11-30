# Phase 5: Experiment and Observer backpressure

Plan: [index.md](index.md)  
Tasks: 8–9  
Depends on: Tasks 1–2

## Objective

Bound pending matrix execution and isolate Observer read load from durable writes and other subscribers.

## Current-Code Evidence

| Path | Symbols / section | Why it matters |
|---|---|---|
| `src/experiments/matrix_runner.py` | `MatrixBatchRunner.run` | Semaphore bounds active cells, but `gather` creates a coroutine task for every pending cell; durable batches reject concurrency above one |
| `src/experiments/matrix_manifest.py` | `FilesystemMatrixManifestStore.open`, `transition`, `write_completion`, `has_valid_completion` | Existing restart and atomic completion contract |
| `src/api/observer_service.py` | `ObserverReadService.events` | Keyset reads; additional presentation-level filters over up to 64 storage pages |
| `src/api/routes/observer_stream.py` | `ObserverStreamSession.subscribe`, `observer_stream` | Per-session queue and slow-consumer handling exist; head polls currently call full `service.state` |
| `src/api/routes/observer_stream.py` | WebSocket sender and `receive()` loop | A finished sender cannot wake a route blocked on `receive()`; a pre-upgrade close is an HTTP handshake rejection |
| `src/api/streaming.py` | `StreamFanout.subscribe` | Separate durable control/outbox stream; its cursor contract must remain independent |

## Files to Change

| Path | Action | Required change |
|---|---|---|
| `src/experiments/matrix_runner.py` | Modify | Fixed worker set over ordered pending IDs |
| `src/api/observer_service.py`, `src/api/routes/observer.py`, `src/api/routes/observer_stream.py` | Modify | Bounded request/session admission, parity-tested lightweight head lookup, and lossless filter pagination |
| `src/api/app.py`, `src/infrastructure/settings.py`, `src/api/observer_schemas.py` | Modify | Construct limits in normal app composition, validate local deployment settings, and type the opt-in continuation |
| `tests/unit/test_experiment_matrix_runner.py`, `tests/unit/test_experiment_matrix_resume.py` | Extend | Bounded tasks and interrupted/resumed matrix contract |
| `tests/unit/test_observer_api.py`, `tests/integration/test_observer_stream_backpressure.py` | Extend | Cursor, overload, authorization and slow-consumer contract |

## Task 8: Bound experiment batch dispatch

### Intent

Bound execution task creation by active workers while retaining filesystem resume and current deterministic cell identities.

### Implementation Steps

1. Preserve matrix expansion, ordered `pending_ids`, preflight validation, existing durable `max_concurrency=1` enforcement, artifact fingerprints, and completion/sidecar order. Replace per-cell `gather` and the now-redundant semaphore with `min(max_concurrency, len(pending_ids))` workers over one shared iterator. Advance it synchronously between awaits; stop dequeuing on `stop_batch`. An already-started cell continues by the existing error-policy rules.
2. Supervise workers as one group. On external cancellation or unexpected worker failure, cancel and await remaining workers before re-raising the original failure type; do not leak an `ExceptionGroup` in place of the old exception contract. Do not mark interrupted running cells completed; preserve manifest `open` recovery. Keep normal fail-fast separate: no new cell or retry starts once `stop_batch` is set, but an attempt already executing may finish via its existing transitions. Keep `arm_results` in successful completion order, including when completion order differs from dispatch order, and leave counters unchanged. No new task or queue per waiting cell; the existing bounded matrix expansion and result object remain the public interface.
3. Measure scheduled task count and peak RSS against a cheap many-cell fixture; separately time manifest transitions and restart. Keep existing manifest format and synchronous atomic writes; record any measured rewrite bottleneck for a separately qualified change rather than mixing it into the worker comparison.

### Required Interfaces and Contracts

- No `MatrixExecutionPolicy` or artifact schema change. In-memory uses configured workers; durable stays serial. Previously completed cells continue to require existing verification and readiness checks.

### Error Handling and Logging

Keep existing closed failure codes and run/cell metadata. Add bounded worker and pending high-water counts on batch start/end; no per-waiting-cell log.

### Tests

Hold workers at an async barrier to assert a fixed task budget; force completion order to differ from dispatch order. Exercise fail-fast with one attempt already running, continue, uncaught worker failure with exact error type and no escaped workers, cancellation/resume, valid completion reuse, cultural sidecar preflight, durable rejection, and zero pending. Compare fingerprints and artifact order against the existing serial fixture.

### Acceptance Criteria

The number of live execution tasks is proportional to configured concurrency; interrupted and resumed matrices have the same verified completions, with no duplicate execution of a valid completed cell.

### Verification

`uv run pytest tests/unit/test_experiment_matrix_runner.py tests/unit/test_experiment_matrix_resume.py tests/unit/test_experiment_matrix_manifest.py tests/unit/test_experiment_matrix_metric_sidecars.py`.

## Task 9: Bound Observer event demand and preserve cursor semantics

### Intent

Limit competing historical reads and subscriber load while maintaining the same ordered visible history on reconnect.

### Implementation Steps

1. Add process-local Observer session and concurrent read admission with positive `PALIMPSEST_OBSERVER_MAX_STREAM_SESSIONS` (default 16) and `PALIMPSEST_OBSERVER_MAX_CONCURRENT_READS` (default 2). Construct once in app composition. Use immediate try-acquire and release in `finally`, with no waiter queue. Authenticate and validate cheap cursor inputs first. Use `service_unavailable(code="observer_overloaded")` for saturated HTTP event reads. Before WebSocket upgrade, reject saturation through Starlette's existing handshake denial (HTTP 403 with a pre-accept close); do not claim the client receives 1013 then. After upgrade, send 1013 on read saturation. Take one read permit around the initial state/manifest load, each event page, or each head read, and do not hold it across socket I/O. Test a shared real pool under concurrent writes; document its chosen limits and measure checkout wait rather than claiming the per-process cap reserves a writer slot.
2. In the Observer stream, keep initial full frame/manifest construction and canonical cursor validation; replace repeated full `state()` head polls with a small `ObserverReadService` method returning `_head(...).next_tick.value`, after checking equality with `frame.world.tick` in live and durable cases (including eventless, initial, and completed runs). If semantics differ, retain the current head path. Keep stream completion behind exhaustion of visible journal pages checked after observing terminal status; do not infer completion from an earlier empty page racing the final commit. Preserve heartbeat/tick semantics, and never coalesce events or rely on notifications as authority.
3. In `ObserverReadService.events`, pin the request’s initial head and scan ordered source rows strictly before that boundary. Advance the scan pair only for examined source events, so a full response cannot move past an unexamined visible event. Keep visibility exclusion and only push filters with exact semantics; retain final actor-or-target, semantic-type and location checks. For a budget-limited filtered scan, expose an optional `scan_cursor` pair (`after_tick`, `after_sequence`) distinct from delivered event cursors via additive, opt-in `include_scan_cursor` HTTP handling. The pair denotes the last examined source key and is returned when the budget is exhausted and the source page indicates possible remaining history, even if zero rows matched. Use field-set-based exclusion for this optional response field so it is absent on legacy requests without dropping any existing nullable keys. Existing WebSocket reconnect uses last delivered pair and no scan-cursor field. Scan at most the existing 64 pages per HTTP request and preserve the existing unfiltered one-page path.
4. Replace the receive-loop polling of `send_task.done()` with two supervised tasks and `FIRST_COMPLETED`: the sender exits on terminal producer status, while the receiver handles disconnect/rejected client messages. Cancel and await the sibling, close the producer iterator, and release the session lease in `finally`. Propagate overload and queue-full reason out of the producer instead of requiring it to enqueue a sentinel into a full queue. Bound each WebSocket send to 10 seconds so a stalled transport cannot retain a session indefinitely. Preserve ordered completion on healthy clients and slow-consumer disconnect; unsent data remains in the journal, and reconnect resumes from the client's last delivered occurrence rather than the producer's last enqueued occurrence.

### Required Interfaces and Contracts

- Preserve `/v1`, `observer-protocol-v1`, auth scopes, original frame schemas, ordering, hidden-event policy and the separate durable outbox API. The opt-in HTTP continuation carries only authorized scan progress; use the last examined visible-source key, never a hidden-event key. Gate the alternative head and extra SQL/paging path on Task 2 evidence; bounded admission and lossless cursor tests apply independently.

### Error Handling and Logging

Emit safe aggregated pool saturation, pages, rows, queue peak and slow-consumer counts. Ensure release on failed auth setup after acquisition, disconnect, timeout and cancellation. No event content or credentials in logs.

### Tests

Exercise one slow and one healthy subscriber through completion and a concurrent writer. Use the actual ASGI route for pre-upgrade HTTP rejection, post-upgrade 1013, finished sender with idle receiver, blocked send/queue overflow and capacity reuse. Cover reconnect over equal-tick multiple sequences, omitted hidden events, empty/partial filtered pages with later matches, semantic aliases and actor-or-target, legacy response bytes/keys, and head equivalence at every verified boundary.

### Acceptance Criteria

Overload cannot create an unbounded waiter backlog or block simulation; a healthy/reconnecting authorized client can recover the full ordered visible event history. A qualified head/paging change reduces measured work without changing visible event semantics.

### Verification

`uv run pytest tests/unit/test_observer_api.py tests/unit/test_observer_privacy.py tests/unit/test_api_streaming.py` and `uv run pytest -m integration tests/integration/test_observer_stream_backpressure.py tests/integration/test_api_stream_resume.py tests/integration/test_api_stream_backpressure.py`.

## Phase Risks and Mitigations

- Valid completions and sidecars must survive cancellation/resume; keep store transitions and finalization order.
- A full reader session must not monopolize read admission; take permits per read, never per stream duration.

## Phase Completion Checklist

- Fixed worker and Observer overload/recovery cases pass; performance comparisons are classified.
- Update the matching index checkboxes after verification.
