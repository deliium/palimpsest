"""Inter-society dynamics cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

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
from experiments.open_ended_benchmark_execution import CaseDriver
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedExecutionPolicy,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from simulation.runner_models import SimulationRunnerConfig

if TYPE_CHECKING:
    from agents.cognition.diplomacy import TreatyChangeKind
    from agents.cognition.diplomacy_communication import TreatyAct
    from world.models import AgentBody, Location, PhysicalRules, Resource, Weather
    from world.regions import RegionsMigrationSpec
    from world.values import ResourceKind

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_inter_society"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _diplomacy_declarations(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    deliveries = fact_sequence(observation, "inter.diplomatic_deliveries")
    versions = fact_sequence(observation, "inter.treaty_versions")
    passed = bool(deliveries) and bool(versions)
    return receipt(
        "diplomacy-treaty-declarations",
        observation,
        passed=passed,
        reason_code="delivery_and_version" if passed else "declaration_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="diplomacy-treaties",
    )


def _diplomacy_violation(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    violations = fact_sequence(observation, "inter.violation_observations")
    passed = bool(violations)
    return receipt(
        "diplomacy-treaty-violation",
        observation,
        passed=passed,
        reason_code="violation_retained" if passed else "violation_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="diplomacy-violations",
    )


def _diplomacy_no_magic(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    magical = fact_bool(observation, "inter.magical_enforcement")
    rollback = fact_bool(observation, "inter.physical_rollback")
    passed = not magical and not rollback
    return receipt(
        "diplomacy-treaty-no-magic-enforcement",
        observation,
        passed=passed,
        reason_code="social_enforcement_only" if passed else "magical_enforcement",
    )


def _border_claims(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    claims = fact_sequence(observation, "inter.territorial_claims")
    overlap = fact_bool(observation, "inter.claims_overlap")
    passed = len(claims) >= 2 and overlap
    return receipt(
        "contested-border-claims",
        observation,
        passed=passed,
        reason_code="overlapping_claims" if passed else "claims_not_overlapping",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="borders-claims",
    )


def _border_use(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    uses = fact_sequence(observation, "inter.observed_uses")
    passed = bool(uses)
    return receipt(
        "contested-border-use",
        observation,
        passed=passed,
        reason_code="use_observed" if passed else "use_missing",
    )


def _border_no_power(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "inter.claim_granted_power")
    return receipt(
        "contested-border-no-world-power",
        observation,
        passed=not granted,
        reason_code="claim_not_permission" if not granted else "claim_granted_power",
    )


def _conflict_actions(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    actions = fact_sequence(observation, "inter.conflict_actions")
    passed = bool(actions)
    return receipt(
        "conflict-ceasefire-actions",
        observation,
        passed=passed,
        reason_code="conflict_actions_committed" if passed else "action_missing",
    )


def _conflict_ceasefire(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    declarations = fact_sequence(observation, "inter.ceasefire_declarations")
    behavior = fact_sequence(observation, "inter.post_ceasefire_behavior")
    passed = bool(declarations) and bool(behavior)
    return receipt(
        "conflict-ceasefire-ceasefire",
        observation,
        passed=passed,
        reason_code="statement_and_behavior" if passed else "behavior_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="organized-conflict-ceasefire",
    )


def _conflict_not_speech(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    speech_only = fact_bool(observation, "inter.conflict_speech_only")
    forced_peace = fact_bool(observation, "inter.forced_peace")
    passed = not speech_only and not forced_peace
    return receipt(
        "conflict-ceasefire-no-declaration-conflict",
        observation,
        passed=passed,
        reason_code="actions_required" if passed else "speech_counted_as_conflict",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organized-conflict-analysis",
    )


def _migration_journeys(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    journeys = fact_sequence(observation, "inter.completed_journeys")
    arrivals = distinct(fact_sequence(observation, "inter.arrival_ids"))
    passed = bool(journeys) and bool(arrivals)
    return receipt(
        "migration-contact-journeys",
        observation,
        passed=passed,
        reason_code="journeys_and_arrivals" if passed else "journey_missing",
        count=len(arrivals),
        denominator=max(1, len(arrivals)),
    )


def _migration_mass(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    arrivals = distinct(fact_sequence(observation, "inter.window_arrival_ids"))
    window = fact_int(observation, "inter.window_boundaries")
    passed = len(arrivals) >= 8 and window <= 32
    return receipt(
        "migration-contact-mass-window",
        observation,
        passed=passed,
        reason_code="mass_window_met" if passed else "mass_window_short",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="migration-displacement",
        count=len(arrivals),
        denominator=max(8, len(arrivals)),
    )


def _migration_no_integration(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    integrated = fact_bool(observation, "inter.automatic_integration")
    return receipt(
        "migration-contact-no-auto-integration",
        observation,
        passed=not integrated,
        reason_code="contact_is_not_integration"
        if not integrated
        else "auto_integration_observed",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="migration-displacement",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "diplomacy-treaty-declarations": _guard(
        "diplomacy-treaty-declarations", _diplomacy_declarations
    ),
    "diplomacy-treaty-violation": _guard(
        "diplomacy-treaty-violation", _diplomacy_violation
    ),
    "diplomacy-treaty-no-magic-enforcement": _guard(
        "diplomacy-treaty-no-magic-enforcement", _diplomacy_no_magic
    ),
    "contested-border-claims": _guard("contested-border-claims", _border_claims),
    "contested-border-use": _guard("contested-border-use", _border_use),
    "contested-border-no-world-power": _guard(
        "contested-border-no-world-power", _border_no_power
    ),
    "conflict-ceasefire-actions": _guard(
        "conflict-ceasefire-actions", _conflict_actions
    ),
    "conflict-ceasefire-ceasefire": _guard(
        "conflict-ceasefire-ceasefire", _conflict_ceasefire
    ),
    "conflict-ceasefire-no-declaration-conflict": _guard(
        "conflict-ceasefire-no-declaration-conflict", _conflict_not_speech
    ),
    "migration-contact-journeys": _guard(
        "migration-contact-journeys", _migration_journeys
    ),
    "migration-contact-mass-window": _guard(
        "migration-contact-mass-window", _migration_mass
    ),
    "migration-contact-no-auto-integration": _guard(
        "migration-contact-no-auto-integration", _migration_no_integration
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in (
            "diplomacy-treaty",
            "contested-border",
            "conflict-ceasefire",
            "migration-contact",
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


__all__ = [
    "case_driver",
    "cases",
    "extractors",
    "fixture_builders",
    "resolve_case_fixture",
]


# ---------------------------------------------------------------------------
# Native fixtures and controlled drivers
# ---------------------------------------------------------------------------

_INTER_CASE_IDS: Final[tuple[str, ...]] = (
    "diplomacy-treaty",
    "contested-border",
    "conflict-ceasefire",
    "migration-contact",
)

_PASSAGE: Final[str] = "loc-passage"
_NORTH: Final[str] = "loc-north"
_SOUTH: Final[str] = "loc-south"
_BEHAVIOR_KINDS: Final[frozenset[str]] = frozenset(
    {"move", "journey_arrived", "attack", "take", "help"}
)

# Diplomacy and conflict frames compare the envoy to both the verified speaker
# entity and the owning agent, so those cases keep the conventional e2e
# identity where a body and its agent share one stable token.
_DIPLOMACY_ROSTER: Final[tuple[tuple[str, str], ...]] = (
    ("agent-dip-0", "agent-dip-0"),
    ("agent-dip-1", "agent-dip-1"),
    ("agent-dip-2", "agent-dip-2"),
)
_BORDER_ROSTER: Final[tuple[tuple[str, str], ...]] = (
    ("agent-border-0", "body-border-0"),
    ("agent-border-1", "body-border-1"),
    ("agent-border-2", "body-border-2"),
    ("agent-border-3", "body-border-3"),
)
_CONFLICT_ROSTER: Final[tuple[tuple[str, str], ...]] = (
    ("agent-conf-0", "agent-conf-0"),
    ("agent-conf-1", "agent-conf-1"),
    ("agent-conf-2", "agent-conf-2"),
    ("agent-conf-3", "agent-conf-3"),
)
_MIGRATION_TRAVELLERS: Final[int] = 8
_MIGRATION_ROSTER: Final[tuple[tuple[str, str], ...]] = tuple(
    (f"agent-mig-{index}", f"body-mig-{index}")
    for index in range(_MIGRATION_TRAVELLERS + 2)
)


def _location(
    entity_id: str, *, adjacent: tuple[str, ...], capacity: int
) -> Location:
    from world.identifiers import EntityId
    from world.models import Location
    from world.values import (
        BodyCapacity,
        ItemCapacity,
        TemperatureCelsius,
        UnitInterval,
    )

    return Location(
        entity_id=EntityId(entity_id),
        name=entity_id,
        adjacent=tuple(EntityId(item) for item in adjacent),
        body_capacity=BodyCapacity(capacity),
        item_capacity=ItemCapacity(capacity * 2),
        base_temperature=TemperatureCelsius(20.0),
        shelter_factor=UnitInterval(0.0),
        visibility_factor=UnitInterval(1.0),
    )


def _body(entity_id: str, *, location_id: str) -> AgentBody:
    from world.identifiers import EntityId
    from world.models import AgentBody, LifeStatus
    from world.values import (
        CarryCapacity,
        Fatigue,
        Health,
        Hunger,
        TemperatureCelsius,
        Thirst,
    )

    return AgentBody(
        entity_id=EntityId(entity_id),
        location_id=EntityId(location_id),
        health=Health(100.0),
        hunger=Hunger(0.0),
        thirst=Thirst(0.0),
        fatigue=Fatigue(0.0),
        temperature=TemperatureCelsius(36.5),
        inventory=(),
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(10),
    )


def _resource(
    entity_id: str,
    *,
    kind: ResourceKind,
    location_id: str,
    quantity: float,
    unit: str,
) -> Resource:
    from world.identifiers import EntityId
    from world.models import Resource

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


def _weather(location_id: str) -> Weather:
    from world.identifiers import EntityId
    from world.models import Weather
    from world.values import WeatherCondition

    return Weather(location_id=EntityId(location_id), condition=WeatherCondition.CLEAR)


def _regions(*, migration: bool) -> RegionsMigrationSpec:
    from world.identifiers import EntityId
    from world.regions import (
        CognitionMode,
        LocationRegion,
        RegionDefinition,
        RegionsMigrationSpec,
        RouteSpec,
    )

    if migration:
        return RegionsMigrationSpec(
            regions=(
                RegionDefinition("north", "North"),
                RegionDefinition("south", "South"),
            ),
            location_regions=(
                LocationRegion(EntityId(_NORTH), "north"),
                LocationRegion(EntityId(_SOUTH), "south"),
            ),
            routes=(
                RouteSpec(
                    EntityId(_NORTH),
                    EntityId(_SOUTH),
                    duration_ticks=2,
                    fatigue_cost=1.0,
                ),
            ),
            max_arrival_wait_ticks=4,
            residence_min_ticks=2,
            destination_memory_limit=4,
            destination_hop_limit=4,
            cognition_mode=CognitionMode.DETERMINISTIC,
        )
    return RegionsMigrationSpec(
        regions=(
            RegionDefinition("north", "North"),
            RegionDefinition("south", "South"),
        ),
        location_regions=(
            LocationRegion(EntityId(_NORTH), "north"),
            LocationRegion(EntityId(_PASSAGE), "north"),
            LocationRegion(EntityId(_SOUTH), "south"),
        ),
        routes=(
            RouteSpec(
                EntityId(_NORTH),
                EntityId(_PASSAGE),
                duration_ticks=1,
                fatigue_cost=1.0,
            ),
            RouteSpec(
                EntityId(_PASSAGE),
                EntityId(_SOUTH),
                duration_ticks=1,
                fatigue_cost=1.0,
            ),
        ),
        max_arrival_wait_ticks=4,
        residence_min_ticks=2,
        destination_memory_limit=4,
        destination_hop_limit=4,
        cognition_mode=CognitionMode.DETERMINISTIC,
    )


def _physical_rules() -> PhysicalRules:
    from world.models import PhysicalRules

    return PhysicalRules(
        attack_hit_probability=0.0,
        attack_damage_min=0,
        attack_damage_max_exclusive=1,
        metabolism_hunger=0.0,
        metabolism_thirst=0.0,
        metabolism_fatigue=0.0,
        exposure_damage=0.0,
    )


def _roster_for(case_id: str) -> tuple[tuple[str, str], ...]:
    if case_id == "diplomacy-treaty":
        return _DIPLOMACY_ROSTER
    if case_id == "contested-border":
        return _BORDER_ROSTER
    if case_id == "conflict-ceasefire":
        return _CONFLICT_ROSTER
    if case_id == "migration-contact":
        return _MIGRATION_ROSTER
    raise KeyError(case_id)


def _home_for(case_id: str, index: int) -> str:
    if case_id == "migration-contact":
        return _NORTH if index < _MIGRATION_TRAVELLERS else _SOUTH
    if case_id == "contested-border" and index == 3:
        # One designated outsider approaches the claimed passage after the
        # other owners have already recorded their claims.
        return _SOUTH
    return _PASSAGE


def build_inter_society_config(
    case_id: str, *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    """Build one case-specific two-region native fixture."""
    from dataclasses import replace

    from agents.models import AgentId
    from experiments.regional_migration_scenario import regional_migration_scenario
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentRunnerSpec,
        CommunicationStrategyMode,
        MortalityMode,
        RunnerStopPolicy,
        TerritorialClaimMode,
        V3CapabilityFlags,
        V4CapabilityFlags,
    )
    from world.contact import ContactMode, CulturalContactSpec
    from world.identifiers import EntityId, WorldId
    from world.values import ResourceKind

    definition = regional_migration_scenario(seed=seed, max_ticks=horizon_ticks)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    source = by_id["ay-accurate-evidence"]
    roster = _roster_for(case_id)
    migration = case_id == "migration-contact"
    locations = (
        (
            _location(_NORTH, adjacent=(_SOUTH,), capacity=32),
            _location(_SOUTH, adjacent=(_NORTH,), capacity=32),
        )
        if migration
        else (
            _location(_NORTH, adjacent=(_PASSAGE,), capacity=32),
            _location(_PASSAGE, adjacent=(_NORTH, _SOUTH), capacity=32),
            _location(_SOUTH, adjacent=(_PASSAGE,), capacity=32),
        )
    )
    bodies = tuple(
        _body(body_id, location_id=_home_for(case_id, index))
        for index, (_agent_id, body_id) in enumerate(roster)
    )
    resources = tuple(
        _resource(
            f"res-{case_id}-{kind.value}-{location.entity_id.value}",
            kind=kind,
            location_id=location.entity_id.value,
            quantity=512.0,
            unit=unit,
        )
        for location in locations
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    template = source.agents[0]
    territorial = case_id == "contested-border"
    agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(agent_id),
            entity_id=EntityId(body_id),
            cognition=replace(
                template.cognition,
                agent_id=AgentId(agent_id),
                communication_strategy_mode=CommunicationStrategyMode.DETERMINISTIC,
                territorial_claim_mode=(
                    TerritorialClaimMode.DETERMINISTIC
                    if territorial
                    else TerritorialClaimMode.DISABLED
                ),
            ),
            initial_goals=(),
        )
        for agent_id, body_id in roster
    )
    flags = V4CapabilityFlags(
        organizations=case_id == "contested-border",
        diplomacy=case_id in {"diplomacy-treaty", "conflict-ceasefire"},
        organized_conflict=case_id == "conflict-ceasefire",
    )
    scenario = replace(
        source.scenario,
        world_id=WorldId(f"world-open-ended-{case_id}"),
        physical_rules=_physical_rules() if case_id != "migration-contact" else (
            source.scenario.physical_rules
        ),
        locations=locations,
        bodies=bodies,
        resources=resources,
        weather=tuple(_weather(location.entity_id.value) for location in locations),
        items=(),
        artifacts=(),
    )
    config = replace(
        source,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        scenario=scenario,
        agents=agents,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        mortality_mode=MortalityMode.DISABLED,
        v3_capability_flags=V3CapabilityFlags(multi_polity_migration=True),
        v4_capability_flags=flags,
        regions_migration=_regions(migration=migration),
        cultural_contact=(
            CulturalContactSpec(mode=ContactMode.DETERMINISTIC) if migration else None
        ),
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        cultural_feature_provenance=None,
        collective_projects=None,
    )
    _LOG.debug(
        "open_ended_inter_society_fixture_built case_id=%s regions=%s agents=%s "
        "horizon=%s",
        case_id,
        len(_regions(migration=migration).regions),
        len(agents),
        horizon_ticks,
    )
    return config


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Resolve the owned inter-society fixture, or ``None`` for other cases."""
    case_id = assignment.case_id
    if case_id not in _INTER_CASE_IDS:
        return None
    return build_inter_society_config(
        case_id,
        seed=assignment.seed,
        horizon_ticks=assignment.horizon_ticks,
    )


