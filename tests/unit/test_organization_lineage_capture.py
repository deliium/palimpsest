# mypy: ignore-errors
"""Organization-lineage capture lifecycle and delivery tests."""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from agents.cognition.models import InternalAgentState
from agents.cognition.organization_concepts import (
    OrganizationConcept,
    OrganizationConceptLedger,
    OrganizationConceptualization,
    OrganizationEvidenceChannel,
    OrganizationIdentityBelief,
    OrganizationIdentityStance,
    OrganizationLineageKind,
    OrganizationLineageRecord,
    OrganizationMemberBelief,
    OrganizationMembershipBasis,
    OrganizationMembershipStatus,
    OrganizationProcedureBelief,
    OrganizationProcedureKind,
    OrganizationStatus,
    OrganizationTemporalScope,
    organization_concept_id,
    organization_lineage_id,
)
from agents.cognition.organization_lineage_communication import (
    OrganizationLifecycleDeclaration,
    OrganizationLifecycleKind,
    organization_lifecycle_relation,
)
from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.organization_lineage_capture import (
    run_with_organization_lineage_capture,
)
from simulation.models import RunId
from simulation.organization_lineage_codec import encode_organization_lineage_snapshot
from simulation.run_control import AgentRuntimeCheckpoint, AgentRuntimeStatus
from simulation.runner import SimulationRunner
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
from world.actions import Talk, Wait
from world.communications import CommunicationSourceBasis, origin_utterance
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit

_DIGEST = "a" * 64


def _org_config(*, max_ticks: int = 4) -> SimulationRunnerConfig:
    body_a = alive_body("body-a")
    body_b = alive_body("body-b")
    agent_a = AgentId("agent-a")
    agent_b = AgentId("agent-b")
    return replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-organization-lineage",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-organization-lineage"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(body_capacity=8),),
                bodies=(body_a, body_b),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=agent_a,
                    entity_id=body_a.entity_id,
                    cognition=AgentCognitionSpec(agent_id=agent_a),
                ),
                AgentRunnerSpec(
                    agent_id=agent_b,
                    entity_id=body_b.entity_id,
                    cognition=AgentCognitionSpec(agent_id=agent_b),
                ),
            ),
            max_ticks=max_ticks,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks,
            stop_on_all_agents_terminal=False,
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )


def _concept(
    *,
    owner: AgentId,
    creation_tick: int,
    members: tuple[str, ...],
    anchor: str,
    last_tick: int,
) -> OrganizationConcept:
    organization_id = organization_concept_id(
        owner.value, creation_tick, members, (anchor,)
    )
    lineage = OrganizationLineageRecord(
        lineage_id=organization_lineage_id(
            owner.value,
            "emerged",
            creation_tick,
            (organization_id,),
            (organization_id,),
        ),
        kind=OrganizationLineageKind.EMERGED,
        tick=creation_tick,
        from_ids=(organization_id,),
        to_ids=(organization_id,),
        evidence_digest=_DIGEST,
    )
    return OrganizationConcept(
        organization_id=organization_id,
        owner_id=owner,
        creation_tick=creation_tick,
        inception_digest=_DIGEST,
        status=OrganizationStatus.RECOGNIZED,
        temporal_scope=OrganizationTemporalScope.ONGOING,
        strength=0.6,
        member_evidence_count=3,
        structural_channel_count=2,
        first_tick=creation_tick,
        last_tick=last_tick,
        members=tuple(
            OrganizationMemberBelief(
                member_id=member_id,
                status=OrganizationMembershipStatus.EXPLICIT,
                basis=OrganizationMembershipBasis.PARTICIPATION,
                temporal_scope=OrganizationTemporalScope.ONGOING,
                first_tick=creation_tick,
                last_tick=last_tick,
                strength=0.6,
                channels=(OrganizationEvidenceChannel.OBSERVED,),
                independently_evidenced=True,
            )
            for member_id in members
        ),
        procedures=(
            OrganizationProcedureBelief(
                procedure_kind=OrganizationProcedureKind.INSTITUTION_CONCEPT,
                anchor_id=anchor,
                recurrence=2,
                status=OrganizationStatus.RECOGNIZED,
                first_tick=creation_tick,
                last_tick=last_tick,
            ),
        ),
        resources=(),
        records=(),
        identities=(
            OrganizationIdentityBelief(
                label_token=anchor,
                conceptualization=OrganizationConceptualization.NAMED_CUSTOM,
                stance=OrganizationIdentityStance.MEMBER,
                first_tick=creation_tick,
                last_tick=last_tick,
            ),
        ),
        lineage=(lineage,),
    )


