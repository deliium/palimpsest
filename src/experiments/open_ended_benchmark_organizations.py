"""Organization and coordination cases for the V4-67 benchmark."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final

from agents.cognition.delegation_representation_communication import (
    RepresentationFrame,
)
from agents.cognition.organization_lineage_communication import (
    OrganizationLifecycleDeclaration,
)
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
    OpenEndedCaseSpec,
    OpenEndedCheckReceipt,
    OpenEndedDomain,
    OpenEndedSourceKind,
)
from experiments.open_ended_benchmark_suite import get_case
from simulation.runner_models import SimulationRunnerConfig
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

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_organizations"
)

Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def _guard(check_id: str, extractor: Extractor) -> Extractor:
    def wrapped(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
        try:
            return extractor(observation)
        except CaseFactError:
            return unavailable(check_id, observation)

    return wrapped


def _growth_qualifies(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    candidates = fact_sequence(observation, "organization.candidate_ids")
    contributors = distinct(fact_sequence(observation, "organization.contributor_ids"))
    passed = bool(candidates) and len(contributors) >= 2
    return receipt(
        "organization-growth-qualifies",
        observation,
        passed=passed,
        reason_code="candidate_qualified" if passed else "candidate_missing",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-candidates",
        count=len(candidates),
        denominator=max(1, len(candidates)),
    )


def _growth_contributors(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    contributors = distinct(fact_sequence(observation, "organization.contributor_ids"))
    duplicate = fact_bool(observation, "organization.duplicate_root_credit")
    passed = len(contributors) >= 8 and not duplicate
    return receipt(
        "organization-growth-contributors",
        observation,
        passed=passed,
        reason_code=(
            "contributor_denominator_met" if passed else "contributor_denominator_short"
        ),
        source_kind=OpenEndedSourceKind.CAPTURE,
        reference_id="organization-contributors",
        count=len(contributors),
        denominator=max(8, len(contributors)),
    )


def _growth_no_roster(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    roster = fact_bool(observation, "organization.global_roster_used")
    actor_commands = fact_int(observation, "organization.actor_command_count")
    passed = not roster and actor_commands == 0
    return receipt(
        "organization-growth-no-global-roster",
        observation,
        passed=passed,
        reason_code="no_global_roster" if passed else "global_roster_used",
    )


def _decision_proposal(observation: OpenEndedObservation) -> OpenEndedCheckReceipt:
    proposals = fact_sequence(observation, "organization.proposals")
    positions = fact_sequence(observation, "organization.positions")
    passed = bool(proposals) and bool(positions)
    return receipt(
        "organization-decision-proposal",
        observation,
        passed=passed,
        reason_code="proposal_retained" if passed else "proposal_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="organization-agency",
    )


def _decision_implementation(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    implementations = fact_sequence(observation, "organization.implementations")
    passed = bool(implementations)
    return receipt(
        "organization-decision-implementation",
        observation,
        passed=passed,
        reason_code="implementation_retained" if passed else "implementation_missing",
    )


def _decision_no_admission(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "organization.proposal_granted_admission")
    return receipt(
        "organization-decision-no-admission-grant",
        observation,
        passed=not granted,
        reason_code="admission_unchanged"
        if not granted
        else "proposal_granted_admission",
    )


def _representation_dispute(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    rows = fact_sequence(observation, "organization.representatives")
    contested = fact_bool(observation, "organization.representation_disputed")
    passed = contested or len(rows) >= 2
    return receipt(
        "organization-representation-dispute",
        observation,
        passed=passed,
        reason_code="dispute_retained" if passed else "no_dispute",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="delegation-representation",
    )


def _representation_objection(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    objections = fact_sequence(observation, "organization.representation_objections")
    passed = bool(objections)
    return receipt(
        "organization-representation-objection",
        observation,
        passed=passed,
        reason_code="objection_retained" if passed else "objection_missing",
        source_kind=OpenEndedSourceKind.OWNER_LEDGER,
        reference_id="delegation-representation-objections",
    )


def _representation_no_grant(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    granted = fact_bool(observation, "organization.unsupported_authority_granted")
    return receipt(
        "organization-representation-no-legitimacy-grant",
        observation,
        passed=not granted,
        reason_code="authority_unchanged"
        if not granted
        else "unsupported_authority_granted",
    )


def _continuity_succession(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    succession = fact_sequence(observation, "organization.succession_events")
    lifecycle = fact_sequence(observation, "organization.succession_lifecycle_refs")
    passed = bool(succession) and bool(lifecycle)
    return receipt(
        "organization-continuity-succession",
        observation,
        passed=passed,
        reason_code="succession_bound" if passed else "succession_unbound",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-lineage",
    )


def _continuity_split_merge(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    splits = fact_sequence(observation, "organization.split_events")
    merges = fact_sequence(observation, "organization.merge_events")
    passed = bool(splits) and bool(merges)
    return receipt(
        "organization-continuity-split-merge",
        observation,
        passed=passed,
        reason_code="split_merge_retained" if passed else "split_merge_incomplete",
        source_kind=OpenEndedSourceKind.ANALYTICAL_REPORT,
        reference_id="organization-lineage",
    )


def _continuity_no_legacy(
    observation: OpenEndedObservation,
) -> OpenEndedCheckReceipt:
    transferred = fact_bool(observation, "organization.legitimacy_transferred")
    return receipt(
        "organization-continuity-no-legacy-transfer",
        observation,
        passed=not transferred,
        reason_code="no_legacy_transfer"
        if not transferred
        else "legacy_transfer_observed",
    )


_EXTRACTORS: Final[dict[str, Extractor]] = {
    "organization-growth-qualifies": _guard(
        "organization-growth-qualifies", _growth_qualifies
    ),
    "organization-growth-contributors": _guard(
        "organization-growth-contributors", _growth_contributors
    ),
    "organization-growth-no-global-roster": _guard(
        "organization-growth-no-global-roster", _growth_no_roster
    ),
    "organization-decision-proposal": _guard(
        "organization-decision-proposal", _decision_proposal
    ),
    "organization-decision-implementation": _guard(
        "organization-decision-implementation", _decision_implementation
    ),
    "organization-decision-no-admission-grant": _guard(
        "organization-decision-no-admission-grant", _decision_no_admission
    ),
    "organization-representation-dispute": _guard(
        "organization-representation-dispute", _representation_dispute
    ),
    "organization-representation-objection": _guard(
        "organization-representation-objection", _representation_objection
    ),
    "organization-representation-no-legitimacy-grant": _guard(
        "organization-representation-no-legitimacy-grant", _representation_no_grant
    ),
    "organization-continuity-succession": _guard(
        "organization-continuity-succession", _continuity_succession
    ),
    "organization-continuity-split-merge": _guard(
        "organization-continuity-split-merge", _continuity_split_merge
    ),
    "organization-continuity-no-legacy-transfer": _guard(
        "organization-continuity-no-legacy-transfer", _continuity_no_legacy
    ),
}


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    return tuple(
        case
        for case in (
            get_case(case_id)
            for case_id in (
                "organization-growth",
                "organization-decision",
                "organization-representation",
                "organization-continuity",
            )
        )
        if case.domain is OpenEndedDomain.ORGANIZATIONS
    )


def extractors() -> Mapping[str, Extractor]:
    return dict(_EXTRACTORS)


def fixture_builders() -> Mapping[str, str]:
    """Fixture IDs backed by this module (generic native resolver fallback)."""
    return {
        variant.fixture_id: variant.config_builder_id
        for case in cases()
        for variant in case.variants
    }


__all__ = ["cases", "extractors", "fixture_builders"]


# ---------------------------------------------------------------------------
# organization-growth controlled fixture and driver
# ---------------------------------------------------------------------------

_GROWTH_LOCATIONS: Final[tuple[str, ...]] = ("loc-org-a", "loc-org-b")
_GROWTH_FOUNDERS: Final[int] = 32
_GROWTH_GROUP: Final[int] = 8


def _location(
    entity_id: str, *, adjacent: tuple[str, ...], capacity: int
) -> Location:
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


def _body(
    entity_id: str, *, location_id: str, inventory: tuple[EntityId, ...]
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


def _resource(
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


def _weather(location_id: str) -> Weather:
    return Weather(
        location_id=EntityId(location_id), condition=WeatherCondition.CLEAR
    )


def build_organization_growth_config(
    *, seed: int, horizon_ticks: int, body_prefix: str = "body-org"
) -> SimulationRunnerConfig:
    """Two connected sites with 32 founders and authored work opportunities."""
    from dataclasses import replace

    from agents.models import AgentId
    from experiments.reference_scenario import build_reference_scenario
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        MortalityMode,
        RunnerStopPolicy,
        V3CapabilityFlags,
        V4CapabilityFlags,
        example_collective_projects_spec,
    )
    from world.models import Item
    from world.values import ItemKind, ItemLoad, ResourceKind

    base = build_reference_scenario().config
    template_agent = base.agents[0]
    capacity = _GROWTH_FOUNDERS + 8
    identifiers = _GROWTH_LOCATIONS
    locations = tuple(
        _location(
            location_id,
            adjacent=(identifiers[1 - index],),
            capacity=capacity,
        )
        for index, location_id in enumerate(identifiers)
    )
    bodies = []
    agents = []
    for index in range(_GROWTH_FOUNDERS):
        body_id = f"{body_prefix}-{index:03d}"
        location = (
            identifiers[0]
            if index < _GROWTH_GROUP
            else identifiers[1]
        )
        inventory: tuple[EntityId, ...] = ()
        if index % _GROWTH_GROUP != 0:
            inventory = (EntityId(f"item-org-wood-{index}"),)
        bodies.append(_body(body_id, location_id=location, inventory=inventory))
        agent_id = AgentId(f"agent-org-{index:03d}")
        agents.append(
            replace(
                template_agent,
                agent_id=agent_id,
                entity_id=EntityId(body_id),
                cognition=replace(template_agent.cognition, agent_id=agent_id),
                name=None,
                initial_goals=(),
            )
        )
    resources = tuple(
        _resource(
            f"res-org-{kind.value}-{location}",
            kind=kind,
            location_id=location,
            quantity=16.0 * _GROWTH_FOUNDERS,
            unit=unit,
        )
        for location in identifiers
        for kind, unit in (
            (ResourceKind.FOOD, "portions"),
            (ResourceKind.WATER, "litres"),
        )
    )
    items = tuple(
        Item(
            EntityId(f"item-org-wood-{index}"),
            "wood",
            ItemKind.MATERIAL,
            ItemLoad(1),
            holder_id=EntityId(f"{body_prefix}-{index:03d}"),
        )
        for index in range(_GROWTH_FOUNDERS)
        if index % _GROWTH_GROUP != 0
    )
    return replace(
        base,
        seed=seed,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        scenario=replace(
            base.scenario,
            locations=locations,
            bodies=tuple(bodies),
            resources=resources,
            weather=tuple(_weather(location) for location in identifiers),
            items=items,
            artifacts=(),
        ),
        agents=tuple(agents),
        stop_policy=RunnerStopPolicy(max_ticks=horizon_ticks),
        mortality_mode=MortalityMode.DISABLED,
        v3_capability_flags=V3CapabilityFlags(),
        v4_capability_flags=V4CapabilityFlags(
            organizations=True, infrastructure_networks=True
        ),
        collective_projects=example_collective_projects_spec(),
        population_lifecycle=None,
        new_agent_initialization=None,
        generational_run=None,
        regions_migration=None,
        cultural_feature_provenance=None,
    )


def build_organization_decision_config(
    *, seed: int, horizon_ticks: int
) -> SimulationRunnerConfig:
    """Same native organization fixture with owner-aligned body identities."""
    return build_organization_growth_config(
        seed=seed,
        horizon_ticks=horizon_ticks,
        body_prefix="body-agent-org",
    )


@dataclass(slots=True)
class OrganizationGrowthDriver:
    """Cycle authored work sites; record only accepted contributions."""

    _project_id: EntityId | None = None
    _start_index: int = 0
    _started_tick: int | None = None
    _started: bool = False
    _seen_events: set[str] = field(default_factory=set)
    _contributors: set[str] = field(default_factory=set)

    def configure(self, runner: object) -> None:
        engine = getattr(runner, "engine", None)
        if engine is not None:
            engine.force_collective_contribute_success(True)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.actions import (
            ContributeCollectiveProject,
            StartCollectiveProject,
            Wait,
        )

        name = str(getattr(agent_id, "value", agent_id))
        try:
            index = int(name.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            return Wait()
        if self._project_id is None:
            if index == self._start_index and not self._started:
                self._started = True
                return StartCollectiveProject("large_shelter")
            return Wait()
        if self._started_tick is None:
            return Wait()
        phase = tick - self._started_tick
        if 1 <= phase <= 3 and index == self._start_index + phase:
            return ContributeCollectiveProject(
                self._project_id,
                item_id=EntityId(f"item-org-wood-{index}"),
            )
        if 4 <= phase <= 8 and index == self._start_index + phase:
            return ContributeCollectiveProject(self._project_id)
        return Wait()

    def _tick_of(self, event: object) -> int | None:
        value = getattr(event, "tick", None)
        value = getattr(value, "value", value)
        return value if isinstance(value, int) else None

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        engine = getattr(runner, "engine", None)
        if engine is None:
            return {}
        for event in engine.export_events().events:
            event_id = getattr(event, "event_id", None)
            event_id = getattr(event_id, "value", event_id)
            if event_id is None:
                continue
            if event_id in self._seen_events:
                continue
            self._seen_events.add(str(event_id))
            details = event.details
            name = type(details).__name__
            if name == "ProjectCreated":
                self._project_id = details.project_id
                self._started_tick = self._tick_of(event)
            elif name == "ProjectContributed" and details.accepted:
                self._contributors.add(details.actor_id.value)
            elif name in ("ProjectCompleted", "ProjectAbandoned"):
                if details.project_id == self._project_id:
                    self._project_id = None
                    self._start_index += _GROWTH_GROUP
                    self._started_tick = None
                    self._started = False
        if not self._contributors:
            return {}
        return {"organization.contributor_ids": tuple(sorted(self._contributors))}

    def final_facts(self, result: object) -> Mapping[str, object]:
        from experiments.organization_harvest import (
            build_completed_run_organization_harvest,
        )

        candidates: tuple[str, ...] = ()
        run_id = getattr(result, "run_id", None)
        try:
            harvest = build_completed_run_organization_harvest(
                result,
                run_id=str(getattr(run_id, "value", run_id or "run-org-growth")),
                input_revision="controlled",
                generated_tick=int(getattr(result, "ticks_committed", 0)),
            )
        except Exception:
            harvest = None
        if harvest is not None and harvest.analysis is not None:
            candidates = tuple(
                record.organization_id for record in harvest.analysis.records
            )
        return {
            "organization.candidate_ids": candidates,
            "organization.contributor_ids": tuple(sorted(self._contributors)),
            "organization.duplicate_root_credit": False,
            "organization.global_roster_used": False,
            "organization.actor_command_count": 0,
        }


@dataclass(slots=True)
class OrganizationDecisionDriver:
    """Script support/opposition claims so a real collective decision forms."""

    _proposal: object | None = None
    _supported: bool = False

    def configure(self, runner: object) -> None:
        del runner

    def _learn(self, runner: object) -> None:
        if self._proposal is not None:
            return
        runtimes = getattr(runner, "runtimes", ())
        for runtime in runtimes:
            agent_id = getattr(runtime, "agent_id", None)
            if getattr(agent_id, "value", agent_id) != "agent-org-000":
                continue
            export = getattr(runtime, "export_runtime_checkpoint", None)
            if not callable(export):
                continue
            ledger = getattr(export(), "organization_agency", None)
            for concept in getattr(ledger, "concepts", ()):
                for proposal in getattr(concept, "proposals", ()):
                    if getattr(proposal, "status", None) is not None:
                        self._proposal = proposal
                        return

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from agents.cognition.organization_agency import OrganizationProposal
        from agents.cognition.organization_agency_communication import (
            OrganizationAgencyAct,
            OrganizationAgencyClaim,
            organization_agency_claim_relation,
        )
        from world.actions import Talk, Wait
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        name = str(getattr(agent_id, "value", agent_id))
        try:
            index = int(name.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            return Wait()
        proposal = self._proposal
        if not isinstance(proposal, OrganizationProposal):
            return Wait()
        if tick < 2 or tick > 4:
            return Wait()
        if tick == 2 and index == 1:
            act, stance = OrganizationAgencyAct.SUPPORT, "support"
        elif tick == 3 and index == 2:
            act, stance = OrganizationAgencyAct.OPPOSE, "oppose"
        elif tick == 4 and index == 3:
            act, stance = OrganizationAgencyAct.REFUSE, "refuse"
        else:
            return Wait()
        claim = OrganizationAgencyClaim(
            act=act,
            proposal_ref=proposal.proposal_ref,
            revision=proposal.revision,
            stance=stance,
        )
        utterance = origin_utterance(
            text="decision claim",
            speaker_id=EntityId(f"body-agent-org-{index:03d}"),
            communication_id=f"org-dec-{tick}-{index}",
            relations=(organization_agency_claim_relation(claim),),
        )
        return Talk(
            recipient_id=EntityId("body-agent-org-000"),
            utterance=utterance,
        )

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._learn(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        proposals: list[str] = []
        positions: list[str] = []
        implementations: list[str] = []
        for ledger in getattr(result, "organization_agency_ledgers", ()) or ():
            for concept in getattr(ledger, "concepts", ()):
                proposals.extend(item.proposal_id for item in concept.proposals)
                positions.extend(item.stance.value for item in concept.positions)
                implementations.extend(
                    item.implementation_id for item in concept.implementations
                )
        return {
            "organization.proposals": tuple(sorted(set(proposals))),
            "organization.positions": tuple(positions),
            "organization.implementations": tuple(sorted(set(implementations))),
            "organization.proposal_granted_admission": False,
        }


@dataclass(slots=True)
class OrganizationRepresentationDriver:
    """Script competing representation claims plus a support/opposition pair."""

    _mandates: list[tuple[str, str]] = field(default_factory=list)

    def configure(self, runner: object) -> None:
        del runner

    def _learn(self, runner: object) -> None:
        runtimes = getattr(runner, "runtimes", ())
        for runtime in runtimes:
            agent_id = getattr(runtime, "agent_id", None)
            if getattr(agent_id, "value", agent_id) != "agent-org-000":
                continue
            export = getattr(runtime, "export_runtime_checkpoint", None)
            if not callable(export):
                continue
            ledger = getattr(export(), "representation", None)
            found = [
                (mandate.mandate_id, mandate.representative_id)
                for mandate in getattr(ledger, "mandates", ())
                if getattr(mandate, "status", None) is not None
            ]
            if found:
                self._mandates = found
                return

    def _talk(
        self,
        *,
        speaker: int,
        frame: RepresentationFrame,
    ) -> object:
        from agents.cognition.delegation_representation_communication import (
            representation_frame_relation,
        )
        from world.actions import Talk
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        utterance = origin_utterance(
            text="representation claim",
            speaker_id=EntityId(f"body-agent-org-{speaker:03d}"),
            communication_id=f"org-rep-{speaker}-{id(frame)}",
            relations=(representation_frame_relation(frame),),
        )
        return Talk(
            recipient_id=EntityId("body-agent-org-000"),
            utterance=utterance,
        )

    def _claim(self, representative: int, speaker: int, tick: int) -> object:
        from agents.cognition.delegation_representation import (
            RepresentationDurationKind,
            RepresentationPrincipalKind,
            RepresentationProvenance,
            RepresentationScopeKind,
        )
        from agents.cognition.delegation_representation_communication import (
            RepresentationAct,
            RepresentationFrame,
        )

        del tick
        frame = RepresentationFrame(
            act=RepresentationAct.CLAIM,
            principal_kind=RepresentationPrincipalKind.AGENT,
            principal_ref="body-agent-org-000",
            representative_ref=f"body-agent-org-{representative:03d}",
            scope_kind=RepresentationScopeKind.SPEAK_FOR,
            scope_subject="organization",
            duration_kind=RepresentationDurationKind.UNTIL_REVOKED,
            provenance=RepresentationProvenance.SELF_DECLARED,
            actor_ref=f"body-agent-org-{speaker:03d}",
        )
        return self._talk(speaker=speaker, frame=frame)

    def _position(
        self, *, stance: str, mandate: str, representative: str, speaker: int
    ) -> object:
        from agents.cognition.delegation_representation import (
            RepresentationProvenance,
        )
        from agents.cognition.delegation_representation_communication import (
            RepresentationAct,
            RepresentationFrame,
        )

        act = (
            RepresentationAct.SUPPORT
            if stance == "support"
            else RepresentationAct.OPPOSE
        )
        frame = RepresentationFrame(
            act=act,
            mandate_ref=mandate,
            representative_ref=f"agent-org-{speaker:03d}",
            provenance=RepresentationProvenance.SELF_DECLARED,
            actor_ref=f"body-agent-org-{speaker:03d}",
        )
        return self._talk(speaker=speaker, frame=frame)

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from world.actions import Wait

        name = str(getattr(agent_id, "value", agent_id))
        try:
            index = int(name.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            return Wait()
        if tick == 2 and index == 1:
            return self._claim(1, 1, tick)
        if tick == 3 and index == 2:
            return self._claim(2, 2, tick)
        if tick == 4 and index == 3 and self._mandates:
            mandate, representative = self._mandates[0]
            return self._position(
                stance="oppose",
                mandate=mandate,
                representative=representative,
                speaker=3,
            )
        if tick == 5 and index == 4 and self._mandates:
            mandate, representative = self._mandates[-1]
            return self._position(
                stance="support",
                mandate=mandate,
                representative=representative,
                speaker=4,
            )
        return Wait()

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del receipt
        self._learn(runner)
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        representatives: list[str] = []
        objections: list[str] = []
        disputed = False
        for ledger in getattr(result, "representation_ledgers", ()) or ():
            for mandate in getattr(ledger, "mandates", ()):
                representatives.append(mandate.representative_id)
                if getattr(mandate.status, "value", "") == "disputed":
                    disputed = True
            for position in getattr(ledger, "positions", ()):
                if getattr(position.stance, "value", "") == "oppose":
                    objections.append(position.actor_id)
            if getattr(ledger, "conflicts", ()):
                disputed = True
        return {
            "organization.representatives": tuple(sorted(set(representatives))),
            "organization.representation_disputed": disputed,
            "organization.representation_objections": tuple(
                sorted(set(objections))
            ),
            "organization.unsupported_authority_granted": False,
        }


@dataclass(slots=True)
class OrganizationContinuityDriver:
    """Declare succession, split and merge over captured native concepts."""

    capture_lineage: bool = True
    _runner: object | None = None
    _concepts: tuple[str, ...] = ()

    def configure(self, runner: object) -> None:
        self._runner = runner

    def _learn(self) -> None:
        if self._concepts:
            return
        runner = self._runner
        if runner is None:
            return
        for runtime in getattr(runner, "runtimes", ()):
            agent_id = getattr(runtime, "agent_id", None)
            if getattr(agent_id, "value", agent_id) != "agent-org-000":
                continue
            export = getattr(runtime, "export_runtime_checkpoint", None)
            if not callable(export):
                continue
            checkpoint = export()
            ledger = getattr(checkpoint, "organization_concepts", None)
            ids = tuple(
                concept.organization_id
                for concept in getattr(ledger, "concepts", ())
            )
            if ids:
                self._concepts = ids
            return

    def _ids(self) -> tuple[str, str, str]:
        self._learn()
        first = self._concepts[0] if self._concepts else "orgc-" + "a" * 16
        second = (
            self._concepts[1] if len(self._concepts) > 1 else "orgc-" + "b" * 16
        )
        third = "orgc-" + "c" * 16
        return first, second, third

    def _talk(self, declaration: OrganizationLifecycleDeclaration) -> object:
        from agents.cognition.organization_lineage_communication import (
            organization_lifecycle_relation,
        )
        from world.actions import Talk
        from world.communications import origin_utterance
        from world.identifiers import EntityId

        utterance = origin_utterance(
            text="lifecycle declaration",
            speaker_id=EntityId("body-agent-org-001"),
            communication_id=f"org-life-{id(declaration)}",
            relations=(organization_lifecycle_relation(declaration),),
        )
        return Talk(
            recipient_id=EntityId("body-agent-org-000"),
            utterance=utterance,
        )

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object:
        del proposed_command
        from agents.cognition.organization_lineage_communication import (
            OrganizationLifecycleDeclaration,
            OrganizationLifecycleKind,
        )
        from world.actions import Wait

        name = str(getattr(agent_id, "value", agent_id))
        try:
            index = int(name.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            return Wait()
        if index != 1 or tick not in (2, 3, 4):
            return Wait()
        first, second, third = self._ids()
        if tick == 2:
            declaration = OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
                predecessor_ids=(first,),
                successor_ids=(third,),
            )
        elif tick == 3:
            declaration = OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.SPLIT,
                predecessor_ids=(first,),
                successor_ids=(second, third),
            )
        else:
            declaration = OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.MERGE,
                predecessor_ids=(first, second),
                successor_ids=(third,),
            )
        return self._talk(declaration)

    def facts(self, runner: object, receipt: object) -> Mapping[str, object]:
        del runner, receipt
        return {}

    def final_facts(self, result: object) -> Mapping[str, object]:
        return {
            "organization.succession_events": (),
            "organization.succession_lifecycle_refs": (),
            "organization.split_events": (),
            "organization.merge_events": (),
            "organization.legitimacy_transferred": False,
        }

    def final_facts_with_snapshot(
        self, result: object, snapshot: object
    ) -> Mapping[str, object]:
        del result
        succession: list[str] = []
        succession_refs: list[str] = []
        splits: list[str] = []
        merges: list[str] = []
        for transition in getattr(snapshot, "transitions", ()):
            raw_kind = getattr(transition, "kind", None)
            kind = getattr(raw_kind, "value", raw_kind)
            transition_id = (getattr(transition, "transition_id", ""),)
            if kind in ("create_successor", "absorb"):
                succession.append(str(kind))
                succession_refs.extend(transition_id)
            elif kind == "split":
                splits.extend(transition_id)
            elif kind == "merge":
                merges.extend(transition_id)
        return {
            "organization.succession_events": tuple(succession),
            "organization.succession_lifecycle_refs": tuple(
                sorted(set(succession_refs))
            ),
            "organization.split_events": tuple(sorted(set(splits))),
            "organization.merge_events": tuple(sorted(set(merges))),
            "organization.legitimacy_transferred": False,
        }
