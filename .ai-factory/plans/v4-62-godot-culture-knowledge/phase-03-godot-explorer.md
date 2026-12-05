# Phase 3: Godot culture and knowledge workspace

Plan: [index.md](index.md)  
Tasks: 7–9  
Depends on: Phase 2 / Tasks 4–6

## Objective

Select a trait, see its geographic and social distribution, play exact historical samples, and inspect qualified lineage from the same selection.

## Current-Code Evidence

| Path | Symbol / pattern | Reuse |
|---|---|---|
| `clients/godot-observer/scripts/protocol/civilization.gd`, `scripts/net/civilization_source.gd`, `scripts/view/civilization_beliefs.gd` | V3 culture and technology sidecars | Preserve V3 toggles and reuse location/body visibility and evidence conventions. |
| `clients/godot-observer/scripts/net/research_modes_source.gd`, `scripts/protocol/research_modes_models.gd` | Strict DTO and scoped latest-wins request | Dedicated new slot; retain the existing V4 science mode unchanged. |
| `clients/godot-observer/scripts/net/http_client.gd` | `get_json(max_bytes=...)`, `_on_completed`, `error_reason` | Byte guard runs before JSON parsing; the default 409 mapping hides distinct culture conflict codes. |
| `clients/godot-observer/scripts/net/session.gd` | `_accept_history_target`, `_handle_history_state_response`, `_retire_history_intent`, `_token_for`, `configure_credentials` | Generic state notifications omit intent ID; same-tick requests may be coalesced; credentials are inspection/debug. |
| `clients/godot-observer/scripts/main.gd` | `_perspective_agent_id`, `_on_perspective`, `_on_labels_cleared` | Synchronous clearing when perspective changes; follow the selected agent. |
| `clients/godot-observer/scripts/ui/institutions_lineage_graph.gd` | Bounded graph for institutions | Reference for layout and wrapping; no institutional adjacency reused to infer culture. |

## Files to Change

| Path under `clients/godot-observer/` | Action | Responsibility |
|---|---|---|
| `scripts/protocol/culture_knowledge_models.gd`, `scripts/net/culture_knowledge_source.gd` | Create | Exact page validation, scoping, and transport. |
| `scripts/presentation/culture_knowledge_view.gd`, `scripts/ui/culture_knowledge_panel.gd`, `scripts/view/culture_knowledge_layer.gd` | Create | Pure presentation model, default-closed workspace, scoped markers. |
| `scripts/main.gd`, `scripts/ui/ui_layer.gd`, `scripts/view/world_view.gd`, `scripts/net/session.gd`, `scripts/net/version_client.gd`, `scripts/net/http_client.gd` | Modify | Compose and dispose feature, discover protocol, scope conflict codes and use accepted history frames. |
| `tests/test_culture_knowledge.gd`, `tests/run_protocol.gd` | Create / modify | Parser, switching, UI, history and placement regression checks. |

## Task 7: Implement strict scoped transport and clearing

1. Add `CultureKnowledgeModels.parse_page(body, expected_scope)` and `CultureKnowledgeSource` using the existing observer HTTP client and `Session._token_for` inspection/debug routing through the same session-side forwarding pattern as research modes. Pass `max_bytes=262144` in `get_json`; use a symbolic route with only a numeric request generation, never the URL or IDs (the HTTP client logs route strings). For that symbolic route only, decode 409 via `safe_error_code` with exactly `observer_culture_revision_changed` and `observer_culture_boundary_mismatch` allowlisted; keep `cursor_ahead` for existing routes. Validate exact envelope, echoed `trait_id`, row shapes and family descriptors, class/anchor/axis compatibility, owner/revision echo, ordering and bounds; follow existing Godot integral-number validation for JSON integers. Do not require debug for objective; only issue researcher/agent requests when debug is configured. Never display raw server error strings.
2. One dedicated latest-wins slot; sequence `boundaries → traits → distribution → lineage` for initial selection, loading lineage when opened. Allow one request in flight, at most four 25-row pages retained for an active section, and 256 KiB per response. When capped, keep `truncated` visible and offer explicit replacement pages rather than accumulating indefinitely. Client keeps the scope tuple `(source generation, run, perspective epoch, view, owner, family, revision, boundary, trait, section)` plus request generation; check the entire tuple before accepting a result. Use only the dedicated slot for culture, leaving frame transport independent.
3. On owner change, perspective exit, credential replacement, route/revision error, source replacement, or panel close, synchronously advance epoch and clear rows, markers, revision, selection and continuation before canceling old work. Wire this into `_on_perspective`, `_on_labels_cleared`, the credential apply callback and source replacement; re-evaluate live perspective when opening the panel, not from the last response. Require an explicit reload after revision conflict. Only `/version` advertisement opens discovery, never a speculative authenticated read. No persisted browser evidence, secrets in URLs or retained private payloads in client logs.

**Errors/logging:** Render `Unavailable`, `Access required`, `Partial evidence`, `Revision changed — reopen`, or `Invalid response` using closed codes. Debug logging uses control state, closed codes and counts only.  
**Tests / acceptance:** Fake transport holds a researcher response during owner entry and an A response during switch to B; stale results never reach the view. Reject unknown enum, unexpected keys, wrong owner/revision, oversized page, and accidental reuse of the general observer slot. Run the pinned headless suite from Task 11.

## Task 8: Build trait selection distribution and lineage views

