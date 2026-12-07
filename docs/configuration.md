# Configuration

[← Previous Page](physical-simulation.md) · [Back to README](../README.md) · [Next Page →](development.md)

All application settings use the **`PALIMPSEST_`** prefix only. Environment variables override a project-root `.env` file (the directory that contains `pyproject.toml`). Missing `.env` is allowed. Importing packages does not read required secrets or connect to PostgreSQL.

## Settings

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_ENVIRONMENT` | `local` (console logs), `test`, or `production` (JSON logs) |
| `PALIMPSEST_LOG_LEVEL` | Only application log-level setting: `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `PALIMPSEST_API_HOST` / `PALIMPSEST_API_PORT` | Bind metadata for operators; Uvicorn in Docker listens on `0.0.0.0:8080` |
| `PALIMPSEST_DATABASE_URL` | Async SQLAlchemy URL, **`postgresql+asyncpg://` only**. Required at runtime startup, not at import |
| `PALIMPSEST_TEST_DATABASE_URL` | Disposable integration-test URL; database **name** must contain `palimpsest_test` and must not be `postgres` / `template0` / `template1` |
| `PALIMPSEST_POOL_SIZE` / `PALIMPSEST_MAX_OVERFLOW` / `PALIMPSEST_POOL_TIMEOUT_SECONDS` | Async pool bounds (`pool_pre_ping` is always on) |
| `PALIMPSEST_DEFAULT_RUN_SEED` | Optional composition default. Always copied into `SimulationRunConfig`; never an implicit global RNG |
| `PALIMPSEST_LLM_*` | Disabled-by-default provider settings. See [LLM providers](llm-providers.md) |
| `PALIMPSEST_API_*` | Research API bind, capability credentials, stream queue/heartbeat/poll, debug gate. See [Research API](research-api.md) |

Booleans are rejected as integer settings. Invalid environments, pool bounds, seeds, and non-asyncpg URLs fail validation. Credentials are `SecretStr` and are stripped from `repr`, validation errors, and logs. LLM base URLs and API keys never appear in `SettingsError`, `repr`, or `bootstrap_fields()` (only `has_llm_base_url` / `has_llm_api_key` and enum/count diagnostics).

Alembic loads its URL from validated settings (never from `alembic.ini`). If both `PALIMPSEST_DATABASE_URL` and `PALIMPSEST_TEST_DATABASE_URL` are set and disagree, migration settings fail closed. Integration fixtures bind Alembic to the validated disposable test DSN so a conflicting runtime URL cannot divert the upgrade.

Copy `.env.example` to `.env` for local overrides. Do not commit `.env`.

## Logging

`configure_logging` is idempotent: one owned handler named `palimpsest`, UTC timestamps, exception rendering, isolated context variables. Unrelated handlers are preserved. `uvicorn.access` is set to WARNING so access lines do not duplicate application request records.

| Event | Level | Logger |
| --- | --- | --- |
| `logging_configured` | DEBUG | `infrastructure.logging` |
| `settings_loaded` | DEBUG | `infrastructure.settings` |
| `engine_created`, `session_opened`, `session_closed`, `readiness_check_started`, `engine_disposing`, `engine_disposed` | DEBUG | `infrastructure.database` |
| `request_started`, `request_completed` | DEBUG | `api.request` — `method`, `status`, `duration_ms`, `request_id` only (route templates logged by handlers; never raw paths/query strings) |
| `run_configured` | DEBUG | `simulation.run` — `run_id`, `derivation_version`, `scope` (never seed) |
| `logging_ready` | INFO | `infrastructure.logging` |
| `app_started`, `app_stopping`, `app_stopped` | INFO | `infrastructure.lifecycle` |
| `database_ready` | INFO | `infrastructure.database` |
| `migration_started`, `migration_completed` | INFO | `infrastructure.migrations` — `revision`, `mode` |
| `malformed_request_id` | WARNING | `api.request` — reason only, never the raw inbound value |
| `readiness_check_failed` | WARNING | `infrastructure.database` |
| `replay_mismatch` | WARNING | `simulation.run` |
| `setup_failed` | ERROR | `infrastructure` |
| `transaction_failed` | ERROR | `infrastructure.database` |
| `unhandled_failure` | ERROR | `api.request` |
| `invalid_setup` | ERROR | `simulation.run` |

### Correlation and provenance

- `X-Request-ID`: inbound value must match `[A-Za-z0-9._-]{1,128}`; otherwise an operational hex id is generated. Echoed on success and error. Cleared after every request. **Not** a simulation id.
- Run logs may include `run_id`, `derivation_version`, `stream_scope` (purpose labels only). **Never log seeds** or draw values.
- Never log: bodies, `Authorization`, arbitrary query strings, wholesale settings, DSNs, credentials, prompts, raw LLM responses, memories, beliefs, communication content, embeddings, SQL parameters, vector values, **seeds**, or random draws.

`PALIMPSEST_TEST_DEBUG` may print concise test-harness DEBUG lines. Tests must not configure application logging during collection.

## Seeds, IDs, and clocks

- `SimulationRunConfig.seed` is required and non-negative (not a bool). Derivation-v2 runs also carry `PhysicalRules` (fingerprint participates in digests).
- Named streams: `create_named_stream(config, StreamScope(namespace, names))` via SHA-256. Distinct name tuples do not alias. Process-global `random` is untouched.
- Purpose labels for physical draws include `search_success`, `attack_hit`, `attack_damage`, `flee_success`, `flee_destination`, and `weather`.
- `derive_run_id` / `derive_scoped_id` / `derive_system_cause_id` use the same digest scheme.
- `LogicalClock` uses explicit `Tick` values. Domain contracts do not default to wall-clock or UUID factories.
- Exact LLM replay needs recorded responses or stubs (`LLM_REPLAY_REQUIREMENT = recorded_or_stub`). Satisfied by `deterministic_fake` or a `replay` recording store — see [LLM providers](llm-providers.md).

## Optional regions and migration (`runner-config-v44`)

Enable `v3_capability_flags.multi_polity_migration` together with the exact
`regions_migration` sibling. Both are required on v44. An object with the flag
off, a flag without the object, or the object on an older schema rejects. With
the channel absent, ordinary configurations still write v4 unless another
active feature selects a higher version.

