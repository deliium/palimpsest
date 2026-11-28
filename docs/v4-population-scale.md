[V4 Scale Contract](v4-scale.md) · [Back to README](../README.md) · [Development](development.md)

# V4 Live-Population Baseline

The benchmark varies live-founder population at fixed topology and horizon. A
configured founder count is a fixture label. A capacity claim requires both
live registered bodies and ordinary completed cognition throughout the measured
window, together with exact scientific parity and the stated service budgets.

## Workloads

| Lane | Work done |
| --- | --- |
| `v3-core` | Ordinary sequential V3 cognition, regional travel, mortality, and timed population entry with in-memory owner stores. |
| `v3-durable` | Same V3 scenario and cognition; normal SQL run control, journal, scientific evidence and pending finalization, with 32-tick checkpoints. Owner stores remain in memory. |
| `v4-research` | Durable V3 plus organizations, predictive science and its standard production catalog, markets, trade goods, teaching, valuation and cultural provenance. Uses native civilization analytics capture and digest-pinned research reads. |
| Diagnostics | Same-config fake/strict-replay reflection transports, detached in-memory/pgvector retrieval, native supply-chain, infrastructure, scientific-institution and disaster fixtures, and the V3 benchmark smoke. These do not qualify a capacity tier. |

Founders are distributed across four connected locations in two regions. Each
location has capacity `N + max(4, N // 32)`, its own non-regenerating stock of
food and water (16 units of each per local founder), and a one-tick regional
route between the gateways. Normal lifecycle and mortality are on. Entry
attempts occur once per quarter horizon at a gateway. No work is scripted into
the capacity lanes. The V4 lane starts with one portable trade good per founder;
candidate emergence is optional, while sufficient source evidence is required.

Smoke uses 32 founders, 64 ticks, and seed 23. The baseline tests 128, 256, 512,
1,024 and 2,048 founders, 128 ticks each, with seeds 23, 47 and 89. Each seed has
a separately covered reference and profiled attempt. Of the capacity runs,
resolved ticks 32–127 are timed for qualification; research includes each
tick's capture callback. Startup, terminal finalization, verification, detached
publication and read probes have separate scopes. The reference evaluation
requires:

- At least `ceil(0.90 × N)` live bodies at each ending boundary and at least that
  many distinct owners completing cognition in each timed tick, plus at least
  one admission over the horizon.
- Nearest-rank tick p95 at or below 1,000 ms and measured worker process-tree RSS
  at or below 3 GiB.
- For research, complete native evidence, warm p95 at or below 250 ms for each
  of Observer state, analytics summary and analytics windows, and at most 60
  seconds for detached build, canonical encoding and first publication.
- Exact reference/profiled parity. Objective mismatches in the live/replay
  comparison are hard failures; boundary-tagged observation divergences
  disqualify the durable lane without overriding the objective result. Only
  reference wall times count against evaluation budgets. A profiled/reference
  service ratio above 1.10 is flagged separately.

## Reproduce

For durable and research attempts, provide `PALIMPSEST_TEST_DATABASE_URL` for a
disposable database whose name contains `palimpsest_test` on a PostgreSQL
instance with pgvector and permission to create separate databases. The harness
migrates and drops each uniquely named attempt database. Use a fresh output
directory outside the checkout for each invocation.

```bash
PALIMPSEST_POP_SCALE=1 PALIMPSEST_POP_SCALE_MODE=smoke \
  PALIMPSEST_POP_SCALE_OUTPUT=/tmp/opencode/v4-48-smoke \
  uv run pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_population_scale.py -q --cov --cov-report=term

PALIMPSEST_POP_SCALE=1 PALIMPSEST_POP_SCALE_MODE=baseline \
  PALIMPSEST_POP_SCALE_OUTPUT=/tmp/opencode/v4-48-baseline \
  uv run pytest -m 'integration and scale' \
  tests/benchmarks/test_v4_population_scale.py -q --cov --cov-report=term

uv run python -m tests.benchmarks.v4_population_envelope \
  /tmp/opencode/v4-48-baseline/manifest.json \
  /tmp/opencode/v4-48-baseline/envelope.json
```

The supervisor runs workers serially with a 900-second deadline, 4 GiB
process-tree RSS limit where `/proc` is available, and a 2 GiB file quota.
Server RSS is outside the worker budget. Direct construction accepts payloads
that may exceed the production API's 1 MiB create limit; each worker records
whether it fits. Observer timings are backend ASGI timings using a
benchmark-local presentation layout, not browser frame rates. The offline
provider cells measure neither external service latency nor billing.

`preflight.json` fixes the source revision and content digests, workload policy,
coverage, environment and budgets. `attempt.json` distinguishes a worker that
never entered measurement from one that started and was stopped; a heartbeat
records the last finalized boundary only. The manifest seals attempts and pair
comparisons by digest. Envelope generation checks these links and reports the
largest consecutively qualified tier per lane, or `null`. For publication,
retain the manifest, preflight, envelope and referenced sanitized attempt,
worker and pair documents. Keep temporary recording/research directories,
coverage databases and subprocess logs out of the published archive.

