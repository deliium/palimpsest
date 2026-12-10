"""Science cases and independent evidence checks for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final

from agents.models import AgentId
from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    distinct,
    fact_bool,
    fact_int,
    fact_sequence,
    receipt,
    unavailable,
)
from experiments.open_ended_benchmark_evidence import OpenEndedObservation
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedExecutionPolicy,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from world.identifiers import EntityId
from world.models import AgentBody, LifeStatus, Location, Resource, Weather
from world.values import (
    BodyCapacity,
    CarryCapacity,
    Fatigue,
    Health,
    Hunger,
    ItemCapacity,
    ResourceKind,
    TemperatureCelsius,
    Thirst,
    UnitInterval,
    WeatherCondition,
)

if TYPE_CHECKING:
    from agents.cognition.experimentation import ExperimentHypothesis
    from experiments.open_ended_benchmark_execution import CaseDriver
    from simulation.runner_models import (
        AgentRunnerSpec,
        ExperimentLaw,
        SimulationRunnerConfig,
    )
    from world.production import ProductionCatalog

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_science"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _hypothesis_source(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hypotheses = fact_sequence(observation, "science.hypotheses")
    passed = bool(hypotheses)
    return receipt(
        "hypothesis-experiment-source",
        observation,
        passed=passed,
        reason_code="hypothesis_source_retained" if passed else "hypothesis_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-hypotheses",
    )


def _hypothesis_trial(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    trials = fact_sequence(observation, "science.committed_trials")
    passed = bool(trials)
    return receipt(
        "hypothesis-experiment-trial",
        observation,
        passed=passed,
        reason_code="trial_committed" if passed else "trial_missing",
    )


def _hypothesis_outcome(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    outcomes = fact_sequence(observation, "science.observed_outcomes")
    passed = bool(outcomes)
    return receipt(
        "hypothesis-experiment-outcome",
        observation,
        passed=passed,
        reason_code="outcome_timed_and_attributed" if passed else "outcome_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-hypotheses-outcomes",
    )


def _replication_roots(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    if observation.fact("science.independent_design_roots") is not None:
        roots = distinct(fact_sequence(observation, "science.independent_design_roots"))
    else:
        roots = distinct(fact_sequence(observation, "science.design_roots"))
    passed = len(roots) >= 2
    return receipt(
        "replication-measurement-roots",
        observation,
        passed=passed,
        reason_code="independent_roots" if passed else "shared_root_only",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-replication",
        count=len(roots),
        denominator=max(2, len(roots)),
    )


def _replication_error(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    errors = fact_sequence(observation, "science.measurement_errors")
    reference = fact_bool(observation, "science.detached_reference_used")
    passed = bool(errors) and reference
    return receipt(
        "replication-measurement-error",
        observation,
        passed=passed,
        reason_code="error_quantified" if passed else "error_unquantified",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="measurement-instruments",
        count=len(errors),
        denominator=max(1, len(errors)),
    )


def _replication_conflict(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    conflicts = fact_sequence(observation, "science.conflicting_results")
    passed = bool(conflicts)
    return receipt(
        "replication-measurement-conflict",
        observation,
        passed=passed,
        reason_code="conflict_retained" if passed else "conflict_erased",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="scientific-replication-results",
    )


def _theory_frozen(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    forecasts = fact_sequence(observation, "science.frozen_forecasts")
    targets = fact_sequence(observation, "science.target_ticks")
    passed = bool(forecasts) and bool(targets)
    return receipt(
        "theory-prediction-frozen",
        observation,
        passed=passed,
        reason_code="forecasts_frozen_before_targets" if passed else "forecast_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="competing-theories",
    )


def _theory_accuracy(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    hits = fact_int(observation, "science.forecast_hits")
    misses = fact_int(observation, "science.forecast_misses")
    denominator = hits + misses
    passed = denominator > 0
    return receipt(
        "theory-prediction-accuracy",
        observation,
        passed=passed,
        reason_code="shared_denominator" if passed else "no_eligible_forecast",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="scientific-models",
        count=hits,
        denominator=max(1, denominator),
    )


def _theory_wrong(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    misses = fact_int(observation, "science.forecast_misses")
    unresolved = fact_int(observation, "science.forecast_unresolved")
    passed = misses > 0 or unresolved > 0
    return receipt(
        "theory-prediction-wrong-retained",
        observation,
        passed=passed,
        reason_code="wrong_or_unresolved_retained"
        if passed
        else "wrong_forecasts_hidden",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="competing-theories",
    )


def _knowledge_transmission(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    edges = fact_sequence(observation, "science.transmission_edges")
    passed = bool(edges)
    return receipt(
        "knowledge-institution-transmission",
        observation,
        passed=passed,
        reason_code="transmission_evidence" if passed else "transmission_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="knowledge-genealogy",
        count=len(edges),
        denominator=max(1, len(edges)),
    )


def _knowledge_recurrence(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    windows = fact_sequence(observation, "science.recurrence_windows")
    passed = len(windows) >= 2
    return receipt(
        "knowledge-institution-recurrence",
        observation,
        passed=passed,
        reason_code="recurrence_detected" if passed else "recurrence_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="scientific-institutions",
        count=len(windows),
        denominator=max(2, len(windows)),
    )


def _knowledge_no_actor(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    actor = fact_bool(observation, "science.institution_actor_used")
    return receipt(
        "knowledge-institution-no-actor",
        observation,
        passed=not actor,
        reason_code="practice_is_agent_mediated" if not actor else "institution_actor",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "hypothesis-experiment-source": _guard(
        "hypothesis-experiment-source", _hypothesis_source
    ),
    "hypothesis-experiment-trial": _guard(
        "hypothesis-experiment-trial", _hypothesis_trial
    ),
    "hypothesis-experiment-outcome": _guard(
        "hypothesis-experiment-outcome", _hypothesis_outcome
    ),
    "replication-measurement-roots": _guard(
        "replication-measurement-roots", _replication_roots
    ),
    "replication-measurement-error": _guard(
        "replication-measurement-error", _replication_error
    ),
    "replication-measurement-conflict": _guard(
        "replication-measurement-conflict", _replication_conflict
    ),
    "theory-prediction-frozen": _guard("theory-prediction-frozen", _theory_frozen),
    "theory-prediction-accuracy": _guard(
        "theory-prediction-accuracy", _theory_accuracy
    ),
    "theory-prediction-wrong-retained": _guard(
        "theory-prediction-wrong-retained", _theory_wrong
    ),
    "knowledge-institution-transmission": _guard(
        "knowledge-institution-transmission", _knowledge_transmission
    ),
    "knowledge-institution-recurrence": _guard(
        "knowledge-institution-recurrence", _knowledge_recurrence
    ),
    "knowledge-institution-no-actor": _guard(
        "knowledge-institution-no-actor", _knowledge_no_actor
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "hypothesis-experiment",
            "replication-measurement",
            "theory-prediction",
            "knowledge-institution",
        )
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


# ---------------------------------------------------------------------------
# Controlled native fixtures and production wiring
# ---------------------------------------------------------------------------

_OWNED_CASE_IDS: Final[frozenset[str]] = frozenset(
    {
        "hypothesis-experiment",
        "replication-measurement",
        "theory-prediction",
        "knowledge-institution",
    }
)

_SCIENCE_AGENTS: Final[tuple[str, ...]] = ("agent-sci-1", "agent-sci-2")
_SCIENCE_BODIES: Final[tuple[str, ...]] = ("body-sci-1", "body-sci-2")
_SCIENCE_LOCATIONS: Final[tuple[str, ...]] = ("loc-sci-a", "loc-sci-b")
_SCIENCE_TOOLS: Final[tuple[str, ...]] = (
    "item-sci-tool-1",
    "item-sci-tool-2",
)
_SCIENCE_MATERIALS: Final[tuple[str, ...]] = (
    "item-sci-wood-1",
    "item-sci-wood-2",
)
_SCIENCE_RECURRENCE_WINDOW: Final[int] = 32
_KNOWLEDGE_LIFESPAN_TICKS: Final[int] = 40


def _science_location(entity_id: str, *, adjacent: tuple[str, ...]) -> Location:
    return Location(
        entity_id=EntityId(entity_id),
        name=entity_id,
        adjacent=tuple(EntityId(item) for item in adjacent),
        body_capacity=BodyCapacity(8),
        item_capacity=ItemCapacity(32),
        base_temperature=TemperatureCelsius(20.0),
        shelter_factor=UnitInterval(0.0),
        visibility_factor=UnitInterval(1.0),
    )


def _science_body(
    entity_id: str,
    *,
    location_id: str,
    inventory: tuple[EntityId, ...],
) -> AgentBody:
    return AgentBody(
        entity_id=EntityId(entity_id),
        location_id=EntityId(location_id),
        health=Health(100),
        hunger=Hunger(0),
        thirst=Thirst(0),
        fatigue=Fatigue(0),
        temperature=TemperatureCelsius(36.5),
        inventory=inventory,
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(10),
    )


def _science_resource(
    entity_id: str,
    *,
    kind: ResourceKind,
    location_id: str,
    quantity: float,
    unit: str,
) -> Resource:
    return Resource(
        entity_id=EntityId(entity_id),
        name=kind.value,
        kind=kind,
        location_id=EntityId(location_id),
        quantity=quantity,
        maximum_quantity=quantity,
        regeneration_per_tick=0.0,
        unit=unit,
    )


def _science_weather(location_id: str) -> Weather:
    return Weather(
        location_id=EntityId(location_id), condition=WeatherCondition.CLEAR
    )


def _production_catalog() -> ProductionCatalog:
    from world.production import example_production_catalog

    return example_production_catalog()


def _with_catalog(
    agents: Sequence[AgentRunnerSpec], catalog: ProductionCatalog
) -> tuple[AgentRunnerSpec, ...]:
    return tuple(
        replace(
            agent,
            cognition=replace(
                agent.cognition, production_catalog=catalog
            ),
        )
        for agent in agents
    )


def _science_laws() -> tuple[ExperimentLaw, ...]:
    """One admitted success and one admitted failure control."""

    from simulation.runner_models import example_experiment_law

    return (
        example_experiment_law(
            operator="vary_process",
            operand_a_kind="item:tool",
            operand_b_kind="none",
            process_token="harvest",
            outcome_class="success",
            delta="none",
        ),
        example_experiment_law(
            operator="vary_process",
            operand_a_kind="item:material",
            operand_b_kind="none",
            process_token="harvest",
            outcome_class="failure",
            delta="none",
        ),
    )


def _science_base_config(
    *, seed: int, max_ticks: int, two_sites: bool = False
) -> SimulationRunnerConfig:
    """Connected native sites with tools, materials, food and water."""

    from experiments.catalog import base_runner_config_from_scenario
    from simulation.runner_models import (
        AgentCognitionSpec,
        AgentRunnerSpec,
        WorldScenarioSpec,
    )
    from world.identifiers import WorldId, WorldRevision
    from world.models import Item, default_physical_rules
    from world.values import ItemKind, ItemLoad

    locations = (
        _science_location(_SCIENCE_LOCATIONS[0], adjacent=(_SCIENCE_LOCATIONS[1],)),
        _science_location(_SCIENCE_LOCATIONS[1], adjacent=(_SCIENCE_LOCATIONS[0],)),
    )
    body_locations = (
        _SCIENCE_LOCATIONS if two_sites else (_SCIENCE_LOCATIONS[0],) * len(
            _SCIENCE_BODIES
        )
    )
    bodies = tuple(
        _science_body(
            body_id,
            location_id=body_locations[index],
            inventory=(
                EntityId(_SCIENCE_TOOLS[index]),
                EntityId(_SCIENCE_MATERIALS[index]),
            ),
        )
        for index, body_id in enumerate(_SCIENCE_BODIES)
    )
    items = tuple(
        Item(
            entity_id=EntityId(item_id),
            name="Chisel" if item_id in _SCIENCE_TOOLS else "wood",
            kind=(
                ItemKind.TOOL
                if item_id in _SCIENCE_TOOLS
                else ItemKind.MATERIAL
            ),
            load=ItemLoad(1),
            holder_id=EntityId(
                _SCIENCE_BODIES[_SCIENCE_TOOLS.index(item_id)]
                if item_id in _SCIENCE_TOOLS
                else _SCIENCE_BODIES[_SCIENCE_MATERIALS.index(item_id)]
            ),
        )
        for item_id in (*_SCIENCE_TOOLS, *_SCIENCE_MATERIALS)
    )
    resources = tuple(
        _science_resource(
            f"res-sci-{kind.value}-{location}",
            kind=kind,
            location_id=location,
            quantity=64.0,
            unit=unit,
        )
        for location in _SCIENCE_LOCATIONS
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(agent_id),
            entity_id=bodies[index].entity_id,
            cognition=AgentCognitionSpec(agent_id=AgentId(agent_id)),
        )
        for index, agent_id in enumerate(_SCIENCE_AGENTS)
    )
    return base_runner_config_from_scenario(
        seed=seed,
        stochastic_identity=f"open-ended-science-{seed}",
        scenario=WorldScenarioSpec(
            world_id=WorldId(f"world-open-ended-science-{seed}"),
            revision=WorldRevision(0),
            physical_rules=default_physical_rules(),
            locations=locations,
            bodies=bodies,
            items=items,
            resources=resources,
            weather=tuple(
                _science_weather(location) for location in _SCIENCE_LOCATIONS
            ),
        ),
        agents=agents,
        max_ticks=max_ticks,
    )


def _with_field_horizon(
    config: SimulationRunnerConfig, horizon_ticks: int
) -> SimulationRunnerConfig:
    return replace(
        config,
        stop_policy=replace(
            config.stop_policy, max_ticks=horizon_ticks
        ),
    )


def _hypothesis_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from experiments.scientific_hypotheses_scenario import (
        scientific_hypotheses_scenario,
    )

    native_ticks = max(horizon_ticks, 64)
    definition = scientific_hypotheses_scenario(
        _science_base_config(seed=seed, max_ticks=native_ticks),
        max_ticks=native_ticks,
    )
    config = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "science-communicated"
    )
    experimentation = config.bounded_experimentation
    assert experimentation is not None
    catalog = _production_catalog()
    return _with_field_horizon(
        replace(
            config,
            agents=_with_catalog(config.agents, catalog),
            bounded_experimentation=replace(
                experimentation,
                laws=_science_laws(),
            ),
        ),
        horizon_ticks,
    )


def _replication_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from dataclasses import replace as dataclass_replace

    from experiments.measurement_scenario import (
        measurement_instruments_scenario,
    )
    from experiments.replication_scenario import scientific_replication_scenario
    from simulation.runner_models import RUNNER_SCHEMA_VERSION_V57

    native_ticks = max(horizon_ticks, 64)
    base = _science_base_config(seed=seed, max_ticks=native_ticks)
    definition = scientific_replication_scenario(base, max_ticks=native_ticks)
    config = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "replication-individual"
    )
    measurement = measurement_instruments_scenario(base, max_ticks=native_ticks)
    instrumented = next(
        row.runner_config
        for row in measurement.conditions
        if row.condition_id == "measurement-unbiased"
    )
    spec = instrumented.measurement_instruments
    assert spec is not None
    experimentation = config.bounded_experimentation
    assert experimentation is not None
    instruments = tuple(
        dataclass_replace(row, damage_milli=750) if index == 1 else row
        for index, row in enumerate(spec.instruments)
    )
    catalog = _production_catalog()
    return _with_field_horizon(
        replace(
            config,
            schema_version=RUNNER_SCHEMA_VERSION_V57,
            scenario=instrumented.scenario,
            measurement_instruments=dataclass_replace(
                spec, instruments=instruments
            ),
            agents=_with_catalog(config.agents, catalog),
            bounded_experimentation=replace(
                experimentation,
                laws=_science_laws(),
            ),
        ),
        horizon_ticks,
    )


def _theory_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from experiments.competing_theories_scenario import (
        competing_theories_scenario,
    )

    native_ticks = max(horizon_ticks, 96)
    definition = competing_theories_scenario(
        _science_base_config(seed=seed, max_ticks=native_ticks),
        max_ticks=native_ticks,
    )
    config = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "theories-observation"
    )
    catalog = _production_catalog()
    return _with_field_horizon(
        replace(config, agents=_with_catalog(config.agents, catalog)),
        horizon_ticks,
    )


def _knowledge_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    from experiments.science_diffusion_scenario import (
        science_diffusion_scenario,
    )
    from simulation.generational_models import GenerationalRunSpec
    from simulation.new_agent_initialization import (
        default_new_agent_initialization_spec,
    )
    from simulation.runner_models import (
        RunnerStopPolicy,
        example_population_lifecycle_spec,
    )

    native_ticks = max(horizon_ticks, 128)
    definition = science_diffusion_scenario(
        _science_base_config(
            seed=seed, max_ticks=native_ticks, two_sites=True
        ),
        max_ticks=native_ticks,
    )
    config = next(
        row.runner_config
        for row in definition.conditions
        if row.condition_id == "diffusion-science"
    )
    catalog = _production_catalog()
    return replace(
        config,
        artifacts_enabled=False,
        stop_policy=RunnerStopPolicy(
            max_ticks=horizon_ticks,
            stop_on_all_agents_terminal=False,
            allow_injected_stop=False,
        ),
        v3_capability_flags=replace(
            config.v3_capability_flags, generational_population=True
        ),
        population_lifecycle=example_population_lifecycle_spec(
            lifespan_ticks=_KNOWLEDGE_LIFESPAN_TICKS,
            max_population=8,
            policy_id="fixed_interval_entry",
        ),
        new_agent_initialization=default_new_agent_initialization_spec(),
        generational_run=GenerationalRunSpec(
            max_generation_index=None,
            stop_on_extinction=False,
            criterion_cadence_ticks=1,
        ),
        agents=_with_catalog(config.agents, catalog),
    )


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Resolve one case-owned native fixture; foreign cases return ``None``."""

    case_id = assignment.case_id
    if case_id not in _OWNED_CASE_IDS:
        return None
    if case_id == "hypothesis-experiment":
        return _hypothesis_config(
            seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
        )
    if case_id == "replication-measurement":
        return _replication_config(
            seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
        )
    if case_id == "theory-prediction":
        return _theory_config(
            seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
        )
    return _knowledge_config(
        seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
    )