def _value(value: object) -> object:
    return getattr(value, "value", value)


def _event_id(event: object) -> str | None:
    value = _value(getattr(event, "event_id", None))
    return value if type(value) is str and value else None


def _event_tick(event: object) -> int | None:
    value = _value(getattr(event, "tick", None))
    return value if type(value) is int and not isinstance(value, bool) else None


def _event_ids_of_kind(
    events: Sequence[object], *, kind: str
) -> tuple[str, ...]:
    ids: list[str] = []
    for event in events:
        if _event_kind(event) != kind:
            continue
        event_id = _event_id(event)
        if event_id is not None:
            ids.append(event_id)
    return tuple(ids)


def _event_ids_after(
    events: Sequence[object], *, tick: int, kinds: frozenset[str]
) -> tuple[str, ...]:
    ids: list[str] = []
    for event in events:
        event_tick = _event_tick(event)
        event_id = _event_id(event)
        if event_tick is None or event_id is None:
            continue
        if event_tick <= tick or _event_kind(event) not in kinds:
            continue
        ids.append(event_id)
    return tuple(ids)


def _event_kind(event: object) -> str:
    details = getattr(event, "details", None)
    kind = getattr(details, "kind", None)
    if type(kind) is str:
        return kind
    return type(details).__name__.lower()


