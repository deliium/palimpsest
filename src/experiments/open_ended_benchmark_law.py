"""Formal rules, law, and evidence cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final, cast

from experiments.open_ended_benchmark_case_facts import (
    CaseFactError,
    fact_bool,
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

if TYPE_CHECKING:
    from agents.cognition.commons_governance_communication import CommonsFrame
    from agents.cognition.evidence_testimony_communication import EvidenceFrame
    from agents.cognition.formal_rule_communication import FormalRuleClaim
    from agents.cognition.legal_dispute_communication import DisputeFrame
    from experiments.open_ended_benchmark_execution import CaseDriver
    from simulation.runner_models import (
        DurableRecordsSpec,
        MediationMode,
        PopulationLifecycleSpec,
        SimulationRunnerConfig,
        StructuredCommitmentsSpec,
    )
    from world.actions import AgentCommand, Talk
    from world.communications import CommunicationRelation
    from world.identifiers import EntityId
    from world.models import AgentBody, Item, Location, Resource, Weather

_LOG: Final[logging.Logger] = logging.getLogger("experiments.open_ended_benchmark_law")

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]

_STAGES: Final[tuple[str, ...]] = (
    "habit",
    "expectation",
    "norm",
    "documented",
    "recognized_enforcement",
)


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _norm_stages(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    stages = tuple(str(item) for item in fact_sequence(observation, "law.rule_stages"))
    receipts = fact_sequence(observation, "law.cohort_receipts")
    ordered = stages == _STAGES[: len(stages)]
    passed = ordered and len(stages) >= len(_STAGES) and bool(receipts)
    return receipt(
        "formalized-norm-stages",
        observation,
        passed=passed,
        reason_code="ordered_stages" if passed else "stage_order_or_receipt_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="formal-rules",
    )


def _norm_revision(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    parents = fact_sequence(observation, "law.revision_parents")
    retained = fact_bool(observation, "law.earlier_version_retained")
    passed = bool(parents) and retained
    return receipt(
        "formalized-norm-revision",
        observation,
        passed=passed,
        reason_code="revision_lineage_retained"
        if passed
        else "revision_lineage_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="formal-rules-revisions",
    )


def _norm_social(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    resolved = fact_bool(observation, "law.prohibited_act_resolved")
    rejected = fact_bool(observation, "law.impossible_act_rejected")
    passed = resolved and rejected
    return receipt(
        "formalized-norm-social-not-physical",
        observation,
        passed=passed,
        reason_code="social_not_physical" if passed else "rule_changed_physics",
    )


def _contract_claims(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    claims = fact_sequence(observation, "law.contract_claims")
    proposals = fact_sequence(observation, "law.mediation_proposals")
    passed = bool(claims) and bool(proposals)
    return receipt(
        "contract-dispute-claims",
        observation,
        passed=passed,
        reason_code="claims_and_proposals" if passed else "claims_or_proposals_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="dispute-resolution",
    )


def _contract_follow_through(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    receipts = fact_sequence(observation, "law.follow_through_receipts")
    one_sided = fact_bool(observation, "law.one_sided_acceptance")
    passed = bool(receipts) and not one_sided
    return receipt(
        "contract-dispute-follow-through",
        observation,
        passed=passed,
        reason_code="voluntary_follow_through" if passed else "follow_through_missing",
    )


def _contract_no_enforcement(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    binding = fact_bool(observation, "law.binding_enforcement")
    forced = fact_bool(observation, "law.forced_transfer")
    passed = not binding and not forced
    return receipt(
        "contract-dispute-no-enforcement",
        observation,
        passed=passed,
        reason_code="no_enforcement" if passed else "enforcement_observed",
    )


def _evidence_delivery(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    deliveries = fact_sequence(observation, "law.deliveries")
    interpretations = fact_sequence(observation, "law.interpretations")
    passed = bool(deliveries) and bool(interpretations)
    return receipt(
        "fallible-evidence-delivery",
        observation,
        passed=passed,
        reason_code="delivery_retained" if passed else "delivery_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="evidence-testimony",
    )


def _evidence_inaccurate_record(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    mismatch = fact_bool(observation, "law.record_fact_mismatch")
    rewrote = fact_bool(observation, "law.record_rewrote_fact")
    passed = mismatch and not rewrote
    return receipt(
        "fallible-evidence-inaccurate-record",
        observation,
        passed=passed,
        reason_code="record_fallible" if passed else "record_truth_or_rewrite",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="durable-record",
    )


def _evidence_shared_root(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    shared = fact_sequence(observation, "law.shared_roots")
    independent = fact_sequence(observation, "law.independent_roots")
    passed = bool(shared) and not independent
    return receipt(
        "fallible-evidence-shared-root",
        observation,
        passed=passed,
        reason_code="shared_root_not_corroboration"
        if passed
        else "shared_root_miscounted",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="evidence-roots",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "formalized-norm-stages": _guard("formalized-norm-stages", _norm_stages),
    "formalized-norm-revision": _guard("formalized-norm-revision", _norm_revision),
    "formalized-norm-social-not-physical": _guard(
        "formalized-norm-social-not-physical", _norm_social
    ),
    "contract-dispute-claims": _guard("contract-dispute-claims", _contract_claims),
    "contract-dispute-follow-through": _guard(
        "contract-dispute-follow-through", _contract_follow_through
    ),
    "contract-dispute-no-enforcement": _guard(
        "contract-dispute-no-enforcement", _contract_no_enforcement
    ),
    "fallible-evidence-delivery": _guard(
        "fallible-evidence-delivery", _evidence_delivery
    ),
    "fallible-evidence-inaccurate-record": _guard(
        "fallible-evidence-inaccurate-record", _evidence_inaccurate_record
    ),
    "fallible-evidence-shared-root": _guard(
        "fallible-evidence-shared-root", _evidence_shared_root
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        get_case(case_id)
        for case_id in ("formalized-norm", "contract-dispute", "fallible-evidence")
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
# Controlled native fixtures
# ---------------------------------------------------------------------------

_LAW_LOCATION: Final[str] = "loc-law"
_LAW_COMMONS_LOCATION: Final[str] = "loc-common"
_LAW_STOCK: Final[str] = "res-water"
_LAW_GIFT: Final[str] = "item-law-gift"
_LAW_CONTRACT_ITEM: Final[str] = "item-law-contract"
_LAW_BODY_AGENTS: Final[Mapping[str, str]] = {
    "body-a": "agent-1",
    "body-b": "agent-2",
    "body-c": "agent-3",
    "body-d": "agent-4",
}


def _agent_for(body_id: str) -> str:
    return _LAW_BODY_AGENTS[body_id]


def _location(entity_id: str, *, capacity: int = 8) -> Location:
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
        adjacent=(),
        body_capacity=BodyCapacity(capacity),
        item_capacity=ItemCapacity(capacity * 2),
        base_temperature=TemperatureCelsius(20.0),
        shelter_factor=UnitInterval(0.0),
        visibility_factor=UnitInterval(1.0),
    )


def _body(
    entity_id: str,
    *,
    location_id: str,
    inventory: tuple[str, ...] = (),
) -> AgentBody:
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
        health=Health(100),
        hunger=Hunger(0),
        thirst=Thirst(0),
        fatigue=Fatigue(0),
        temperature=TemperatureCelsius(36.5),
        inventory=tuple(EntityId(item) for item in inventory),
        life_status=LifeStatus.ALIVE,
        carry_capacity=CarryCapacity(10),
    )


def _water(location_id: str) -> Resource:
    from world.identifiers import EntityId
    from world.models import Resource
    from world.values import ResourceKind

    return Resource(
        entity_id=EntityId(_LAW_STOCK),
        name="water",
        kind=ResourceKind.WATER,
        location_id=EntityId(location_id),
        quantity=64.0,
        maximum_quantity=64.0,
        regeneration_per_tick=1.0,
        unit="litres",
    )


def _weather(location_id: str) -> Weather:
    from world.identifiers import EntityId
    from world.models import Weather
    from world.values import WeatherCondition

    return Weather(
        location_id=EntityId(location_id), condition=WeatherCondition.CLEAR
    )


def _item(item_id: str, *, holder_id: str) -> Item:
    from world.identifiers import EntityId
    from world.models import Item
    from world.values import ItemKind, ItemLoad

    return Item(
        EntityId(item_id),
        "gift",
        ItemKind.MATERIAL,
        ItemLoad(1),
        holder_id=EntityId(holder_id),
    )


def _law_config(
    *,
    seed: int,
    horizon_ticks: int,
    body_ids: tuple[str, ...],
    item_ids: tuple[str, ...] = (),
    mediation_mode: MediationMode | None = None,
    durable_records: DurableRecordsSpec | None = None,
    structured_commitments: StructuredCommitmentsSpec | None = None,
    artifacts_enabled: bool = False,
    legal_disputes: bool = False,
) -> SimulationRunnerConfig:
    """Build a small case-specific world over the canonical reference base."""
    from agents.models import AgentId
    from experiments.reference_scenario import build_reference_scenario
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentCognitionSpec,
        AgentRunnerSpec,
        MortalityMode,
        RunnerStopPolicy,
        V4CapabilityFlags,
        WorldScenarioSpec,
        example_cultural_feature_provenance_spec,
    )
    from simulation.runner_models import (
        MediationMode as RuntimeMediationMode,
    )
    from world.identifiers import EntityId, WorldId, WorldRevision
    from world.models import default_physical_rules

    base = build_reference_scenario(seed=seed).config
    cultural = durable_records is not None
    v3_flags = (
        replace(base.v3_capability_flags, cultural_historical_memory=True)
        if cultural
        else base.v3_capability_flags
    )
    location = _LAW_LOCATION
    bodies = tuple(
        _body(
            body_id,
            location_id=location,
            inventory=(item_ids[0],) if item_ids and body_id == "body-a" else (),
        )
        for body_id in body_ids
    )
    items = tuple(
        _item(item_id, holder_id="body-a") for item_id in item_ids
    )
    configured_mediation = (
        RuntimeMediationMode.DISABLED
        if mediation_mode is None
        else mediation_mode
    )
    agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(_agent_for(body_id)),
            entity_id=EntityId(body_id),
            cognition=AgentCognitionSpec(
                agent_id=AgentId(_agent_for(body_id)),
                mediation_mode=configured_mediation,
            ),
        )
        for body_id in body_ids
    )
    scenario = WorldScenarioSpec(
        world_id=WorldId("world-open-ended-law"),
        revision=WorldRevision(0),
        physical_rules=default_physical_rules(),
        locations=(_location(location),),
        bodies=bodies,
        weather=(_weather(location),),
        items=items,
        resources=(_water(location),),
        artifacts=(),
    )
    return replace(
        base,
        seed=seed,
        scenario=scenario,
        agents=agents,
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        mortality_mode=MortalityMode.DISABLED,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        v3_capability_flags=v3_flags,
        v4_capability_flags=V4CapabilityFlags(legal_disputes=legal_disputes),
        durable_records=durable_records,
        structured_commitments=structured_commitments,
        artifacts_enabled=artifacts_enabled,
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        regions_migration=None,
        cultural_feature_provenance=(
            example_cultural_feature_provenance_spec() if cultural else None
        ),
    )


def _lifecycle(*, horizon_ticks: int) -> PopulationLifecycleSpec:
    from simulation.runner_models import (
        PopulationLifecycleSpec,
        default_lifespan_distribution_spec,
    )
    from world.lifecycle import LifecycleStageId, LifecycleStageThreshold

    lifespan = max(12, min(32, horizon_ticks + 4))
    return PopulationLifecycleSpec(
        lifespan_ticks=lifespan,
        stage_thresholds=(
            LifecycleStageThreshold(LifecycleStageId("infant"), 2),
            LifecycleStageThreshold(LifecycleStageId("juvenile"), 5),
            LifecycleStageThreshold(LifecycleStageId("adult"), lifespan - 1),
        ),
        dependent_until_stage=LifecycleStageId("juvenile"),
        demographic_policy_id="generational_interval_entry",
        demographic_policy_params={
            "interval_ticks": 2,
            "entries_per_interval": 1,
            "generation_length_ticks": 4,
            "name_prefix": "entrant",
            "cohort_id_prefix": "cohort",
            "spawn_location_ids": [_LAW_COMMONS_LOCATION],
        },
        max_population=12,
        natural_death_on_lifespan=True,
        lifespan_distribution=default_lifespan_distribution_spec(),
    )


def _formalized_norm_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    """Commons world plus formal rules, durable records and cohort admission."""
    from experiments.commons_governance_scenario import commons_governance_scenario
    from experiments.reference_scenario import build_reference_scenario
    from simulation.generational_models import GenerationalRunSpec
    from simulation.new_agent_initialization import (
        default_new_agent_initialization_spec,
    )
    from simulation.runner_models import (
        ArtifactInterpretationMode,
        MortalityMode,
        RunnerStopPolicy,
        SocialConventionMode,
        example_cultural_feature_provenance_spec,
        example_durable_records_spec,
    )
    from world.models import Item
    from world.values import ItemKind, ItemLoad

    base = build_reference_scenario(seed=seed).config
    definition = commons_governance_scenario(base, max_ticks=max(1, horizon_ticks))
    config = next(
        item.runner_config
        for item in definition.conditions
        if item.condition_id == "shared-pool-on"
    )
    agents = tuple(
        replace(
            agent,
            cognition=replace(
                agent.cognition,
                social_convention_mode=SocialConventionMode.DETERMINISTIC,
                artifact_interpretation_mode=(
                    ArtifactInterpretationMode.DETERMINISTIC
                ),
            ),
        )
        for agent in config.agents
    )
    scenario = replace(
        config.scenario,
        bodies=tuple(
            replace(
                body,
                inventory=(*body.inventory, _entity(_LAW_GIFT)),
            )
            if body.entity_id == _entity("body-a")
            else body
            for body in config.scenario.bodies
        ),
        items=(
            Item(
                _entity(_LAW_GIFT),
                "gift",
                ItemKind.MATERIAL,
                ItemLoad(1),
                holder_id=_entity("body-a"),
            ),
        ),
    )
    return replace(
        config,
        scenario=scenario,
        agents=agents,
        stop_policy=RunnerStopPolicy(
            max_ticks=horizon_ticks, stop_on_all_agents_terminal=False
        ),
        mortality_mode=MortalityMode.DISABLED,
        artifacts_enabled=False,
        durable_records=example_durable_records_spec(),
        population_lifecycle=_lifecycle(horizon_ticks=horizon_ticks),
        new_agent_initialization=default_new_agent_initialization_spec(),
        generational_run=GenerationalRunSpec(
            max_generation_index=None,
            stop_on_extinction=False,
            criterion_cadence_ticks=1,
        ),
        v3_capability_flags=replace(
            config.v3_capability_flags,
            generational_population=True,
            cultural_historical_memory=True,
        ),
        generational_narratives=None,
        regions_migration=None,
        cultural_feature_provenance=example_cultural_feature_provenance_spec(),
    )


def _entity(token: str) -> EntityId:
    from world.identifiers import EntityId

    return EntityId(token)


def resolve_case_fixture(
    assignment: OpenEndedAssignment,
) -> SimulationRunnerConfig | None:
    """Resolve this module's cases to case-specific legal native configs."""
    if assignment.case_id == "formalized-norm":
        return _formalized_norm_config(
            seed=assignment.seed, horizon_ticks=assignment.horizon_ticks
        )
    if assignment.case_id == "contract-dispute":
        from simulation.runner_models import (
            MediationMode,
            example_structured_commitments_spec,
        )

        return _law_config(
            seed=assignment.seed,
            horizon_ticks=assignment.horizon_ticks,
            body_ids=("body-a", "body-b"),
            item_ids=(_LAW_CONTRACT_ITEM,),
            mediation_mode=MediationMode.DETERMINISTIC,
            structured_commitments=example_structured_commitments_spec(),
            legal_disputes=True,
        )
    if assignment.case_id == "fallible-evidence":
        from simulation.runner_models import example_durable_records_spec

        return _law_config(
            seed=assignment.seed,
            horizon_ticks=assignment.horizon_ticks,
            body_ids=("body-a", "body-b", "body-c"),
            item_ids=(_LAW_CONTRACT_ITEM,),
            durable_records=example_durable_records_spec(),
            legal_disputes=True,
        )
    return None


