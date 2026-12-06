# Phase 4: Navigation and qualification

Plan: [index.md](index.md)  
Tasks: 10–12  
Depends on: Phases 2–3

## Objective

Prove the complete researcher workflow against retained native evidence: inspect experiment provenance and patterns, review an exact spatial occurrence in Godot, and return to Research UI without changing simulation state.

## Current-Code Evidence

| Path | Symbols / sections | Why it matters |
|---|---|---|
| `clients/research-ui/src/deeplink.ts`, `clients/research-ui/src/research/selection.ts`, `clients/research-ui/src/embed/GodotEmbed.svelte` | `buildGodotObserverUrl`, `godotFocusOptions`, same-origin iframe and fallback | Existing selection and reverse-link contracts |
| `clients/godot-observer/scripts/protocol/research_ui_link.gd`, `clients/godot-observer/scripts/net/origin.gd` | `ResearchUiLink.build_query` / `build_path` / `open`, inbound URL parser | Existing credential-free allowlists; Research view names need synchronization |
| `clients/godot-observer/scripts/net/session.gd`, `src/api/routes/observer.py`, `src/observer/research_ui_state.py` | `_apply_pending_deeplink`, `seek_event`, `list_observer_events`, Python `RESEARCH_UI_VIEWS` and selection codec | Startup currently trusts the coordinate for seeking; keep the three language contracts aligned |
| `clients/godot-observer/scripts/ui/{debugger_panel,diplomacy_conflict_panel,research_modes_panel,culture_knowledge_panel,comparison_panel}.gd` | Debugger's existing Research link and detached pane selections | Natural links from accepted Godot evidence, with no Research UI analysis in Godot |
| `tests/compose/test_generational_research_ui_browser.py`, `tests/compose/test_research_ui_wiring.py`, `docs/development.md` | Existing browser and exported Godot qualification harness | Reuse pinned browser, image and Godot export paths |

## Files to Change

| Path | Action | Responsibility |
|---|---|---|
| `clients/research-ui/src/{deeplink,router}.ts`, `clients/research-ui/src/research/selection.ts`, `clients/research-ui/src/views/ResearchEvidenceContext.svelte` | Modify | Typed outbound targets and first-class run-bound selection |
| `clients/godot-observer/scripts/protocol/research_ui_link.gd`, `clients/godot-observer/scripts/ui/{diplomacy_conflict_panel,research_modes_panel,culture_knowledge_panel,comparison_panel}.gd` | Modify | Allowlisted Research view/section and exact target links |
| `clients/godot-observer/scripts/net/session.gd`, `src/observer/research_ui_state.py` | Modify | Verify event occurrence before seek; keep Python, TS and Godot query vectors aligned |
| `tests/architecture/test_v4_research_audit_coverage.py`, `tests/integration/test_v4_research_audit.py`, `tests/compose/test_v4_research_ui_browser.py` | Create | Native registry, retained CLI/reader and browser evidence qualification |
| `docs/research-reproducibility.md`, `docs/research-ui.md`, `docs/configuration.md`, `docs/development.md`, `README.md`, `.ai-factory/{DESCRIPTION,ARCHITECTURE}.md` | Create / update | Usage, authority, limits, exact verification commands, and context handoff |

## Task 10: Preserve exact Godot and Research UI navigation

### Implementation Steps

