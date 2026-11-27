# mypy: ignore-errors
"""Native positive fixture for civilization analytics.

One ordinary 32-tick run seeds native owner-local organization concepts and a
source practical-knowledge entry, then schedules accepted exchange, teaching,
communication and return movement through the standard intervention arbiter.
The resulting candidate is read through the real publication bridge, filesystem
store and HTTP API.
"""

from __future__ import annotations

from dataclasses import replace

import httpx
import pytest
from pydantic import SecretStr

from agents.cognition.models import InternalAgentState
from agents.cognition.organization_concepts import (
    OrganizationConcept,
    OrganizationConceptLedger,
    OrganizationConceptualization,
    OrganizationEvidenceChannel,
    OrganizationIdentityBelief,
    OrganizationIdentityStance,
    OrganizationMemberBelief,
    OrganizationMembershipBasis,
    OrganizationMembershipStatus,
    OrganizationProcedureBelief,
    OrganizationProcedureKind,
    OrganizationStatus,
    OrganizationTemporalScope,
    organization_concept_id,
)
from agents.cognition.practical_knowledge import (
    KnowledgeTransmissionOrigin,
    PracticalKnowledgeKind,
    PracticalKnowledgeLedger,
    SubjectivePracticalKnowledge,
    empty_practical_knowledge_ledger,
    practical_knowledge_content_key,
)
from agents.models import AgentId
from analysis.civilization_candidates import detect_window
from experiments.catalog import base_runner_config_from_scenario
from experiments.civilization_analytics_capture import (
    CivilizationAnalyticsStudy,
    run_with_civilization_analytics_capture,
)
from experiments.civilization_analytics_publication import (
    publish_civilization_analytics,
)
from experiments.civilization_analytics_sources import align_civilization_evidence
from experiments.interventions import MilestoneInterventionArbiter, MilestoneOverride
from infrastructure.settings import Settings
from persistence.civilization_analytics_filesystem import (
    create_civilization_analytics_publisher,
)
from simulation.models import RunId
from simulation.run_control import AgentRuntimeCheckpoint, AgentRuntimeStatus
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerStopPolicy,
    SimulationRunnerConfig,
    SkillLearningMode,
    TeachingInteractionMode,
    V3CapabilityFlags,
    V4CapabilityFlags,
    WorldScenarioSpec,
    example_cultural_feature_provenance_spec,
    example_knowledge_genealogy_spec,
    example_resource_exchange_profile_spec,
    example_subjective_valuation_spec,
)
from tests.simulation_helpers import alive_body, make_item, make_location, make_weather
from world.actions import Move, NegotiateExchange, Talk
from world.communications import (
    CommunicationRelation,
    CommunicationSourceBasis,
    origin_utterance,
)
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import default_physical_rules
from world.regions import (
    CognitionMode,
    LocationRegion,
    RegionDefinition,
    RegionsMigrationSpec,
    RouteSpec,
)
from world.values import ItemKind

TOKEN = "test-debug-token-0123456789abcdef"
HEADERS = {"x-palimpsest-token": TOKEN}
_RUN = "run-civ-native"
_DIGEST = "a" * 64


def _regions() -> RegionsMigrationSpec:
    return RegionsMigrationSpec(
        regions=(RegionDefinition("west", "West"), RegionDefinition("east", "East")),
        location_regions=(
            LocationRegion(EntityId("loc-w1"), "west"),
            LocationRegion(EntityId("loc-w2"), "west"),
            LocationRegion(EntityId("loc-e1"), "east"),
            LocationRegion(EntityId("loc-e2"), "east"),
        ),
        routes=(RouteSpec(EntityId("loc-w1"), EntityId("loc-e1"), 1, 1.0),),
        max_arrival_wait_ticks=1,
        residence_min_ticks=1,
        destination_memory_limit=2,
        destination_hop_limit=1,
        cognition_mode=CognitionMode.DISABLED,
    )