## Evidence and decision

**No population tier qualified.** The sealed baseline is at
`/tmp/opencode/v4-48-baseline/`. Its manifest SHA-256 is
`f5ede29442fa454c1d360316dc840d9bb9ac056cc25475c465305665035cb92c`.
Two independent envelope generations were byte-identical (SHA-256
`ff4d64cd84c888b9a69cd11ec983c069d681f1947f6250e79515487a4e25ac28`).

| Lane | First nonqualifying tier | Limiting evidence |
| --- | ---: | --- |
| `v3-core` | 128, tested incomplete | All six attempts, across seeds 23, 47 and 89, finalized one tick. That tick had 128 live and active owners. Separate reproductions on all three seeds confirmed a tick-1 `cognition_failure`: belief evidence extraction rejected a list above its candidate limit. No timed window, admitted entry, tick p95, or matched-window overhead ratio exists. |
| `v3-durable` | 128, unverified | SQL smoke matched core scientific output. Historical objective hashes matched, while exact observations diverged at checkpoints 32 and 64. Missing replay context failed closed with `stream_discontinuity`. |
| `v4-research` | 128, unverified | Capture on/off and reference/profiled scientific results matched. The reference and profiled attempts both exercised native coverage and authorized reads. Live/replay observations differed at 16, 17, 31, 32, 63 and 64. |

For the core 128-founder prefix, the reference first-tick readings were 7.067,
7.073 and 6.640 seconds by seed; they do not establish a steady-state threshold
breach. The 128-founder floor was 116. The 32-founder/64-tick smoke admitted
three owners per lane; measured-window minima were 2 live/active in both V3
lanes and 1 in research, against a floor of 29. Every capacity tier at 256
founders and above was skipped. The 512-founder reflection diagnostic
completed only one tick and made no provider calls.

The 32-founder reflection fake stopped with a native relationship
`idempotency_conflict` during owner finalization. The sealed baseline's
128- and 512-founder provider pairs had zero calls, so no runner-level provider
latency or parity qualified. The zero-call result is a configuration-boundary
drift, not a transport result: `simulation.runner` binds an LLM-assisted
selector only for `LIVE`/`RECORD`/`CACHE`/`REPLAY` (`_LLM_ASSISTED_POLICIES`),
so the planned `DETERMINISTIC_FAKE` lane constructs
`LLMReflectionSelector(None)` and takes its deterministic fallback. Switching
that policy would also switch memory reconstruction to the provider, changing
the scientific workload, so it stays out of this baseline.

A refined diagnostic (2026-11-28) leaves the sealed baseline unchanged while
making the transport evidence observable. The worker records
`runner_provider_unbound` from the declared `deterministic_fake` policy and
writes it with a benchmark-local probe that drives the injected transport
through the production `LLMReflectionSelector` and a fixed native-shaped
selection request in `RECORD`, then `REPLAY`. The probe requires a nonzero
identical call set, equal selected ids, zero replay misses, zero upstream
attempts and intact request identity. The 32-founder smoke produced one call
per side with equal outputs, one replay hit, zero misses and zero upstream
attempts for both provider lanes. The probe is diagnostic-only and never vetoes
or qualifies a capacity cell; external latency and billing remain unmeasured.
The same refinement classifies live/restart evidence with
`compare_population_replay`: objective mismatches are hard failures, while
observation divergences are recorded with boundary and surface names and
disqualify only the durable lane. The 32-founder SQL smoke matched every
objective receipt while observation digests diverged at 16, 17, 31, 32, 63 and
64 in research, and at 32 and 64 in the V3 durable lane. Strict transport hits,
corrupt/missing-record failures and zero replay upstream attempts passed in
focused tests. The first 512-trace
pgvector and V3 suite baseline diagnostics failed during harness setup. The
corrected 512-trace diagnostic is retained
separately at `/tmp/opencode/v4-48-diagnostic-followup/pgvector-result.json`
(SHA-256 `8df17bdda13678bf80d219da0e3cef8b348cdfae0028c949f25f1132ff5ab943`).
It verified the ordered scores; warm p95 was 11.2 ms in memory and 266.7 ms
in pgvector (32 calls per store). The corrected V3 mechanism smoke completed
30 cases; its suite document has SHA-256
`72971a08a1ee663ba67a029bc2bdd4a361ef831e37b50e6f1077dc8aed8ccb62`
and is retained at `/tmp/opencode/v4-48-diagnostic-followup/diagnostic-v3-suite/suite/suite.json`.
All four native attribution fixtures ran their declared horizons.

