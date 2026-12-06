"""Registered V4-65 causal-intervention presets and trusted fixture setup.

A preset fixes one channel-enabled fixture for all arms, the fork and horizon
ticks, one primary endpoint, a closed alias table, and the ordinary pre-``F``
setup that qualifies the target. Setup uses only ordinary commands or declared
research fixture hooks; it never differs between control and treatment arms.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from agents.models import AgentId
from experiments.catalog import (
    experiment_an_durable_records,
    experiment_ao_knowledge_repositories,
)
from experiments.causal_intervention_design import (
    CausalStudyDescriptor,
    ResolvedCausalDesign,
    stochastic_identity_for,
)
from experiments.disease_scenario import disease_mechanics_scenario
from experiments.mediation_scenario import mediation_opportunities_scenario
from experiments.reference_scenario import (
    AGENT_MIRA,
    AGENT_SOREN,
    BODY_SOREN,
    LOC_CAMP,
    LOC_GROVE,
    build_reference_scenario,
)
from experiments.statistical_design import EndpointSpec
from simulation.causal_interventions import InterventionKind
from simulation.models import StochasticIdentity
from simulation.runner_models import (
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
)
from world.actions import (
    AgentCommand,
    ContributeCollectiveProject,
    DamageRecord,
    DepositRecord,
    EstablishRepository,
    Inscribe,
    StartCollectiveProject,
    Talk,
)
from world.artifacts import (
    ArtifactContent,
    ArtifactKind,
    DurableRecordGenre,
    marks_sha256,
)
from world.communications import CommunicationRelation, origin_utterance
from world.identifiers import EntityId
from world.models import Item
from world.regions import (
    CognitionMode,
    LocationRegion,
    RegionDefinition,
    RegionsMigrationSpec,
    RouteSpec,
)
from world.values import ItemKind, ItemLoad

__all__ = [
    "CAUSAL_PRESET_SCHEMA",
    "CausalFixtureSetup",
    "CausalInterventionPreset",
    "SetupAction",
    "SetupProgress",
    "get_causal_preset",
    "list_causal_presets",
    "prepare_causal_design",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.causal_intervention_presets"
)

CAUSAL_PRESET_SCHEMA: Final[str] = "causal-intervention-preset-v1"
_RECORD_MARKS: Final[tuple[str, ...]] = (
    "causal_record_alpha",
    "causal_record_beta",
    "causal_record_gamma",
)
_REFERENCE_MARK_DIGEST: Final[str] = marks_sha256(_RECORD_MARKS)
_STONE_IDS: Final[tuple[str, ...]] = tuple(
    f"item-causal-stone-{index}" for index in range(1, 9)
)


@dataclass(slots=True)
class SetupProgress:
    """Physical IDs observed during shared ordinary setup."""

    artifact_id: str | None = None
    repository_id: str | None = None
    project_id: str | None = None
    asset_id: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.extra is None:
            self.extra = {}


@dataclass(frozen=True, slots=True)
class SetupAction:
    tick: int
    actor: AgentId
    milestone_id: str
    build: Callable[[SetupProgress], AgentCommand]

    def __post_init__(self) -> None:
        if isinstance(self.tick, bool) or type(self.tick) is not int or self.tick < 0:
            raise ValueError("SetupAction.tick must be a non-negative int")
        if type(self.actor) is not AgentId:
            raise TypeError("SetupAction.actor must be AgentId")
        if not self.milestone_id:
            raise ValueError("SetupAction.milestone_id required")
        if not callable(self.build):
            raise TypeError("SetupAction.build must be callable")


@dataclass(frozen=True, slots=True)
class CausalFixtureSetup:
    config: SimulationRunnerConfig
    actions: tuple[SetupAction, ...]
    resolve: Callable[[SetupProgress], Mapping[str, str]]
    force_collective_success: bool = False


@dataclass(frozen=True, slots=True)
class CausalInterventionPreset:
    preset_id: str
    revision: str
    fixture_id: str
    fork_tick: int
    horizon: int
    endpoint: EndpointSpec
    endpoint_method: str
    allowed_kinds: tuple[InterventionKind, ...]
    aliases: tuple[str, ...]
    build_fixture: Callable[[int], CausalFixtureSetup]
    description: str

    def to_document(self) -> dict[str, object]:
        return {
            "schema": CAUSAL_PRESET_SCHEMA,
            "preset_id": self.preset_id,
            "revision": self.revision,
            "fixture_id": self.fixture_id,
            "fork_tick": self.fork_tick,
            "horizon": self.horizon,
            "endpoint": self.endpoint.to_document(),
            "endpoint_method": self.endpoint_method,
            "allowed_kinds": [kind.value for kind in self.allowed_kinds],
            "aliases": list(self.aliases),
            "description": self.description,
        }

    def descriptor(self) -> CausalStudyDescriptor:
        return CausalStudyDescriptor(
            preset_id=self.preset_id,
            preset_revision=self.revision,
            fixture_id=self.fixture_id,
            fork_tick=self.fork_tick,
            horizon=self.horizon,
            endpoint=self.endpoint,
            allowed_kinds=self.allowed_kinds,
            aliases=self.aliases,
        )


def _fixed_stop(horizon: int) -> RunnerStopPolicy:
    return RunnerStopPolicy(
        max_ticks=horizon,
        stop_on_all_agents_terminal=False,
        allow_injected_stop=False,
    )


def _zero_seed_config(
    seed: int, preset_id: str, revision: str
) -> SimulationRunnerConfig:
    bundle = build_reference_scenario(
        seed=0,
        max_ticks=48,
        stochastic_identity="causal-fixture-template-v1",
    )
    config: SimulationRunnerConfig = bundle.config
    return replace(
        config,
        seed=seed,
        stochastic_identity=StochasticIdentity(
            stochastic_identity_for(preset_id, revision, seed)
        ),
        mortality_mode=MortalityMode.DISABLED,
    )


def _arm_config(definition: object, condition_id: str) -> SimulationRunnerConfig:
    from experiments.models import ExperimentDefinition

    if type(definition) is not ExperimentDefinition:
        raise TypeError("definition must be ExperimentDefinition")
    for condition in definition.conditions:
        if condition.condition_id == condition_id:
            return condition.runner_config
    raise KeyError(condition_id)


def _finalize(
    config: SimulationRunnerConfig,
    *,
    horizon: int,
    seed: int,
    preset_id: str,
    revision: str,
) -> SimulationRunnerConfig:
    return replace(
        config,
        seed=seed,
        stochastic_identity=StochasticIdentity(
            stochastic_identity_for(preset_id, revision, seed)
        ),
        stop_policy=_fixed_stop(horizon),
        mortality_mode=MortalityMode.DISABLED,
    )


def _archive_fixture(seed: int) -> CausalFixtureSetup:
    horizon = 36
    base = _zero_seed_config(seed, "archive-loss@1", "1")
    definition = experiment_ao_knowledge_repositories(base, max_ticks=horizon)
    config = _finalize(
        _arm_config(definition, "ao-establish-deposit"),
        horizon=horizon,
        seed=seed,
        preset_id="archive-loss@1",
        revision="1",
    )

    def inscribe(progress: SetupProgress) -> AgentCommand:
        return Inscribe(
            kind=ArtifactKind.RECORD,
            content=ArtifactContent(marks=_RECORD_MARKS),
            record_genre=DurableRecordGenre.CHRONICLE,
        )

    def establish(progress: SetupProgress) -> AgentCommand:
        return EstablishRepository(
            location_id=EntityId(LOC_GROVE), access_mode="founder_list"
        )

    def deposit(progress: SetupProgress) -> AgentCommand:
        if progress.artifact_id is None or progress.repository_id is None:
            raise ValueError("archive_setup_target_missing")
        return DepositRecord(
            repository_id=EntityId(progress.repository_id),
            artifact_id=EntityId(progress.artifact_id),
        )

    actions = (
        SetupAction(0, AgentId(AGENT_MIRA), "setup-inscribe", inscribe),
        SetupAction(1, AgentId(AGENT_MIRA), "setup-establish", establish),
        SetupAction(2, AgentId(AGENT_MIRA), "setup-deposit", deposit),
    )

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        if progress.repository_id is None:
            return {}
        return {
            "archive-main": progress.repository_id,
            "outsider": BODY_SOREN,
        }

    return CausalFixtureSetup(
        config=config, actions=actions, resolve=resolve
    )


def _archive_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="archive-loss@1",
        revision="1",
        fixture_id="knowledge-repository-founder-list",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="repository_member_retrievals",
            unit="events",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(
            InterventionKind.DESTROY_ARCHIVE,
            InterventionKind.ALTER_INSTITUTION_MEMBERSHIP,
        ),
        aliases=("archive-main", "outsider"),
        build_fixture=_archive_fixture,
        description="Destroy one archive or change one physical access eligibility.",
    )


def _record_fixture(seed: int) -> CausalFixtureSetup:
    horizon = 36
    base = _zero_seed_config(seed, "record-change@1", "1")
    definition = experiment_an_durable_records(base, max_ticks=horizon)
    config = _finalize(
        _arm_config(definition, "an-perfect-copy"),
        horizon=horizon,
        seed=seed,
        preset_id="record-change@1",
        revision="1",
    )

    def inscribe(progress: SetupProgress) -> AgentCommand:
        return Inscribe(
            kind=ArtifactKind.RECORD,
            content=ArtifactContent(marks=_RECORD_MARKS),
            record_genre=DurableRecordGenre.INSTRUCTION,
        )

    actions = (
        SetupAction(0, AgentId(AGENT_MIRA), "setup-record", inscribe),
    )

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        if progress.artifact_id is None:
            return {}
        return {"record-source": progress.artifact_id}

    return CausalFixtureSetup(config=config, actions=actions, resolve=resolve)


def _record_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="record-change@1",
        revision="1",
        fixture_id="durable-record-single",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="record_reference_mark_present",
            unit="boolean",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.REPLACE_RECORD_MARKS,),
        aliases=("record-source",),
        build_fixture=_record_fixture,
        description="Replace one objective record's marks after digest proof.",
    )


def _technology_fixture(seed: int) -> CausalFixtureSetup:
    horizon = 36
    base = _zero_seed_config(seed, "technology-source@1", "1")
    definition = experiment_an_durable_records(base, max_ticks=horizon)
    config = _finalize(
        _arm_config(definition, "an-perfect-copy"),
        horizon=horizon,
        seed=seed,
        preset_id="technology-source@1",
        revision="1",
    )

    def inscribe(progress: SetupProgress) -> AgentCommand:
        return Inscribe(
            kind=ArtifactKind.RECORD,
            content=ArtifactContent(marks=_RECORD_MARKS),
            record_genre=DurableRecordGenre.INSTRUCTION,
        )

    def damage(progress: SetupProgress) -> AgentCommand:
        if progress.artifact_id is None:
            raise ValueError("technology_setup_artifact_missing")
        return DamageRecord(artifact_id=EntityId(progress.artifact_id), mode="damage")

    actions = (
        SetupAction(0, AgentId(AGENT_MIRA), "setup-technology", inscribe),
        SetupAction(1, AgentId(AGENT_MIRA), "setup-damage", damage),
    )

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        if progress.artifact_id is None:
            return {}
        return {"technology-source": progress.artifact_id}

    return CausalFixtureSetup(config=config, actions=actions, resolve=resolve)


def _technology_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="technology-source@1",
        revision="1",
        fixture_id="durable-technology-record",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="technology_source_intact",
            unit="boolean",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.TECHNOLOGY_SOURCE,),
        aliases=("technology-source",),
        build_fixture=_technology_fixture,
        description="Preserve or destroy one damaged technology-bearing record.",
    )


def _membership_fixture(seed: int) -> CausalFixtureSetup:
    setup = _archive_fixture(seed)
    preset_id = "institution-membership@1"
    horizon = 36
    config = _finalize(
        setup.config,
        horizon=horizon,
        seed=seed,
        preset_id=preset_id,
        revision="1",
    )
    return CausalFixtureSetup(
        config=config, actions=setup.actions, resolve=setup.resolve
    )


def _membership_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="institution-membership@1",
        revision="1",
        fixture_id="founder-list-repository-eligibility",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="repository_operations_by_target",
            unit="events",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.ALTER_INSTITUTION_MEMBERSHIP,),
        aliases=("archive-main", "outsider"),
        build_fixture=_membership_fixture,
        description="Grant or revoke one founder-list physical access eligibility.",
    )


def _mediation_fixture(seed: int) -> CausalFixtureSetup:
    horizon = 36
    definition = mediation_opportunities_scenario(seed=0, max_ticks=horizon)
    config = _finalize(
        _arm_config(definition, "bi-mediation-on"),
        horizon=horizon,
        seed=seed,
        preset_id="mediator-removal@1",
        revision="1",
    )
    mediator = EntityId("body-a")
    target = EntityId("body-b")

    def witness(progress: SetupProgress) -> AgentCommand:
        utterance = origin_utterance(
            text="mediation",
            speaker_id=mediator,
            relations=(
                CommunicationRelation(
                    subject="dispute",
                    predicate="mediation_mediate",
                    object=f"case-causal|1|{target.value}|claim-1",
                ),
            ),
        )
        return Talk(recipient_id=target, utterance=utterance)

    actions = (SetupAction(0, AgentId("agent-a"), "setup-mediation", witness),)

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        return {"mediator": "body-a"}

    return CausalFixtureSetup(config=config, actions=actions, resolve=resolve)


def _mediation_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="mediator-removal@1",
        revision="1",
        fixture_id="mediation-opportunity-witness",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="mediation_communications",
            unit="events",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.REMOVE_MEDIATOR,),
        aliases=("mediator",),
        build_fixture=_mediation_fixture,
        description="Terminally remove one witnessed mediator fixture actor.",
    )


def _regions_spec() -> RegionsMigrationSpec:
    regions = (
        RegionDefinition(region_id="region-north", label="North"),
        RegionDefinition(region_id="region-south", label="South"),
    )
    memberships = (
        LocationRegion(location_id=EntityId(LOC_CAMP), region_id="region-north"),
        LocationRegion(location_id=EntityId("loc-ridge"), region_id="region-north"),
        LocationRegion(location_id=EntityId(LOC_GROVE), region_id="region-south"),
        LocationRegion(location_id=EntityId("loc-spring"), region_id="region-south"),
    )
    routes = (
        RouteSpec(EntityId(LOC_CAMP), EntityId(LOC_GROVE), 2, 2.0),
        RouteSpec(EntityId(LOC_CAMP), EntityId("loc-spring"), 2, 2.0),
        RouteSpec(EntityId(LOC_CAMP), EntityId("loc-ridge"), 2, 2.0),
    )
    return RegionsMigrationSpec(
        regions=regions,
        location_regions=memberships,
        routes=routes,
        max_arrival_wait_ticks=0,
        residence_min_ticks=1,
        destination_memory_limit=4,
        destination_hop_limit=2,
        cognition_mode=CognitionMode.DETERMINISTIC,
    )


def _travel_config(seed: int, preset_id: str) -> SimulationRunnerConfig:
    from experiments.infrastructure_networks_scenario import (
        infrastructure_networks_scenario,
    )
    from experiments.models import ExperimentSeedMatrix
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        V3CapabilityFlags,
        V4CapabilityFlags,
        example_collective_projects_spec,
    )

    horizon = 48
    base = _zero_seed_config(seed, preset_id, "1")
    definition = infrastructure_networks_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(0,)),
        max_ticks=horizon,
    )
    config = _arm_config(definition, "infra-treatment")
    config = replace(
        config,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        v4_capability_flags=V4CapabilityFlags(infrastructure_networks=True),
        v3_capability_flags=V3CapabilityFlags(multi_polity_migration=True),
        regions_migration=_regions_spec(),
        collective_projects=example_collective_projects_spec(),
    )
    return _finalize(
        config,
        horizon=horizon,
        seed=seed,
        preset_id=preset_id,
        revision="1",
    )


def _route_fixture(seed: int) -> CausalFixtureSetup:
    config = _travel_config(seed, "route-closure@1")

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        return {"route-west": LOC_CAMP, "route-east": LOC_GROVE}

    return CausalFixtureSetup(
        config=config, actions=(), resolve=resolve
    )


def _route_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="route-closure@1",
        revision="1",
        fixture_id="regions-travel-network-edge",
        fork_tick=4,
        horizon=48,
        endpoint=EndpointSpec(
            endpoint_id="journeys_started_on_edge",
            unit="events",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.CLOSE_ROUTE,),
        aliases=("route-west", "route-east"),
        build_fixture=_route_fixture,
        description="Close one existing undirected route for tick F only.",
    )


def _disease_config(seed: int) -> SimulationRunnerConfig:
    from dataclasses import replace as dc_replace

    from experiments.models import ExperimentSeedMatrix
    from simulation.disease_config import DiseaseMechanicsSpec

    horizon = 36
    base = _zero_seed_config(seed, "disease-introduction@1", "1")
    definition = disease_mechanics_scenario(
        base,
        seed_matrix=ExperimentSeedMatrix(seeds=(0,)),
        max_ticks=horizon,
    )
    config = _arm_config(definition, "contact-enabled")
    spec = config.disease_mechanics
    if type(spec) is not DiseaseMechanicsSpec:
        raise TypeError("disease preset requires DiseaseMechanicsSpec")
    clean = dc_replace(
        spec,
        initial_latent_entity_ids=(),
        exposure_chance_milli=0,
        transmission_chance_milli=0,
        symptom_chance_milli=0,
        mortality_chance_milli=0,
    )
    return _finalize(
        replace(config, disease_mechanics=clean),
        horizon=horizon,
        seed=seed,
        preset_id="disease-introduction@1",
        revision="1",
    )


def _disease_fixture(seed: int) -> CausalFixtureSetup:
    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        return {"patient": "body-a"}

    return CausalFixtureSetup(
        config=_disease_config(seed), actions=(), resolve=resolve
    )


def _disease_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="disease-introduction@1",
        revision="1",
        fixture_id="abstract-epidemic-clean-bootstrap",
        fork_tick=4,
        horizon=36,
        endpoint=EndpointSpec(
            endpoint_id="agents_entering_active_disease",
            unit="agents",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.INTRODUCE_DISEASE,),
        aliases=("patient",),
        build_fixture=_disease_fixture,
        description="Seed one latent condition inside the abstract epidemic channel.",
    )


def _stone_items() -> tuple[Item, ...]:
    return tuple(
        Item(
            entity_id=EntityId(item_id),
            name="stone",
            kind=ItemKind.MATERIAL,
            load=ItemLoad(1),
            holder_id=EntityId(BODY_SOREN),
        )
        for item_id in _STONE_IDS
    )


def _with_stone_inventory(bodies: Sequence[object]) -> tuple[object, ...]:
    from world.models import AgentBody

    stone_ids = tuple(EntityId(item_id) for item_id in _STONE_IDS)
    updated: list[object] = []
    for body in bodies:
        if type(body) is AgentBody and body.entity_id.value == BODY_SOREN:
            updated.append(
                replace(body, inventory=tuple(body.inventory) + stone_ids)
            )
        else:
            updated.append(body)
    return tuple(updated)


def _infrastructure_fixture(seed: int) -> CausalFixtureSetup:
    config = _travel_config(seed, "infrastructure-removal@1")
    config = replace(
        config,
        scenario=replace(
            config.scenario,
            items=tuple(config.scenario.items) + _stone_items(),
            bodies=_with_stone_inventory(config.scenario.bodies),  # type: ignore[arg-type]
        ),
    )
    actor = AgentId(AGENT_SOREN)

    def start(progress: SetupProgress) -> AgentCommand:
        return StartCollectiveProject(
            project_kind="road", target_location_id=EntityId(LOC_GROVE)
        )

    def contribute(index: int) -> Callable[[SetupProgress], AgentCommand]:
        def build(progress: SetupProgress) -> AgentCommand:
            if progress.project_id is None:
                raise ValueError("infrastructure_setup_project_missing")
            item_id = EntityId(_STONE_IDS[index])
            return ContributeCollectiveProject(
                project_id=EntityId(progress.project_id), item_id=item_id
            )

        return build

    actions = (
        SetupAction(0, actor, "setup-project-start", start),
        *(SetupAction(index + 1, actor, f"setup-contribute-{index}", contribute(index))
          for index in range(6)),
    )

    def resolve(progress: SetupProgress) -> Mapping[str, str]:
        if progress.asset_id is None:
            return {}
        return {"road-asset": progress.asset_id}

    return CausalFixtureSetup(
        config=config,
        actions=actions,
        resolve=resolve,
        force_collective_success=True,
    )


def _infrastructure_preset() -> CausalInterventionPreset:
    return CausalInterventionPreset(
        preset_id="infrastructure-removal@1",
        revision="1",
        fixture_id="collective-road-infrastructure",
        fork_tick=16,
        horizon=48,
        endpoint=EndpointSpec(
            endpoint_id="journeys_arrived_on_asset_edge",
            unit="events",
            revision="1",
        ),
        endpoint_method="causal-endpoint-v1",
        allowed_kinds=(InterventionKind.REMOVE_INFRASTRUCTURE,),
        aliases=("road-asset",),
        build_fixture=_infrastructure_fixture,
        description="Destroy one live by-ID infrastructure asset.",
    )


_PRESETS: Final[tuple[CausalInterventionPreset, ...]] = (
    _archive_preset(),
    _record_preset(),
    _technology_preset(),
    _membership_preset(),
    _mediation_preset(),
    _route_preset(),
    _disease_preset(),
    _infrastructure_preset(),
)
_BY_ID: Final[Mapping[str, CausalInterventionPreset]] = {
    preset.preset_id: preset for preset in _PRESETS
}


def list_causal_presets() -> tuple[CausalInterventionPreset, ...]:
    return _PRESETS


def get_causal_preset(preset_id: str) -> CausalInterventionPreset:
    if not isinstance(preset_id, str) or preset_id not in _BY_ID:
        raise KeyError(preset_id)
    return _BY_ID[preset_id]


def prepare_causal_design(
    preset: CausalInterventionPreset, seed: int
) -> ResolvedCausalDesign:
    """Resolve one zero-seed fixture configuration for design freezing."""
    fixture = preset.build_fixture(0)
    return ResolvedCausalDesign(
        descriptor=preset.descriptor(),
        fixture_config=fixture.config,
        endpoint_method=preset.endpoint_method,
    )


def resolve_reference_mark_digest() -> str:
    return _REFERENCE_MARK_DIGEST


def preset_target_limits(preset: CausalInterventionPreset) -> Sequence[str]:
    return preset.aliases