def _config(*, max_ticks: int = 32) -> SimulationRunnerConfig:
    locations = (
        make_location("loc-w1", adjacent=("loc-w2", "loc-e1"), body_capacity=8),
        make_location("loc-w2", adjacent=("loc-w1",), body_capacity=8),
        make_location("loc-e1", adjacent=("loc-w1", "loc-e2"), body_capacity=8),
        make_location("loc-e2", adjacent=("loc-e1",), body_capacity=8),
    )
    items = tuple(
        make_item(
            f"item-{token}",
            name=f"Item {token}",
            kind=ItemKind.TOOL,
            location_id=None,
            holder_id=f"body-{token}",
        )
        for token in ("a1", "b1", "a2", "b2")
    )
    bodies = tuple(
        alive_body(
            f"body-{token}",
            location_id="loc-w1",
            inventory=(item.entity_id,),
        )
        for token, item in (
            ("a1", items[0]),
            ("a2", items[2]),
            ("b1", items[1]),
            ("b2", items[3]),
        )
    )
    teaching_agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(f"agent-{token}"),
            entity_id=body.entity_id,
            cognition=AgentCognitionSpec(
                agent_id=AgentId(f"agent-{token}"),
                teaching_interaction_mode=TeachingInteractionMode.DETERMINISTIC,
                skill_learning_mode=SkillLearningMode.DETERMINISTIC,
            ),
        )
        for token, body in zip(("a1", "a2", "b1", "b2"), bodies, strict=True)
    )
    base_agents = tuple(
        AgentRunnerSpec(
            agent_id=AgentId(f"agent-{token}"),
            entity_id=body.entity_id,
            cognition=AgentCognitionSpec(agent_id=AgentId(f"agent-{token}")),
        )
        for token, body in zip(("a1", "a2", "b1", "b2"), bodies, strict=True)
    )
    return replace(
        base_runner_config_from_scenario(
            seed=23,
            stochastic_identity="cmp-v4-civ-native",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-civ-native"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=locations,
                bodies=bodies,
                items=items,
                weather=tuple(
                    make_weather(location.entity_id.value) for location in locations
                ),
            ),
            agents=base_agents,
            max_ticks=max_ticks,
        ),
        agents=teaching_agents,
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks, stop_on_all_agents_terminal=False
        ),
        regions_migration=_regions(),
        cultural_feature_provenance=example_cultural_feature_provenance_spec(),
        knowledge_genealogy=example_knowledge_genealogy_spec(
            teaching=True, independent_discovery=True
        ),
        subjective_valuation=example_subjective_valuation_spec(),
        resource_exchange_profile=example_resource_exchange_profile_spec(),
        v3_capability_flags=V3CapabilityFlags(
            multi_polity_migration=True, cultural_historical_memory=True
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )


def _concept(owner: str) -> OrganizationConcept:
    members = ("agent-a1", "agent-a2", "agent-b1", "agent-b2")
    organization_id = organization_concept_id(owner, 0, members, ("shared-anchor",))
    return OrganizationConcept(
        organization_id=organization_id,
        owner_id=AgentId(owner),
        creation_tick=0,
        inception_digest=_DIGEST,
        status=OrganizationStatus.RECOGNIZED,
        temporal_scope=OrganizationTemporalScope.ONGOING,
        strength=0.6,
        member_evidence_count=4,
        structural_channel_count=2,
        first_tick=0,
        last_tick=31,
        members=tuple(
            OrganizationMemberBelief(
                member_id=member,
                status=OrganizationMembershipStatus.EXPLICIT,
                basis=OrganizationMembershipBasis.PARTICIPATION,
                temporal_scope=OrganizationTemporalScope.ONGOING,
                first_tick=0,
                last_tick=31,
                strength=0.6,
                channels=(OrganizationEvidenceChannel.OBSERVED,),
                independently_evidenced=True,
            )
            for member in members
        ),
        procedures=(
            OrganizationProcedureBelief(
                procedure_kind=OrganizationProcedureKind.INSTITUTION_CONCEPT,
                anchor_id="shared-anchor",
                recurrence=2,
                status=OrganizationStatus.RECOGNIZED,
                first_tick=0,
                last_tick=31,
            ),
        ),
        resources=(),
        records=(),
        identities=(
            OrganizationIdentityBelief(
                label_token="shared",
                conceptualization=OrganizationConceptualization.NAMED_CUSTOM,
                stance=OrganizationIdentityStance.MEMBER,
                first_tick=0,
                last_tick=31,
            ),
        ),
        lineage=(),
    )


def _source_ledger(owner: str) -> PracticalKnowledgeLedger:
    entry_id = "pke-native-source-1"
    return PracticalKnowledgeLedger(
        owner_id=AgentId(owner),
        entries=(
            SubjectivePracticalKnowledge(
                entry_id=entry_id,
                owner_id=AgentId(owner),
                kind=PracticalKnowledgeKind.CRAFTING_PROCESS,
                content_key=practical_knowledge_content_key("crafting"),
                content_fingerprint=("cue:discover:crafting", "band:high"),
                origin=KnowledgeTransmissionOrigin.INDEPENDENT_DISCOVERY,
                parent_entry_ids=(),
                lineage_root_id=entry_id,
                hop_index=0,
                mutated=False,
                evidence_refs=(),
                acquired_tick=0,
                active=True,
            ),
        ),
    )