1. Restrict `buildGodotObserverUrl` to typed, allowlisted fields that `origin.gd` accepts. Preserve existing generation/cohort/lineage/civilization links, `debugger=1`, query ordering, and iframe/new-tab fallback. Pass `location_id` only for evidenced location. A boundary target carries exact accepted `(run_id, tick)` and optional validated focus; an event target carries original `(run_id, event_id, tick, sequence)` plus focus where proven. Keep the original event tick and delegate to existing through-sequence playback (`seek_event`), not a tick-only `T+1` seek. A graph edge, study, conflict episode, or cluster receives no spatial link unless the selected evidence supplies a valid target.
2. In `_apply_pending_deeplink`, validate a complete event target against the authorized occurrence stream before invoking `seek_event`. Use the existing `/observer/events` tick window with `from_tick=to_tick=tick`, `limit=1`, and an exclusive predecessor cursor `(tick, sequence-1)` for positive sequence or no cursor for sequence zero; compare all returned coordinates and event ID. Pass the returned typed event into `seek_event`. On absence, denied read, or mismatch, show unavailable without seeking to a different coordinate or opening its debugger. Guard both lookup and seek adoption by source/run/token/config and navigation generation; user seek, source switch or go-live supersedes a pending deep link. Bind deferred focus/debugger to the accepted seek ID and proved occurrence, not `_last_frame.world.tick == event.tick`. `_apply_sought_frame` explicitly permits the last event of a tick to adopt a frame at `event.tick + 1`; that valid state boundary still belongs to the same occurrence. Preserve tick-only, incomplete legacy targets and historical-map navigation independently.
3. Align `ResearchUiLink.VIEWS`/query keys with TypeScript and Python `src/observer/research_ui_state.py` via shared test vectors. Include Audit, Epidemics, Ecology, and Macro-patterns; add `section` only for a fixed compatible family and preserve old key order and fallback. On valid outbound Godot selections, map diplomacy/conflict to their existing tabs; map epidemic/ecology/science mode families, culture/knowledge and comparison only to supported Research domain tabs. Use a verified visible occurrence or a run/boundary/tab link without fabricating an event. Reject incompatible or unknown section combinations before fetching details. Do not put owner-scoped row IDs, signed cursors, publication credentials, payloads or raw report refs into new URLs.

### Error Handling and Logging

- Preserve safe fallback for unknown views; fail closed for malformed tick/sequence, foreign runs and unverifiable occurrence. Only validated view/run IDs are suitable as log metadata; never log full URLs, credential fields or owner content.

### Tests and Verification

- Add TS vectors under `clients/research-ui/src/research/v4DeepLinks.test.ts`, corresponding Python observer-codec vectors, and matching Godot vectors in the current Research UI link suite; run `pnpm --dir clients/research-ui test` and `"${GODOT_BIN}" --headless --path clients/godot-observer --script res://tests/run_protocol.gd` using the pinned version in `docs/development.md`.
- Cover legacy byte parity, explicit boundary, sequence zero, duplicate event ID disambiguated by occurrence, wrong ID at a valid coordinate, held proof superseded by user navigation, stale/denied proof, hostile option key, and a macro row with no spatial anchor. Test both a mid-tick occurrence and a last occurrence whose accepted state is at `T+1`; require one focus/debugger adoption after acceptance. Assert the wrong ID causes no seek or focus. Task 11 qualifies the browser jump in both directions.

### Acceptance Criteria

- Research and Godot round-trip a permitted exact target without leaking authentication or broadening evidence exposure. A descriptive analytical pattern stays a Research UI view when it has no spatial proof.

## Task 11: Qualify real runs and prove launch coverage

### Implementation Steps

1. Add an architecture gate that enumerates public V4 catalog builders and first-party launch parser callbacks independently of `V4ResearchAuditRegistry`. Assert each falls into declared direct audited, governed report-only, or provably fixed non-V4 scope; treating any V4 selector as unsupported requires a native rejection check. Exercise each distinct audited dispatch in a small deterministic fixture and prove controls, interruptions and report-only runs preserve the expected manifest. Compare observer/API, migration head, replay and default-writer pins before and after.
2. In `tests/integration/test_v4_research_audit.py` use existing fixture builders: a production matrix cell of a V4 trade or science preset, a real V4-64 event-count study with two retained paired seeds plus a protocol-excluded row and an interrupted/resumed dispatch, the V4-64 stock endpoint fixture, and a real V4-65 parent/control/treatment ensemble with two seeds. Launch through the production CLI, verify the retained directories, promote summaries into a separate root, and read under inspection/debug/denied tokens with no native root mounted in API and no manager-run rows for the studies. Verify native digest/anchor parity; publish the provisional study before resume and verify it after the final report is published. Mutate a report, a scalar with a rehashed ledger, a nonterminal sample anchor with a valid terminal head, and a recording reference independently; test invalid and missing evidence separately. Add deterministic twin scientific-input parity, legacy artifact read and model-routing without any network call.
3. In `tests/compose/test_v4_research_ui_browser.py`, seed finalized native data and published report views across multiple runs if required. Require at least one populated native read for each of the thirteen areas; capture-off, unsupported and wrong-credential checks are separate lanes. Discover a V4-64 and V4-65 study through Experiments independently of the simulation run list and read the pinned report before following links. Select a verified conflict/trade occurrence in Research UI, follow “What happened where?” into the same-origin Godot Web export or its new-tab fallback, verify exact accepted occurrence/focus, then follow a Godot link back to the intended Research tab. Assert head unchanged, wrong complete occurrence rejected, and no unauthorized data in page or route. Include held privileged response after auth switch, a graph without a spatial anchor, and a legacy partial audit.