def _seed_two_concepts(runner: SimulationRunner) -> tuple[str, str]:
    owner = AgentId("agent-a")
    # Boundary 0 rejects future creation/last ticks; keep both present from start.
    pred = _concept(
        owner=owner,
        creation_tick=0,
        members=("agent-a", "agent-b"),
        anchor="pred-anchor",
        last_tick=0,
    )
    succ = _concept(
        owner=owner,
        creation_tick=0,
        members=("agent-a", "agent-b"),
        anchor="succ-anchor",
        last_tick=0,
    )
    ledger = OrganizationConceptLedger(owner_id=owner, concepts=(pred, succ))
    for runtime in runner.runtimes:
        if runtime.status is AgentRuntimeStatus.CREATED:
            runtime.start()
        if runtime.agent_id != owner:
            continue
        checkpoint = AgentRuntimeCheckpoint(
            agent_id=owner,
            status=AgentRuntimeStatus.ACTIVE,
            internal_state=InternalAgentState(owner_id=owner),
            last_observation_key=None,
            processed_invocation_count=0,
            finalized_hash_count=0,
            goals=(),
            organization_concepts=ledger,
        )
        runtime.restore_runtime_checkpoint(checkpoint)
    return pred.organization_id, succ.organization_id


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


def _talk(
    *,
    speaker: str,
    recipient: str,
    communication_id: str,
    declaration: OrganizationLifecycleDeclaration,
) -> Talk:
    return Talk(
        recipient_id=EntityId(recipient),
        utterance=origin_utterance(
            text="lineage",
            speaker_id=EntityId(speaker),
            communication_id=communication_id,
            relations=(organization_lifecycle_relation(declaration),),
            source_basis=CommunicationSourceBasis.UNREFERENCED,
        ),
    )


class _ScheduleArbiter:
    def __init__(self, schedule: dict[tuple[int, str], object]):
        self._schedule = schedule

    def maybe_replace(self, *, tick, agent_id, proposed_command):
        del proposed_command
        command = self._schedule.get((tick, agent_id.value))
        if command is not None:
            return command
        return Wait()


def _history_fingerprint(runner: SimulationRunner) -> tuple[tuple[str, str, int], ...]:
    events = tuple(runner.engine.export_events().events)
    return tuple(
        (event.event_id.value, type(event.details).__name__, event.tick)
        for event in events
    )


@pytest.mark.asyncio
async def test_boundary_zero_has_no_batch() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-lineage-zero"),
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        zero = await runner.export_organization_lineage_boundary()
        assert zero.boundary_tick == 0
        assert zero.batch is None


@pytest.mark.asyncio
async def test_capture_off_never_exports(monkeypatch: pytest.MonkeyPatch) -> None:
    from simulation.runner import SimulationRunner as RunnerCls

    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-lineage-off"),
    )
    export = AsyncMock(
        side_effect=AssertionError("export must not run when capture=False")
    )
    monkeypatch.setattr(RunnerCls, "export_organization_lineage_boundary", export)
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=False)
    assert captured.status == "disabled"
    assert captured.snapshot is None
    assert captured.result.ticks_committed == 2
    export.assert_not_called()


@pytest.mark.asyncio
async def test_capture_unsupported_without_organizations() -> None:
    config = replace(
        _org_config(max_ticks=2),
        v4_capability_flags=V4CapabilityFlags(organizations=False),
    )
    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId("run-lineage-no-org"),
    )
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "unavailable"
    assert captured.reason_code == "organizations_required"
    assert captured.snapshot is None
    assert captured.result.ticks_committed == 2


@pytest.mark.asyncio
async def test_capture_exact_horizon_and_terminal_sample() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=3),
        run_id=RunId("run-lineage-horizon"),
    )
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "complete"
    assert captured.snapshot is not None
    assert captured.snapshot.ticks_committed == 3
    assert captured.snapshot.last_covered_boundary == 3
    assert captured.snapshot.coverage_reason == "complete"


@pytest.mark.asyncio
async def test_capture_off_on_parity_and_twins() -> None:
    config = _org_config(max_ticks=3)
    run_id = RunId("run-lineage-parity")

    off_runner = await SimulationRunner.from_config(config, run_id=run_id)
    async with off_runner:
        off = await run_with_organization_lineage_capture(off_runner, capture=False)
        off_fp = _history_fingerprint(off_runner)
    assert off.status == "disabled"

    on_runner = await SimulationRunner.from_config(config, run_id=run_id)
    async with on_runner:
        on = await run_with_organization_lineage_capture(on_runner, capture=True)
        on_fp = _history_fingerprint(on_runner)
    assert on.status == "complete"
    assert on.snapshot is not None
    assert on.result.ticks_committed == off.result.ticks_committed
    assert on.result.stop_reason == off.result.stop_reason
    assert on.result.objective_state_hash == off.result.objective_state_hash
    assert on.result.cognition_counters == off.result.cognition_counters
    assert on_fp == off_fp

    twin_runner = await SimulationRunner.from_config(config, run_id=run_id)
    async with twin_runner:
        twin = await run_with_organization_lineage_capture(twin_runner, capture=True)
    assert twin.status == "complete"
    assert twin.snapshot is not None
    assert encode_organization_lineage_snapshot(twin.snapshot) == (
        encode_organization_lineage_snapshot(on.snapshot)
    )


