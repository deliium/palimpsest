"""Run one native culture-and-knowledge acceptance scenario and publish it.

The fixture deliberately uses the production capture, compilation and
publication path. Native prerequisite ledgers are seeded through their public
constructors so the browser lane sees positive rows for all seven families
without any hand-written wire DTOs.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agents.cognition.practical_knowledge import (
    PracticalKnowledgeKind,
    empty_practical_knowledge_ledger,
    mint_experiment_practical_knowledge,
)
from agents.cognition.scientific_models import (
    ModelHypothesis,
    ModelHypothesisRevision,
    ModelLifecycle,
    ModelPredictorVariant,
    ModelRevision,
    ModelRevisionReason,
    ModelSourceKind,
    ModelTargetKind,
    PredictiveModel,
    ScientificModelLedger,
)
from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.observer_culture_knowledge_capture import (
    CultureKnowledgeCapture,
    CultureKnowledgeCaptureOptions,
    run_with_culture_knowledge_capture,
)
from memory.belief_formation import (
    DEFAULT_BELIEF_FORMATION_POLICY,
)
from memory.belief_service import InMemorySemanticBeliefService
from memory.beliefs import (
    BeliefEvidenceBundle,
    BeliefEvidenceContribution,
    BeliefRevisionRequest,
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    EvidenceStance,
    SemanticClaim,
)
from memory.models import MemoryId, MemoryScope
from memory.service import InMemoryMemoryService
from simulation.cultural_evidence import (
    CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER,
    CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
    CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
    CulturalBoundaryExport,
    CulturalChannelExport,
    CulturalOwnerExport,
)
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
)
from simulation.models import RunId
from simulation.observer_culture_source import ObserverCultureSourceSet
from simulation.religion_like_evidence import (
    CodedEvidenceRow,
    NativeSourceRef,
    OwnerLaneCoverage,
    ReligionLikeBoundary,
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeSeries,
    ReligionLikeStudy,
)
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    CulturalNarrativeMode,
    MortalityMode,
    RunnerPersistenceSpec,
    RunnerStopPolicy,
    SemanticNamingMode,
    SocialConventionMode,
    SocialNormMode,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.actions import Tell, Wait
from world.communications import CommunicationRelation, origin_utterance
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import default_physical_rules

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from experiments.religion_like_systems_capture import ReligionLikeSealedInputs

# ---------------------------------------------------------------------------
# Native scenario and belief prerequisites (test-only, no pytest dependency)
# ---------------------------------------------------------------------------


def _authority_claim() -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(kind=ClaimSubjectKind.CONCEPT, concept="council"),
        predicate="decides",
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value="binding"),
    )


def _identity_claim() -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(kind=ClaimSubjectKind.CONCEPT, concept="band"),
        predicate="membership",
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value="insider"),
    )


def _uptake_codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            BeliefThemeSelector(
                theme="legitimate_authority",
                issue_id="authority",
                value_id="binding",
                semantic_claim=_authority_claim(),
            ),
            BeliefThemeSelector(
                theme="group_identity",
                issue_id="identity",
                value_id="insider",
                semantic_claim=_identity_claim(),
            ),
        )
    )


def _seed_request(
    *,
    owner: AgentId,
    claim: SemanticClaim,
    tick: int,
    operation: str,
    contributions: tuple[tuple[str, float], ...],
) -> BeliefRevisionRequest:
    return BeliefRevisionRequest(
        owner_id=owner,
        operation_id=operation,
        logical_tick=tick,
        claim=claim,
        evidence=BeliefEvidenceBundle(
            supporting=tuple(
                BeliefEvidenceContribution(
                    memory_id=MemoryId(memory_id),
                    stance=EvidenceStance.SUPPORTING,
                    contribution=contribution,
                    ordinal=ordinal,
                    lineage_root_id=MemoryId(memory_id),
                )
                for ordinal, (memory_id, contribution) in enumerate(contributions)
            ),
            contradicting=(),
        ),
        policy=DEFAULT_BELIEF_FORMATION_POLICY.as_ref(),
    )


async def _seed_uptake_state(
    beliefs: dict[str, InMemorySemanticBeliefService],
    sender: AgentId,
    receiver: AgentId,
) -> None:
    await beliefs[sender.value].revise(
        _seed_request(
            owner=sender,
            claim=_authority_claim(),
            tick=0,
            operation="seed-sender-authority",
            contributions=(("m-sa", 0.25), ("m-sb", 0.25)),
        )
    )
    for owner in (sender, receiver):
        await beliefs[owner.value].revise(
            _seed_request(
                owner=owner,
                claim=_identity_claim(),
                tick=0,
                operation=f"seed-{owner.value}-identity",
                contributions=(("m-ia", 0.25), ("m-ib", 0.25)),
            )
        )
    await beliefs[receiver.value].revise(
        _seed_request(
            owner=receiver,
            claim=_authority_claim(),
            tick=0,
            operation="seed-receiver-authority-candidate",
            contributions=(("m-ra", 0.397),),
        )
    )


def _tell(sender_body: EntityId, recipient_body: EntityId) -> Tell:
    return Tell(
        recipient_id=recipient_body,
        utterance=origin_utterance(
            text="council decides binding",
            speaker_id=sender_body,
            communication_id="comm-ideology-uptake",
            sender_confidence=1.0,
            relations=(
                CommunicationRelation(
                    subject="council", predicate="decides", object="binding"
                ),
            ),
        ),
    )


class _CultureInterventions:
    """One ideology-delivery Tell at the first owner tick."""

    def __init__(self, *, sender: AgentId, tell: Tell) -> None:
        self._sender = sender
        self._tell = tell
        self._used = False

    def maybe_replace(
        self, *, tick: int, agent_id: AgentId, proposed_command: object
    ) -> Tell | Wait:
        del proposed_command
        if tick == 0 and agent_id == self._sender and not self._used:
            self._used = True
            return self._tell
        return Wait()


def _factories(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[RunnerDependencyFactories, dict[str, InMemorySemanticBeliefService]]:
    from persistence import create_run_repository, create_tick_journal_repository

    beliefs: dict[str, InMemorySemanticBeliefService] = {}
    memories: dict[str, InMemoryMemoryService] = {}

    def belief_factory(scope: MemoryScope) -> InMemorySemanticBeliefService:
        service = InMemorySemanticBeliefService(scope)
        beliefs[scope.owner_id.value] = service
        return service

    def memory_factory(
        scope: MemoryScope, *, reconstructor: object | None = None
    ) -> InMemoryMemoryService:
        service = InMemoryMemoryService(scope, reconstructor=reconstructor)
        memories[scope.owner_id.value] = service
        return service

    return (
        RunnerDependencyFactories(
            run_repository=create_run_repository(session_factory),
            journal=create_tick_journal_repository(session_factory),
            belief_factory=belief_factory,
            memory_factory=memory_factory,
        ),
        beliefs,
    )


# ---------------------------------------------------------------------------
# Native enrichment and religion prerequisite
# ---------------------------------------------------------------------------


def _practical(owner: str, boundary: int) -> CulturalChannelExport:
    ledger, _entry_id = mint_experiment_practical_knowledge(
        empty_practical_knowledge_ledger(AgentId(owner)),
        enabled_kinds=("foraging_method",),
        tick=max(1, boundary - 1),
        kind=PracticalKnowledgeKind.FORAGING_METHOD,
        technique_token="dig",
        evidence_refs=(f"acceptance:{boundary}",),
        fingerprint=("f" * 64,),
    )
    return CulturalChannelExport(
        channel=CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
        enabled=True,
        coverage=CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
        basis=CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER,
        ledger=ledger,
    )


def _scientific_model(owner: str, boundary: int) -> ScientificModelLedger:
    owner_id = AgentId(owner)
    tick = max(1, boundary - 1)
    hypothesis_revision = ModelHypothesisRevision(
        revision_index=0,
        tick=tick,
        reason=ModelRevisionReason.FORMULATED,
        conditions=(),
        predicted_class="increase",
    )
    hypothesis = ModelHypothesis(
        owner_id=owner_id,
        hypothesis_id=f"hyp-{owner}-{boundary}",
        target_kind=ModelTargetKind.RESOURCE_REGENERATION,
        target_ref="water",
        unit_token="unit",
        horizon_ticks=2,
        source_kind=ModelSourceKind.OBSERVED_REGULARITY,
        revisions=(hypothesis_revision,),
        created_tick=tick,
        sequence=1,
    )
    revision = ModelRevision(
        revision_index=0,
        tick=tick,
        reason=ModelRevisionReason.FORMULATED,
        source_revision_ref=f"rev-{owner}-{boundary}",
        parameter_digest="a" * 64,
        conditions=(),
        predicted_class=None,
    )
    model = PredictiveModel(
        owner_id=owner_id,
        model_id=f"model-{owner}-{boundary}",
        hypothesis_id=hypothesis.hypothesis_id,
        target_kind=ModelTargetKind.RESOURCE_REGENERATION,
        target_ref="water",
        unit_token="unit",
        horizon_ticks=2,
        predictor_variant=ModelPredictorVariant.HYPOTHESIS_BASELINE_V1,
        source_revision_ref=revision.source_revision_ref,
        parameter_digest=revision.parameter_digest,
        lifecycle=ModelLifecycle.ACTIVE,
        revisions=(revision,),
        created_tick=tick,
        sequence=1,
    )
    return ScientificModelLedger(
        owner_id=owner_id, hypotheses=(hypothesis,), models=(model,)
    )


def _enrich_samples(
    capture: CultureKnowledgeCapture,
) -> tuple[ObserverCultureSourceSet, ...]:
    enriched: list[ObserverCultureSourceSet] = []
    for sample in capture.samples:
        cultural: CulturalBoundaryExport | None = sample.cultural
        if cultural is not None:
            owners: list[CulturalOwnerExport] = []
            for owner in cultural.owners:
                channel = _practical(owner.owner_id.value, sample.boundary_tick)
                channels = tuple(
                    item
                    for item in owner.channels
                    if item.channel != CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE
                )
                owners.append(replace(owner, channels=(*channels, channel)))
            cultural = replace(cultural, owners=tuple(owners))
        model_owners = tuple(
            _scientific_model(owner.owner_id.value, sample.boundary_tick)
            for owner in (cultural.owners if cultural else ())
        )
        enriched.append(
            replace(
                sample,
                cultural=cultural,
                scientific_models=model_owners,
            )
        )
    return tuple(enriched)


RELIGION_RUN = "run-1"
_FINGERPRINT = "a" * 64
_SECOND_FINGERPRINT = "b" * 64
_ANCHOR = "c" * 16
_OFFICE_CONTEXT = "d" * 16
_LANE_SOURCE = {
    "myths": "narrative",
    "historical_narratives": "narrative",
    "rituals": "convention",
    "symbols": "symbolic_composition",
    "norms": "norm",
    "institutions": "institution_concept",
    "identity": "group_membership",
    "authority_roles": "office",
}


def _selector_set() -> tuple[ReligionLikeSelector, ...]:
    return (
        ReligionLikeSelector("myth", "myths", (_FINGERPRINT,)),
        ReligionLikeSelector(
            "history", "historical_narratives", (_SECOND_FINGERPRINT,)
        ),
        ReligionLikeSelector(
            "rite",
            "rituals",
            ("timed_gathering", "wait", None, "day", "none", None),
        ),
        ReligionLikeSelector(
            "symbol", "symbols", ("attributive", "red", "stone", "location")
        ),
        ReligionLikeSelector(
            "norm", "norms", ("return_transfer", "give_back", None, None)
        ),
        ReligionLikeSelector("inst", "institutions", (_ANCHOR,)),
        ReligionLikeSelector("group", "identity", ("we", "alice", "bob")),
        ReligionLikeSelector(
            "office",
            "authority_roles",
            ("teaching", _OFFICE_CONTEXT, "deference"),
        ),
    )


def _study_with(profile: ReligionLikeProfile) -> ReligionLikeStudy:
    return ReligionLikeStudy(selectors=_selector_set(), profiles=(profile,))


def _religion_row(
    owner: str,
    lane: str,
    selector: str,
    native_id: str,
    *,
    witnesses: tuple[tuple[int, str], ...] = (),
) -> CodedEvidenceRow:
    return CodedEvidenceRow(
        owner_id=owner,
        lane=lane,
        selector_id=selector,
        source_ref=NativeSourceRef(
            run_id=RELIGION_RUN,
            owner_id=owner,
            source_kind=_LANE_SOURCE[lane],
            native_id=native_id,
        ),
        observation_witnesses=witnesses,
        narrative_parents=(),
        sense_revision=None,
        first_tick=None,
    )


def _religion_series(
    study: ReligionLikeStudy, owners: tuple[str, str]
) -> ReligionLikeSeries:
    lanes = ("myths", "rituals", "norms")
    rows_by_tick = {
        tick: tuple(
            row
            for owner in owners
            for row in (
                _religion_row(owner, "myths", "myth", f"{owner}-myth"),
                _religion_row(
                    owner,
                    "rituals",
                    "rite",
                    f"{owner}-rite",
                    witnesses=((1, "obs-1"), (2, "obs-2")),
                ),
                _religion_row(owner, "norms", "norm", f"{owner}-norm"),
            )
        )
        for tick in (32, 64, 96)
    }
    boundaries = tuple(
        ReligionLikeBoundary(
            run_id=RELIGION_RUN,
            boundary_tick=tick,
            revision=tick,
            study_digest=study.digest,
            living_owners=owners,
            rows=rows_by_tick.get(tick, ()),
            coverage=tuple(
                OwnerLaneCoverage(
                    owner_id=owner, lane=lane, status="observed_retained"
                )
                for owner in owners
                for lane in lanes
            ),
        )
        for tick in range(97)
    )
    return ReligionLikeSeries(
        run_id=RELIGION_RUN,
        study_digest=study.digest,
        boundaries=boundaries,
        final_committed_tick=96,
    )


def _religion_sealed(
    _run_id: str, owners: tuple[str, str]
) -> ReligionLikeSealedInputs:
    from experiments.religion_like_systems_capture import ReligionLikeSealedInputs

    profile = ReligionLikeProfile(
        "p",
        ("myth", "rite", "norm"),
        ("myths", "rituals", "norms"),
        3,
        2,
        2,
        ("myths",),
    )
    study = _study_with(profile)
    series = _religion_series(study, owners)
    return ReligionLikeSealedInputs(
        run_id=RELIGION_RUN,
        study_digest=study.digest,
        ticks_committed=96,
        boundaries=series.boundaries,
    )


async def _publish(root: Path, database_url: str, run_id: str) -> dict[str, Any]:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from persistence import (
        create_run_repository,
        create_snapshot_repository,
        create_tick_journal_repository,
    )
    from persistence.observer_culture_knowledge_filesystem import (
        create_culture_knowledge_writer,
    )
    from research_runner.observer_culture_knowledge_composition import (
        publish_observer_culture_knowledge,
    )
    from simulation.replay import ReplayService

    engine = create_async_engine(database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        factories, beliefs = _factories(session_factory)
        locations = (
            make_location(
                "loc-camp",
                name="Camp",
                adjacent=("loc-spring", "loc-grove", "loc-ridge"),
            ),
            make_location("loc-spring", name="Spring", adjacent=("loc-camp",)),
            make_location("loc-grove", name="Grove", adjacent=("loc-camp",)),
            make_location("loc-ridge", name="Ridge", adjacent=("loc-camp",)),
        )
        first = alive_body(
            "body-1", location_id=locations[0].entity_id.value
        )
        second = alive_body(
            "body-2", location_id=locations[0].entity_id.value
        )
        first_id = AgentId("agent-1")
        second_id = AgentId("agent-2")
        scenario = WorldScenarioSpec(
            world_id=WorldId("world-v4-62-culture-acceptance"),
            revision=WorldRevision(0),
            physical_rules=default_physical_rules(),
            locations=locations,
            bodies=(first, second),
            weather=tuple(
                make_weather(location.entity_id.value) for location in locations
            ),
        )
        simple_agents = (
            AgentRunnerSpec(
                agent_id=first_id,
                entity_id=first.entity_id,
                cognition=AgentCognitionSpec(agent_id=first_id),
            ),
            AgentRunnerSpec(
                agent_id=second_id,
                entity_id=second.entity_id,
                cognition=AgentCognitionSpec(agent_id=second_id),
            ),
        )
        base = replace(
            base_runner_config_from_scenario(
                seed=23,
                stochastic_identity="cmp-v4-62-culture-knowledge",
                scenario=scenario,
                agents=simple_agents,
                max_ticks=96,
            ),
            schema_version=RUNNER_SCHEMA_VERSION_V56,
            mortality_mode=MortalityMode.DISABLED,
            stop_policy=RunnerStopPolicy(
                max_ticks=96, stop_on_all_agents_terminal=False
            ),
            v4_capability_flags=V4CapabilityFlags(),
        )
        config = replace(
            base,
            persistence=RunnerPersistenceSpec(durable=True),
            agents=tuple(
                replace(
                    agent,
                    cognition=replace(
                        agent.cognition,
                        semantic_naming_mode=SemanticNamingMode.DETERMINISTIC,
                        cultural_narrative_mode=CulturalNarrativeMode.DETERMINISTIC,
                        social_norm_mode=SocialNormMode.DETERMINISTIC,
                        social_convention_mode=SocialConventionMode.DETERMINISTIC,
                    ),
                )
                for agent in base.agents
            ),
        )
        runner = await SimulationRunner.from_config(
            config,
            run_id=RunId(run_id),
            factories=factories,
        )
        sender = AgentId(base.agents[0].agent_id.value)
        receiver = AgentId(base.agents[1].agent_id.value)
        sender_body = EntityId(base.agents[0].entity_id.value)
        receiver_body = EntityId(base.agents[1].entity_id.value)
        await _seed_uptake_state(beliefs, sender, receiver)
        runner.set_intervention_arbiter(
            _CultureInterventions(
                sender=sender,
                tell=_tell(sender_body, receiver_body),
            )
        )
        async with runner:
            captured = await run_with_culture_knowledge_capture(
                runner,
                CultureKnowledgeCaptureOptions(codebook=_uptake_codebook()),
            )
        if captured.capture is None:
            raise RuntimeError(
                f"culture_capture_missing:{captured.status}:{captured.reason_code}"
            )
        capture = replace(
            captured.capture,
            samples=_enrich_samples(captured.capture),
            religion=_religion_sealed(
                run_id, (sender.value, receiver.value)
            ),
            religion_study=_study_with(
                ReligionLikeProfile(
                    "p",
                    ("myth", "rite", "norm"),
                    ("myths", "rituals", "norms"),
                    3,
                    2,
                    2,
                    ("myths",),
                )
            ),
        )
        journal = create_tick_journal_repository(session_factory)
        replay = ReplayService(
            create_run_repository(session_factory),
            journal,
            create_snapshot_repository(session_factory),
        )
        outcome = await publish_observer_culture_knowledge(
            capture,
            replay,
            create_culture_knowledge_writer(root),
        )
        if outcome.get("status") != "published":
            raise RuntimeError(f"culture_publication_failed:{outcome}")
        boundary = outcome.get("boundary")
        if not isinstance(boundary, int):
            raise RuntimeError(f"culture_publication_missing_boundary:{outcome}")
        return {
            "run_id": run_id,
            "boundary": boundary,
            "revision": outcome.get("internal_digest"),
            "families": 7,
        }
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    run_id = f"{args.run_id}-culture"
    print(
        json.dumps(
            asyncio.run(_publish(Path(args.root), args.database_url, run_id)),
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