### Error Handling and Logging

- Fail required browser qualification when the export, image, credentials or real fixture are absent; never report a skipped lane as passed. Log safe check names and closed failure reasons. Preserve original native failure output for local debugging without printing captured content.

### Tests and Verification

- `uv run --frozen --python 3.12.14 pytest tests/architecture/test_v4_research_audit_coverage.py tests/architecture/test_v4_architecture_invariants.py tests/unit/test_v1_regression_gate.py tests/unit/test_v2_scientific_invariants.py tests/unit/test_alembic_head_pin.py -q`
- `uv run --frozen --python 3.12.14 pytest -m integration tests/integration/test_v4_research_audit.py tests/integration/test_statistical_experiments.py tests/integration/test_causal_interventions.py -q`
- `PALIMPSEST_API_IMAGE=palimpsest-api:v466 PALIMPSEST_V3_ACCEPTANCE_REQUIRED=1 uv run --frozen --with playwright --python 3.12.14 pytest -m compose -q tests/compose/test_v4_research_ui_browser.py tests/compose/test_research_ui_wiring.py` after building the image with the pinned Web and Svelte exports. Use the same required-lane convention as `docs/development.md`.
- `pnpm --dir clients/research-ui check` and `pnpm --dir clients/research-ui build`.

### Acceptance Criteria

- All supported trusted V4 paths have a verified coverage disposition, representative native workflows are auditable end to end, and the real browser checks qualify exact routes and authorization.

## Task 12: Document reproducibility and research interpretation

### Implementation Steps

1. Run the mandatory `$aif-docs` checkpoint. In `docs/research-reproducibility.md` document restricted run roots versus promoted API roots, build/recording provisioning and retention, per-field meaning, separate endpoint verification, objective replay and exact eligibility, historical ledger/report selection, supported launch/resume/verify/promote commands, and legacy/partial semantics. Provide one native V4-64 and one V4-65 worked example using their real fixtures and identifiers from Task 11; preserve private recording locations and values.
2. Extend `docs/research-ui.md` with the thirteen-area source and capability map, numerator/denominator and evidence interpretation, absence and capture states, plus the bidirectional Godot workflow. Document the new settings and operational checks in `docs/configuration.md` and `docs/development.md`, add a targeted README index entry, and update `.ai-factory/DESCRIPTION.md` and `.ai-factory/ARCHITECTURE.md` with the approved seam and unchanged pins. Keep M8 status with the roadmap owner.
3. Check exact command names/paths and examples against the produced artifact and test commands. Do not claim exact reproduction unless evidence meets the documented criterion. Record remaining environmental qualification limits with the specific disabled or unexecuted check.

### Error Handling and Logging

- Documentation examples use configured local roots and capability placeholders; no real credentials, recording content or private payloads.

### Tests and Verification

- Run each documented `research-audit inspect`, `verify` and `publish-summary` example against Task 11’s output; check expected verified/incomplete exit status, selector/recording-root flags and resulting API discovery. Verify links resolve to existing docs and capability names.

### Acceptance Criteria

- Another researcher can identify and verify retained inputs, understand what the outcome supports, and navigate between analysis and the exact Godot evidence using the published instructions.

## Phase Risks and Mitigations

- Different browser and Godot builds can mask routing regressions. Use the pinned exported build and require the real acceptance lane in addition to parser tests.
- Provenance may make reported claims look stronger than the underlying design. Keep integrity, inference coverage, and causal validity separate in reports and docs.

## Phase Completion Checklist

- Tasks 10–12 pass client protocol, CLI, representative integration and exported-browser checks.
- Mark the corresponding tasks in `index.md` after verification and record any explicit unqualified lane.
