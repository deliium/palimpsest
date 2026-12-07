# Agent Context Budget

Apply these rules to repository exploration, especially `aif-plan` and
`aif-implement`.

## Excluded context

Do not read, search inside, or recursively list these paths (at any depth):

- Environments and dependencies: `.venv/`, `venv/`, `.uv/`, `node_modules/`.
- Lockfiles: `uv.lock` (use `pyproject.toml` for dependency intent).
- Caches: `__pycache__/`, `.cache/`, `.pytest_cache/`, `.mypy_cache/`,
  `.ruff_cache/`, `.hypothesis/`, `.grimp_cache/`, `.import_linter_cache/`,
  `.tox/`, `.nox/`, `.godot/`.
- Generated output: `build/`, `dist/`, `htmlcov/`, `docs/_build/`,
  `*.egg-info/`, `.coverage`, `.coverage.*`, `coverage.xml`, `*.pyc`, `*.pyo`.
- Tool internals: `.git/`, `.idea/`.

Do not bypass these exclusions through shell commands, scripts, or other tools.
Running tools that use these paths internally is allowed: for example,
`uv run`, `uv sync --locked`, tests, linters, builds, and Git commands.
Dependency changes may regenerate `uv.lock` with `uv`; do not dump its contents
or full diff into context.

Only inspect an excluded artifact when the user explicitly requests it and the
agent's permissions permit it. Keep any such inspection narrowly scoped.

## Focused exploration

- Start with the task, applicable project rules, and required AI Factory context.
  Read `.ai-factory/config.yaml`, `DESCRIPTION.md`, `ARCHITECTURE.md`, and the
  active plan as required by the invoked skill.
- Scope searches to relevant first-party paths: `src/`, `tests/`, `alembic/`,
  `clients/`, `scripts/`, and relevant `docs/` pages. Use filename discovery,
  then targeted content searches and bounded reads.
- Avoid repository-wide recursive listings, unrestricted searches, and full-file
  dumps when a symbol search or a relevant section is sufficient. Respect Git
  ignore rules; do not use unfiltered hidden/ignored-file searches.
- Load only the invoked skill and references needed for the current task.
  Do not scan the duplicate skill installations in `.agents/skills/`,
  `.codex/skills/`, and `.cursor/skills/` as application code.
- Discover plan filenames before reading the active plan. Read historical plans,
  archives, patches, and references only when required by the skill or task.
- Reuse information already in context. Summarize command results; request more
  output only when needed to diagnose a failure.
- Treat tests, documentation, migrations, and infrastructure as task-specific
  context, not default bulk context:
  - Find relevant tests by filename or symbol; read only the cases and fixtures
    needed for the change. Keep test coverage enabled.
  - Read only relevant documentation sections; do not preload `docs/` or the
    entire README for unrelated implementation tasks.
  - Inspect `alembic/versions/` only for migration work, schema history, or a
    relevant regression. Models alone do not describe migration dependencies.
  - Read Docker/Compose files, launch scripts, `.github/`, and `.python-version`
    only for relevant runtime, packaging, CI, or development-environment tasks.
  - Do not scan `scripts/` or assistant configuration directories by default;
    load a specific script, skill, or configuration only when needed.
- Keep required `.ai-factory/` rules, project context, and the active plan
  accessible. Do not exclude useful first-party files through `.gitignore` or
  blanket read denials just to reduce context.
- Keep tool output bounded: request matching filenames or short excerpts first,
  use targeted Git diffs, and summarize test/linter output. If output is
  truncated, narrow the request rather than dumping the full result.

OpenCode enforces direct-read exclusions in `opencode.json`. These instructions
also cover searches and shell access; they are behavioral rules for other agents.

## AI Context Files

| Path | Description |
| --- | --- |
| `.ai-factory/ARCHITECTURE.md` | Bounded-package architecture, trust boundaries, and versioned extension rules |

## Documentation