def _agent_index(agent_id: object) -> int | None:
    name = str(getattr(agent_id, "value", agent_id))
    try:
        return int(name.rsplit("-", 1)[1]) - 1
    except (IndexError, ValueError):
        return None


def _event_tick(event: object) -> int | None:
    value = getattr(event, "tick", None)
    value = getattr(value, "value", value)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _event_token(event: object) -> str | None:
    value = getattr(event, "event_id", None)
    value = getattr(value, "value", value)
    return value if isinstance(value, str) and value else None


def _entity_value(value: object) -> str:
    text = getattr(value, "value", value)
    return text if isinstance(text, str) else ""


def _window_token(tick: int) -> str:
    return f"window-{tick // _SCIENCE_RECURRENCE_WINDOW}"


def _hypothesis_claim() -> ExperimentHypothesis:
    from agents.cognition.experimentation import formulate_hypothesis
    from world.experimentation import (
        ExperimentOperator,
        ExperimentOutcomeClass,
        ExperimentProcessToken,
    )

    return formulate_hypothesis(
        owner_id=AgentId(_SCIENCE_AGENTS[0]),
        hypothesis_id="hyp:open-ended-science-claim",
        operator=ExperimentOperator.VARY_PROCESS,
        operand_a_id=_SCIENCE_TOOLS[1],
        operand_b_id=None,
        process_token=ExperimentProcessToken.HARVEST,
        predicted_outcome=ExperimentOutcomeClass.SUCCESS,
        conditions=(),
        created_tick=0,
    )


