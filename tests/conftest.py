"""Pytest bootstrap for Palimpsest.

Application logging is never configured during collection. The only
application log-level setting is ``PALIMPSEST_LOG_LEVEL``; tests may emit
concise DEBUG diagnostics when ``PALIMPSEST_TEST_DEBUG`` is truthy.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import asyncpg
import pytest

APPLICATION_LOG_LEVEL_ENV: Final[str] = "PALIMPSEST_LOG_LEVEL"
TEST_DEBUG_ENV: Final[str] = "PALIMPSEST_TEST_DEBUG"
APPLICATION_LOGGING_CONFIGURED_DURING_COLLECTION: bool = False

_DOCKER_EXECUTABLES: Final[frozenset[str]] = frozenset(
    {"docker", "docker-compose", "podman", "nerdctl"}
)
_TRUTHY: Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})


def _debug_requested() -> bool:
    return os.environ.get(TEST_DEBUG_ENV, "").strip().lower() in _TRUTHY


def _emit_test_debug(message: str) -> None:
    if _debug_requested():
        print(f"[palimpsest-tests] DEBUG {message}", file=sys.stderr)


def pytest_configure(config: pytest.Config) -> None:
    """Register diagnostics without configuring application logging."""
    _emit_test_debug(
        "collection bootstrap "
        f"rootdir={config.rootpath} markexpr={config.option.markexpr!r}"
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Assign default markers from each test path."""
    _emit_test_debug(f"collected {len(items)} items")
    for item in items:
        path = Path(str(item.path)).as_posix()
        if "/tests/integration/" in path:
            item.add_marker(pytest.mark.integration)
        elif "/tests/compose/" in path:
            item.add_marker(pytest.mark.compose)
        elif "/tests/architecture/" in path:
            item.add_marker(pytest.mark.architecture)
        elif "/tests/typecheck/" in path:
            item.add_marker(pytest.mark.typecheck)
        elif (
            item.get_closest_marker("integration") is None
            and item.get_closest_marker("compose") is None
        ):
            item.add_marker(pytest.mark.unit)


def _command_executable(args: Any) -> str:
    if isinstance(args, (list, tuple)) and args:
        command = args[0]
    else:
        command = args
    return Path(str(command)).name


def _guard_docker_invocation(args: Any, *, nodeid: str) -> None:
    executable = _command_executable(args)
    if executable in _DOCKER_EXECUTABLES:
        raise RuntimeError(
            f"Unit test {nodeid} attempted to invoke {executable}. "
            "Docker is forbidden in unit tests."
        )


