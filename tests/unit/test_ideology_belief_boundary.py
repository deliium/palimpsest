# mypy: ignore-errors
"""Finalized-boundary export for ideology-like belief evidence."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from memory.belief_formation import (
    DEFAULT_BELIEF_FORMATION_POLICY,
    transmission_root_for_trace,
)
from memory.belief_service import InMemorySemanticBeliefService
from memory.beliefs import (
    BeliefActivationState,
    BeliefConfidenceState,
    BeliefEvidenceBundle,
    BeliefEvidenceContribution,
    BeliefPolicyRef,
    BeliefRevisionRequest,
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    EvidenceStance,
    SemanticClaim,
)
from memory.models import (
    CommunicatedTransmissionMeta,
    ConceptMention,
    MemoryId,
    MemoryMutationBatch,
    MemoryProvenance,
    MemoryRelation,
    MemoryRunId,
    MemoryScope,
    MemorySituationContext,
    MemorySourceKind,
    MemoryTrace,
    MentionId,
    RelationEndpoint,
    RelationEndpointKind,
)
from memory.service import InMemoryMemoryService
from simulation.fork_checkpoint import ForkCheckpointError
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
    IdeologyBeliefBoundary,
    IdeologyBeliefEvidenceError,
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
from world.identifiers import EntityId, EventId, WorldId, WorldRevision
from world.models import LifeStatus, default_physical_rules
from world.values import Health

pytestmark = pytest.mark.unit

_THEMES = (
    "legitimate_authority",
    "resource_distribution",
    "group_identity",
    "acceptable_behavior",
    "social_organization",
)


def _claim() -> SemanticClaim:
    return SemanticClaim(
        subject=ClaimSubject(
            kind=ClaimSubjectKind.CONCEPT, concept="council"
        ),
        predicate="decides",
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value="binding"),
    )


def _codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=tuple(
            BeliefThemeSelector(
                theme=theme,
                issue_id=f"issue-{theme}",
                value_id="yes",
                semantic_claim=SemanticClaim(
                    subject=ClaimSubject(
                        kind=ClaimSubjectKind.CONCEPT,
                        concept=f"subject-{theme}",
                    ),
                    predicate=f"predicate-{theme}",
                    value=ClaimValue(
                        kind=BeliefValueKind.TEXT,
                        text_value=f"value-{theme}",
                    ),
                ),
            )
            for theme in _THEMES
        )
    )


def _authority_codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            BeliefThemeSelector(
                theme="legitimate_authority",
                issue_id="authority",
                value_id="binding",
                semantic_claim=_claim(),
            ),
        )
    )


def _two_atom_codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            BeliefThemeSelector(
                theme="legitimate_authority",
                issue_id="authority",
                value_id="binding",
                semantic_claim=_claim(),
            ),
            BeliefThemeSelector(
                theme="group_identity",
                issue_id="identity",
                value_id="insider",
                semantic_claim=SemanticClaim(
                    subject=ClaimSubject(
                        kind=ClaimSubjectKind.CONCEPT, concept="band"
                    ),
                    predicate="membership",
                    value=ClaimValue(
                        kind=BeliefValueKind.TEXT, text_value="insider"
                    ),
                ),
            ),
        )
    )


def _config(*, max_ticks: int = 2) -> SimulationRunnerConfig:
    first = alive_body("body-1")
    second = alive_body("body-2")
    first_id = AgentId("agent-1")
    second_id = AgentId("agent-2")
    return replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-ideology-evidence",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-ideology-evidence"),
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


def _active_request(
    *, owner: AgentId, claim: SemanticClaim | None = None, tick: int = 0
) -> BeliefRevisionRequest:
    policy = BeliefPolicyRef(policy_id="test", version="1")
    return BeliefRevisionRequest(
        owner_id=owner,
        operation_id=f"op-{owner.value}",
        logical_tick=tick,
        claim=claim or _claim(),
        evidence=BeliefEvidenceBundle(
            supporting=(
                BeliefEvidenceContribution(
                    memory_id=MemoryId("m-1"),
                    stance=EvidenceStance.SUPPORTING,
                    contribution=0.5,
                    ordinal=0,
                    lineage_root_id=MemoryId("m-1"),
                ),
                BeliefEvidenceContribution(
                    memory_id=MemoryId("m-2"),
                    stance=EvidenceStance.SUPPORTING,
                    contribution=0.5,
                    ordinal=1,
                    lineage_root_id=MemoryId("m-2"),
                ),
            ),
            contradicting=(),
        ),
        policy=policy,
        activation_state=BeliefActivationState.ACTIVE,
        confidence=BeliefConfidenceState(
            confidence=0.8, support_mass=0.8, contradiction_mass=0.0
        ),
    )


class _BundleProxy:
    def __init__(self, scope: MemoryScope, belief: object, memory: object) -> None:
        self.scope = scope
        self.belief = belief
        self.memory = memory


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
    roots: tuple[str, ...] | None = None,
) -> BeliefRevisionRequest:
    roots = roots or tuple(memory_id for memory_id, _ in contributions)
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
                    lineage_root_id=MemoryId(roots[ordinal]),
                )
                for ordinal, (memory_id, contribution) in enumerate(contributions)
            ),
            contradicting=(),
        ),
        policy=DEFAULT_BELIEF_FORMATION_POLICY.as_ref(),
    )


def _communicated_trace(
    *,
    owner: AgentId,
    memory_id: str,
    tick: int,
    event_id: str,
    speaker: str,
    subject: str,
    predicate: str,
    value: str,
    root: str,
) -> MemoryTrace:
    subject_mention = ConceptMention(
        mention_id=MentionId(f"{memory_id}-subject"), concept=subject
    )
    value_mention = ConceptMention(
        mention_id=MentionId(f"{memory_id}-value"), concept=value
    )
    return MemoryTrace(
        memory_id=MemoryId(memory_id),
        owner_id=owner,
        world_revision=WorldRevision(0),
        concepts=(subject_mention, value_mention),
        entities=(),
        relations=(
            MemoryRelation(
                relation_id=MentionId(f"{memory_id}-relation"),
                predicate=predicate,
                subject=RelationEndpoint(
                    kind=RelationEndpointKind.CONCEPT,
                    mention_id=subject_mention.mention_id,
                ),
                object=RelationEndpoint(
                    kind=RelationEndpointKind.CONCEPT,
                    mention_id=value_mention.mention_id,
                ),
            ),
        ),
        context=MemorySituationContext(),
        emotional_salience=0.0,
        confidence=1.0,
        provenance=MemoryProvenance(
            kind=MemorySourceKind.COMMUNICATED,
            source_tick=tick,
            observed_source_id=EventId(event_id),
            speaker_id=EntityId(speaker),
            transmission=CommunicatedTransmissionMeta(
                communication_id=root,
                action_kind="tell",
                hop_count=0,
                sender_confidence=1.0,
                receiver_confidence=1.0,
                content_fingerprint="a" * 64,
                source_agent_chain=(EntityId(speaker),),
                transmission_root_id=root,
            ),
        ),
        created_tick=tick,
        source_tick=tick,
        last_access_tick=tick,
        access_count=0,
    )


@pytest.mark.asyncio
async def test_boundary_zero_projects_empty_observed_portfolios() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-zero")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        codebook = _codebook()
        boundary = await runner.export_ideology_belief_boundary(codebook=codebook)
        assert type(boundary) is IdeologyBeliefBoundary
        assert boundary.boundary_tick == 0
        assert boundary.codebook_digest == codebook.digest
        assert boundary.living_owners == ("agent-1", "agent-2")
        assert boundary.observed_owners == ("agent-1", "agent-2")
        assert boundary.deliveries == ()
        assert all(portfolio.rows == () for portfolio in boundary.portfolios)
        assert boundary.coverage.native_heads == 0


@pytest.mark.asyncio
async def test_export_requires_initialized_boundary() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-pending")
    )
    async with runner:
        with pytest.raises(ForkCheckpointError):
            await runner.export_ideology_belief_boundary(codebook=_codebook())


@pytest.mark.asyncio
async def test_export_reads_commit_facing_bundle_not_construction_handles() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-bundle")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        bundle = runner._agents[0]
        scope = bundle.bundle.scope
        replacement_belief = InMemorySemanticBeliefService(scope)
        replacement_memory = InMemoryMemoryService(scope)
        coded_claim = _codebook().entries[0].semantic_claim
        assert coded_claim is not None
        await replacement_belief.revise(
            _active_request(owner=scope.owner_id, claim=coded_claim)
        )
        assert await bundle.belief_service.snapshot() == ()
        object.__setattr__(
            bundle,
            "bundle",
            _BundleProxy(scope, replacement_belief, replacement_memory),
        )
        boundary = await runner.export_ideology_belief_boundary(
            codebook=_codebook()
        )
        portfolio = boundary.portfolio("agent-1")
        assert portfolio is not None
        assert len(portfolio.rows) == 1
        assert portfolio.rows[0].source_kind == "semantic"
        assert portfolio.rows[0].revision_id is not None


@pytest.mark.asyncio
async def test_export_rejects_foreign_scope_bundle() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-foreign")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        bundle = runner._agents[0]
        scope = bundle.bundle.scope
        foreign_scope = MemoryScope(
            run_id=MemoryRunId("other-run"), owner_id=scope.owner_id
        )
        object.__setattr__(
            bundle,
            "bundle",
            _BundleProxy(
                foreign_scope, bundle.belief_service, bundle.memory_service
            ),
        )
        with pytest.raises(IdeologyBeliefEvidenceError) as caught:
            await runner.export_ideology_belief_boundary(codebook=_codebook())
        assert caught.value.reason_code == "ideology_belief_evidence_ownership"


@pytest.mark.asyncio
async def test_terminal_export_after_finish_is_repeatable_and_inert() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2), run_id=RunId("run-ideology-terminal")
    )
    async with runner:
        result = await runner.run()
        assert result.ticks_committed == 2
        first = await runner.export_ideology_belief_boundary(codebook=_codebook())
        second = await runner.export_ideology_belief_boundary(codebook=_codebook())
        assert first == second
        assert first.boundary_tick == 2
        assert first.revision == runner.engine.revision.value
        assert runner.ticks_committed == 2


@pytest.mark.asyncio
async def test_corrupt_receipt_rejects_the_whole_boundary() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=1), run_id=RunId("run-ideology-corrupt")
    )
    async with runner:
        await runner.run()
        receipt = runner._finalized_tick_receipts[-1]
        runner._finalized_tick_receipts[-1] = replace(
            receipt, event_count=receipt.event_count + 1
        )
        with pytest.raises(IdeologyBeliefEvidenceError):
            await runner.export_ideology_belief_boundary(codebook=_codebook())


@pytest.mark.asyncio
async def test_legacy_snapshot_accessor_is_read_only() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-legacy")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        runtime = runner._agents[0].runtime
        before_tick = runner.ticks_committed
        before_revision = runner.engine.revision.value
        assert runtime._snapshot_legacy_beliefs_for_research() == ()
        assert runner.ticks_committed == before_tick
        assert runner.engine.revision.value == before_revision


def test_boundary_validation_rejects_owner_overflow() -> None:
    from simulation.ideology_belief_evidence import (
        IdeologyBeliefBoundary,
        IdeologyBeliefCoverage,
    )

    with pytest.raises(IdeologyBeliefEvidenceError):
        IdeologyBeliefBoundary(
            run_id="run-1",
            boundary_tick=0,
            revision=0,
            codebook_digest="a" * 64,
            living_owners=tuple(f"agent-{index}" for index in range(257)),
            portfolios=(),
            activation_witnesses=(),
            deliveries=(),
            coverage=IdeologyBeliefCoverage(),
        )


@pytest.mark.asyncio
async def test_boundary_exports_exact_communicated_activation_witness() -> None:
    factories, beliefs, memories = _service_factories()
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2),
        run_id=RunId("run-ideology-witness"),
        factories=factories,
    )
    async with runner:
        await runner.run()
        receiver = AgentId("agent-2")
        trace = _communicated_trace(
            owner=receiver,
            memory_id="m-comm",
            tick=1,
            event_id="evt-tell",
            speaker="body-1",
            subject="council",
            predicate="decides",
            value="binding",
            root="m-comm",
        )
        await memories["agent-2"].apply(MemoryMutationBatch(writes=(trace,)))
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=0,
                operation="seed-candidate",
                contributions=(("m-seed", 0.397),),
            )
        )
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=1,
                operation="seed-active",
                contributions=(("m-comm", 0.2),),
                roots=(transmission_root_for_trace(trace).value,),
            )
        )
        boundary = await runner.export_ideology_belief_boundary(
            codebook=_authority_codebook()
        )
    witnesses = [
        witness
        for witness in boundary.activation_witnesses
        if witness.owner_id == "agent-2"
    ]
    assert len(witnesses) == 1
    witness = witnesses[0]
    assert witness.atom.theme == "legitimate_authority"
    assert len(witness.supports) == 1
    support = witness.supports[0]
    assert support.event_id == "evt-tell"
    assert support.speaker_id == "agent-1"
    assert support.memory_id == "m-comm"
    assert support.declared_root == "m-comm"
    assert support.transmission_root_id.startswith("tr-")


@pytest.mark.asyncio
async def test_boundary_marks_same_tick_revision_candidates_ambiguous() -> None:
    factories, beliefs, _ = _service_factories()
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2),
        run_id=RunId("run-ideology-ambiguous"),
        factories=factories,
    )
    async with runner:
        await runner.run()
        receiver = AgentId("agent-2")
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=1,
                operation="seed-active-one",
                contributions=(("m-one-a", 0.25), ("m-one-b", 0.25)),
            )
        )
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=1,
                operation="seed-active-two",
                contributions=(("m-two", 0.25),),
            )
        )
        boundary = await runner.export_ideology_belief_boundary(
            codebook=_authority_codebook()
        )
    assert boundary.coverage.ambiguous_activations >= 1
    assert "activation_ambiguous" in boundary.coverage_codes
    assert all(
        witness.owner_id != "agent-2"
        for witness in boundary.activation_witnesses
    )


@pytest.mark.asyncio
async def test_boundary_missing_history_keeps_portfolio_and_marks_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factories, beliefs, _ = _service_factories()
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2),
        run_id=RunId("run-ideology-missing-history"),
        factories=factories,
    )

    async def _missing_history(self: object, belief_id: object) -> None:
        return None

    monkeypatch.setattr(
        InMemorySemanticBeliefService, "history", _missing_history
    )
    async with runner:
        await runner.run()
        receiver = AgentId("agent-2")
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=1,
                operation="seed-active",
                contributions=(("m-one-a", 0.25), ("m-one-b", 0.25)),
            )
        )
        boundary = await runner.export_ideology_belief_boundary(
            codebook=_authority_codebook()
        )
    portfolio = boundary.portfolio("agent-2")
    assert portfolio is not None
    assert len(portfolio.rows) == 1
    assert "activation_history_missing" in boundary.coverage_codes
    assert boundary.activation_witnesses == ()


@pytest.mark.asyncio
async def test_boundary_history_call_cap_rejects_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import simulation.ideology_belief_evidence as evidence

    factories, beliefs, _ = _service_factories()
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2),
        run_id=RunId("run-ideology-history-cap"),
        factories=factories,
    )
    async with runner:
        await runner.run()
        receiver = AgentId("agent-2")
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=_claim(),
                tick=1,
                operation="seed-authority",
                contributions=(("m-a", 0.25), ("m-b", 0.25)),
            )
        )
        second = _two_atom_codebook().entries[0].semantic_claim
        assert second is not None
        await beliefs["agent-2"].revise(
            _seed_request(
                owner=receiver,
                claim=second,
                tick=1,
                operation="seed-identity",
                contributions=(("m-c", 0.25), ("m-d", 0.25)),
            )
        )
        monkeypatch.setattr(evidence, "MAX_BOUNDARY_HISTORY_CALLS", 1)
        with pytest.raises(IdeologyBeliefEvidenceError) as caught:
            await runner.export_ideology_belief_boundary(
                codebook=_two_atom_codebook()
            )
    assert caught.value.reason_code == "ideology_belief_evidence_quota"


def test_boundary_validation_rejects_native_head_overflow() -> None:
    from simulation.ideology_belief_evidence import (
        IdeologyBeliefBoundary,
        IdeologyBeliefCoverage,
        OwnerBeliefPortfolio,
        PortfolioCounts,
    )

    portfolio = OwnerBeliefPortfolio(
        owner_id="agent-1",
        observed=True,
        rows=(),
        counts=PortfolioCounts(
            native_heads=4097,
            coded_rows=0,
            inactive_heads=0,
            opaque_rows=0,
            unmatched_rows=0,
            duplicate_projections=0,
            below_threshold=0,
        ),
    )
    with pytest.raises(IdeologyBeliefEvidenceError):
        IdeologyBeliefBoundary(
            run_id="run-1",
            boundary_tick=0,
            revision=0,
            codebook_digest="a" * 64,
            living_owners=("agent-1",),
            portfolios=(portfolio,),
            activation_witnesses=(),
            deliveries=(),
            coverage=IdeologyBeliefCoverage(
                living_owners=1,
                observed_owners=1,
                native_heads=4097,
            ),
        )


@pytest.mark.asyncio
async def test_boundary_excludes_dead_owners_from_living_roster() -> None:
    config = _config()
    dead_bodies = tuple(
        replace(
            body,
            health=Health(0),
            life_status=LifeStatus.DEAD,
        )
        if body.entity_id.value == "body-2"
        else body
        for body in config.scenario.bodies
    )
    config = replace(
        config,
        scenario=replace(config.scenario, bodies=dead_bodies),
    )
    runner = await SimulationRunner.from_config(
        config, run_id=RunId("run-ideology-dead-owner")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        boundary = await runner.export_ideology_belief_boundary(
            codebook=_authority_codebook()
        )
    assert boundary.living_owners == ("agent-1",)


@pytest.mark.asyncio
async def test_export_rejects_pending_owner_finalization() -> None:
    runner = await SimulationRunner.from_config(
        _config(), run_id=RunId("run-ideology-pending-finalization")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        class _Pending:
            async def list_pending_for_run(
                self, *, run_id: object
            ) -> tuple[object, ...]:
                del run_id
                return (object(),)

        runner._pending_finalizations = _Pending()
        with pytest.raises(ForkCheckpointError):
            await runner.export_ideology_belief_boundary(
                codebook=_authority_codebook()
            )