def _hypothesis_local_id() -> str:
    from agents.cognition.experimentation import experiment_hypothesis_id
    from world.experimentation import (
        ExperimentOperator,
        ExperimentProcessToken,
    )

    return experiment_hypothesis_id(
        AgentId(_SCIENCE_AGENTS[1]),
        ExperimentOperator.VARY_PROCESS,
        _SCIENCE_TOOLS[1],
        None,
        ExperimentProcessToken.HARVEST,
    )


def _experiment_action(operand: str, *, hypothesis_id: str = "") -> object:
    from world.actions import Experiment
    from world.experimentation import (
        ExperimentOperator,
        ExperimentProcessToken,
    )

    return Experiment(
        operator=ExperimentOperator.VARY_PROCESS,
        operand_a_id=EntityId(operand),
        process_token=ExperimentProcessToken.HARVEST,
        hypothesis_id=hypothesis_id,
    )


def _measure_action(instrument_id: str, target_id: str) -> object:
    from world.actions import Measure
    from world.measurement import MeasurementQuantity

    return Measure(
        instrument_id=EntityId(instrument_id),
        target_id=EntityId(target_id),
        quantity=MeasurementQuantity.AMBIENT_TEMPERATURE,
    )


def _calibrate_action(instrument_id: str, reference_id: str) -> object:
    from world.actions import CalibrateInstrument

    return CalibrateInstrument(
        instrument_id=EntityId(instrument_id),
        reference_id=EntityId(reference_id),
    )