The reference host is Linux x86-64 (AMD Ryzen AI 7 H 350, Python 3.12.14). The SQL
probes used PostgreSQL 17.11, pgvector 0.8.6, Alembic `0017`, and a disposable
container with a 2 GiB memory limit. The host reported 30.6 GiB RAM, 16 allowed
logical CPUs, and no readable cgroup CPU/RAM limits. The baseline used coverage
7.16.1 with parent and per-attempt child coverage active. It was measured from
revision `ce226638469586a63c0b842bb04ea21c503a6fb5` with dirty source identity
`b769a8ac17b06b193b4afe407db79f2346bcb502b9f1d1dd5e9b99d936e2262f`.

| Cost center | Measured scope and denominator |
| --- | --- |
| Cognition | At 128, the three profiled prefixes spent 1.67–1.71 s across 129 prepare calls (12.9–13.3 ms/call, including one prepare on the failed attempt). Finalization took 2.18–2.21 s across 128 calls. The spans are inclusive. |
| Memory retrieval | The 32-founder core profile measured 870 recalls at 8.8 ms/call, including nested retrieval. Detached 128-trace cold retrieval took 2.5 ms in memory and 28.8 ms in pgvector; warm p95 was 3.2 and 28.5 ms over 32 calls per store, with matching ordered scores. |
| LLM | No qualifying runner-level calls. Transport correctness was tested separately. |
| Persistence | The durable profile issued 4,008 SQL statements across execution and verification. Per-call means: journal append 78.1 ms (64), pending append 6.6 ms and acknowledgment 7.8 ms (870 each). The two checkpoint-tick journal spans are inclusive. |
| Social graphs | At 128, each profiled prefix performed 3,840 revisions at 0.33–0.34 ms/call. At 32 in research, detached extraction of 4,915 revisions took 139 ms; exact graph build took 4.6 ms, nested within 12.3 ms for graph metrics. |
| Observer projection | Research smoke detached frame projection took 1.5 ms once. Real authorized state reads at boundaries 31 and 64 had 3.12 s reference warm p95 over 32 calls; that path includes durable restoration. |
| Analytics | Across 65 research inline calls, physical capture spent 1.17 s and cultural capture 83 ms. Terminal build/encode/publication took 8.7 ms in the reference. Summary and windows warm p95 were 3.6 and 2.4 ms respectively over 32 reads each. |

Retain the ordered execution path. The first follow-up is a correctness
experiment at the `memory.belief_formation` candidate boundary: use the
128-founder reproduction to measure candidate cardinality without
retaining content, and require unchanged admitted commands and owner evidence
before considering changes to that boundary. Do not truncate candidates to
obtain a longer run. In parallel scope, isolate the SQL observation mismatch
with a smaller admission/checkpoint reproduction. Measure prior-occurrence
and feature-context differences without changing the replay oracle. Defer
performance ranking until repeated full-window evidence exists; the current
core prefix and single-seed research reads identify narrower measurements,
not optimization targets.

For a future optimization, compare one change at a time under the same
fixture and environment. Require exact parity, at least 10% median improvement
on the targeted metric, and no other qualified monitored metric regressing by
more than 5% without an explicit decision.

The Task 8 delivery gate (`tests/architecture`, the V1 regression gate, the V2
scientific invariants, and the population contracts) passed 883 tests with one
skip; the earlier broader focused regression run passed 915 with one skip.
After the Task 4 refinement it passed 887 tests with one skip, with 38
population contract tests. After the verification follow-up it passed 893 tests
with one skip, with 44 population contract tests. `lint-imports` kept all 25
contracts and Ruff passed.
The added population contract cases cover objective mismatches versus
observation divergences, `runner_provider_unbound` versus a replay miss,
transport-probe hit/miss accounting, non-canonical boundary spellings,
unavailable replay surfaces, incomplete live-oracle evidence, profiling-wrapper
exactly-once and exception transparency, cognition-oracle counter identity
across modes, stale heartbeat and invalid worker records, process-group cleanup,
and a durable lane that stays `tested_incomplete` after a recorded divergence.
The refinement's SQL smoke is sealed at
`/tmp/opencode/v4-48-task4-smoke2/manifest.json` (SHA-256
`2bf956fd4f2a6f37b90cbce2ad74935f616e66e3cf996c376bce3f842999bdc8`);
it is a smoke, not tier evidence, and it does not rewrite the baseline. All six
research fixture sizes, including 2,048 founders, passed construction and codec
tests. Those tests make no claim about executing a full horizon. The scoped diff
contains only `tests/benchmarks`, `tests/unit/test_v4_population_scale.py`, and
documentation; `src/`, `alembic/`, and `clients/` are unchanged.

## See Also

- [Long-horizon scalability](long-horizon-scalability.md) — the separate tick-horizon envelope.
- [Civilization analytics](civilization-analytics.md) — finalized evidence and immutable research revisions.
- [V4 scale contract](v4-scale.md) — declarative partition and budget contracts.