@pytest.mark.asyncio
async def test_five_lifecycle_declarations_deliver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _preserve_seeded_orgs(monkeypatch)
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=6),
        run_id=RunId("run-lineage-five"),
    )
    pred, succ = _seed_two_concepts(runner)
    extra = organization_concept_id("agent-a", 2, ("agent-b",), ("extra-anchor",))
    schedule = {
        (0, "agent-a"): _talk(
            speaker="body-a",
            recipient="body-b",
            communication_id="comm-split",
            declaration=OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.SPLIT,
                predecessor_ids=(pred,),
                successor_ids=(succ, extra),
            ),
        ),
        (1, "agent-a"): _talk(
            speaker="body-a",
            recipient="body-b",
            communication_id="comm-merge",
            declaration=OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.MERGE,
                predecessor_ids=(pred, succ),
                successor_ids=(extra,),
            ),
        ),
        (2, "agent-a"): _talk(
            speaker="body-a",
            recipient="body-b",
            communication_id="comm-dissolve",
            declaration=OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.DISSOLVE,
                predecessor_ids=(pred,),
                successor_ids=(),
            ),
        ),
        (3, "agent-a"): _talk(
            speaker="body-a",
            recipient="body-b",
            communication_id="comm-succ",
            declaration=OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
                predecessor_ids=(pred,),
                successor_ids=(succ,),
            ),
        ),
        (4, "agent-a"): _talk(
            speaker="body-a",
            recipient="body-b",
            communication_id="comm-absorb",
            declaration=OrganizationLifecycleDeclaration(
                kind=OrganizationLifecycleKind.ABSORB,
                predecessor_ids=(pred,),
                successor_ids=(succ,),
            ),
        ),
    }
    runner.set_intervention_arbiter(_ScheduleArbiter(schedule))
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "complete"
    assert captured.snapshot is not None
    kinds = {row.kind for row in captured.snapshot.transitions}
    assert kinds >= {
        "split",
        "merge",
        "dissolve",
        "create_successor",
        "absorb",
    }


@pytest.mark.asyncio
async def test_retrospective_declaration_visibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _preserve_seeded_orgs(monkeypatch)
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=3),
        run_id=RunId("run-lineage-retro"),
    )
    pred, succ = _seed_two_concepts(runner)
    runner.set_intervention_arbiter(
        _ScheduleArbiter(
            {
                (1, "agent-a"): _talk(
                    speaker="body-a",
                    recipient="body-b",
                    communication_id="comm-retro",
                    declaration=OrganizationLifecycleDeclaration(
                        kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
                        predecessor_ids=(pred,),
                        successor_ids=(succ,),
                        effective_tick=0,
                    ),
                )
            }
        )
    )
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "complete"
    assert captured.snapshot is not None
    speech = [
        row
        for row in captured.snapshot.transitions
        if row.provenance == "declaration" and row.kind == "create_successor"
    ]
    assert speech
    assert all(row.observed_boundary == 2 for row in speech)
    assert all(
        row.effective_tick == 0 or row.effective_tick is None for row in speech
    )
    assert all(row.observed_boundary != 1 for row in speech)


@pytest.mark.asyncio
async def test_calculator_failure_returns_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import analysis.organization_history as history_mod
    import experiments.organization_lineage_capture as capture_mod

    def _boom(_sealed):
        raise history_mod.OrganizationLineageHistoryError(
            "organization_lineage_snapshot_budget_overflow"
        )

    monkeypatch.setattr(
        capture_mod, "build_organization_lineage_snapshot", _boom
    )
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-lineage-calc"),
    )
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "unavailable"
    assert captured.snapshot is None
    assert captured.reason_code == "organization_lineage_snapshot_budget_overflow"
    assert captured.result.ticks_committed == 2


@pytest.mark.asyncio
async def test_capture_cap_yields_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    import experiments.organization_lineage_capture as capture_mod

    monkeypatch.setattr(capture_mod, "MAX_ORGANIZATION_LINEAGE_CAPTURE_ROWS", 1)
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=3),
        run_id=RunId("run-lineage-cap"),
    )
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status in {"partial", "unavailable"}
    if captured.status == "partial":
        assert captured.snapshot is not None
        assert captured.snapshot.coverage_reason == "partial"
        assert captured.reason_code == "capture_cap"


@pytest.mark.asyncio
async def test_played_snapshot_fixture(organization_lineage_played_snapshot) -> None:
    snapshot = organization_lineage_played_snapshot
    assert snapshot.nodes
    assert any(
        row.kind == "create_successor" and row.provenance == "declaration"
        for row in snapshot.transitions
    )


@pytest.mark.asyncio
async def test_non_bool_capture_is_caller_error() -> None:
    runner = await SimulationRunner.from_config(
        _org_config(max_ticks=2),
        run_id=RunId("run-lineage-bool"),
    )
    async with runner:
        with pytest.raises(TypeError, match="exact bool"):
            await run_with_organization_lineage_capture(
                runner, capture="yes"  # type: ignore[arg-type]
            )