def _teaching_talk(
    *,
    speaker: str,
    recipient: str,
    communication_id: str,
    domain: str = "crafting",
) -> object:
    from world.actions import Talk
    from world.communications import CommunicationRelation, origin_utterance

    utterance = origin_utterance(
        text="controlled demonstration",
        speaker_id=EntityId(speaker),
        communication_id=communication_id,
        relations=(
            CommunicationRelation(
                subject="technique",
                predicate="demonstrate",
                object=domain,
            ),
        ),
    )
    return Talk(recipient_id=EntityId(recipient), utterance=utterance)


@dataclass(slots=True)
class _CommittedEvidence:
    """Metadata-only committed evidence captured while the runner is alive."""

    _seen: set[str] = field(default_factory=set)
    _experiments: dict[str, tuple[int, str, str, str]] = field(
        default_factory=dict
    )
    _measurements: dict[tuple[int, str, str, str], int] = field(
        default_factory=dict
    )
    _calibration_errors: list[float] = field(default_factory=list)
    _reference_physical: dict[str, int] = field(default_factory=dict)
    _trusted_instrument: str | None = None
    _test_instruments: frozenset[str] = frozenset()

    def configure(self, runner: object) -> None:
        config = getattr(runner, "config", None)
        spec = getattr(config, "measurement_instruments", None)
        instruments = tuple(getattr(spec, "instruments", ()) or ())
        identifiers = tuple(row.item_id.value for row in instruments)
        if identifiers:
            self._trusted_instrument = identifiers[0]
            self._test_instruments = frozenset(identifiers[1:])
        for reference in tuple(getattr(spec, "references", ()) or ()):
            self._reference_physical[reference.item_id.value] = int(
                reference.physical_value_milli
            )

    def capture(self, runner: object) -> None:
        engine = getattr(runner, "engine", None)
        export = getattr(engine, "export_events", None)
        if not callable(export):
            return
        for event in export().events:
            event_id = _event_token(event)
            if event_id is None or event_id in self._seen:
                continue
            self._seen.add(event_id)
            details = getattr(event, "details", None)
            name = type(details).__name__
            tick = _event_tick(event)
            if tick is None:
                continue
            if name == "ExperimentResolved":
                actor = _entity_value(getattr(event, "actor_id", None))
                self._experiments[event_id] = (
                    tick,
                    actor,
                    str(getattr(details, "outcome_class", "")),
                    str(getattr(details, "operator", "")),
                )
            elif name == "InstrumentCalibrated":
                reference = _entity_value(
                    getattr(details, "reference_id", None)
                )
                physical = self._reference_physical.get(reference)
                displayed = getattr(
                    details, "reference_display_milli", None
                )
                if (
                    physical is not None
                    and isinstance(displayed, int)
                    and not isinstance(displayed, bool)
                ):
                    self._calibration_errors.append(
                        abs(displayed - physical) / 1000.0
                    )
            elif name == "MeasurementTaken":
                reading = getattr(details, "reading", None)
                instrument = _entity_value(
                    getattr(reading, "instrument_id", None)
                )
                target = _entity_value(getattr(reading, "target_id", None))
                quantity = str(getattr(reading, "quantity", ""))
                displayed = getattr(reading, "displayed_scalar_milli", None)
                if (
                    instrument
                    and target
                    and isinstance(displayed, int)
                    and not isinstance(displayed, bool)
                ):
                    self._measurements[
                        (tick, target, quantity, instrument)
                    ] = displayed

    def experiment_events(self) -> tuple[tuple[int, str, str, str], ...]:
        return tuple(sorted(self._experiments.values()))

    def design_roots(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                f"{actor}:{event_id}"
                for event_id, (_tick, actor, _outcome, _operator) in (
                    self._experiments.items()
                )
            )
        )

    def conflicting_results(self) -> tuple[str, ...]:
        outcomes = {row[2] for row in self._experiments.values()}
        actors = {row[1] for row in self._experiments.values()}
        if len(outcomes) < 2 or len(actors) < 2:
            return ()
        return tuple(
            sorted(
                f"{event_id}:{actor}:{outcome}"
                for event_id, (_tick, actor, outcome, _operator) in (
                    self._experiments.items()
                )
            )
        )

    def measurement_errors(self) -> tuple[float, ...]:
        if self._calibration_errors:
            return tuple(self._calibration_errors)
        trusted = self._trusted_instrument
        if trusted is None or not self._test_instruments:
            return ()
        errors: list[float] = []
        for (tick, target, quantity, instrument), displayed in sorted(
            self._measurements.items()
        ):
            if instrument not in self._test_instruments:
                continue
            reference = self._measurements.get(
                (tick, target, quantity, trusted)
            )
            if reference is None:
                continue
            errors.append(abs(displayed - reference) / 1000.0)
        return tuple(errors)

    def detached_reference_used(self) -> bool:
        if self._reference_physical:
            return True
        trusted = self._trusted_instrument
        if trusted is None:
            return False
        return any(
            instrument == trusted
            for (_tick, _target, _quantity, instrument) in self._measurements
        )

    def event_windows(self) -> tuple[str, ...]:
        ticks = {row[0] for row in self._experiments.values()}
        ticks.update(
            tick
            for tick, _target, _quantity, _instrument in self._measurements
        )
        return tuple(sorted({_window_token(tick) for tick in ticks}))