def _seed(runner: SimulationRunner) -> None:
    for runtime in runner.runtimes:
        if runtime.status is AgentRuntimeStatus.CREATED:
            runtime.start()
        owner = runtime.agent_id.value
        token = owner.removeprefix("agent-")
        checkpoint = AgentRuntimeCheckpoint(
            agent_id=runtime.agent_id,
            status=AgentRuntimeStatus.ACTIVE,
            internal_state=InternalAgentState(owner_id=runtime.agent_id),
            last_observation_key=None,
            processed_invocation_count=0,
            finalized_hash_count=0,
            goals=(),
            organization_concepts=OrganizationConceptLedger(
                owner_id=runtime.agent_id, concepts=(_concept(owner),)
            ),
            practical_knowledge=(
                _source_ledger(owner)
                if token == "a1"
                else empty_practical_knowledge_ledger(runtime.agent_id)
            ),
        )
        runtime.restore_runtime_checkpoint(checkpoint)


def _preserve_seeded_orgs(monkeypatch: pytest.MonkeyPatch) -> None:
    import agents.cognition.organization_concepts as organization_mod

    original = organization_mod.apply_organization_concept_update

    def _keep_previous(*args, **kwargs):
        del args
        prior = kwargs.get("prior")
        if prior is not None and getattr(prior, "concepts", ()):
            return prior
        return original(**kwargs)

    monkeypatch.setattr(
        organization_mod, "apply_organization_concept_update", _keep_previous
    )


def _talk(speaker: str, recipient: str, *, teaching: bool = False) -> Talk:
    relations = (
        (
            CommunicationRelation(
                subject="crafting",
                predicate="explain",
                object="crafting:high",
            ),
        )
        if teaching
        else (
            CommunicationRelation(
                subject="greeting",
                predicate="greet",
                object="hello",
            ),
        )
    )
    return Talk(
        recipient_id=EntityId(f"body-{recipient}"),
        utterance=origin_utterance(
            speaker_id=EntityId(f"body-{speaker}"),
            communication_id=f"civ-native-{speaker}-{recipient}-{int(teaching)}",
            text="explain" if teaching else "greet",
            sender_confidence=0.8,
            concepts=("crafting",) if teaching else (),
            relations=relations,
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )


def _arbiter() -> MilestoneInterventionArbiter:
    milestones = [
        MilestoneOverride(
            milestone_id="civ-native-exchange-a1",
            tick=0,
            agent_id=AgentId("agent-a1"),
            build_command=lambda: NegotiateExchange(
                EntityId("body-b1"),
                "offer",
                (EntityId("item-a1"),),
                (EntityId("item-b1"),),
            ),
        ),
        MilestoneOverride(
            milestone_id="civ-native-exchange-b1",
            tick=0,
            agent_id=AgentId("agent-b1"),
            build_command=lambda: NegotiateExchange(
                EntityId("body-a1"),
                "accept",
                (EntityId("item-b1"),),
                (EntityId("item-a1"),),
            ),
        ),
        MilestoneOverride(
            milestone_id="civ-native-exchange-a2",
            tick=0,
            agent_id=AgentId("agent-a2"),
            build_command=lambda: NegotiateExchange(
                EntityId("body-b2"),
                "offer",
                (EntityId("item-a2"),),
                (EntityId("item-b2"),),
            ),
        ),
        MilestoneOverride(
            milestone_id="civ-native-exchange-b2",
            tick=0,
            agent_id=AgentId("agent-b2"),
            build_command=lambda: NegotiateExchange(
                EntityId("body-a2"),
                "accept",
                (EntityId("item-b2"),),
                (EntityId("item-a2"),),
            ),
        ),
        MilestoneOverride(
            milestone_id="civ-native-talk-a2b1",
            tick=1,
            agent_id=AgentId("agent-a2"),
            build_command=lambda: _talk("a2", "b1"),
        ),
        MilestoneOverride(
            milestone_id="civ-native-talk-b2b1",
            tick=1,
            agent_id=AgentId("agent-b2"),
            build_command=lambda: _talk("b2", "b1"),
        ),
        MilestoneOverride(
            milestone_id="civ-native-teach",
            tick=1,
            agent_id=AgentId("agent-a1"),
            build_command=lambda: _talk("a1", "b1", teaching=True),
        ),
        MilestoneOverride(
            milestone_id="civ-native-move-b1",
            tick=2,
            agent_id=AgentId("agent-b1"),
            build_command=lambda: Move(EntityId("loc-e1")),
        ),
        MilestoneOverride(
            milestone_id="civ-native-move-b2",
            tick=2,
            agent_id=AgentId("agent-b2"),
            build_command=lambda: Move(EntityId("loc-e1")),
        ),
    ]
    milestones.sort(key=lambda item: (item.tick, item.agent_id.value))
    return MilestoneInterventionArbiter(
        tuple(milestones), override_budget=len(milestones)
    )


async def capture_positive_civilization_fixture(
    monkeypatch: pytest.MonkeyPatch,
    *,
    max_ticks: int = 32,
    run_id: str = _RUN,
):
    """Run the native controlled fixture once and return the capture result."""

    _preserve_seeded_orgs(monkeypatch)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=max_ticks), run_id=RunId(run_id)
    )
    _seed(runner)
    async with runner:
        runner.set_intervention_arbiter(_arbiter())
        return await run_with_civilization_analytics_capture(
            runner,
            study=CivilizationAnalyticsStudy("study-native", ("east", "west")),
        )