1. Add Culture & Knowledge button and side panel in the existing `ui_layer.gd` workspace region. Use a seven-family selector, view selector (`Objective`, `Researcher`, `Selected agent`), exact sample indicator, filtered/paged trait list (filter current page by label only), evidence badge, coverage, map and social tabs, lineage tab and Play/Pause. Opening is read-only. Follow current owner from PerspectiveControl; when an agent is selected, culture mode is forced to that owner and privileged researcher lanes are cleared/disabled until perspective exits. `Selected agent` without a selected owner shows an instruction and sends no GET. Map chrome explicitly states the base frame is objective and only the attached evidence is owner-scoped.
2. Render evidence badges in text on directory rows, map legend/tooltips, social rows, lineage and empty/unplaced sections; macro classifications always say `ANALYTICAL`. Show the closed process/model descriptions and allowed lexeme when present, qualified suffix otherwise. Geographic tab includes a typed distribution table independently of paint, with unplaced counts. Social rows group by qualified agent or closed category. Render directed native lineage in the inspector as source → target with relation and native tick (if present) or observed sample/window. Unknown source, loss, rediscovery and coverage gaps remain distinct; no map route is inferred from two separately placed observations. The inspector must be usable without geographic placement.
3. Use a dedicated `world_view.gd` layer keyed by accepted full frame `(run, layout, B)` and scope. Reuse render anchor lookups for exactly matching location/region IDs; never substitute body positions or guess absent anchors. On open choose latest published eligible B at or before the accepted durable/frame boundary for browsing; if none, show no earlier sample and allow explicit sample choice. For a manual sample or trait selection that differs from the accepted frame, show titled tables/lineage “sample B”; defer markers until the frame matches, with a clear “map frame differs” label. Selection causes no implicit seek; Previous/Next and Play are explicit navigation. Manual external seek clears mismatched markers and does not silently retarget selected trait to another sample.

**Errors/logging:** Unmatched placements are normalized to unplaced, preserving counts and attribution; incomplete denominators display as unknown. Missing/owner-inaccessible cluster data displays “Researcher classification” or “Unavailable”, never borrowed macro membership.  
**Tests / acceptance:** Positive parsed fixtures for all seven families, same-label traits that stay distinct, analytical badges in every visible surface, duplicate-edge rejection and social tie without geography. Assert clearing old map nodes and lineage rows on a perspective flip; V3 controls still work.

## Task 9: Play exact historical diffusion samples

1. On first explicit Play for a selected trait, resolve the history head via existing `enter_history`/`history_state_changed` and wait for ready before submitting work. Pin the lesser of accepted durable head and publication high-water. Filter the family's scheduled slots at or after the selected trait's `first_boundary`; start at that first slot, so selection at the latest frame still plays diffusion. Resume after Pause from the stopped slot while the scope remains unchanged. Previous/Next use the same ordered list. Do not alter ordinary speed settings or live stream controls. Start a one-shot 750 ms timer only after frame and evidence acceptance.
2. Add a dedicated additive `request_culture_history_tick(B, intent_id)` wrapper and `culture_history_intent_finished(intent_id, B, outcome)` signal in `session.gd`. Wrapper returns `already_displayed` only for the current ready full frame with no conflicting work; returns `busy` if an unrelated active or queued seek would coalesce/overwrite it; otherwise submits via `_accept_history_target` and reports queued or rejected. Use one owner prefix and capture ID/tick before `_retire_history_intent` clears them. Emit exactly once for owned accepted/rejected/cancelled work, with accepted only after matching response checks and `_apply_sought_frame`. For a queued cancellation capture and settle the matching pending ID; generic v1 history state signals and manual seek behavior stay unchanged. Correlate the completion to current scope and run/layout/frame before applying strict-parsed sidecar data. Same-tick generic acknowledgment alone never grants culture ownership.
3. Cancel only the culture intent on manual scrub/seek (before submitting the manual target), Pause, history exit, credential/source/perspective changes or Research modes Play; pause Research modes before starting Culture Play. Distinguish a scheduled evidence gap from transport failure: for a gap, acknowledge the full frame, paint no markers, display the closed gap reason, then continue after one dwell; on busy, timeout, proof/mismatched frame, revision change or inaccessible scope, clear the layer and stop until explicit retry. Use one 5-second deadline per step and no unbounded polling. No owner data at a scheduled B means the same labeled gap, never researcher fallback.

**Errors/logging:** Use closed `frame_not_acknowledged`, `sample_unavailable`, `restricted`, `revision_changed` or `end_of_samples` UI reasons. Keep actor/trait IDs and received payload out of logs.  
**Tests / acceptance:** Select at B96, Play begins at first evidence B32, dwells on a B64 gap and reaches B96 with no interpolation. Cover the already-displayed path, unrelated same-tick pending seek, user scrubbing before dispatch and after response, source switch, Pause/resume, and a step timing out. Verify a late completion cannot advance playback and final sample ends without looping. Repeat selected-agent playback with no researcher rows; run the full pinned Godot suite.

## Phase Risks and Mitigations

- A second playback controller could fight manual seeks. Own one labeled intent, cancel it on context changes, and reuse the existing acknowledgment contract.
- An apparently objective basemap can make overlays look authoritative. Give detached evidence distinct text badges and keep frame placement optional.

## Phase Completion Checklist

- The headless suite passes and each feature-off / perspective-switch fixture leaves no stale culture marker.
- Mark Tasks 7–9 complete in `index.md` after verification.
