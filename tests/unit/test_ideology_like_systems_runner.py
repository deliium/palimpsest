# mypy: ignore-errors
"""Real-runner parity and native uptake evidence for ideology-like systems."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.ideology_like_systems_capture import (
    run_with_ideology_like_systems_capture,
)
from experiments.reference_scenario import build_reference_scenario
from memory.belief_formation import (
    DEFAULT_BELIEF_FORMATION_POLICY,
    belief_id_for_claim,
)
from memory.belief_service import InMemorySemanticBeliefService
from memory.beliefs import (
    BeliefActivationState,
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
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
)
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.actions import Tell, Wait
from world.communications import CommunicationRelation, origin_utterance
from world.events import Told
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit


def _authority_claim() -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(
            kind=ClaimSubjectKind.CONCEPT, concept="council"
        ),
        predicate="decides",
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value="binding"),
    )


def _identity_claim() -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(
            kind=ClaimSubjectKind.CONCEPT, concept="band"
        ),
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


def _uptake_config(*, max_ticks: int = 32) -> SimulationRunnerConfig:
    first = alive_body("body-1")
    second = alive_body("body-2")
    first_id = AgentId("agent-1")
    second_id = AgentId("agent-2")
    return replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-ideology-uptake",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-ideology-uptake"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(),),
                bodies=(first, second),
                weather=(make_weather(),),
            ),
            agents=(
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
            ),
            max_ticks=max_ticks,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks, stop_on_all_agents_terminal=False
        ),
        v4_capability_flags=V4CapabilityFlags(),
    )


def _service_factories():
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
            belief_factory=belief_factory,
            memory_factory=memory_factory,
        ),
        beliefs,
        memories,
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


class _TellOnce:
    def __init__(self, *, sender: AgentId, command: object) -> None:
        self._sender = sender
        self._command = command
        self._used = False

    def maybe_replace(self, *, tick, agent_id, proposed_command):
        del proposed_command
        if tick == 0 and agent_id == self._sender and not self._used:
            self._used = True
            return self._command
        return Wait()


async def _seed_uptake_state(beliefs) -> None:
    sender = AgentId("agent-1")
    receiver = AgentId("agent-2")
    await beliefs["agent-1"].revise(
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
    await beliefs["agent-2"].revise(
        _seed_request(
            owner=receiver,
            claim=_authority_claim(),
            tick=0,
            operation="seed-receiver-authority-candidate",
            contributions=(("m-ra", 0.397),),
        )
    )


def _tell() -> Tell:
    return Tell(
        recipient_id=EntityId("body-2"),
        utterance=origin_utterance(
            text="council decides binding",
            speaker_id=EntityId("body-1"),
            communication_id="comm-ideology-uptake",
            sender_confidence=1.0,
            relations=(
                CommunicationRelation(
                    subject="council", predicate="decides", object="binding"
                ),
            ),
        ),
    )


async def _run_uptake(*, run_id: str, deliver: bool):
    factories, beliefs, memories = _service_factories()
    runner = await SimulationRunner.from_config(
        _uptake_config(),
        run_id=RunId(run_id),
        factories=factories,
    )
    await _seed_uptake_state(beliefs)
    if deliver:
        runner.set_intervention_arbiter(
            _TellOnce(sender=AgentId("agent-1"), command=_tell())
        )
    async with runner:
        captured = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_uptake_codebook()
        )
        events = tuple(runner.engine.export_events().events)
        receiver_bundle = next(
            bundle
            for bundle in runner._agents
            if bundle.runtime.agent_id == AgentId("agent-2")
        )
        history = await receiver_bundle.bundle.belief.history(
            belief_id_for_claim(
                owner_id=AgentId("agent-2"), claim=_authority_claim()
            )
        )
    return captured, history, events, memories


def _absent_codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            BeliefThemeSelector(
                theme="legitimate_authority",
                issue_id="study-authority",
                value_id="council",
                semantic_claim=SemanticClaim(
                    subject=ClaimSubject(
                        kind=ClaimSubjectKind.CONCEPT,
                        concept="absent-study-concept",
                    ),
                    predicate="absent-study-predicate",
                    value=ClaimValue(
                        kind=BeliefValueKind.TEXT,
                        text_value="absent-study-value",
                    ),
                ),
            ),
        )
    )


@pytest.mark.asyncio
async def test_reference_scenario_off_and_on_twins_match() -> None:
    off_bundle = build_reference_scenario()
    on_bundle = build_reference_scenario()
    assert off_bundle.config_fingerprint == on_bundle.config_fingerprint

    off_runner = await SimulationRunner.from_config(
        off_bundle.config, run_id=RunId("run-ideology-reference")
    )
    off_runner.set_intervention_arbiter(off_bundle.arbiter)
    async with off_runner:
        off = await run_with_ideology_like_systems_capture(off_runner)

    on_runner = await SimulationRunner.from_config(
        on_bundle.config, run_id=RunId("run-ideology-reference")
    )
    on_runner.set_intervention_arbiter(on_bundle.arbiter)
    async with on_runner:
        on = await run_with_ideology_like_systems_capture(
            on_runner, capture=True, codebook=_absent_codebook()
        )

    assert off.result == on.result
    assert off.result.ticks_committed == 48
    assert on.status == "available"
    assert on.report is not None
    report = on.report
    assert len(report.windows) == 1  # type: ignore[attr-defined]
    assert report.windows[0].clusters == ()  # type: ignore[attr-defined]
    assert report.uncovered_tail_ticks == 16  # type: ignore[attr-defined]
    assert report.windows[0].structure_coverage == "complete"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_native_uptake_is_evidence_linked_and_no_delivery_twin_is_empty() -> None:
    captured, history, events, memories = await _run_uptake(
        run_id="run-ideology-native-uptake", deliver=True
    )
    assert captured.status == "available"
    assert captured.report is not None
    report = captured.report
    assert history is not None
    revision = next(
        item for item in history.revisions if item.logical_tick == 1
    )
    assert revision.activation_state is BeliefActivationState.ACTIVE
    told = next(
        event
        for event in events
        if type(event.details) is Told
        and event.details.utterance.declared.communication_id.value
        == "comm-ideology-uptake"
    )
    matched_memory = None
    for contribution in revision.evidence.supporting:
        trace = await memories["agent-2"].get(contribution.memory_id)
        if (
            trace is not None
            and trace.provenance.observed_source_id == told.event_id
        ):
            matched_memory = trace
            break
    assert matched_memory is not None
    assert matched_memory.created_tick == 1
    assert matched_memory.provenance.speaker_id == EntityId("body-1")
    assert any(
        cluster.transmission_status == "transmission_observed"
        and cluster.transmission.supported >= 1
        for window in report.windows
        for cluster in window.clusters
    )

    off, off_history, _, _ = await _run_uptake(
        run_id="run-ideology-native-uptake", deliver=False
    )
    assert off.status == "available"
    assert off.report is not None
    assert off_history is not None
    assert off_history.belief.activation_state is BeliefActivationState.CANDIDATE
    assert not any(
        cluster.transmission_status == "transmission_observed"
        for window in off.report.windows
        for cluster in window.clusters
    )