| Required key | Shape and constraint |
| --- | --- |
| `regions` | Nonempty list of `{region_id, label}`; nonempty strings, unique IDs |
| `location_regions` | List of `{location_id, region_id}`; one membership per existing location; partial assignment allowed |
| `routes` | List of `{endpoint_a, endpoint_b, duration_ticks, fatigue_cost}`; existing undirected adjacent edges, no reverse duplicates |
| `max_arrival_wait_ticks` | Exact integer ≥ 0 |
| `residence_min_ticks` | Exact integer ≥ 1; analytical dwell threshold |
| `destination_memory_limit` | Exact integer ≥ 1; cap on the remaining recall budget |
| `destination_hop_limit` | Exact integer ≥ 1; bounded subjective route search |
| `cognition_mode` | `disabled` or `deterministic`; physics does not require cognitive bias |

Route duration is an exact integer ≥ 1; fatigue is finite and nonnegative.
Booleans do not count as integers. Memberships and routes may be empty. All
nested shapes reject unknown fields and null values; the wire supplies every
key explicitly. Encoding sorts regions/memberships by ID and edges by their
canonical endpoint pair. Absent optional sibling channels are omitted. Public
goods still require collective projects when composed with migration.

This executable example obtains a complete configuration with valid topology
and checks it through the real codec:

```python
from experiments.regional_migration_scenario import regional_migration_scenario
from simulation.runner_serialization import decode_runner_config, encode_runner_config

definition = regional_migration_scenario(seed=11, max_ticks=8)
config = definition.conditions[2].runner_config  # production-cognition arm
assert config.schema_version == "runner-config-v44"
assert decode_runner_config(encode_runner_config(config)) == config
```