def _install_subprocess_guard(monkeypatch: pytest.MonkeyPatch, nodeid: str) -> None:
    original_run = subprocess.run
    original_popen = subprocess.Popen
    original_call = subprocess.call
    original_check_call = subprocess.check_call
    original_check_output = subprocess.check_output

    def run(args: Any, *rest: Any, **kwargs: Any) -> Any:
        _guard_docker_invocation(args, nodeid=nodeid)
        return original_run(args, *rest, **kwargs)

    def popen(args: Any, *rest: Any, **kwargs: Any) -> Any:
        _guard_docker_invocation(args, nodeid=nodeid)
        return original_popen(args, *rest, **kwargs)

    def call(args: Any, *rest: Any, **kwargs: Any) -> Any:
        _guard_docker_invocation(args, nodeid=nodeid)
        return original_call(args, *rest, **kwargs)

    def check_call(args: Any, *rest: Any, **kwargs: Any) -> Any:
        _guard_docker_invocation(args, nodeid=nodeid)
        return original_check_call(args, *rest, **kwargs)

    def check_output(args: Any, *rest: Any, **kwargs: Any) -> Any:
        _guard_docker_invocation(args, nodeid=nodeid)
        return original_check_output(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(subprocess, "call", call)
    monkeypatch.setattr(subprocess, "check_call", check_call)
    monkeypatch.setattr(subprocess, "check_output", check_output)


def _block_postgres(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError(
        "Unit tests cannot connect to PostgreSQL. Use the integration marker "
        "and PALIMPSEST_TEST_DATABASE_URL for disposable database tests."
    )


def _install_postgres_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asyncpg, "connect", _block_postgres)
    monkeypatch.setattr(asyncpg, "create_pool", _block_postgres)

    for module_name in ("psycopg", "psycopg2"):
        module = sys.modules.get(module_name)
        if module is not None and hasattr(module, "connect"):
            monkeypatch.setattr(module, "connect", _block_postgres)


def _install_inprocess_network_guard(
    monkeypatch: pytest.MonkeyPatch, *, nodeid: str
) -> None:
    """Block in-process TCP connects for unit tests.

    Covers direct ``socket`` connects in the pytest process only. Does **not**
    cover subprocesses. Compatible with ``httpx.MockTransport`` and
    ``httpx.ASGITransport`` (neither opens real sockets).
    """
    original_connect = socket.socket.connect
    original_create_connection = socket.create_connection

    def blocked_connect(self: socket.socket, address: Any) -> None:
        raise RuntimeError(
            f"Unit test {nodeid} attempted an in-process network connect to "
            f"{address!r}. Use MockTransport/ASGITransport; this guard does "
            "not cover subprocesses."
        )

    def blocked_create_connection(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError(
            f"Unit test {nodeid} attempted socket.create_connection. "
            "Use MockTransport/ASGITransport; this guard does not cover "
            "subprocesses."
        )

    monkeypatch.setattr(socket.socket, "connect", blocked_connect)
    monkeypatch.setattr(socket, "create_connection", blocked_create_connection)
    del original_connect, original_create_connection


@pytest.fixture(autouse=True)
def _forbid_live_infrastructure_in_unit_tests(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Prevent unit tests from invoking Docker, PostgreSQL, or live sockets."""
    if request.node.get_closest_marker("integration") is not None:
        yield
        return
    if request.node.get_closest_marker("compose") is not None:
        yield
        return

    _install_subprocess_guard(monkeypatch, request.node.nodeid)
    _install_postgres_guard(monkeypatch)
    _install_inprocess_network_guard(monkeypatch, nodeid=request.node.nodeid)
    yield


@pytest.fixture
async def organization_lineage_played_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    """Nonempty played organization-lineage snapshot for capture and HTTP tests."""

    from dataclasses import replace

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
    from simulation.agent_runtime import AgentRuntimeStatus
    from simulation.models import RunId
    from simulation.run_control import AgentRuntimeCheckpoint
    from simulation.runner import SimulationRunner
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentCognitionSpec,
        AgentRunnerSpec,
        MortalityMode,
        RunnerStopPolicy,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from tests.simulation_helpers import alive_body, make_location, make_weather
    from world.actions import Talk, Wait
    from world.communications import CommunicationSourceBasis, origin_utterance
    from world.identifiers import EntityId, WorldId, WorldRevision
    from world.models import default_physical_rules

    digest = "b" * 64
    owner = AgentId("agent-a")
    body_a = alive_body("body-a")
    body_b = alive_body("body-b")
    config = replace(
        base_runner_config_from_scenario(
            seed=17,
            stochastic_identity="cmp-v4-organization-lineage-played",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-organization-lineage-played"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(body_capacity=8),),
                bodies=(body_a, body_b),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=owner,
                    entity_id=body_a.entity_id,
                    cognition=AgentCognitionSpec(agent_id=owner),
                ),
                AgentRunnerSpec(
                    agent_id=AgentId("agent-b"),
                    entity_id=body_b.entity_id,
                    cognition=AgentCognitionSpec(agent_id=AgentId("agent-b")),
                ),
            ),
            max_ticks=3,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=3,
            stop_on_all_agents_terminal=False,
        ),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )

    def _concept(
        *, creation_tick: int, members: tuple[str, ...], anchor: str
    ) -> Any:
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
            evidence_digest=digest,
        )
        return OrganizationConcept(
            organization_id=organization_id,
            owner_id=owner,
            creation_tick=creation_tick,
            inception_digest=digest,
            status=OrganizationStatus.RECOGNIZED,
            temporal_scope=OrganizationTemporalScope.ONGOING,
            strength=0.6,
            member_evidence_count=3,
            structural_channel_count=2,
            first_tick=creation_tick,
            last_tick=creation_tick,
            members=tuple(
                OrganizationMemberBelief(
                    member_id=member_id,
                    status=OrganizationMembershipStatus.EXPLICIT,
                    basis=OrganizationMembershipBasis.PARTICIPATION,
                    temporal_scope=OrganizationTemporalScope.ONGOING,
                    first_tick=creation_tick,
                    last_tick=creation_tick,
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
                    last_tick=creation_tick,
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
                    last_tick=creation_tick,
                ),
            ),
            lineage=(lineage,),
        )

    import agents.cognition.organization_concepts as organization_mod

    original = organization_mod.apply_organization_concept_update

    def _keep_previous(*args: Any, **kwargs: Any) -> Any:
        del args
        prior = kwargs.get("prior")
        if prior is not None and getattr(prior, "concepts", None):
            return prior
        return original(**kwargs)

    monkeypatch.setattr(
        organization_mod, "apply_organization_concept_update", _keep_previous
    )

    pred = _concept(
        creation_tick=0, members=("agent-a", "agent-b"), anchor="played-pred"
    )
    succ = _concept(
        creation_tick=0, members=("agent-a", "agent-b"), anchor="played-succ"
    )
    ledger = OrganizationConceptLedger(owner_id=owner, concepts=(pred, succ))

    class _PlayedArbiter:
        def maybe_replace(
            self,
            *,
            tick: int,
            agent_id: Any,
            proposed_command: Any,
        ) -> Any:
            del proposed_command
            if tick == 1 and agent_id.value == "agent-a":
                return Talk(
                    recipient_id=EntityId("body-b"),
                    utterance=origin_utterance(
                        text="lineage",
                        speaker_id=EntityId("body-a"),
                        communication_id="comm-played-succ",
                        relations=(
                            organization_lifecycle_relation(
                                OrganizationLifecycleDeclaration(
                                    kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
                                    predecessor_ids=(pred.organization_id,),
                                    successor_ids=(succ.organization_id,),
                                    effective_tick=0,
                                )
                            ),
                        ),
                        source_basis=CommunicationSourceBasis.UNREFERENCED,
                    ),
                )
            return Wait()

    runner = await SimulationRunner.from_config(
        config,
        run_id=RunId("run-organization-lineage-played"),
    )
    for runtime in runner.runtimes:
        if runtime.status is AgentRuntimeStatus.CREATED:
            runtime.start()
        if runtime.agent_id != owner:
            continue
        runtime.restore_runtime_checkpoint(
            AgentRuntimeCheckpoint(
                agent_id=owner,
                status=AgentRuntimeStatus.ACTIVE,
                internal_state=InternalAgentState(owner_id=owner),
                last_observation_key=None,
                processed_invocation_count=0,
                finalized_hash_count=0,
                goals=(),
                organization_concepts=ledger,
            )
        )
    runner.set_intervention_arbiter(_PlayedArbiter())
    async with runner:
        captured = await run_with_organization_lineage_capture(runner, capture=True)
    assert captured.status == "complete"
    assert captured.snapshot is not None
    assert captured.snapshot.nodes
    assert any(
        row.kind == "create_successor" and row.provenance == "declaration"
        for row in captured.snapshot.transitions
    )
    return captured.snapshot


@dataclass(frozen=True, slots=True)
class PlayedInstitutionsRun:
    """Terminal result, capture and journal from one durable played run."""

    result: Any
    capture: Any
    journal: Any
    run_id: Any
    boundary: int


@pytest.fixture
async def observer_institutions_played_run(
    monkeypatch: pytest.MonkeyPatch,
    database_resources: Any,
) -> PlayedInstitutionsRun:
    """Play a minimal durable organization run for the institution producer."""

    from dataclasses import replace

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
    from persistence import create_tick_journal_repository
    from simulation.agent_runtime import AgentRuntimeStatus
    from simulation.run_control import AgentRuntimeCheckpoint
    from simulation.runner import SimulationRunner
    from simulation.runner_models import (
        RUNNER_SCHEMA_VERSION_V56,
        AgentCognitionSpec,
        AgentRunnerSpec,
        MortalityMode,
        RunnerPersistenceSpec,
        RunnerStopPolicy,
        V4CapabilityFlags,
        WorldScenarioSpec,
    )
    from tests.benchmarks.harness import durable_factories, unique_run_id
    from tests.simulation_helpers import alive_body, make_location, make_weather
    from world.actions import Talk, Wait
    from world.communications import CommunicationSourceBasis, origin_utterance
    from world.identifiers import EntityId, WorldId, WorldRevision
    from world.models import default_physical_rules

    digest = "b" * 64
    owner = AgentId("agent-a")
    body_a = alive_body("body-a")
    body_b = alive_body("body-b")
    config = replace(
        base_runner_config_from_scenario(
            seed=17,
            stochastic_identity="cmp-v4-organization-lineage-played",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-organization-lineage-played"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(body_capacity=8),),
                bodies=(body_a, body_b),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=owner,
                    entity_id=body_a.entity_id,
                    cognition=AgentCognitionSpec(agent_id=owner),
                ),
                AgentRunnerSpec(
                    agent_id=AgentId("agent-b"),
                    entity_id=body_b.entity_id,
                    cognition=AgentCognitionSpec(agent_id=AgentId("agent-b")),
                ),
            ),
            max_ticks=3,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=3,
            stop_on_all_agents_terminal=False,
        ),
        persistence=RunnerPersistenceSpec(durable=True),
        v4_capability_flags=V4CapabilityFlags(organizations=True),
    )

    def _concept(
        *, creation_tick: int, members: tuple[str, ...], anchor: str
    ) -> Any:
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
            evidence_digest=digest,
        )
        return OrganizationConcept(
            organization_id=organization_id,
            owner_id=owner,
            creation_tick=creation_tick,
            inception_digest=digest,
            status=OrganizationStatus.RECOGNIZED,
            temporal_scope=OrganizationTemporalScope.ONGOING,
            strength=0.6,
            member_evidence_count=3,
            structural_channel_count=2,
            first_tick=creation_tick,
            last_tick=creation_tick,
            members=tuple(
                OrganizationMemberBelief(
                    member_id=member_id,
                    status=OrganizationMembershipStatus.EXPLICIT,
                    basis=OrganizationMembershipBasis.PARTICIPATION,
                    temporal_scope=OrganizationTemporalScope.ONGOING,
                    first_tick=creation_tick,
                    last_tick=creation_tick,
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
                    last_tick=creation_tick,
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
                    last_tick=creation_tick,
                ),
            ),
            lineage=(lineage,),
        )

    import agents.cognition.organization_concepts as organization_mod

    original = organization_mod.apply_organization_concept_update

    def _keep_previous(*args: Any, **kwargs: Any) -> Any:
        del args
        prior = kwargs.get("prior")
        if prior is not None and getattr(prior, "concepts", None):
            return prior
        return original(**kwargs)

    monkeypatch.setattr(
        organization_mod, "apply_organization_concept_update", _keep_previous
    )

    pred = _concept(
        creation_tick=0, members=("agent-a", "agent-b"), anchor="played-pred"
    )
    succ = _concept(
        creation_tick=0, members=("agent-a", "agent-b"), anchor="played-succ"
    )
    ledger = OrganizationConceptLedger(owner_id=owner, concepts=(pred, succ))

    class _PlayedArbiter:
        def maybe_replace(
            self,
            *,
            tick: int,
            agent_id: Any,
            proposed_command: Any,
        ) -> Any:
            del proposed_command
            if tick == 1 and agent_id.value == "agent-a":
                return Talk(
                    recipient_id=EntityId("body-b"),
                    utterance=origin_utterance(
                        text="lineage",
                        speaker_id=EntityId("body-a"),
                        communication_id="comm-played-succ",
                        relations=(
                            organization_lifecycle_relation(
                                OrganizationLifecycleDeclaration(
                                    kind=OrganizationLifecycleKind.CREATE_SUCCESSOR,
                                    predecessor_ids=(pred.organization_id,),
                                    successor_ids=(succ.organization_id,),
                                    effective_tick=0,
                                )
                            ),
                        ),
                        source_basis=CommunicationSourceBasis.UNREFERENCED,
                    ),
                )
            return Wait()

    run_id = unique_run_id("v4-61-institutions")
    runner = await SimulationRunner.from_config(
        config,
        run_id=run_id,
        factories=durable_factories(database_resources.session_factory),
    )
    for runtime in runner.runtimes:
        if runtime.status is AgentRuntimeStatus.CREATED:
            runtime.start()
        if runtime.agent_id != owner:
            continue
        runtime.restore_runtime_checkpoint(
            AgentRuntimeCheckpoint(
                agent_id=owner,
                status=AgentRuntimeStatus.ACTIVE,
                internal_state=InternalAgentState(owner_id=owner),
                last_observation_key=None,
                processed_invocation_count=0,
                finalized_hash_count=0,
                goals=(),
                organization_concepts=ledger,
            )
        )
    runner.set_intervention_arbiter(_PlayedArbiter())
    async with runner:
        capture = await run_with_organization_lineage_capture(runner, capture=True)
    assert capture.status == "complete"
    assert capture.snapshot is not None
    assert capture.snapshot.nodes
    assert any(
        row.kind == "create_successor" and row.provenance == "declaration"
        for row in capture.snapshot.transitions
    )
    result: Any = capture.result
    assert result.finalized_tick_receipts
    boundary = result.finalized_tick_receipts[-1].resulting_tick
    journal = create_tick_journal_repository(database_resources.session_factory)
    return PlayedInstitutionsRun(
        result=result,
        capture=capture,
        journal=journal,
        run_id=run_id,
        boundary=boundary,
    )