@dataclass(slots=True)
class HypothesisExperimentDriver:
    """Seed one claimed hypothesis and admit ordinary local trials."""

    _claim: object | None = None
    _seen: set[str] = field(default_factory=set)

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        from world.actions import Wait

        index = _agent_index(agent_id)
        if index == 0 and tick == 0:
            from agents.cognition.scientific_hypothesis_communication import (
                encode_scientific_hypothesis_claim,
            )
            from world.actions import Talk
            from world.communications import origin_utterance

            claim = _hypothesis_claim()
            utterance = origin_utterance(
                text="hypothesis claim",
                speaker_id=EntityId(_SCIENCE_BODIES[0]),
                communication_id="sci-hyp-claim-0",
                relations=(encode_scientific_hypothesis_claim(claim),),
            )
            return Talk(
                recipient_id=EntityId(_SCIENCE_BODIES[1]),
                utterance=utterance,
            )
        if index == 1 and tick == 0:
            return _experiment_action(_SCIENCE_TOOLS[1])
        if index == 1 and tick == 1:
            return _experiment_action(
                _SCIENCE_TOOLS[1], hypothesis_id=_hypothesis_local_id()
            )
        if index == 0 and tick in (24, 48):
            return _experiment_action(_SCIENCE_TOOLS[0])
        del proposed_command
        return Wait()

    def facts(
        self, runner: object, receipt: object
    ) -> Mapping[str, object]:
        del runner, receipt
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        ledgers = tuple(getattr(result, "experiment_ledgers", ()) or ())
        if not ledgers:
            return {}
        hypotheses: set[str] = set()
        trials: set[str] = set()
        outcomes: set[str] = set()
        for ledger in ledgers:
            for hypothesis in getattr(ledger, "hypotheses", ()) or ():
                hypotheses.add(str(getattr(hypothesis, "hypothesis_id", "")))
            for trial in getattr(ledger, "trials", ()) or ():
                event_id = str(getattr(trial, "event_id", ""))
                if not event_id:
                    continue
                trials.add(event_id)
                outcomes.add(
                    f"{event_id}:{getattr(trial, 'outcome_class', '')}"
                )
        hypotheses.discard("")
        return {
            "science.hypotheses": tuple(sorted(hypotheses)),
            "science.committed_trials": tuple(sorted(trials)),
            "science.observed_outcomes": tuple(sorted(outcomes)),
        }


