# Religion-like systems

V4-46 is a detached, researcher-defined analysis over existing owner-scoped
evidence. It never creates a `Religion` domain type, actor, registry, behavior
controller, capability flag, route, metric family, runner/result schema, or SQL
migration. A reported result is only a statement that retained evidence met one
named profile in one complete time window.

## What is analysed

Eight independently projected lanes reuse native ledgers:

| Lane | Native source | Field | Eligibility |
| --- | --- | --- | --- |
| `myths` | cultural narratives | `variants` | `ACTIVE`, explicit myth coding, repetition ≥ 2, retained evidence |
| `historical_narratives` | cultural narratives | `variants` | `ACTIVE`, retained event or record anchor |
| `rituals` | social conventions | `beliefs` | `ACTIVE`, at least one observed receipt |
| `symbols` | symbolic compositions | `compositions` | `ACTIVE`, actual referent hypothesis |
| `norms` | social norms | `beliefs` | `ACTIVE`, context window not expired |
| `institutions` | institution concepts | `concepts` | `RECOGNIZED`, positive procedure recurrence on the selected anchor |
| `identity` | group memberships | `beliefs` | `ACTIVE`, `WE`, social evidence, owner in members |
| `authority_roles` | office concepts | `concepts` | `RECOGNIZED`, resolved authority evidence |

A social or authority belief confers no permission. Native labels, declared
roots, testimony, shared byproducts, and overlapping ownership are not proof.
Unmatched rows are not negative evidence.

## Study inputs

A `ReligionLikeStudy` is versioned (`religion-like-study-v1`) and hashed with
SHA-256. It contains exact selectors and explicit profiles.

```python
from simulation.religion_like_evidence import (
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)

study = ReligionLikeStudy(
    selectors=(
        # Narratives are coded by their exact structured-content fingerprint.
        ReligionLikeSelector("myth_water", "myths", ("<sha256-fingerprint>",)),
        # Conventions use their exact content key.
        ReligionLikeSelector(
            "rite_gather",
            "rituals",
            ("timed_gathering", "wait", None, "day", "none", None),
        ),
        # Norms use pattern, expectation, and optional location/counterpart.
        ReligionLikeSelector(
            "norm_return", "norms", ("return_transfer", "give_back", None, None)
        ),
        # Symbols use kind, both parts, and the observed referent kind.
        ReligionLikeSelector(
            "symbol_stone",
            "symbols",
            ("attributive", "red", "stone", "location"),
        ),
    ),
    profiles=(
        ReligionLikeProfile(
            "civic",
            ("myth_water", "rite_gather", "norm_return", "symbol_stone"),
            ("myths", "rituals", "norms", "symbols"),
            4,
            2,
            2,
            ("myths", "symbols"),
        ),
        ReligionLikeProfile(
            "story_only",
            ("myth_water", "rite_gather", "symbol_stone"),
            ("myths", "rituals", "symbols"),
            3,
            2,
            2,
            ("myths", "symbols"),
        ),
    ),
)
```

Profiles must be contrastive: required lanes include at least one of
myths/rituals/symbols/historical narratives and at least one of
norms/institutions/identity/authority roles. A ritual-plus-story pair is never a
sufficient profile. `lineage_anchor_lanes` is a nonempty subset of the required
lanes and may not include rituals or norms. One narrative fingerprint may not be
coded as both myth and historical narrative inside one profile; different
profiles may code it differently.

## Matching and coverage

Windows are fixed, non-overlapping 32-tick observation windows
`[start, end)` with boundaries `start..end` inclusive. Only owners alive at
`end` contribute endpoint support. Results are:

- `matched` — at least one exact signature reaches `min_owners`;
- `insufficient_coverage` — no qualified variant and some selected source was
  unavailable or only partially retained;
- `not_matched_in_retained_evidence` — coverage was complete and no signature
  qualified.

Ritual recurrence uses retained `OBSERVED` convention receipts and the owner
observation tick stored on each item, never an event-time clock. Each native
receipt can contribute at most once per window. A receipt observed at tick 32
and finalized at boundary 33 belongs to the second window. Synthetic tests cover
that straddle explicitly.

Coverage statuses are `observed_retained` (including observed empty),
`partial_retained` (`native_pruned`), and `unavailable`. A `None` ledger means
unavailable; it is not guessed as disabled or empty. Positive rows may survive
partial coverage, but branching and absence claims are suppressed on partial
pairs.

## Lineage and variation

Adjacent windows (`prior.end == current.start`) are compared only inside one
run, study, and profile. Two nodes link only when a participating owner supplies
an exact same qualified native row in a declared anchor lane, or an explicit
native narrative parent→child witness whose child `first_tick` falls in
`[prior.end, current.end)`. Shared rituals, shared norms, owner overlap, equal
signatures, transmitted roots, location, and similarity never bridge nodes.

Edges carry `continued` or `varied`, shared/added/removed atoms, and separate
same-owner symbol sense-revision changes. `split_like`/`merge_like` are derived
from deduplicated out/in degree only on comparable pairs; on partial pairs both
are `None`. Missing time windows are never bridged and appending a later window
does not rewrite earlier node IDs or edges.

## Opt-in capture