Enabled objective writes use replay schema 21 / codec `v19`; otherwise the
existing highest-active-channel selector applies. No new database migration,
environment variable, command, or HTTP prefix is introduced. For movement
semantics see [Physical simulation](physical-simulation.md#discrete-regional-journeys).

Regional DEBUG logs contain IDs, counts, versions, and safe admission/recall
reason codes. Committed travel logs identify start/arrival/end only after commit;
prepared candidates are not reported as committed. `PALIMPSEST_LOG_LEVEL`
controls application verbosity. Never log destination beliefs, testimony,
observations, seeds, or whole configurations.

## See also

- [Architecture](architecture.md)
- [LLM providers](llm-providers.md)
- [Physical simulation](physical-simulation.md)
- [Development](development.md)


## Optional cultural contact (`runner-config-v45`)

`cultural_contact` is a required sibling only on `runner-config-v45` and has the
exact shape `{"mode": "disabled" | "deterministic"}`. It requires
`regions_migration` and an enabled `multi_polity_migration` flag; contact on
pre-v45, v45 without contact, v45 without regions, and contact without the
migration flag reject with stable safe reason codes. Absent contact keeps the
prior highest-active schema. `mode=disabled` is accepted but emits no contact
behaviour. Contact-active runs use the `(replay-v22, codec v20)` write pair;
contact-off regional runs stay on `(replay-v21, codec v19)`.

## Optional bounded symbolic language (`runner-config-v46`)

`symbolic_language_mode` is a per-agent cognition mode with values `disabled`
and `deterministic` (default `disabled`). It is not a `V2CapabilityFlags` or
`V3CapabilityFlags` slot and adds no new root sibling. A deterministic symbolic
mode requires the same agent's `semantic_naming_mode=deterministic`; symbolic
mode on any schema below v46 rejects with `symbolic_language_requires_v46`, and
symbolic mode without naming rejects with
`symbolic_language_requires_semantic_naming`. Bounded sense history is an
additive part of these modes: it adds no capability flag, no runner-config key,
and no configurable cap. Each binding or composition retains at most 16 sense
records, and disabled modes create none. `runner-config-v46` is emitted
only when at least one agent is deterministic, and it requires at least one such
agent (`v46_requires_symbolic_language`).

v46 reuses the active family root: with contact absent it carries the v44
regions root; with contact present it carries the exact v45 root including
`cultural_contact`. It never implies contact, regions, public goods, or cultural
memory by itself. Disabled mode keeps the prior highest-active schema and the
default write remains `runner-config-v4`. Replay stays `replay-v22`, the
persistence codec stays `v20`, and `communication.v1` is unchanged.


## Translation mode

`translation_mode` defaults to `disabled`. `deterministic` requires
`runner-config-v47` and deterministic `semantic_naming_mode`; it is a per-agent
cognition treatment, not a capability flag. `runner-config-v47` adds only the
per-agent mode, reuses the active v44/v45/v46 family roots, and never implies
contact, regions, public goods, collective projects, or symbolic language.
Symbolic-only runs remain on `runner-config-v46`; the default write remains
`runner-config-v4`. All weights, thresholds, caps, and channel deltas are locked
in `translation.v1` and are not serialized in runner JSON.

## Optional generational narratives (`runner-config-v48`)

`generational_narratives` is an optional run-level sibling that alone selects
`runner-config-v48`. It requires all of:

- exact `cultural_feature_provenance`;
- exact `population_lifecycle`;
- `V3CapabilityFlags.generational_population`;
- at least one deterministic `cultural_narrative_mode`.

```yaml
generational_narratives:
  generational_narratives_mode: deterministic
  source_loss_policy: observed_evidence_only
  theme_policy: observed_kind_and_lineage
  max_witnesses: 8
  max_records: 8
  max_transitions: 16
  max_declared_chain: 8
```

`disabled` is rejected; omit the object for off. `durable_records`,
`knowledge_repositories`, `historical_memory_layers`, and regional siblings are
accepted when independently valid but are never implied. A run with lifecycle
and cultural narratives but without this object stays on its prior highest
schema and keeps the `cultural-narratives.v1` policy. Default writes stay `v4`.


## Optional institution concepts (`runner-config-v49`)

`runner-config-v49` is emitted only when some agent's
`institution_concept_mode` is `deterministic`, and it requires at least one such
agent. It adds no root sibling and no write-pair: the per-agent mode reuses the
active lower family roots. `disabled` allocates no ledger, keeps every run
byte-identical, and the default write remains `runner-config-v4`.

`institution_concepts` is owner-scoped, opt-in, and not a capability flag. It
requires no semantic naming mode. Concepts carry only six closed pattern-strength
channels and opaque evidence; there is no world dictionary and no institution
type.

## Optional office succession (`runner-config-v50`)

`runner-config-v50` adds only the per-agent `office_succession_mode`
(`disabled` default, `deterministic` opt-in) and the explicit
`species_default_offices_v1` initialization profile. V50 is required when any
owner enables offices and is rejected when no owner does. Institution mode may
be enabled or disabled on v50. V49 keeps its exact keyset; adding
`office_succession_mode` to v49 rejects. Default runner writes remain
`runner-config-v4`, and replay/codec/migration pins are unchanged. Existing
species profiles stay office-disabled; the office profile is v50-only and
starts with empty office content.

## Optional collective decisions (`runner-config-v51`)

`runner-config-v51` adds only the per-agent `collective_decision_mode`
(`disabled` default, `deterministic` opt-in) to the exact v50 cognition keyset.
V51 is required when any owner enables collective decisions and is rejected when
no owner does. Offices, institutions, narratives, regions, and lifecycle modes
remain composable on v51, and decisions work without offices or institutions.
V50 rejects the `collective_decision_mode` key and a non-disabled mode. Default
runner writes remain `runner-config-v4`; replay stays
`EVENT_SCHEMA_REPLAY_V22`, codec `v20`, and Alembic `0018`. There is no new
capability flag and no new newborn profile; existing initialization profiles
stay decision-disabled.

## Conflict mediation (`runner-config-v52`)

`mediation_mode` is per-agent and defaults to `disabled`. When at least one
agent sets `deterministic`, the runner emits `runner-config-v52` with the exact
v51 cognition keyset plus `mediation_mode`. Historical schemas reject the key
and any non-disabled mode. Disabled compositions keep their prior writer,
fingerprints, bytes, RNG use, and command stream. Mediation requires no
capability flag or unrelated root specification. `mediation.v1` is locked in
code and is not serialized as runner JSON.

Mediation state is owner-scoped: each enabled owner carries one immutable
`MediationLedger`. Runtime checkpoints and forks preserve it, but there is no
durable SQL restart and a disabled owner rejects non-`None` mediation state.


## Institutional memory (runner-config-v53)

`institutional_memory_mode` is per-agent and defaults to `disabled`.
`runner-config-v53` adds only that key to the exact v52 cognition keyset and is
required when any owner enables `deterministic`. Each enabled owner must also
enable its own `office_succession_mode` or `institution_concept_mode`. v53
accepts mediation as an optional composition, while v52 still requires it.
Historical schemas reject the key and a non-disabled mode.

The explicit `species_default_institutional_memory_v1` initialization profile
is accepted on v53 and v54 and starts with empty institutional content. Older
schemas reject it with `institutional_memory_profile_requires_v53`. Modes are
abilities to interpret or transmit public input, not access grants or inherited
knowledge. Default runner writes remain `runner-config-v4`.


## Institutional decay (runner-config-v54)

`institutional_decay_mode` is per-agent and defaults to `disabled`.
`runner-config-v54` adds only that key to the exact v53 cognition keyset and is
selected only when at least one owner enables it. Every enabled owner must also
enable its own deterministic `institution_concept_mode`; office succession and
institutional memory are optional. Older schemas reject the new key with
`institutional_decay_requires_v54`; v54 with no enabled owner fails with
`v54_requires_institutional_decay`; a decay owner without local concepts fails
with `institutional_decay_requires_local_concepts`.

Supported: decay + concepts; decay + concepts + offices; decay + concepts +
memory; all three, with optional existing siblings. Default write remains
`runner-config-v4`; memory mode accepts v53/v54; the institutional-memory
learner profile remains accepted on both and stays decay-disabled.


## Generational runs (`runner-config-v55`)

`runner-config-v55` is selected only by an exact `generational_run` sibling on
an otherwise valid lower-family root. It requires an exact
`population_lifecycle`, the owned `V3CapabilityFlags.generational_population`
flag, explicit `new_agent_initialization`, a finite `stop_policy.max_ticks`, and
`stop_policy.stop_on_all_agents_terminal=false`. The v54 cognition keyset is
preserved, and every institutional mode may remain `disabled`; v55 does not
require institutional decay.

`generational_run` carries only the optional generation horizon, extinction
policy, inclusive population threshold, ordered trusted criteria and cadence,
optional historical checkpoint cadence, and generation-change sampling flag.
The demographic policy remains the existing `generational_interval_entry` (or
`fixed_interval_entry`/`disabled`) schedule inside `population_lifecycle`.
There is no biology, mating, parent assignment, or community installation.

Generational results use `runner-result-v3`; the legacy default remains v2.
Older runner schemas reject v55-only keys, and v55 rejects missing required
siblings. Default write remains `runner-config-v4`, and the existing
replay/codec write pairs remain channel-selected. See
[Generational runner](generational-runner.md).

Experiment BM comparisons reuse `runner-config-v55` and `runner-result-v3`; they
do not add a runner schema. V4-01 separately accepts `runner-config-v56` for
explicit scaffolding identity only: it is the active v55 family keyset plus one
closed `v4_capability_flags` sibling. The accepted set has twelve owned V4 flags
that may construct on the accepted v56 seam: `organizations`
(V4-03/V4-04/V4-05), `formal_rules` (V4-06), `legal_disputes` (V4-07),
`diplomacy` (V4-10/V4-11), `organized_conflict` (V4-12, requiring
`diplomacy`), `infrastructure_networks` (V4-16), `supply_chains` (V4-19),
`markets_credit` (V4-20/V4-21), `science` (V4-27, requiring
`predictive_world_model` and `bounded_experimentation`), `epidemics`
(V4-34, requiring `infrastructure_networks`, `collective_projects`, and the
exact `runner-config-v58` `disease_mechanics` sibling),
`ecological_feedback` (V4-36, requiring `supply_chains`,
`environmental_dynamics`, and the exact `runner-config-v60`
`ecological_resources` sibling; deepened by V4-37 on `runner-config-v61`
with the exact `overexploitation` sibling and by V4-38 on
`runner-config-v62` with exact `commons_governance` while keeping the same owned
flag), and `disasters` (V4-39, requiring ecology plus
`environmental_dynamics` on exact `runner-config-v63` with the
`disasters` sibling).

## Organized conflict (`runner-config-v56`)

V4-12 owns `organized_conflict` on the same v56 seam and requires
`v4_capability_flags.diplomacy`. It adds no runner root field or per-agent key;
the run-level `CognitionOrganizedConflictMode` is derived from the flag.
`PALIMPSEST_ORGANIZED_CONFLICT_ROOT` and
`PALIMPSEST_ORGANIZED_CONFLICT_CURSOR_KEY` configure the read-only publication
store and cursors. The CLI producer accepts `--organized-conflict-root`,
`--organized-conflict-max-publications` (default 16, range 1..1024), and
`--organized-conflict-max-bytes` (default 8 MiB, range 1..268435456). The
Research UI conflict panel is read-only and derives no authority or score.

Formal rules add no runner schema, root field, or per-agent runner key:
`formal_rule_mode` is internal cognition configuration and is derived from
`v4_capability_flags.formal_rules`. Publication and reads are composition
settings, not runner capabilities:

- `--formal-rule-root` (default off), `--formal-rule-max-publications` (default
  16), and `--formal-rule-max-bytes` (default 8 MiB) control the opt-in
  research CLI producer.
- `PALIMPSEST_FORMAL_RULE_ROOT` and `PALIMPSEST_FORMAL_RULE_CURSOR_KEY` configure
  the six read-only API routes. The cursor key must be at least 32 UTF-8 bytes.
- An unset root yields `503 formal_rule_disabled` and a CLI receipt of
  `disabled`.

## Dispute resolution (`runner-config-v56`)

`legal_disputes` is the third owned V4 flag alongside `organizations` and
`formal_rules`. It is enabled only through `v4_capability_flags` on the accepted
`runner-config-v56` keyset and adds no `runner-config-v57`, root field, or
per-agent runner key. `legal_disputes` may run with or without `formal_rules`;
without the formal-rule flag every rule reference stays `orphaned`.

Dispute publication and reads are composition settings, not runner capabilities:

- `--dispute-root` (default off), `--dispute-max-publications` (default 16), and
  `--dispute-max-bytes` (default 8 MiB) control the opt-in research CLI producer.
- `PALIMPSEST_DISPUTE_ROOT` and `PALIMPSEST_DISPUTE_CURSOR_KEY` configure the six
  read-only API routes. `dispute_cursor_key` must be at least 32 UTF-8 bytes.
- An unset root yields `503 dispute_disabled` and a CLI receipt of `disabled`.

## Evidence and testimony (`runner-config-v56`)

V4-08 deepens `legal_disputes` with an owner-scoped evidence ledger. It adds no
capability flag, `runner-config-v57`, root field, or per-agent runner key; the
ledger is active exactly when `legal_disputes` is enabled on the accepted
`runner-config-v56` keyset. Evidence publication and reads are composition
settings, not runner capabilities:

- `--evidence-root` (default off), `--evidence-max-publications` (1–1024,
  default 16), and `--evidence-max-bytes` (1–268435456, default 8 MiB) control
  the opt-in research CLI producer.
- `PALIMPSEST_EVIDENCE_ROOT` and `PALIMPSEST_EVIDENCE_CURSOR_KEY` configure the
  six read-only API routes. The cursor key must be at least 32 UTF-8 bytes.
- An unset root yields `503 evidence_testimony_disabled` and a CLI receipt of
  `disabled`. Publication is post-completion and never changes the scientific
  result.

Operations deepen `organizations`; formal rules own `formal_rules`; structured
disputes own `legal_disputes`. There is no `runner-config-v57`, no
`organization_operations_mode`, and no new root field. Absent evidence yields an
empty operation, formal-rule, or dispute ledger. Generational
siblings remain mandatory only when a generational run is present. Default
writes remain `runner-config-v4`, the latest feature runner remains
`runner-config-v55`, and no behavior or migration is added. See
[V4 versioning](v4-versioning.md). The closed axes
(`lifespan`, `learning_model`, `teaching_frequency`, `record_availability`,
`memory_architecture`, `innovation_rate`, `migration`, `resource_scarcity`,
`population_size`, `institution_support`, `cognitive_architecture`) are
experiment presets over existing fields. Comparability requires a passthrough
lifespan distribution and deterministic `none` initialization; capacity and
entry rate may differ only for the `population_size` axis.

## Path-dependence research artifacts

`historical_contingency@1` is composition-only research surface. It adds sibling artifact schemas and no runner-config field, capability flag, or migration. See [Historical contingency](historical-contingency.md).

## Lineage explorer

- `PALIMPSEST_LINEAGE_ROOT`: reader-only root for captured lineage artifacts. Absent disables the service; it never starts capture.
- `PALIMPSEST_LINEAGE_CURSOR_KEY`: optional signing key of at least 32 UTF-8 bytes for restart-stable lineage cursors.
- `palimpsest-matrix generational --lineage-root ... --lineage-cadence ... --lineage-max-publications ... --lineage-max-bytes ...`: trusted capture composition. Non-root flags require the root. See `docs/lineage-explorer.md`.

## Macro-society analytical identity

- `PALIMPSEST_MACRO_SOCIETY_ROOT`: reader-only root for published
  `macro-society-snapshot-v1` artifacts. Absent disables the four GET routes with
  `503 macro_society_disabled`; it never starts capture or analysis.
- `PALIMPSEST_MACRO_SOCIETY_CURSOR_KEY`: optional signing key of at least 32
  UTF-8 bytes for restart-stable macro-society cursors. When absent, a
  per-process key is used and cursors do not survive a restart.
- `palimpsest-matrix generational --macro-society-root ... --macro-society-max-publications ... --macro-society-max-bytes ...`:
  opt-in completed-run publication. The harvest is derived only from committed
  objective events (communication, interaction, exchange, migration); the other
  five lanes stay absent rather than inferred. See
  `docs/macro-societies.md`.

## Civilization analytics

- `PALIMPSEST_CIVILIZATION_ANALYTICS_ROOT`: reader-only root for immutable
  `civilization-analytics-snapshot-v1` revisions. Absent disables the six GET
  routes with `503 civilization_analytics_disabled`; it never starts capture,
  analysis, or publication.
- `PALIMPSEST_CIVILIZATION_ANALYTICS_CURSOR_KEY`: optional `SecretStr` of at
  least 32 UTF-8 bytes. A reader and cursor signer are attached only when both
  settings are present; there is no implicit key or live fallback.
- Publication is an explicit Python call through
  `publish_civilization_analytics(completed_capture, publisher)`; there is no
  CLI producer or API publication route. See
  [Civilization analytics](civilization-analytics.md).

## Civilization overlay reader

Optional V3 civilization overlays are read from a finished-run publication. The
API has no capture switch: it only reads a configured root.

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_CIVILIZATION_ROOT` | Reader-only root for `civilization-snapshot-v1`/`civilization-catalogue-v1` artifacts. Absent leaves the civilization service unavailable; objective observer routes remain unchanged. |
| `PALIMPSEST_CIVILIZATION_CURSOR_KEY` | Persistent signing key of at least 32 UTF-8 bytes for restart-stable purpose-specific cursors. Required when the root is configured. |
| `PALIMPSEST_API_INSPECTION_CREDENTIAL` | Objective map access. Unchanged existing capability. |
| `PALIMPSEST_API_DEBUG_ENABLED` / `PALIMPSEST_API_DEBUG_CREDENTIAL` | Required for analytical and selected-owner subjective overlays. Existing debug permissions are unchanged. |

The trusted producer is `palimpsest-matrix run|resume|generational` with
`--civilization-overlays-root` and optional
`--civilization-cadence` (default 1), `--civilization-max-boundaries`
(10,000), `--civilization-max-rows` (1,000,000), and
`--civilization-max-bytes` (268,435,456). Capture is default off; publication
happens after successful scientific completion and never reruns a completed
run. Browser-targeted capture requires a durable run in the API's configured
database.

Optional same-database Web deployment:

```bash
PALIMPSEST_CIVILIZATION_HOST_ROOT=<host-root> \
PALIMPSEST_CIVILIZATION_CURSOR_KEY=<32+-byte-secret> \
PALIMPSEST_API_INSPECTION_CREDENTIAL=<inspection-secret> \
PALIMPSEST_API_DEBUG_ENABLED=true \
PALIMPSEST_API_DEBUG_CREDENTIAL=<debug-secret> \
docker compose -f compose.yaml -f compose.civilization.yaml up -d --wait
```

The API mounts the host root read-only (UID 1001); the producer writes it
separately. Plain `./run.sh` and `compose.yaml` remain the root-off zero-install
baseline. See [Godot civilization overlays](godot-civilization-overlays.md) for
selectors, availability semantics, and the verification handoff.

## Delegation-representation publication

Representation activates only through `v4_capability_flags.organizations` on
`runner-config-v56`; there is no per-agent runner key. The inspection root and
cursor key are:

- `PALIMPSEST_REPRESENTATION_ROOT` — filesystem root for
  `delegation-representation-store-v1`; unset disables API reads.
- `PALIMPSEST_REPRESENTATION_CURSOR_KEY` — at least 32 UTF-8 bytes; unset
  disables cursor-backed reads.

The opt-in generational CLI adds `--representation-root`,
`--representation-max-publications` (1–1024, default 16), and
`--representation-max-bytes` (1–268435456, default 8 MiB). Publication runs after
successful scientific completion and records `disabled`, `unavailable`, `ready`,
`published`, or `failed` with a safe reason. A publication failure never changes
the runner result, metrics, or stop reason.

## Diplomacy settings

V4-10 requires `runner-config-v56` with `v4_capability_flags.diplomacy = true`.
Read-only publication is opt-in:

- `PALIMPSEST_DIPLOMACY_ROOT` / `--diplomacy-root` enables the filesystem read
  model (default unset; 503 `diplomacy_disabled`).
- `PALIMPSEST_DIPLOMACY_CURSOR_KEY` / `--diplomacy-*` cursor key must be at least
  32 UTF-8 bytes when set.
- `--diplomacy-max-publications` defaults to 16 (1..1024).
- `--diplomacy-max-bytes` defaults to 8 MiB (1..268435456).

## Border publication (V4-13)

`PALIMPSEST_BORDERS_ROOT` and `PALIMPSEST_BORDERS_CURSOR_KEY` are optional. The
cursor key must be at least 32 UTF-8 bytes. Publication is opt-in and
post-completion; snapshots are written atomically under `borders-store-v1` with
per-run publication and byte quotas. A missing root yields a `disabled` receipt,
and storage failure changes only the receipt, never the scientific result.

## Migration-displacement publication (V4-14)

`PALIMPSEST_MIGRATION_DISPLACEMENT_ROOT` and
`PALIMPSEST_MIGRATION_DISPLACEMENT_CURSOR_KEY` are optional. The cursor key must
be at least 32 UTF-8 bytes. Publication is opt-in and post-completion; snapshots
are written atomically under `migration-displacement-store-v1` with per-run
publication and byte quotas. A missing root yields a `disabled` receipt, and
storage failure changes only the receipt, never the scientific result.
Migration-displacement cognition activates only when `organizations`,
`multi_polity_migration`, and deterministic `regions_migration` cognition are
all enabled on `runner-config-v56`; see
[migration and displacement](migration-displacement.md).

## Inter-society relations publication (V4-15)

`PALIMPSEST_INTER_SOCIETY_RELATIONS_ROOT` and
`PALIMPSEST_INTER_SOCIETY_RELATIONS_CURSOR_KEY` form a dual gate: both must be
set, and the cursor key must be at least 32 UTF-8 bytes, before the API attaches
the reader. Otherwise routes return `503 inter_society_relations_disabled`.
Publication is opt-in and post-completion; snapshots are written atomically
under `inter-society-relations-store-v1` with per-run publication and byte
quotas. CLI opt-in uses `--inter-society-relations-root` plus
`--inter-society-relations-max-publications` / `--inter-society-relations-max-bytes`.
A missing root yields a `disabled` receipt, and storage failure changes only the
receipt, never the scientific result. See
[inter-society relations](inter-society-relations.md).

## Infrastructure networks publication (V4-16)

`PALIMPSEST_INFRASTRUCTURE_NETWORKS_ROOT` and
`PALIMPSEST_INFRASTRUCTURE_NETWORKS_CURSOR_KEY` form a dual gate: both must be
set, and the cursor key must be at least 32 UTF-8 bytes, before the API attaches
the reader. Otherwise routes return `503 infrastructure_networks_disabled`.
Publication is opt-in and post-completion under
`infrastructure-networks-store-v1`. CLI opt-in uses
`--infrastructure-networks-root` plus
`--infrastructure-networks-max-publications` /
`--infrastructure-networks-max-bytes`. Storage failure changes only the
receipt, never the scientific result. See
[infrastructure networks](infrastructure-networks.md).

## Travel network (V4-17)

The travel-network channel is not a new flag or runner schema. It activates only
when `v4_capability_flags.infrastructure_networks` is on and a
`regions_migration` spec is present. There is no `runner-config-v57`.
Infrastructure-only runs keep replay-v23 / codec v21; active travel-network runs
use replay-v27 / codec v25.

## Trade networks publication (V4-18)

`PALIMPSEST_TRADE_NETWORKS_ROOT` and
`PALIMPSEST_TRADE_NETWORKS_CURSOR_KEY` form a dual gate: both must be set, and
the cursor key must be at least 32 UTF-8 bytes, before the API attaches the
reader. Otherwise routes return `503 trade_networks_disabled`. Publication is
opt-in and post-completion under `trade-networks-store-v1`. The seven GET-only
routes are read-only and bind the optional `window_index` filter into each
cursor fingerprint. Analysis itself needs no setting. See
[trade networks](trade-networks.md).

## Supply chains publication (V4-19)

`PALIMPSEST_SUPPLY_CHAINS_ROOT` and
`PALIMPSEST_SUPPLY_CHAINS_CURSOR_KEY` form a dual gate: both must be set, and
the cursor key must be at least 32 UTF-8 bytes, before the API attaches the
reader. Otherwise routes return `503 supply_chains_disabled`. Publication is
opt-in and post-completion under `supply-chains-store-v1`. The seven GET-only
routes are read-only and bind the optional `window_index` filter into each
cursor fingerprint. `supply_chains` itself activates no write pair:
infrastructure-channel runs keep 23/`v21` and travel-channel runs keep
27/`v25`. See [supply chains](supply-chains.md).

### Market-like institutions (V4-20)

`PALIMPSEST_MARKET_INSTITUTIONS_ROOT` and
`PALIMPSEST_MARKET_INSTITUTIONS_CURSOR_KEY` (at least 32 UTF-8 bytes) are both
required for the seven GET-only market-institution routes. Either setting missing
yields `market_institutions_disabled`. No default deployment file sets them.

### Emergent prices (V4-21)

Price cognition activates only when `v4_capability_flags.markets_credit` is
enabled **and** the V3-18 `subjective_valuation` spec is present. The V3-19
`resource_exchange_profile` spec supplies observed-medium evidence but is not a
standalone activation gate.

`PALIMPSEST_EMERGENT_PRICES_ROOT` and
`PALIMPSEST_EMERGENT_PRICES_CURSOR_KEY` (at least 32 UTF-8 bytes) are both
required for the seven GET-only price routes. Either setting missing yields
`emergent_prices_disabled`. No runner root field, per-agent key,
`runner-config-v57`, command, event, migration, or default deployment file is
added. Off-gate experiment `emergent_prices@1` composes `markets_credit`,
`subjective_valuation`, and `resource_exchange_profile`; it is never on the V1
A–E gate. See [emergent prices](emergent-prices.md).

### Credit relationships (V4-22)

Credit cognition activates only when `v4_capability_flags.markets_credit` is
enabled **and** the V3-17 `structured_commitments` spec is present. V4-21 price
expectations are optional; when absent, credit still uses trust and history.

`PALIMPSEST_CREDIT_RELATIONSHIPS_ROOT` and
`PALIMPSEST_CREDIT_RELATIONSHIPS_CURSOR_KEY` (at least 32 UTF-8 bytes) are both
required for the seven GET-only credit routes. Either setting missing yields
`credit_relationships_disabled`. No runner root field, per-agent key,
`runner-config-v57`, command, event, migration, or default deployment file is
added. Off-gate experiment `credit_relationships@1` composes `markets_credit`,
`structured_commitments`, and `subjective_valuation`; it is never on the V1 A–E
gate. See [credit relationships](credit-relationships.md).

Current catalog: 275 metric families; 45 commands; 73 observer semantic types; Alembic `0018`.

## V4-23 accounting ledgers

Accounting cognition requires the owned `organizations` flag plus the V3-11
`durable_records` spec; the durable channel keeps its existing cultural and
provenance prerequisites. No runner key or schema is added. Publication and
reads are dual-gated by `PALIMPSEST_ACCOUNTING_LEDGERS_ROOT` and
`PALIMPSEST_ACCOUNTING_LEDGERS_CURSOR_KEY` (at least 32 UTF-8 bytes); either
missing means `accounting_ledgers_disabled`. See
[Accounting ledgers](accounting-ledgers.md).

## V4-24 economic inequality

V4-24 appends eight economic-inequality families (220 -> 228) and adds seven
GET-only dual-gated `/v1/simulations/{run_id}/economic-inequality` routes plus a
read-only Research UI panel. The analysis needs committed events and at least
one economic channel; reads are dual-gated by
`PALIMPSEST_ECONOMIC_INEQUALITY_ROOT` and
`PALIMPSEST_ECONOMIC_INEQUALITY_CURSOR_KEY` (at least 32 UTF-8 bytes), and
either missing means `economic_inequality_disabled`. No runner key or schema is
added. See [Economic inequality](economic-inequality.md).

V4-25 adds no runner schema: `runner-config-v56` remains the accepted V4 seam. Two composition settings gate reads: `PALIMPSEST_SOCIAL_MOBILITY_ROOT` and `PALIMPSEST_SOCIAL_MOBILITY_CURSOR_KEY` (at least 32 UTF-8 bytes). See [Social mobility](social-mobility.md).

V4-26 adds no runner schema either. Two composition settings gate economic-cascade
reads: `PALIMPSEST_ECONOMIC_CASCADES_ROOT` and
`PALIMPSEST_ECONOMIC_CASCADES_CURSOR_KEY` (at least 32 UTF-8 bytes). When either
is unset every cascade route returns `economic_cascades_disabled`. See
[Economic cascades](economic-cascades.md).


## Scientific hypotheses (`runner-config-v56`)

V4-27 owns `science`. Enabling it requires `predictive_world_model` and a `bounded_experimentation` spec (with that spec's cultural history and provenance prerequisites). `science=False` is inert. No new environment variable is required for science itself; the read artifact uses `PALIMPSEST_SCIENTIFIC_HYPOTHESES_ROOT` and `PALIMPSEST_SCIENTIFIC_HYPOTHESES_CURSOR_KEY`.

## Scientific replication settings

`PALIMPSEST_SCIENTIFIC_REPLICATION_ROOT` and `PALIMPSEST_SCIENTIFIC_REPLICATION_CURSOR_KEY` (>=32 UTF-8 bytes) attach the eight read-only replication routes. Both are optional; absent settings keep the routes disabled. Publication remains programmatic and is not enabled by API settings.

## Measurement instruments (V4-29)

`runner-config-v57` is the accepted v56 family root plus one mandatory
`measurement_instruments` sibling. It is selected only when the spec is present
and requires `science`; v1–v56 reject the sibling. The spec is bounded to 64
instruments and 64 references, anchored to scenario `TOOL` items, and uses
`measurement-instruments.v1`. Active instrument runs write replay event 28 /
codec `v26`. See [Measurement instruments](measurement-instruments.md).

`runner-config-v58` is the accepted v56 family root plus mandatory
`disease_mechanics`. It is selected only when the epidemics channel is
configured and requires owned `infrastructure_networks` (and collective
projects). Active disease runs write reserved replay event 24 / codec `v22`.
Agents never receive objective infection state. See
[Disease mechanics](disease-mechanics.md).

`runner-config-v59` is the exact v58 disease family plus mandatory
`medical_beliefs: {"policy_id": "medical-beliefs.v1"}`. It is selected only when
that spec is present, requires the v58 disease spec and owned `epidemics`, and
keeps replay event 24 / codec `v22` for disease-active runs. Older versions
reject the sibling. No environment variable is added; evidence capture is
programmatic and default off. See [Medical beliefs](medical-beliefs.md).

`runner-config-v60` is the accepted supply-chain family plus mandatory
`ecological_resources` and active `environmental_dynamics`. It is selected only
when owned `ecological_feedback` is on, requires `supply_chains`, and writes
reserved replay event 25 / codec `v23`. Local stock ceilings never become
population quotas. See [Ecological resources](ecological-resources.md).

`runner-config-v61` is the exact v60 ecology family plus mandatory
`overexploitation: {"policy_id": "overexploitation.v1"}`. It is selected only
when that sibling is present, requires the v60 ecology prerequisites, and
writes deepening replay event 29 / codec `v27`. Legacy v60 documents and the
25/`v23` path stay accepted. No environment variable is added; detached
history is programmatic and default off. See
[Overexploitation](overexploitation.md).

`runner-config-v62` is the exact v61 overexploitation family plus mandatory
`commons_governance` with `policy_id` `commons-governance.v1` and sorted
WATER `stock_ids`. It requires formal rules plus deterministic founder
social-norm and institution-concept modes. World replay stays event 29 /
codec `v27`; pending owner state may use `finalization-command-v7`. Legacy
v61/v60 documents stay accepted. Capture is programmatic and default off.
See [Commons governance](commons-governance.md).

`runner-config-v63` is the exact v60/v61/v62 ecology family plus mandatory
`disasters` with `policy_id` `disasters.v1`, closed rules, and an optional
schedule. It requires `ecological_feedback`, `supply_chains`, and
`environmental_dynamics`. Infrastructure destruction also requires
`infrastructure_networks`; epidemic surge also requires active disease.
Disaster-active runs write reserved event **26** / codec **`v24`**. Legacy
feature-off and prior-channel selections stay accepted. No environment
variable, route, or migration is added. See [Disasters](disasters.md).

`runner-config-v64` is an accepted **wire-only** outer envelope, never a domain
base. It carries exactly `schema_version`, `base_config`, and `cognitive_lod`;
`base_config` is any exact accepted domain config and keeps its own schema
version for simulation, replay, and feature selection. The optional
`cognitive_lod` value contains a nonempty `default_schedule` beginning at tick
`0` plus sorted `founder_overrides`. Omitted LOD keeps legacy bytes and native
execution unchanged. See [Cognitive level of detail](cognitive-lod.md).

`runner-config-v65` is the **wire-only** envelope for
[event-driven cognition](event-driven-cognition.md). It carries exactly
`schema_version`, `base_config`, and `event_driven_cognition`, with optional
`cognitive_lod` as a sibling. `base_config` remains the unwrapped domain config
and selects feature and replay versions. The scheduler object requires
`max_idle_ticks`, `urgent_need_threshold`, and `critical_health_threshold`.

`runner-config-v66` is the **wire-only** envelope for
[routine policies](routine-policies.md). It carries exactly `schema_version`,
`base_config`, `routine_policy`, with optional `cognitive_lod` and
`event_driven_cognition` siblings. `routine_policy` is exactly
`{"policy_id": "routine-policies.v1"}`. `base_config` remains the unwrapped
domain config and selects feature and replay versions. The envelope is valid on
any accepted base; shortcuts execute only on the audited bases documented in
the feature page.

`runner-config-v67` is the **wire-only** envelope for the
[hierarchical scheduler](hierarchical-scheduler.md). It carries exactly
`schema_version`, `base_config`, `event_driven_cognition`, and
`hierarchical_scheduler`, with optional `cognitive_lod` and `routine_policy`
siblings. `event_driven_cognition` is mandatory; `hierarchical_scheduler` has
exact integer `routine_interval_ticks`, `reflection_interval_ticks`, and
`analytics_interval_ticks` satisfying
`1 <= routine < reflection < analytics <= 65536`, plus
`schema_version: "hierarchical-scheduler.v1"`. Additive Alembic `0018` stores
the optional receipt on `tick_commits`; legacy selectors remain accepted. A
scheduler-envelope config never becomes a domain base.

## Optional scientific models (V4-30)

Scientific models deepen the owned `science` flag and require
`predictive_world_model` plus a `bounded_experimentation` spec. There is no new
runner schema or capability slot: the latest opt-in runner remains
`runner-config-v57`, and `science=False` stays inert.

Optional read-only inspection uses a paired configuration:

- `PALIMPSEST_SCIENTIFIC_MODELS_ROOT` — immutable snapshot store root;
- `PALIMPSEST_SCIENTIFIC_MODELS_CURSOR_KEY` — at least 32 UTF-8 bytes.
- `PALIMPSEST_COMPETING_THEORIES_ROOT` — immutable theory snapshot store root;
- `PALIMPSEST_COMPETING_THEORIES_CURSOR_KEY` — at least 32 UTF-8 bytes.

Neither set means disabled; exactly one is invalid. See
[Scientific models](scientific-models.md) and [Competing theories](competing-theories.md).

## Optional scientific institutions (V4-32)

Scientific-institution analysis composes the owned `science` and `organizations`
flags with durable records and, optionally, repositories, collective projects,
teaching, replication, offices, institutional memory, and instruments. It adds
no capability flag, runner field, command, event, write pair, or migration.
Capture is explicit and in-process; nothing is published automatically.

Optional read-only inspection uses a paired configuration:

- `PALIMPSEST_SCIENTIFIC_INSTITUTIONS_ROOT` — immutable snapshot store root;
- `PALIMPSEST_SCIENTIFIC_INSTITUTIONS_CURSOR_KEY` — at least 32 UTF-8 bytes.

Neither set means disabled; exactly one is a startup validation error. All
routes require `SUBJECTIVE_DEBUG` and fail closed with
`scientific_institutions_disabled` when unconfigured. See
[Scientific diffusion](science-diffusion.md) and [Scientific institutions](scientific-institutions.md).
## Scientific diffusion reads

V4-33 science-diffusion reads are opt-in and disabled by default. Set both
settings together or neither:

```
PALIMPSEST_SCIENCE_DIFFUSION_ROOT=/path/to/science-diffusion-store
PALIMPSEST_SCIENCE_DIFFUSION_CURSOR_KEY=<at least 32 UTF-8 bytes>
```

Exactly one setting or a short cursor key fails settings validation. Six
GET-only `/v1/simulations/{run_id}/science-diffusion` routes require
`SUBJECTIVE_DEBUG`; unconfigured reads return
`503 science_diffusion_disabled`.

## Institution explorer reader (V4-61)

Optional V4-61 institution-explorer evidence is read from an explicit
finished-boundary publication. Runtime execution never writes it implicitly.

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_OBSERVER_INSTITUTIONS_ROOT` | Reader-only root for `observer-institutions-publication-v1` bodies and their validated index. Absent leaves the two institution routes unavailable. |
| `PALIMPSEST_OBSERVER_INSTITUTIONS_CURSOR_KEY` | Signing key of at least 32 UTF-8 bytes for `observer-institutions-page-v1` continuations. Required with the root. |

Both routes require `SUBJECTIVE_DEBUG`; objective inspection alone cannot read
them. `/version` advertises `observer-institutions-v1` only while the service is
attached and debug is enabled. Setting the root and key does not create
evidence; publish with
`research_runner.observer_institutions_composition.publish_observer_institutions`.

## Culture and knowledge reader (V4-62)

Optional V4-62 culture-and-knowledge evidence is read from an explicit
finished-boundary publication. Runtime execution never writes it implicitly.

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_ROOT` | Reader-only root for `observer-culture-publication-v1` bodies and their validated index. Absent leaves the culture-and-knowledge route unavailable. |
| `PALIMPSEST_OBSERVER_CULTURE_KNOWLEDGE_CURSOR_KEY` | Signing key of at least 32 UTF-8 bytes for `observer-culture-page-v1` continuations. Required with the root. |

The objective view requires `OBJECTIVE_INSPECTION`; researcher and selected-agent
views require `SUBJECTIVE_DEBUG`. `/version` advertises
`observer-culture-knowledge-v1` whenever the service is attached, independent of
debug, so objective discovery remains available. Setting the root and key does
not create evidence; publish with
`research_runner.observer_culture_knowledge_composition.run_and_publish_observer_culture_knowledge`.

Optional V4-63 civilization-comparison evidence is read from an explicit
finished-boundary publication. Runtime execution never writes it implicitly.

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_OBSERVER_COMPARISON_ROOT` | Reader-only root for immutable `observer-comparison-snapshot-v1` revisions and view-specific latest pointers. Absent leaves the comparison route unavailable. |
| `PALIMPSEST_OBSERVER_COMPARISON_CURSOR_KEY` | Signing key of at least 32 UTF-8 bytes for `observer-comparison-page-v1` continuations. Required with the root. |

The objective view requires `OBJECTIVE_INSPECTION` and sees only run scope plus
population, completed exchanges, managed stocks, and objective shock retention.
The researcher view requires `SUBJECTIVE_DEBUG` and sees the full pinned
catalogue. `/version` advertises `observer-comparison.v1` only while the reader
is attached. Publish with
`research_runner.observer_comparison_composition.run_and_publish_observer_comparison`.

## Research audit and report views

| Variable | Purpose |
| --- | --- |
| `PALIMPSEST_RESEARCH_AUDIT_ROOT` | Reader-only root for promoted redacted research-audit summaries and indexes. Absent leaves `/v1/simulations/{run_id}/research/audit` and `/v1/research/experiments` unavailable. |
| `PALIMPSEST_RESEARCH_REPORT_ROOT` | Reader-only root for immutable `research-report-view-v1` revisions. Absent leaves `/v1/simulations/{run_id}/research/reports/{family}` unavailable. |
| `PALIMPSEST_RESEARCH_CURSOR_KEY` | Reserved signing key of at least 32 UTF-8 bytes for research-report continuations. A cursor request without this key fails closed with `research_cursor_key_missing`. |

All three routes are GET-only and require `SUBJECTIVE_DEBUG`. Supported report
families are `resilience`, `collapse-recovery`, `institution-networks`,
`ideology-like`, and `religion-like`. Native configs, LLM recordings, prompts,
and raw report bytes stay in restricted roots and are never served. See
[Research reproducibility](research-reproducibility.md).