@dataclass(slots=True)
class ReplicationMeasurementDriver:
    """Drive paired instrument readings and two independent local trials."""

    _evidence: _CommittedEvidence = field(default_factory=_CommittedEvidence)
    _configured: bool = False

    def configure(self, runner: object) -> None:
        self._runner = runner
        self._evidence.configure(runner)
        self._configured = True

    def _instrument_ids(self, runner: object) -> tuple[str, ...]:
        config = getattr(runner, "config", None)
        spec = getattr(config, "measurement_instruments", None)
        return tuple(
            row.item_id.value
            for row in (getattr(spec, "instruments", ()) or ())
        )

    def _reference_ids(self, runner: object) -> tuple[str, ...]:
        config = getattr(runner, "config", None)
        spec = getattr(config, "measurement_instruments", None)
        return tuple(
            row.item_id.value
            for row in (getattr(spec, "references", ()) or ())
        )

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        from world.actions import Wait

        del proposed_command
        index = _agent_index(agent_id)
        if index is None:
            return Wait()
        instruments = self._instrument_ids(getattr(self, "_runner", None))
        references = self._reference_ids(getattr(self, "_runner", None))
        calibrate = tick in (0, 1) and index < len(instruments) and (
            index < len(references)
        )
        if calibrate and (tick == 0) == (index == 0):
            return _calibrate_action(
                instruments[index], references[index]
            )
        if tick in (0, 1):
            return _experiment_action(
                _SCIENCE_TOOLS[index]
                if index == 0
                else _SCIENCE_MATERIALS[index]
            )
        if tick == 2:
            if index < len(instruments):
                return _measure_action(
                    instruments[index], _SCIENCE_LOCATIONS[0]
                )
            return Wait()
        if tick == 3:
            return _experiment_action(
                _SCIENCE_TOOLS[index]
                if index == 0
                else _SCIENCE_MATERIALS[index]
            )
        return Wait()

    _runner: object | None = None

    def facts(
        self, runner: object, receipt: object
    ) -> Mapping[str, object]:
        del receipt
        self._runner = runner
        if not self._configured:
            self.configure(runner)
        self._evidence.capture(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        roots: set[str] = set(self._evidence.design_roots())
        for ledger in getattr(result, "replication_ledgers", ()) or ():
            for design in getattr(ledger, "designs", ()) or ():
                token = str(getattr(design, "design_token", ""))
                if token:
                    roots.add(token)
        errors = self._evidence.measurement_errors()
        return {
            "science.independent_design_roots": tuple(sorted(roots)),
            "science.measurement_errors": errors,
            "science.detached_reference_used": (
                self._evidence.detached_reference_used()
            ),
            "science.conflicting_results": (
                self._evidence.conflicting_results()
            ),
        }


@dataclass(slots=True)
class TheoryPredictionDriver:
    """Read-only observer; native climate and theory lifecycles author forecasts."""

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del tick, agent_id
        return proposed_command

    def facts(
        self, runner: object, receipt: object
    ) -> Mapping[str, object]:
        del runner, receipt
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        ledgers = tuple(
            getattr(result, "competing_theory_ledgers", ()) or ()
        )
        if not ledgers:
            return {}
        forecasts: set[str] = set()
        targets: set[int] = set()
        hits = 0
        misses = 0
        unresolved = 0
        for ledger in ledgers:
            for case in getattr(ledger, "cases", ()) or ():
                case_forecasts = tuple(getattr(case, "forecasts", ()) or ())
                if not case_forecasts:
                    continue
                case_id = str(getattr(case, "base_case_id", ""))
                for forecast in case_forecasts:
                    claim_id = str(getattr(forecast, "claim_id", ""))
                    forecasts.add(f"{case_id}:{claim_id}")
                target = getattr(case, "target_tick", None)
                if isinstance(target, int) and not isinstance(target, bool):
                    targets.add(target)
                outcomes = tuple(getattr(case, "outcomes", ()) or ())
                hits += sum(
                    1 for row in outcomes if bool(getattr(row, "hit", False))
                )
                misses += sum(
                    1 for row in outcomes if not bool(getattr(row, "hit", True))
                )
                state = getattr(case, "state", None)
                state_value = getattr(state, "value", state)
                if state_value != "scored" or not outcomes:
                    unresolved += len(case_forecasts)
        return {
            "science.frozen_forecasts": tuple(sorted(forecasts)),
            "science.target_ticks": tuple(sorted(targets)),
            "science.forecast_hits": hits,
            "science.forecast_misses": misses,
            "science.forecast_unresolved": unresolved,
        }


def _audit_tick(row: object) -> int | None:
    value = getattr(row, "tick", None)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _knowledge_transmission_edges(result: object) -> tuple[str, ...]:
    edges: set[str] = set()
    for audit in getattr(result, "teaching_audits", ()) or ():
        source = getattr(audit, "source_agent_id", None)
        if source is None:
            continue
        learner = _entity_value(getattr(audit, "agent_id", None))
        edges.add(
            f"{_entity_value(source)}->{learner}"
            f":{getattr(audit, 'domain', '')}:{getattr(audit, 'token', '')}"
        )
    for audit in getattr(result, "practical_knowledge_audits", ()) or ():
        source = getattr(audit, "teacher_agent_id", None) or getattr(
            audit, "source_agent_id", None
        )
        if source is None:
            continue
        learner = _entity_value(getattr(audit, "owner_id", None))
        edges.add(
            f"{_entity_value(source)}->{learner}"
            f":{getattr(audit, 'kind', '')}:{getattr(audit, 'entry_id', '')}"
        )
    return tuple(sorted(edges))


def _knowledge_recurrence_windows(result: object) -> tuple[str, ...]:
    ticks: set[int] = set()
    for audit in getattr(result, "teaching_audits", ()) or ():
        tick = _audit_tick(audit)
        if tick is not None:
            ticks.add(tick)
    for audit in getattr(result, "practical_knowledge_audits", ()) or ():
        tick = _audit_tick(audit)
        if tick is not None:
            ticks.add(tick)
    return tuple(sorted({_window_token(tick) for tick in ticks}))


def _institution_actor_used(result: object) -> bool:
    """No engine-level institutional actor exists in these native channels."""

    for attribute in (
        "institution_actor_ledgers",
        "intentional_institution_actors",
    ):
        if getattr(result, attribute, ()):
            return True
    return False


@dataclass(slots=True)
class KnowledgeInstitutionDriver:
    """Author repeated teaching demonstrations across supported generations."""

    _seen: set[str] = field(default_factory=set)

    def configure(self, runner: object) -> None:
        del runner

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        from world.actions import Move

        index = _agent_index(agent_id)
        phase = tick % _SCIENCE_RECURRENCE_WINDOW
        if index == 1 and phase == 0 and tick <= 160:
            return Move(destination_id=EntityId(_SCIENCE_LOCATIONS[0]))
        if index == 0 and phase == 1 and tick <= 161:
            return _teaching_talk(
                speaker=_SCIENCE_BODIES[0],
                recipient=_SCIENCE_BODIES[1],
                communication_id=f"sci-teach-{tick}",
            )
        return proposed_command

    def facts(
        self, runner: object, receipt: object
    ) -> Mapping[str, object]:
        del runner, receipt
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        return {
            "science.transmission_edges": _knowledge_transmission_edges(
                result
            ),
            "science.recurrence_windows": _knowledge_recurrence_windows(
                result
            ),
            "science.institution_actor_used": _institution_actor_used(
                result
            ),
        }


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return the controlled driver only for owned mechanism assignments."""

    if assignment.case_id not in _OWNED_CASE_IDS:
        return None
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    if assignment.case_id == "hypothesis-experiment":
        return HypothesisExperimentDriver()
    if assignment.case_id == "replication-measurement":
        return ReplicationMeasurementDriver()
    if assignment.case_id == "theory-prediction":
        return TheoryPredictionDriver()
    return KnowledgeInstitutionDriver()


__all__ = [
    "case_driver",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_case_fixture",
]