```python
import asyncio

from experiments.reference_scenario import build_reference_scenario
from experiments.religion_like_systems_capture import (
    run_with_religion_like_systems_capture,
)
from simulation.models import RunId
from simulation.runner import SimulationRunner

async def main() -> None:
    bundle = build_reference_scenario()
    runner = await SimulationRunner.from_config(
        bundle.config, run_id=RunId("run-religion-example")
    )
    runner.set_intervention_arbiter(bundle.arbiter)
    async with runner:
        captured = await run_with_religion_like_systems_capture(
            runner, capture=True, study=study
        )
    print(captured.status)                 # available / partial / ...
    print(captured.reason_code)            # closed code or None
    print(captured.result.ticks_committed) # unchanged by capture
    if captured.report is not None:
        for window in captured.report.profile_windows:
            print(window.profile_id, window.start_tick, window.outcome)

asyncio.run(main())
```

`capture=False` delegates exactly once to `runner.run()` and does not validate
the supplied study. `capture=True` requires a valid study before any runner
action. A valid study on an unsupported but runnable runner still performs the
ordinary run and reports `unsupported`. Capture never installs an arbiter, stop
selector, observer callback, or storage sink, and the report is in-process only.

Statuses: `disabled`, `unsupported`, `unavailable`, `partial`, `available`,
`report_error`. `available` means the report is available, not that every
profile had complete evidence. Capture failures seal the analytical prefix and
never change the scientific result; raised task cancellation propagates.

### Native convention example

The reference scenario above leaves optional native lanes disabled, so it
demonstrates the coverage path. To exercise retained native recurrence, use the
existing social-conventions fixture. The exact key comes from the native
`ConventionContent`; do not invent or parse labels.

```python
from dataclasses import replace

from experiments.social_conventions_scenario import social_conventions_scenario
from experiments.religion_like_systems_capture import (
    run_with_religion_like_systems_capture,
)
from simulation.models import RunId
from simulation.religion_like_evidence import (
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import MortalityMode
from world.actions import Wait

class WaitArbiter:
    def maybe_replace(self, *, tick, agent_id, proposed_command):
        return Wait()

async def native_example() -> None:
    experiment = social_conventions_scenario(seed=19, max_ticks=32)
    condition = next(
        item for item in experiment.conditions
        if item.condition_id == "y-enabled"
    )
    config = replace(
        condition.runner_config,
        mortality_mode=MortalityMode.DISABLED,
    )

    probe = await SimulationRunner.from_config(
        config, run_id=RunId("run-religion-probe")
    )
    probe.set_intervention_arbiter(WaitArbiter())
    async with probe:
        for _ in range(32):
            await probe.run_tick()
        ledgers = probe.export_social_convention_ledgers()

    belief = next(
        belief
        for ledger in ledgers
        for belief in ledger.beliefs
        if belief.status.value == "active"
        and any(item.channel.value == "observed" for item in belief.evidence)
    )
    content = belief.content
    key = (
        content.situation.value,
        content.usual_action,
        None if content.location_id is None else content.location_id.value,
        None if content.day_phase is None else content.day_phase.value,
        content.counterpart_class.value,
        None if content.counterpart_id is None else content.counterpart_id.value,
    )
    native_study = ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("native_rite", "rituals", key),
            ReligionLikeSelector(
                "native_symbol",
                "symbols",
                ("attributive", "red", "stone", "location"),
            ),
            ReligionLikeSelector(
                "native_inst", "institutions", ("a" * 16,)
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "native",
                ("native_rite", "native_symbol", "native_inst"),
                ("rituals", "symbols", "institutions"),
                3,
                1,
                2,
                ("symbols", "institutions"),
            ),
        ),
    )

    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-religion-native")
    )
    runner.set_intervention_arbiter(WaitArbiter())
    async with runner:
        captured = await run_with_religion_like_systems_capture(
            runner, capture=True, study=native_study
        )
    assert captured.report is not None
    ritual_support = next(
        item
        for item in captured.report.profile_windows[0].atom_support
        if item.selector_id == "native_rite"
    )
    print(ritual_support.total_positive_owners, ritual_support.eligible_owners)
```

The ritual support uses the retained `OBSERVED` receipt ticks. The direct
behaviour is exercised by `tests/unit/test_religion_like_runner.py`.

## Limitations

- No automated diagnosis, prevalence claim, universal score, or real-world
  claim. Two researchers can disagree by supplying different profiles.
- Same-owner association is not native causality, transmission, conversion, or
  institutional legitimacy.
- Every selector is exact. There is no free-text or embedding classifier.
- Coverage caps: 256 selectors, 16 profiles, 8,192 native inspections per
  boundary, 8,192 variant rows per report, 131,072 atomic capture units,
  16 MiB canonical capture bytes, and 32,768 lineage accounting units.
  Exceeding a cap fails closed; a sorted subset is never presented as complete.

## Verification

```bash
uv run --frozen --python 3.12.14 pytest -q \
  tests/unit/test_religion_like_evidence.py \
  tests/unit/test_religion_like_systems.py \
  tests/unit/test_religion_like_lineage.py \
  tests/unit/test_religion_like_boundary.py \
  tests/unit/test_religion_like_capture.py \
  tests/unit/test_religion_like_runner.py \
  tests/architecture/test_religion_like_boundaries.py
```

## See also

- [Ideology-like systems](ideology-like-systems.md) — the detached composition
  precedent using the same finalized-boundary and opt-in capture pattern.
- [Cultural metrics](cultural-evolution-metrics.md) — opt-in cultural capture.
- [Institution networks](institution-networks.md) — detached dependence graphs.