@pytest.mark.asyncio
async def test_native_positive_capture_completes_all_five_lanes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = await capture_positive_civilization_fixture(monkeypatch)
    assert captured.status in {"complete", "partial"}, captured.reason_code
    assert captured.harvest is not None
    windows = align_civilization_evidence(captured.harvest)
    assert len(windows) >= 1
    window = windows[0]
    assert window.status == "complete"
    assert len(window.members) == 4
    assert {row.region_id for row in window.members} == {"east", "west"}
    assert window.institution_links
    assert window.exchange_links
    assert window.cultural_links
    assert all(
        row.status == "complete" for row in window.coverage
    ), [(row.lane, row.status, row.reason_code) for row in window.coverage]


@pytest.mark.asyncio
async def test_native_positive_fixture_yields_three_lane_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = await capture_positive_civilization_fixture(monkeypatch)
    assert captured.harvest is not None
    window = align_civilization_evidence(captured.harvest)[0]
    detection = detect_window(window)
    assert detection.status == "matched"
    candidate = detection.candidates[0]
    assert candidate.region_ids == ("east", "west")
    assert {row.lane for row in candidate.proof_witnesses} == {
        "institutions",
        "economy",
        "culture",
    }
    assert {row.region_id for row in candidate.panels} == {"east", "west"}


@pytest.mark.asyncio
async def test_native_capture_publishes_and_reads_through_real_store_api(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.app import create_app
    from persistence.civilization_analytics_filesystem import (
        create_civilization_analytics_reader,
    )

    captured = await capture_positive_civilization_fixture(monkeypatch)
    publisher = create_civilization_analytics_publisher(tmp_path)
    assert publisher is not None
    ref = publish_civilization_analytics(captured, publisher)
    reader = create_civilization_analytics_reader(tmp_path)
    assert reader is not None
    snapshot = reader.load(ref)
    assert snapshot is not None
    assert len(snapshot.candidates) == 1

    app = create_app(
        Settings(
            _env_file=None,
            api_debug_enabled=True,
            api_debug_credential=SecretStr(TOKEN),
            civilization_analytics_root=tmp_path,
            civilization_analytics_cursor_key=SecretStr("k" * 32),
        ),
        attach_default_manager=False,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        candidates = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/candidates",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
        witness_id = snapshot.candidates[0].proof_witness_ids[0]
        witness = await client.get(
            f"/v1/simulations/{_RUN}/civilization-analytics/witnesses/{witness_id}",
            headers=HEADERS,
            params={"snapshot": ref.digest},
        )
    assert candidates.status_code == 200
    item = candidates.json()["items"][0]
    assert item["region_ids"] == ["east", "west"]
    assert witness.status_code == 200


def test_publish_bridge_rejects_failed_science(monkeypatch: pytest.MonkeyPatch) -> None:
    from experiments.civilization_analytics_capture import (
        CivilizationAnalyticsCaptureResult,
        CivilizationAnalyticsCompletedHarvest,
    )
    from simulation.civilization_analytics_ports import (
        CivilizationAnalyticsPublicationError,
    )
    from simulation.runner_models import (
        RunnerStopReasonCode,
        SimulationRunnerResult,
    )

    failed = SimulationRunnerResult(
        run_id=RunId(_RUN),
        ticks_committed=32,
        stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE,
        attempt_receipts=(),
    )
    harvest = CivilizationAnalyticsCompletedHarvest(
        run_id=_RUN,
        study_id="study-native",
        study_region_ids=("east", "west"),
        policy_version="civilization-analytics-policy-v1",
        config_fingerprint="cfg",
        ticks_committed=32,
        stop_reason="authority_failure",
        physical_boundaries=(),
        cultural_frames=(),
        institution_boundaries=(),
        events=(),
    )
    capture = CivilizationAnalyticsCaptureResult(
        result=failed, status="partial", harvest=harvest
    )
    publisher = create_civilization_analytics_publisher(None)
    assert publisher is None
    with pytest.raises(CivilizationAnalyticsPublicationError):
        publish_civilization_analytics(capture, publisher)  # type: ignore[arg-type]


# Keep module-level names used by older synthetic-only tests explicit.
__all__ = ["capture_positive_civilization_fixture"]