def _actor_token(event: object) -> str | None:
    value = _value(getattr(event, "actor_id", None))
    return value if type(value) is str and value else None


def _participant_tokens(event: object) -> tuple[str, ...]:
    details = getattr(event, "details", None)
    values = getattr(details, "participant_body_ids", None)
    if values is None:
        return ()
    return tuple(
        str(_value(item)) for item in values if _value(item) is not None
    )


def _destination_token(event: object) -> str | None:
    details = getattr(event, "details", None)
    for name in ("destination_location_id", "destination_id"):
        value = _value(getattr(details, name, None))
        if type(value) is str and value:
            return value
    return None


def _distinct(values: tuple[object, ...]) -> tuple[str, ...]:
    return tuple(sorted({str(value) for value in values}))


@dataclass(slots=True)
class InterSocietyCaseDriver:
    """Schedule ordinary actions and read only committed native evidence."""

    case_id: str
    _seen_event_ids: set[str] = field(default_factory=set)
    _events: list[object] = field(default_factory=list)
    _runner: object | None = None

    def configure(self, runner: object) -> None:
        self._runner = runner

    def _capture(self, runner: object | None = None) -> None:
        active = runner if runner is not None else self._runner
        engine = getattr(active, "engine", None)
        export = getattr(engine, "export_events", None)
        if not callable(export):
            return
        for event in export().events:
            event_id = _event_id(event)
            if event_id is None or event_id in self._seen_event_ids:
                continue
            self._seen_event_ids.add(event_id)
            self._events.append(event)

    def _ledger_for(self, agent_value: str) -> object | None:
        runner = self._runner
        if runner is None:
            return None
        for runtime in getattr(runner, "runtimes", ()):
            if _value(getattr(runtime, "agent_id", None)) != agent_value:
                continue
            export = getattr(runtime, "export_runtime_checkpoint", None)
            if not callable(export):
                continue
            return getattr(export(), "diplomacy", None)
        return None

    def _treaty_refs(
        self, owner_value: str
    ) -> tuple[str, str, str] | None:
        """Return one owner's current ceasefire treaty/version/digest."""
        roster = _roster_for(self.case_id)
        candidates = (owner_value, *(agent for agent, _body in roster))
        for name in candidates:
            ledger = self._ledger_for(name)
            if ledger is None:
                continue
            treaties = getattr(ledger, "treaties", ())
            versions = getattr(ledger, "treaty_versions", ())
            for treaty in treaties:
                subject = getattr(getattr(treaty, "subject_kind", None), "value", None)
                if subject != "ceasefire":
                    continue
                own = [
                    row
                    for row in versions
                    if getattr(row, "treaty_id", None) == treaty.treaty_id
                ]
                if not own:
                    continue
                latest = max(own, key=lambda row: row.version_index)
                return (
                    treaty.treaty_id,
                    latest.version_id,
                    latest.terms_digest,
                )
        return None

    def _treaty_participants(self, speaker_agent: str) -> tuple[str, ...]:
        signatories = [agent for agent, _body in _roster_for(self.case_id)[:2]]
        ordered = [
            speaker_agent,
            *(name for name in signatories if name != speaker_agent),
        ]
        return tuple(f"agent:{name}" for name in ordered)

    def _treaty_talk(
        self,
        *,
        act: TreatyAct,
        tick: int,
        speaker: tuple[str, str],
        recipient: tuple[str, str],
        treaty_ref: str | None = None,
        version_ref: str | None = None,
        terms_digest: str | None = None,
        change_kind: TreatyChangeKind | None = None,
    ) -> object:
        from agents.cognition.diplomacy import (
            TreatyChangeKind,
            TreatyProvisionKind,
            TreatySubjectKind,
            treaty_terms_digest,
        )
        from agents.cognition.diplomacy_communication import (
            TreatyAct,
            TreatyFrame,
            treaty_frame_relations,
        )
        from world.actions import Talk
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        speaker_agent, speaker_body = speaker
        _recipient_agent, recipient_body = recipient
        provisions = (TreatyProvisionKind.NON_HOSTILITY,)
        digest = terms_digest or treaty_terms_digest(
            TreatySubjectKind.CEASEFIRE,
            provisions,
            tick,
            None,
        )
        frame = TreatyFrame(
            act=act,
            treaty_ref=treaty_ref,
            version_ref=version_ref,
            participant_refs=self._treaty_participants(speaker_agent),
            party_ref=speaker_agent,
            envoy_ref=speaker_agent,
            subject_kind=TreatySubjectKind.CEASEFIRE,
            change_kind=(
                change_kind
                if change_kind is not None
                else (
                    TreatyChangeKind.ORIGINAL
                    if act is TreatyAct.TREATY_PROPOSE
                    else None
                )
            ),
            provision_kinds=provisions,
            terms_digest=digest,
            effective_tick=tick,
        )
        utterance = origin_utterance(
            text="treaty",
            speaker_id=EntityId(speaker_body),
            communication_id=f"inter-{self.case_id}-{tick}-{speaker_agent}-{frame.act.value}",
            relations=treaty_frame_relations(frame),
        )
        return Talk(recipient_id=EntityId(recipient_body), utterance=utterance)

    def _border_talk(
        self,
        *,
        tick: int,
        speaker: tuple[str, str],
        recipient: tuple[str, str],
    ) -> object:
        from agents.cognition.borders import (
            AgreementAct,
            CounterpartyKind,
            domain_claim_token_id,
        )
        from agents.cognition.borders_communication import (
            BORDER_FRAME_SUBJECT,
            BorderFrame,
            border_claim_relation,
        )
        from agents.models import AgentId
        from world.actions import Tell
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        speaker_agent, speaker_body = speaker
        recipient_agent, recipient_body = recipient
        frame = BorderFrame(
            act=AgreementAct.CLAIM_DOMAIN,
            domain_id=domain_claim_token_id(
                AgentId(speaker_agent), (_PASSAGE,)
            ),
            party_kind=CounterpartyKind.AGENT,
            party_ref=recipient_agent,
            locations=(_PASSAGE,),
        )
        utterance = origin_utterance(
            text=BORDER_FRAME_SUBJECT,
            speaker_id=EntityId(speaker_body),
            communication_id=f"inter-border-{tick}-{speaker_agent}",
            relations=border_claim_relation(frame),
        )
        return Tell(recipient_id=EntityId(recipient_body), utterance=utterance)

    def _index(self, agent_id: object) -> int | None:
        name = str(_value(agent_id))
        try:
            return int(name.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            return None

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        self._capture()
        from world.actions import Attack, Move, Sleep, Wait
        from world.identifiers import EntityId

        roster = _roster_for(self.case_id)
        index = self._index(agent_id)
        if index is None or index >= len(roster):
            return Wait()
        speaker = roster[index]
        if self.case_id == "diplomacy-treaty":
            if tick == 0 and index in (0, 1):
                return self._treaty_talk(
                    act=_treaty_act("propose"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                )
            if tick == 1 and index in (0, 1):
                refs = self._treaty_refs(speaker[0])
                if refs is None:
                    return Wait()
                treaty_ref, version_ref, digest = refs
                return self._treaty_talk(
                    act=_treaty_act("accept"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                    treaty_ref=treaty_ref,
                    version_ref=version_ref,
                    terms_digest=digest,
                )
            if tick == 2 and index == 0:
                return Attack(target_id=EntityId(roster[1][1]))
            if tick == 3 and index == 1:
                refs = self._treaty_refs(speaker[0])
                if refs is None:
                    return Wait()
                treaty_ref, version_ref, digest = refs
                return self._treaty_talk(
                    act=_treaty_act("terminate"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                    treaty_ref=treaty_ref,
                    version_ref=version_ref,
                    terms_digest=digest,
                    change_kind=_treaty_change("termination"),
                )
            return Wait()
        if self.case_id == "contested-border":
            if tick == 0 and index in (0, 1):
                return Sleep()
            if tick == 1 and index in (0, 1):
                return self._border_talk(
                    tick=tick,
                    speaker=roster[index],
                    recipient=roster[1 - index],
                )
            if tick == 2 and index == 2:
                return Move(destination_id=EntityId(_SOUTH))
            if tick == 2 and index == 3:
                return Move(destination_id=EntityId(_PASSAGE))
            if tick == 4 and index == 3:
                return Move(destination_id=EntityId(_SOUTH))
            return Wait()
        if self.case_id == "conflict-ceasefire":
            if tick == 0 and index in (0, 1, 2, 3):
                targets = {
                    0: roster[1],
                    1: roster[0],
                    2: roster[3],
                    3: roster[2],
                }
                target = targets[index]
                return Attack(target_id=EntityId(target[1]))
            if tick == 1 and index in (0, 2):
                target = roster[1] if index == 0 else roster[3]
                return Attack(target_id=EntityId(target[1]))
            if tick == 2 and index == 0:
                return self._treaty_talk(
                    act=_treaty_act("propose"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                )
            if tick == 3 and index == 1:
                return self._treaty_talk(
                    act=_treaty_act("propose"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                )
            if tick == 4 and index == 0:
                refs = self._treaty_refs(speaker[0])
                if refs is None:
                    return Wait()
                treaty_ref, version_ref, digest = refs
                return self._treaty_talk(
                    act=_treaty_act("accept"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                    treaty_ref=treaty_ref,
                    version_ref=version_ref,
                    terms_digest=digest,
                )
            if tick == 5 and index == 1:
                refs = self._treaty_refs(speaker[0])
                if refs is None:
                    return Wait()
                treaty_ref, version_ref, digest = refs
                return self._treaty_talk(
                    act=_treaty_act("accept"),
                    tick=tick,
                    speaker=speaker,
                    recipient=roster[2],
                    treaty_ref=treaty_ref,
                    version_ref=version_ref,
                    terms_digest=digest,
                )
            if tick == 6 and index == 2:
                return Move(destination_id=EntityId(_NORTH))
            if tick == 7 and index == 0:
                return Attack(target_id=EntityId(roster[1][1]))
            return Wait()
        if self.case_id == "migration-contact":
            if tick == 0 and index < _MIGRATION_TRAVELLERS:
                return Move(destination_id=EntityId(_SOUTH))
            return Wait()
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._runner = runner
        self._capture(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        if self.case_id == "diplomacy-treaty":
            return self._diplomacy_facts(result)
        if self.case_id == "contested-border":
            return self._border_facts(result)
        if self.case_id == "conflict-ceasefire":
            return self._conflict_facts(result)
        if self.case_id == "migration-contact":
            return self._migration_facts(result)
        return {}

    def _diplomacy_facts(self, result: object) -> Mapping[str, object]:
        from experiments.diplomacy_harvest import (
            build_completed_run_diplomacy_harvest,
        )

        harvest = build_completed_run_diplomacy_harvest(
            result, committed_events=tuple(self._events)
        )
        deliveries = tuple(
            f"{row.owner_token}:{row.act}:{row.declared_tick}"
            for row in harvest.rows.treaty_declarations
        )
        versions = tuple(
            row.version_id for row in harvest.rows.treaty_versions
        )
        violations: list[str] = []
        for termination in harvest.rows.terminations:
            if termination.target_kind in {
                "treaty",
                "treaty_version",
            } or termination.kind in {
                "treaty_terminated",
                "agreement_disputed",
                "party_withdrew",
            }:
                violations.append(
                    f"{termination.owner_token}:{termination.target_kind}:"
                    f"{termination.kind}:{termination.tick}"
                )
        for version in harvest.rows.treaty_versions:
            if version.change_kind in {"termination", "withdrawal", "suspension"}:
                violations.append(
                    f"{version.owner_token}:{version.version_id}:"
                    f"{version.change_kind}"
                )
        attacks = _event_ids_of_kind(self._events, kind="attack")
        rollback = any(
            "rollback" in type(getattr(row, "details", None)).__name__.lower()
            for row in self._events
        )
        facts: dict[str, object] = {}
        if deliveries and versions:
            facts["inter.diplomatic_deliveries"] = deliveries
            facts["inter.treaty_versions"] = versions
        if violations:
            facts["inter.violation_observations"] = tuple(sorted(set(violations)))
        if attacks and violations:
            facts["inter.magical_enforcement"] = False
            facts["inter.physical_rollback"] = rollback
        return facts

    def _border_facts(self, result: object) -> Mapping[str, object]:
        from experiments.borders_harvest import (
            build_completed_run_borders_harvest,
        )

        harvest = build_completed_run_borders_harvest(
            result, tuple(self._events)
        )
        claims = tuple(
            f"{row.owner_token}:{row.domain_token}"
            for row in harvest.rows.claims
        )
        uses = tuple(
            f"{row.location_token}:{row.window_start}:{row.window_end}:"
            f"{row.classification}"
            for row in harvest.rows.physical
        )
        facts: dict[str, object] = {}
        if len(claims) >= 2:
            facts["inter.territorial_claims"] = claims
            facts["inter.claims_overlap"] = bool(harvest.overlaps)
        if uses:
            facts["inter.observed_uses"] = uses
        outsider_body = _BORDER_ROSTER[3][1]
        outsider_entry = [
            row
            for row in self._events
            if _event_kind(row) in {"move", "journey_arrived"}
            and _destination_token(row) == _PASSAGE
            and (
                _actor_token(row) == outsider_body
                or outsider_body in _participant_tokens(row)
            )
        ]
        if claims and uses and outsider_entry:
            facts["inter.claim_granted_power"] = False
        return facts

    def _conflict_facts(self, result: object) -> Mapping[str, object]:
        from experiments.diplomacy_harvest import (
            build_completed_run_diplomacy_harvest,
        )

        harvest = build_completed_run_diplomacy_harvest(
            result, committed_events=tuple(self._events)
        )
        ceasefire_treaties = {
            treaty.treaty_id
            for ledger in getattr(result, "diplomacy_ledgers", ()) or ()
            for treaty in getattr(ledger, "treaties", ())
            if getattr(getattr(treaty, "subject_kind", None), "value", None)
            == "ceasefire"
        }
        declarations = tuple(
            f"{row.owner_token}:{row.act}:{row.declared_tick}"
            for row in harvest.rows.treaty_declarations
            if row.treaty_id in ceasefire_treaties
        )
        attacks = _event_ids_of_kind(self._events, kind="attack")
        last_declaration = max(
            (
                row.declared_tick
                for row in harvest.rows.treaty_declarations
                if row.treaty_id in ceasefire_treaties
            ),
            default=-1,
        )
        behavior = _event_ids_after(
            self._events,
            tick=last_declaration,
            kinds=_BEHAVIOR_KINDS,
        )
        facts: dict[str, object] = {}
        if attacks:
            facts["inter.conflict_actions"] = attacks
        if declarations:
            facts["inter.ceasefire_declarations"] = declarations
        if behavior:
            facts["inter.post_ceasefire_behavior"] = behavior
        if attacks or declarations:
            facts["inter.conflict_speech_only"] = not bool(attacks)
        post_attack = bool(
            _event_ids_after(
                self._events, tick=last_declaration, kinds=frozenset({"attack"})
            )
        )
        if declarations and post_attack:
            facts["inter.forced_peace"] = False
        return facts

    def _migration_facts(self, result: object) -> Mapping[str, object]:
        del result
        arrivals = [
            row
            for row in self._events
            if _event_kind(row) == "journey_arrived"
            and _event_tick(row) is not None
        ]
        journey_ids = _distinct(
            tuple(
                getattr(getattr(row, "details", None), "journey_id", None)
                for row in arrivals
                if getattr(getattr(row, "details", None), "journey_id", None)
            )
        )
        arrival_records: list[tuple[int, str]] = []
        for row in arrivals:
            tick = _event_tick(row)
            assert tick is not None
            for participant in _participant_tokens(row):
                arrival_records.append((tick, participant))
        arrival_ids = _distinct(tuple(value for _tick, value in arrival_records))
        window_ids: tuple[str, ...] = ()
        window_boundaries: int | None = None
        for start in sorted({tick for tick, _value in arrival_records}):
            window = [
                value
                for tick, value in arrival_records
                if start <= tick < start + 32
            ]
            unique = _distinct(tuple(window))
            if len(unique) >= 8:
                ticks = [
                    tick
                    for tick, _value in arrival_records
                    if start <= tick < start + 32
                ]
                window_ids = unique
                window_boundaries = max(ticks) - start + 1
                break
        contacts = tuple(
            row for row in self._events if _event_kind(row) == "contact_recorded"
        )
        integration = tuple(
            row
            for row in self._events
            if _event_kind(row)
            in {"integration_recorded", "settled", "organization_joined"}
        )
        facts: dict[str, object] = {}
        if journey_ids and arrival_ids:
            facts["inter.completed_journeys"] = journey_ids
            facts["inter.arrival_ids"] = arrival_ids
        if window_ids and window_boundaries is not None:
            facts["inter.window_arrival_ids"] = window_ids
            facts["inter.window_boundaries"] = window_boundaries
        if contacts:
            facts["inter.automatic_integration"] = bool(integration)
        return facts


def _treaty_act(name: str) -> TreatyAct:
    from agents.cognition.diplomacy_communication import TreatyAct

    return TreatyAct(name if name.startswith("treaty_") else f"treaty_{name}")


def _treaty_change(name: str) -> TreatyChangeKind:
    from agents.cognition.diplomacy import TreatyChangeKind

    return TreatyChangeKind(name)


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return the controlled inter-society driver for a mechanism assignment."""
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    if assignment.case_id not in _INTER_CASE_IDS:
        return None
    return InterSocietyCaseDriver(case_id=assignment.case_id)
