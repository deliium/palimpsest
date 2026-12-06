# Research reproducibility and audit

V4-66 adds a local, immutable research-audit sidecar for trusted V4
experiments. It records resolved launch inputs and native artifact identities
without changing world state, replay codecs, runner/result schemas, observer
semantics, or LLM selection.

## What is recorded

Each registered unit has:

- A **start** record with plan/fixture identity, installed package version,
  source revision/build digest/source state, exact runner/world config bytes and
  SHA-256, seed hierarchy, agent architecture/modes, provider/model/options,
  prompt identities or an explicit gap, recording policy, and intervention
  lineage.
- One immutable **attempt disposition** per native attempt, with outcome
  (`completed`, `failed`, `interrupted`), finality (`retryable`,
  `native_terminal`, `unresolved`), selected schemas, finalized anchor,
  coverage, model/prompt/recording evidence, and native artifact references.
- An optional **report** record binding a detached analysis/report to the
  native input and terminal digests, dataset identity, method/version, and
  report artifact.

Missing values are explicit, never defaults:

```text
present | not_applicable | unavailable
```

Closed reasons include `legacy`, `no_calls`, `no_capture`, `no_intervention`,
`no_analysis`, `interrupted`, `unrecorded`, and `origin_unknown`.

## Storage

The filesystem store uses canonical JSON, SHA-256 addresses, no-clobber writes,
a single generation pointer, and revision-pinned redacted indexes. Native
configs, results, receipt pages, datasets, and reports remain restricted
sidecar artifacts. The API serves only redacted summaries and published report
views; it never serves prompts, messages, recording keys, or raw configuration.

## Verification

```bash
uv run palimpsest-matrix research-audit inspect ROOT --run-id RUN_ID
uv run palimpsest-matrix research-audit verify ROOT --run-id RUN_ID
```

Exact identity selection:

```bash
uv run palimpsest-matrix research-audit verify ROOT \
  --workflow-kind experiment \
  --experiment-id infrastructure_networks@1 \
  --execution-id 'infrastructure_networks@1/treatment/s0/r0'
```

Verification reports four independent claims:

- `integrity`: `verified`, `incomplete`, or `invalid`
- `endpoint_verification`: `verified`, `unavailable`, `invalid`, or
  `not_applicable`
- `objective_replay`: `verified`, `unavailable`, or `invalid`
- `exact_reproduction`: `eligible`, `ineligible`, or `unproven`

An exact-reproduction claim requires complete executable inputs, observed call
coverage, a retained build/platform identity, and a deterministic-fake or
lossless required-replay launch. `live`, `record`, and `cache` runs may carry
auditable exchange evidence but are not exact-required launches. Missing
evidence returns an incomplete result; it does not make a valid byte seal
invalid.

## API reads

Configure:

```text
PALIMPSEST_RESEARCH_AUDIT_ROOT=/path/to/audit-root
PALIMPSEST_RESEARCH_REPORT_ROOT=/path/to/report-root
PALIMPSEST_RESEARCH_CURSOR_KEY=<at-least-32-bytes>
```

GET-only routes require `SUBJECTIVE_DEBUG`:

- `/v1/simulations/{run_id}/research/audit`
- `/v1/research/experiments`
- `/v1/research/experiments/{workflow_kind}/{experiment_id}/{execution_id}`
- `/v1/simulations/{run_id}/research/reports/{family}`

Supported report families are `resilience`, `collapse-recovery`,
`institution-networks`, `ideology-like`, and `religion-like`.

## Limits

- A revision string or commit hash declares provenance; it is not by itself a
  build attestation.
- A verified report proves the retained inputs and bytes, not the scientific
  truth of every scalar.
- Legacy artifacts are decoded with their original schema and report missing
  audit fields explicitly.
- Browser/Godot qualification lanes remain separate from CLI verification.