# ---------------------------------------------------------------------------
# Controlled drivers
# ---------------------------------------------------------------------------


def case_driver(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return a controlled driver only for this module's mechanism lane."""
    if assignment.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
        return None
    if assignment.case_id == "formalized-norm":
        return FormalizedNormDriver()
    if assignment.case_id == "contract-dispute":
        return ContractDisputeDriver()
    if assignment.case_id == "fallible-evidence":
        return FallibleEvidenceDriver()
    return None


def _event_tick(event: object) -> int | None:
    tick = getattr(event, "tick", None)
    tick = getattr(tick, "value", tick)
    return tick if isinstance(tick, int) else None


def _event_id(event: object) -> str | None:
    event_id = getattr(event, "event_id", None)
    event_id = getattr(event_id, "value", event_id)
    return event_id if isinstance(event_id, str) else None


def _token(value: object) -> str:
    return str(getattr(value, "value", value))


def _talk(
    *,
    recipient: str,
    speaker: str,
    communication_id: str,
    relation: CommunicationRelation,
) -> Talk:
    from world.actions import Talk
    from world.communications import origin_utterance

    utterance = origin_utterance(
        text="law",
        speaker_id=_entity(speaker),
        communication_id=communication_id,
        relations=(relation,),
    )
    return Talk(recipient_id=_entity(recipient), utterance=utterance)


def _commons_talk(
    *,
    recipient: str,
    speaker: str,
    communication_id: str,
    frame: CommonsFrame,
) -> Talk:
    from agents.cognition.commons_governance_communication import (
        commons_frame_relation,
    )

    return _talk(
        recipient=recipient,
        speaker=speaker,
        communication_id=communication_id,
        relation=commons_frame_relation(frame),
    )


def _dispute_talk(
    *,
    recipient: str,
    speaker: str,
    communication_id: str,
    frame: DisputeFrame,
) -> Talk:
    from agents.cognition.legal_dispute_communication import (
        dispute_frame_relation,
    )

    return _talk(
        recipient=recipient,
        speaker=speaker,
        communication_id=communication_id,
        relation=dispute_frame_relation(frame),
    )


def _evidence_talk(
    *,
    recipient: str,
    speaker: str,
    communication_id: str,
    frame: EvidenceFrame,
) -> Talk:
    from agents.cognition.evidence_testimony_communication import (
        evidence_frame_relation,
    )

    return _talk(
        recipient=recipient,
        speaker=speaker,
        communication_id=communication_id,
        relation=evidence_frame_relation(frame),
    )


@dataclass(slots=True)
class _CommittedScan:
    events: list[object] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    resolutions: list[object] = field(default_factory=list)

    def refresh(self, runner: object) -> None:
        engine = getattr(runner, "engine", None)
        if engine is not None:
            for event in engine.export_events().events:
                event_id = _event_id(event)
                if event_id is None or event_id in self.seen:
                    continue
                self.seen.add(event_id)
                self.events.append(event)
        receipts = getattr(runner, "finalized_tick_receipts", ()) or ()
        self.resolutions = [
            resolution
            for receipt in receipts
            for resolution in getattr(receipt, "resolutions", ())
        ]

    def remember_result(self, result: object) -> None:
        receipts = getattr(result, "finalized_tick_receipts", ()) or ()
        self.resolutions = [
            resolution
            for receipt in receipts
            for resolution in getattr(receipt, "resolutions", ())
        ]


def _rule_stages(ledgers: Sequence[object] | None) -> tuple[str, ...]:
    present: set[str] = set()
    for ledger in ledgers or ():
        for rule in getattr(ledger, "rules", ()):
            for version in getattr(rule, "versions", ()):
                stage = getattr(getattr(version, "stage", None), "value", None)
                if stage in _STAGES:
                    present.add(stage)
    return tuple(stage for stage in _STAGES if stage in present)


def _revision_parents(ledgers: Sequence[object] | None) -> tuple[str, ...]:
    parents: list[str] = []
    for ledger in ledgers or ():
        for rule in getattr(ledger, "rules", ()):
            for version in getattr(rule, "versions", ()):
                parent = getattr(version, "supersedes_version_id", None)
                if isinstance(parent, str):
                    parents.append(parent)
    return tuple(sorted(set(parents)))


def _earlier_version_retained(ledgers: Sequence[object] | None) -> bool:
    for ledger in ledgers or ():
        for rule in getattr(ledger, "rules", ()):
            versions = tuple(getattr(rule, "versions", ()))
            if len(versions) < 2:
                continue
            ids = [getattr(version, "version_id", None) for version in versions]
            if ids[0] is not None and ids[0] in ids[1:]:
                continue
            if all(isinstance(item, str) for item in ids):
                return True
    return False


def _cohort_receipts(result: object) -> tuple[str, ...]:
    progress = getattr(result, "generational_progress", None)
    if progress is None:
        return ()
    rows: list[str] = []
    for row in getattr(progress, "cohorts", ()) or ():
        entry_tick = int(getattr(row, "entry_tick", 0))
        generation = int(getattr(row, "generation_index", 0))
        admitted = int(getattr(row, "admitted", 0))
        if admitted <= 0 or (entry_tick <= 0 and generation <= 0):
            continue
        rows.append(
            f"{getattr(row, 'cohort_id', 'cohort')}@{entry_tick}:{admitted}"
        )
    return tuple(sorted(rows))


def _prohibition_actions(ledgers: Sequence[object] | None) -> set[str]:
    actions: set[str] = set()
    for ledger in ledgers or ():
        for rule in getattr(ledger, "rules", ()):
            constraint = getattr(getattr(rule, "constraint", None), "value", None)
            action = getattr(rule, "action_token", None)
            if constraint == "prohibition" and isinstance(action, str):
                actions.add(action)
    return actions


def _command_group(command_kind: str) -> str:
    return {
        "drink": "feed",
        "eat": "feed",
    }.get(command_kind, command_kind)


def _has_applied_prohibition(
    ledgers: Sequence[object] | None, resolutions: Sequence[object]
) -> bool:
    prohibited = _prohibition_actions(ledgers)
    if not prohibited:
        return False
    for resolution in resolutions:
        status = getattr(getattr(resolution, "status", None), "value", None)
        command = getattr(resolution, "command_kind", None)
        if status == "applied" and isinstance(command, str):
            if _command_group(command) in prohibited:
                return True
    return False


def _has_rejected_command(
    resolutions: Sequence[object], command_kind: str
) -> bool:
    for resolution in resolutions:
        status = getattr(getattr(resolution, "status", None), "value", None)
        command = getattr(resolution, "command_kind", None)
        if status == "rejected" and command == command_kind:
            return True
    return False


def _formal_rule_talk(
    *,
    recipient: str,
    speaker: str,
    communication_id: str,
    claim: FormalRuleClaim,
) -> Talk:
    from agents.cognition.formal_rule_communication import (
        formal_rule_claim_relation,
    )
    from world.communications import CommunicationRelation

    return _talk(
        recipient=recipient,
        speaker=speaker,
        communication_id=communication_id,
        relation=CommunicationRelation(*formal_rule_claim_relation(claim)),
    )


@dataclass(slots=True)
class FormalizedNormDriver:
    """Author ordinary exchange, speech, inscription and physical probes."""

    _scan: _CommittedScan = field(default_factory=_CommittedScan)
    _artifact_ids: list[str] = field(default_factory=list)
    _runner: object | None = None

    def configure(self, runner: object) -> None:
        self._runner = runner

    def _refresh(self, runner: object) -> None:
        before = len(self._scan.events)
        self._scan.refresh(runner)
        for event in self._scan.events[before:]:
            details = getattr(event, "details", None)
            if type(details).__name__ == "ArtifactCreated":
                artifact = getattr(details, "artifact_id", None)
                token = _token(artifact) if artifact is not None else None
                if token is not None and token not in self._artifact_ids:
                    self._artifact_ids.append(token)

    def _commons_proposal_id(self, tick: int) -> str:
        from agents.cognition.commons_governance import commons_proposal_id

        return commons_proposal_id(
            stock_id=_entity(_LAW_STOCK),
            proposer_id=_entity("body-b"),
            topic="rest",
            peer_id=None,
            origin_tick=tick,
        )

    def _recognize_claim(self) -> FormalRuleClaim:
        from agents.cognition.formal_rule_communication import (
            FormalRuleAct,
            FormalRuleClaim,
        )
        from agents.cognition.formal_rules import (
            FormalRuleAuthorityKind,
            FormalRuleConstraintKind,
            FormalRuleScope,
            FormalRuleScopeKind,
            formal_rule_id,
            formal_rule_system_id,
        )

        scope = FormalRuleScope(FormalRuleScopeKind.PERSON, ("agent-1",))
        system = formal_rule_system_id(
            "agent-1", scope.digest, FormalRuleAuthorityKind.CUSTOM
        )
        rule = formal_rule_id(
            "agent-1",
            system,
            FormalRuleConstraintKind.OBLIGATION,
            "give",
            scope.digest,
        )
        return FormalRuleClaim(
            act=FormalRuleAct.RECOGNIZE,
            system_ref=system,
            rule_ref=rule,
            authority_kind=FormalRuleAuthorityKind.CUSTOM,
        )

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> AgentCommand:
        del proposed_command
        from agents.cognition.commons_governance_communication import (
            CommonsAct,
            CommonsFrame,
            CommonsTopic,
        )
        from world.actions import Drink, Give, Inscribe, Wait
        from world.artifacts import (
            ArtifactContent,
            ArtifactKind,
            DurableRecordGenre,
        )

        name = _token(agent_id)
        index = int(name.rsplit("-", 1)[-1]) if name[-1].isdigit() else 0
        runner = getattr(self, "_runner", None)
        if runner is None:
            return Wait()
        self._refresh(runner)
        body = {
            1: "body-a",
            2: "body-b",
            3: "body-c",
            4: "body-d",
        }.get(index)
        if body is None:
            return Wait()
        if tick == 1 and index == 1:
            return Give(_entity("body-b"), _entity(_LAW_GIFT))
        if tick == 2 and index == 2:
            return Give(_entity("body-a"), _entity(_LAW_GIFT))
        if tick == 3 and index == 2:
            return _commons_talk(
                recipient="body-a",
                speaker=body,
                communication_id="law-commons-propose",
                frame=CommonsFrame(
                    act=CommonsAct.PROPOSE,
                    topic=CommonsTopic.REST,
                    stock_id=_entity(_LAW_STOCK),
                ),
            )
        if tick == 4 and index == 3:
            return _commons_talk(
                recipient="body-a",
                speaker=body,
                communication_id="law-commons-support",
                frame=CommonsFrame(
                    act=CommonsAct.SUPPORT,
                    topic=CommonsTopic.REST,
                    stock_id=_entity(_LAW_STOCK),
                    proposal_id=self._commons_proposal_id(3),
                ),
            )
        if tick == 5 and index == 1:
            return Give(_entity("body-b"), _entity(_LAW_GIFT))
        if tick == 6 and index == 2:
            return Give(_entity("body-a"), _entity(_LAW_GIFT))
        if tick == 7 and index == 1:
            return Give(_entity("body-b"), _entity(_LAW_GIFT))
        if tick == 8 and index == 2:
            return Give(_entity("body-a"), _entity(_LAW_GIFT))
        if tick == 8 and index == 3:
            return Inscribe(
                kind=ArtifactKind.RECORD,
                content=ArtifactContent(marks=("wait",)),
                record_genre=DurableRecordGenre.INSTRUCTION,
            )
        if tick == 9 and index == 4:
            return Inscribe(
                kind=ArtifactKind.RECORD,
                content=ArtifactContent(marks=("give",)),
                record_genre=DurableRecordGenre.AGREEMENT,
            )
        if tick == 10 and index in (2, 3):
            claim = self._recognize_claim()
            return _formal_rule_talk(
                recipient="body-a",
                speaker=body,
                communication_id=f"law-recognize-{index}",
                claim=claim,
            )
        if tick == 12 and index == 1:
            return Drink(_entity(_LAW_STOCK))
        if tick == 13 and index == 1:
            return Give(_entity("body-b"), _entity("item-law-missing"))
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._runner = runner
        self._refresh(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        self._scan.remember_result(result)
        ledgers = getattr(result, "formal_rule_ledgers", ()) or ()
        stages = _rule_stages(ledgers)
        parents = _revision_parents(ledgers)
        retained = _earlier_version_retained(ledgers)
        cohorts = _cohort_receipts(result)
        if not stages:
            return {}
        facts: dict[str, object] = {
            "law.rule_stages": stages,
            "law.revision_parents": parents,
            "law.earlier_version_retained": retained,
            "law.prohibited_act_resolved": _has_applied_prohibition(
                ledgers, self._scan.resolutions
            ),
            "law.impossible_act_rejected": _has_rejected_command(
                self._scan.resolutions, "give"
            ),
            "law.cohort_receipts": cohorts,
        }
        return facts


@dataclass(slots=True)
class ContractDisputeDriver:
    """Author two attributed claims, two mediation proposals and follow-through."""

    _scan: _CommittedScan = field(default_factory=_CommittedScan)

    def configure(self, runner: object) -> None:
        del runner

    def _case_ref(self) -> str:
        from agents.cognition.legal_disputes import dispute_case_ref

        return dispute_case_ref(
            "contract-law-share", sorted(("agent-1", "agent-2"))
        )

    def _terms(self) -> tuple[str, ...]:
        return ("return_item",)

    def _mediation_proposal(self) -> CommunicationRelation:
        import hashlib

        from agents.cognition.mediation import MediationAct
        from agents.cognition.mediation_communication import encode_mediation_relation

        case_ref = hashlib.sha256(b"contract-law-share").hexdigest()
        return encode_mediation_relation(
            act=MediationAct.PROPOSE_COMPROMISE,
            case_ref=case_ref,
            revision=0,
            subject_token="contract_law_share",
            action_token="give",
            proposed_entity=_entity("body-a"),
            item_token=_LAW_CONTRACT_ITEM,
            quantity=1,
            terms=self._terms(),
        )

    def _claim(self, *, affirmative: bool, party_ref: str) -> DisputeFrame:
        from agents.cognition.legal_dispute_communication import (
            DisputeAct,
            DisputeFrame,
        )
        from agents.cognition.legal_disputes import (
            DisputeClaimPolarity,
            DisputeClaimRole,
            DisputeKind,
            DisputeSubjectKind,
        )

        return DisputeFrame(
            act=DisputeAct.CLAIM,
            case_ref=self._case_ref(),
            role=DisputeClaimRole.CLAIM,
            kind=DisputeKind.CONTRACT_INTERPRETATION,
            polarity=(
                DisputeClaimPolarity.AFFIRM
                if affirmative
                else DisputeClaimPolarity.DENY
            ),
            party_ref=party_ref,
            subject_kind=DisputeSubjectKind.UNSPECIFIED,
            subject_token="contract-law-share",
        )

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> AgentCommand:
        del proposed_command
        from world.actions import Give, Wait

        name = _token(agent_id)
        index = int(name.rsplit("-", 1)[-1]) if name[-1].isdigit() else 0
        if tick == 1 and index == 1:
            frame = self._claim(affirmative=True, party_ref="body-a")
            return _dispute_talk(
                recipient="body-b",
                speaker="body-a",
                communication_id="law-claim-a",
                frame=frame,
            )
        if tick == 2 and index == 2:
            frame = self._claim(affirmative=False, party_ref="body-b")
            return _dispute_talk(
                recipient="body-a",
                speaker="body-b",
                communication_id="law-claim-b",
                frame=frame,
            )
        if tick == 3 and index == 2:
            return _talk(
                recipient="body-a",
                speaker="body-b",
                communication_id="law-mediation-proposal",
                relation=self._mediation_proposal(),
            )
        if tick == 5 and index == 1:
            return Give(_entity("body-b"), _entity(_LAW_CONTRACT_ITEM))
        if tick == 6 and index == 2:
            return Give(_entity("body-a"), _entity(_LAW_CONTRACT_ITEM))
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._scan.refresh(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        self._scan.remember_result(result)
        claims: list[str] = []
        proposals: list[str] = []
        accepts: dict[str, set[str]] = {}
        for ledger in getattr(result, "dispute_ledgers", ()) or ():
            for claim in getattr(ledger, "claims", ()):
                claim_ref = getattr(claim, "claim_ref", None)
                if isinstance(claim_ref, str):
                    claims.append(claim_ref)
            for resolution in getattr(ledger, "resolutions", ()):
                ref = getattr(resolution, "resolution_ref", None)
                if isinstance(ref, str):
                    proposals.append(ref)
            for response in getattr(ledger, "resolution_responses", ()):
                if getattr(getattr(response, "kind", None), "value", None) != "accept":
                    continue
                if not getattr(response, "active", False):
                    continue
                ref = getattr(response, "resolution_ref", None)
                party = getattr(response, "party_id", None)
                if isinstance(ref, str) and isinstance(party, str):
                    accepts.setdefault(ref, set()).add(party)
        for ledger in getattr(result, "mediation_ledgers", ()) or ():
            for recommendation in getattr(ledger, "recommendations", ()):
                ref = getattr(recommendation, "recommendation_id", None)
                if isinstance(ref, str):
                    proposals.append(ref)
        follow_through: list[str] = []
        taken = False
        binding = False
        for event in self._scan.events:
            details = getattr(event, "details", None)
            name = type(details).__name__
            if name == "Given":
                event_id = _event_id(event)
                if event_id is not None:
                    follow_through.append(event_id)
            elif name == "Taken":
                taken = True
        for ledger in getattr(result, "dispute_ledgers", ()) or ():
            for resolution in getattr(ledger, "resolutions", ()):
                status = getattr(getattr(resolution, "status", None), "value", None)
                if status in {"enforced", "binding", "imposed"}:
                    binding = True
        one_sided = any(len(parties) == 1 for parties in accepts.values())
        facts: dict[str, object] = {
            "law.contract_claims": tuple(sorted(set(claims))),
            "law.mediation_proposals": tuple(sorted(set(proposals))),
            "law.follow_through_receipts": tuple(sorted(set(follow_through))),
            "law.one_sided_acceptance": one_sided,
            "law.binding_enforcement": binding,
            "law.forced_transfer": taken,
        }
        if not claims or not proposals:
            return {}
        return facts


@dataclass(slots=True)
class FallibleEvidenceDriver:
    """Author a conflicting durable mark plus shared-root retellings."""

    _scan: _CommittedScan = field(default_factory=_CommittedScan)
    _artifact_id: str | None = None
    _record_claim: str = "holder_body_law_a"
    _runner: object | None = None
    _actual_recipient: str = "body-b"
    _deliveries: set[str] = field(default_factory=set)
    _interpretations: set[str] = field(default_factory=set)
    _shared: set[str] = field(default_factory=set)
    _independent: set[str] = field(default_factory=set)

    def _accumulate(self, ledgers: object) -> None:
        for ledger in cast(Sequence[object], ledgers or ()):
            for source in getattr(ledger, "sources", ()):
                source_id = getattr(source, "source_id", None)
                kind = getattr(getattr(source, "source_kind", None), "value", None)
                reference = getattr(
                    getattr(source, "reference_kind", None), "value", None
                )
                if not isinstance(source_id, str):
                    continue
                if kind not in {
                    "artifact",
                    "written_record",
                    "witness_testimony",
                } and reference not in {
                    "artifact",
                    "durable_record",
                    "observed_communication",
                }:
                    continue
                self._deliveries.add(source_id)
            for item in getattr(ledger, "items", ()):
                item_id = getattr(item, "item_id", None)
                if isinstance(item_id, str):
                    self._interpretations.add(item_id)
            roots: dict[str, list[bool]] = {}
            for testimony in getattr(ledger, "testimony", ()):
                root = getattr(testimony, "root_ref", None)
                if not isinstance(root, str):
                    continue
                roots.setdefault(root, []).append(
                    bool(getattr(testimony, "independently_evidenced", False))
                )
            for root, rows in roots.items():
                if len(rows) >= 2:
                    self._shared.add(root)
                if any(rows):
                    self._independent.add(root)

    def configure(self, runner: object) -> None:
        self._runner = runner

    def _refresh(self, runner: object) -> None:
        before = len(self._scan.events)
        self._scan.refresh(runner)
        for event in self._scan.events[before:]:
            details = getattr(event, "details", None)
            if type(details).__name__ == "ArtifactCreated":
                artifact = getattr(details, "artifact_id", None)
                if artifact is not None:
                    self._artifact_id = _token(artifact)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> AgentCommand:
        del proposed_command
        from agents.cognition.evidence_testimony import (
            EvidenceInterpretationKind,
            EvidenceTestimonyChannel,
        )
        from agents.cognition.evidence_testimony_communication import (
            EvidenceAct,
            EvidenceFrame,
        )
        from world.actions import Give, Inscribe, Wait
        from world.artifacts import (
            ArtifactContent,
            ArtifactKind,
            DurableRecordGenre,
        )

        name = _token(agent_id)
        index = int(name.rsplit("-", 1)[-1]) if name[-1].isdigit() else 0
        runner = getattr(self, "_runner", None)
        if runner is None:
            return Wait()
        self._refresh(runner)
        if tick == 1 and index == 1:
            return Give(_entity("body-b"), _entity(_LAW_CONTRACT_ITEM))
        if tick == 2 and index == 3:
            return Inscribe(
                kind=ArtifactKind.RECORD,
                content=ArtifactContent(marks=(self._record_claim,)),
                record_genre=DurableRecordGenre.AGREEMENT,
            )
        if tick == 4 and index == 2 and self._artifact_id is not None:
            return _evidence_talk(
                recipient="body-a",
                speaker="body-b",
                communication_id="law-interpret",
                frame=EvidenceFrame(
                    act=EvidenceAct.INTERPRET,
                    subject_token=self._artifact_id,
                    interpretation=EvidenceInterpretationKind.SUPPORTS,
                    reference_id=self._artifact_id,
                    confidence_band="mid",
                ),
            )
        if tick == 5 and index == 2:
            return _evidence_talk(
                recipient="body-a",
                speaker="body-b",
                communication_id="law-testify-b",
                frame=EvidenceFrame(
                    act=EvidenceAct.TESTIFY,
                    subject_token="contract-law-share",
                    testimony_channel=EvidenceTestimonyChannel.COMMUNICATED,
                    witness_id="body-b",
                    root_ref="shared-root-1",
                    confidence_band="mid",
                ),
            )
        if tick == 6 and index == 3:
            return _evidence_talk(
                recipient="body-a",
                speaker="body-c",
                communication_id="law-testify-c",
                frame=EvidenceFrame(
                    act=EvidenceAct.TESTIFY,
                    subject_token="contract-law-share",
                    testimony_channel=EvidenceTestimonyChannel.COMMUNICATED,
                    witness_id="body-c",
                    root_ref="shared-root-1",
                    confidence_band="low",
                ),
            )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._runner = runner
        self._refresh(runner)
        export = getattr(runner, "export_evidence_ledgers", None)
        if callable(export):
            self._accumulate(export())
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        self._scan.remember_result(result)
        self._accumulate(getattr(result, "evidence_ledgers", ()) or ())
        deliveries = sorted(self._deliveries)
        interpretations = sorted(self._interpretations)
        shared = self._shared
        independent = self._independent
        given_holder: str | None = None
        for event in self._scan.events:
            details = getattr(event, "details", None)
            if type(details).__name__ != "Given":
                continue
            item = getattr(details, "item_id", None)
            if item is None or _token(item) != _LAW_CONTRACT_ITEM:
                continue
            holder = getattr(details, "resulting_holder_id", None)
            if holder is not None:
                given_holder = _token(holder)
        claimed_holder = self._record_claim.removeprefix("holder_").replace(
            "_", "-"
        )
        mismatch = given_holder is not None and given_holder != claimed_holder
        rewrote = (
            given_holder is not None
            and given_holder != self._actual_recipient
        )
        facts: dict[str, object] = {}
        if deliveries:
            facts["law.deliveries"] = tuple(sorted(set(deliveries)))
        if interpretations:
            facts["law.interpretations"] = tuple(sorted(set(interpretations)))
        if given_holder is not None:
            facts["law.record_fact_mismatch"] = mismatch
            facts["law.record_rewrote_fact"] = rewrote
        if shared:
            facts["law.shared_roots"] = tuple(sorted(shared))
            facts["law.independent_roots"] = tuple(sorted(independent))
        return facts
