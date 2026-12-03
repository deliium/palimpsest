# Godot economy workspace (V4-59)

The Godot observer can open an optional, default-closed economy workspace over
the accepted observer frame. It is presentation-only: toggles, windows,
selectors, and line width never change playback, the frame, routes, commands,
or simulation state.

## Authority and lanes

| Lane | Authority | Source |
| --- | --- | --- |
| infrastructure | objective | existing V4 objective representations |
| route quality | objective | existing V4 objective representations |
| trade | analytical | `observer-economy-v1` |
| resource flows | analytical | `observer-economy-v1` |
| supply dependencies | analytical | `observer-economy-v1` |
| production chains | analytical | `observer-economy-v1` |
| market-like locations | analytical | `observer-economy-v1` |
| credit/debt | subjective | `observer-economy-v1` (debug only) |
| inequality | analytical | `observer-economy-v1` (debug only) |

Every research lane is independently toggled. Credit claims stay owner-attributed
and are never placed on the map. Inequality stays a table/chart; null values are
not zero. Infrastructure and route quality use the existing objective V4 GETs and
work without the research store.

## Controls

- **Economy** opens the panel; the default checked lanes are infrastructure and
  route quality.
- **Window**: Latest elapsed, Previous, Next, or Manual. Latest elapsed is
  `floor(tick / 32) - 1`; manual indices below that can request the possible
  short terminal window. Changing a window only changes the research read.
- **Selector**: after enabling a filterable lane, choose an exact product or
  resource. `All` never widens a selected filter. A missing key after a complete
  catalogue shows `selector_unavailable`; a capped catalogue shows
  `catalogue_incomplete`.
- **More** fetches the next bounded page for that lane. **Retry** repeats the
  current intent. No automatic retry loop runs.

Scope and credentials are memory-only. Credentials never appear in query strings,
focus URLs, or logs.

## Evidence contract

The research reader serves one `observer-economy-v1` page per request from the
immutable `observer-economy-evidence-v1` artifact:

```text
GET /v1/simulations/{run_id}/observer/economy/{family}
```

Families: `trade`, `resource-flows`, `supply-dependencies`, `production-chains`,
`market-locations`, `credit-debt`, `inequality`, and `catalog`.

Required query fields: `tick`, `publication_cutoff`, `window_index`.
Optional: `selector`, `limit`, `revision`, `cursor`. Continuations require an
explicit revision. The route requires the debug capability for every family,
including `catalog`.

The server proves the artifact boundary against the unleased `COMPLETED` run and
the durable head. Unproved replies (`disabled`, `not_captured`,
`outside_coverage`, proof mismatch) carry no revision, bounds, rows, or cursor.
A proved window can still be `missing` or `selector_unavailable`; that is
different from a captured complete empty.

## Presentation rules

- Placement requires an exact location carried by the row. Credit, inequality,
  abstract dependency endpoints, and unknown IDs stay unplaced and inspectable.
- Trade lines are analytical presentation. Width and alpha are a fixed function
  of the observed count: `level = min(1, log(1+count)/log(65))`,
  `width = 1.5 + 5*level`, `alpha = 0.30 + 0.60*level`. Nonpositive counts draw
  nothing. Reverse directions are offset and arrowed independently.
- Named movements are a separate accent from class-level trade totals; they are
  never added together.
- Supply and production place only typed location endpoints. A chain edge
  highlights a site only with the exact location, recipe, and window.
- Market markers require native market/venue rows; a trade post alone is not a
  market.

## Producer setup

Publication is explicit, not automatic on GET:

```python
from experiments.observer_economy_publication import (
    publish_completed_run_observer_economy,
)
```

Run it after `SimulationRunner.run()`/`finish_run()` and after the durable run is
unleased `COMPLETED`, with the API's replay service, run-control repository, and a
configured `observer_economy_root`/`observer_economy_cursor_key` pair.

## Configuration

```text
PALIMPSEST_OBSERVER_ECONOMY_ROOT=/path/to/economy
PALIMPSEST_OBSERVER_ECONOMY_CURSOR_KEY=<at least 32 UTF-8 bytes>
```

Both are optional. Neither configured disables research reads; both are required
to serve them. Incomplete or invalid configuration fails closed for this route
without affecting objective V4 reads.

## Verification

Executed locally for this plan:

- focused regression selection (economy suites, diplomacy API, V1 gate,
  V2 scientific invariants, coverage): 40 passed
- architecture suite: 849 passed, 1 skipped
- `ruff check src tests`, `mypy src`, `lint-imports`: passed
- pinned Godot 4.7.2 editor import and `run_protocol.gd`: `failed=0`
- Web export: 10 files, 39,514,754 wasm bytes
- source-matched API image build: successful (`PALIMPSEST_REVISION` set)
- real compose browser lane against the source-matched image:
  `test_v459_browser_economy_windows_and_product` and
  `test_v459_browser_economy_inspection_only` — **2 passed**

The executed browser lane proves the real producer-to-API path, catalog/trade
availability, debug gating, no-store responses and capture-off `not_captured`.
It does not yet prove positive trade/market/credit/inequality rows or the
32/64/70 window walk: the current compose fixture is a generational durable run
whose economy lanes are sparse. Those stronger assertions remain an explicit
qualification gap and are not reported as passed.