| Document | Path | Description |
| --- | --- | --- |
| README | `README.md` | Project landing page and complete documentation index |
| Architecture | `docs/architecture.md` | Authority boundaries and regional migration contract |
| Trade networks | `docs/trade-networks.md` | Event-sourced flows, corridors, dependence, lineage, snapshot and routes |
| Experiments | `docs/experiments.md` | AY treatments, reproduction, and demographic interpretation |
| Statistical experiments | `docs/statistical-experiments.md` | V4-64 matched ensemble studies, reusable presets, paired intervals/distributions/effect sizes, exclusions, immutable reports |
| Research reproducibility | `docs/research-reproducibility.md` | Immutable audit sidecar, build/config/seed/model/prompt/recording provenance, offline verify, exact-reproduction eligibility, authorized reads |
| Research UI | `docs/research-ui.md` | Thirteen-area research workspace, evidence context, report views, and Godot interoperability |
| Causal interventions | `docs/causal-interventions.md` | V4-65 verified forked replay, typed researcher boundary treatments, matched control/treatment branches, lineage and endpoint comparison |
| Cultural metrics | `docs/cultural-evolution-metrics.md` | Opt-in capture, six families, seed-block intervals, provenance limits |
| Historical contingency | `docs/historical-contingency.md` | Experiment BN forked replay, intervention lineage, seven outcome domains, seed-block statistics |
| V3 benchmark suite | `docs/v3-benchmark-suite.md` | Thirty generational cases, controlled/autonomous lanes, seed-block comparison, qualification matrix, measured envelope |
| Scientific hypotheses | `docs/scientific-hypotheses.md` | Owner-scoped testable hypotheses, `hyp_v1` testimony, six detached families, snapshot/store/routes, Research UI panel |
| Scientific replication | `docs/scientific-replication.md` | Owner-scoped designs, `rep_v1` testimony, conditions, categorical uncertainty, conflicting outcomes, snapshot/store/routes, Research UI panel |
| Scientific models | `docs/scientific-models.md` | Owner-scoped predictive models, prior forecasts, observed outcomes, calibration, revisions, comparison, snapshot/store/routes |
| Competing theories | `docs/competing-theories.md` | Owner-scoped incompatible explanations, citations, support networks, teaching, frozen forecasts/failures, snapshot/store/routes |
| Scientific diffusion | `docs/science-diffusion.md` | Detached hypothesis/model transmission through teaching, records, organizations, migration and societies; five transformations; snapshot/store/routes and Research UI |
| Scientific institutions | `docs/scientific-institutions.md` | Composed detached practice detection, stable windows, forward-only `sci-inst-` lineage, three metric families, snapshot/store/routes, Research UI panel |
| Measurement instruments | `docs/measurement-instruments.md` | Fallible physical tools, five dimensions, calibration, owner reliability beliefs, bounded `msr_v1` testimony, v57/event-28 lifecycle |
| Disease mechanics | `docs/disease-mechanics.md` | Opt-in abstract epidemics channel, private infection state, symptom cues only, v58/event-24/`v22` replay |
| Medical beliefs | `docs/medical-beliefs.md` | Owner-scoped subjective disease explanations, bounded interventions and testimony, v59/finalization-v6, detached five-lane evidence |
| Ecological resources | `docs/ecological-resources.md` | Opt-in local renewable stock damage, seasonal renewal under effective capacity, v60/event-25/`v23` replay |
| Overexploitation | `docs/overexploitation.md` | Opt-in local overdraw, capacity pressure, fallible owner inference, v61/event-29/`v27` replay |
| Commons governance | `docs/commons-governance.md` | Voluntary owner-scoped shared-stock evidence, `cgo_v1` speech, paired experiments, v62/finalization-v7 |
| Disasters | `docs/disasters.md` | Opt-in configured objective shocks, seeded schedule/spontaneous draws, v63/event-26/`v24` replay |
| Societal resilience | `docs/societal-resilience.md` | Detached ten-panel shock-response series, programmatic report, no composite score |
| Collapse and recovery | `docs/collapse-recovery.md` | Detached eight-axis trajectories, succession graph, programmatic report, no CivilizationCollapsed flag |
| Institution networks | `docs/institution-networks.md` | Detached five-lane dependence graphs, labeled cascades, programmatic report |
| Organization politics | `docs/organization-politics.md` | Detached five disagreement kinds, faction-like patterns, programmatic report, no political parties |
| Organization lineage | `docs/organization-lineage.md` | Agent-attributed lifecycle history, opt-in capture, as-of queries, no legitimacy inheritance |
| Ideology-like systems | `docs/ideology-like-systems.md` | Detached belief-theme coding, cross-theme cores, five measures, programmatic report, no Ideology type |
| Lineage explorer | `docs/lineage-explorer.md` | Eight-family read-only lineage graph API, optional capture, cursors and availability semantics |
| Observer | `docs/observer.md` | Read-only region and journey presentation |
| Physical simulation | `docs/physical-simulation.md` | Discrete journeys, fatigue, capacity, and death |
| Configuration | `docs/configuration.md` | Exact regional specification and optional capability gates |
| Development | `docs/development.md` | Verification commands and pinned Godot suite |
| Civilization analytics | `docs/civilization-analytics.md` | Opt-in five-lane historical composition, `civ-` analytical candidates, lifecycle/regional rows, digest-pinned store/routes |
| Long-horizon scalability | `docs/long-horizon-scalability.md` | Measured 10k/100k envelope, query latency, retirement/archive/client limits |
| Cognitive LOD | `docs/cognitive-lod.md` | Opt-in `runner-config-v64` fidelity schedules, work caps, continuity, bounded finalized reports |
| Event-driven cognition | `docs/event-driven-cognition.md` | Opt-in `runner-config-v65` wake policy, idle tick semantics, LOD composition, and recovery |
| Routine policies | `docs/routine-policies.md` | Opt-in `runner-config-v66` familiar-action shortcuts, escalation, bounded owner history, composition, and limits |
| Hierarchical scheduler | `docs/hierarchical-scheduler.md` | Opt-in `runner-config-v67` absolute-tick lanes, decision receipts, `0018`, verified replay, and detached analytics |
