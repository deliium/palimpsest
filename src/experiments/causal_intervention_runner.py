"""Shared-prefix execution for matched V4-65 causal interventions.

One deterministic-fake parent is finalized through ``[0,F)`` per numeric seed.
Every arm then starts from the same verified checkpoint and the same owner
state. Exactly one researcher boundary change separates a treatment child from
its control sibling; the child otherwise runs an ordinary native suffix.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final, cast

from agents.models import AgentId
from experiments.causal_intervention_design import (
    CausalInterventionManifest,
    CausalRosterRow,
)
from experiments.causal_intervention_presets import (
    CausalFixtureSetup,
    CausalInterventionPreset,
    SetupAction,
    SetupProgress,
    get_causal_preset,
)
from experiments.causal_intervention_report import (
    CausalAssignmentOutcome,
    CausalEndpointValue,
    CausalTerminalEvidence,
    evaluate_endpoint,
)
from experiments.interventions import MilestoneInterventionArbiter, MilestoneOverride
from simulation.causal_interventions import (
    CausalInterventionBoundary,
    CausalInterventionError,
    InterventionApplicationStatus,
    InterventionKind,
    InterventionPayload,
    payload_fingerprint,
)
from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.fork_checkpoint import (
    FinalizedResearchBoundary,
    RunnerForkCheckpoint,
    fork_state_digest,
)
from simulation.journal import encode_persistence, hash_snapshot
from simulation.models import RunId
from simulation.persistence import SnapshotId
from simulation.runner import (
    RunnerDependencyFactories,
    SimulationRunner,
    _engine_snapshot,
)
from simulation.runner_models import runner_stop_is_failure
from world.actions import AgentCommand, Wait
from world.events import (
    ArtifactCreated,
    InfrastructureConstructed,
    ProjectCompleted,
    ProjectCreated,
    RepositoryEstablished,
    WorldEvent,
)
from world.identifiers import EntityId

__all__ = [
    "CausalBranchExecution",
    "CausalExecutionContext",
    "CausalExecutionError",
    "CausalExecutionSummary",
    "CausalInterventionBatchRunner",
    "CausalPrefixExecution",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.causal_intervention_runner"
)


class CausalExecutionError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class CausalExecutionContext:
    factories: RunnerDependencyFactories | None = None
    materialize_engine: (
        Callable[[RunnerForkCheckpoint, RunId], Awaitable[WorldEngine]] | None
    ) = None
    source_identity: str = "unspecified"
    assignment_filter: frozenset[str] | None = None
    on_prefix: Callable[[CausalPrefixExecution], None] | None = None


@dataclass(frozen=True, slots=True)
class CausalBranchExecution:
    row: CausalRosterRow
    status: str
    reason_code: str | None
    boundary: CausalInterventionBoundary | None
    endpoint: CausalEndpointValue | None
    events: tuple[WorldEvent, ...]
    terminal: CausalTerminalEvidence | None
    base_snapshot_bytes: bytes = b""

    def to_outcome(self) -> CausalAssignmentOutcome:
        evidence_digest = (
            None
            if self.boundary is None
            else self.boundary.child_post_boundary_digest
        )
        return CausalAssignmentOutcome(
            assignment_id=self.row.assignment_id,
            arm_id=self.row.arm_id,
            role=self.row.role,
            seed=self.row.seed,
            status=self.status,
            reason_code=self.reason_code,
            endpoint=self.endpoint,
            boundary_document=(
                None if self.boundary is None else self.boundary.to_document()
            ),
            evidence_digest=evidence_digest,
        )


@dataclass(frozen=True, slots=True)
class CausalPrefixExecution:
    seed: int
    parent_run_id: str
    fork_tick: int
    horizon: int
    prefix_objective_digest: str
    checkpoint_digest: str
    targets: Mapping[str, str]
    parent_unchanged: bool
    branches: tuple[CausalBranchExecution, ...]
    snapshot_bytes: bytes = b""
    bootstrap_bytes: bytes = b""


@dataclass(frozen=True, slots=True)
class CausalExecutionSummary:
    ensemble_digest: str
    spec_fingerprint: str
    prefixes: tuple[CausalPrefixExecution, ...]

    @property
    def outcomes(self) -> tuple[CausalAssignmentOutcome, ...]:
        return tuple(
            branch.to_outcome()
            for prefix in self.prefixes
            for branch in prefix.branches
        )


async def _materialize_default(
    checkpoint: RunnerForkCheckpoint, child_run: RunId
) -> WorldEngine:
    from simulation.branch_service import rematerialize_snapshot

    snapshot = rematerialize_snapshot(
        checkpoint.snapshot,
        child_run_id=child_run,
        snapshot_id=SnapshotId(f"causal-child-{child_run.value}"),
        predecessor_commit_hash=None,
        next_tick=Tick(checkpoint.boundary_tick.value),
    )
    config = checkpoint.config
    engine = WorldEngine.restore_from_snapshot(
        snapshot,
        population_lifecycle=config.population_lifecycle,
        new_agent_initialization=config.new_agent_initialization,
        kinship_spec=config.kinship,
        environmental_dynamics=config.environmental_dynamics,
        artifacts_enabled=config.artifacts_enabled,
        supply_chains_active=config.v4_capability_flags.supply_chains,
        disease_mechanics=config.disease_mechanics,
        ecological_resources=config.ecological_resources,
        disasters=config.disasters,
    )
    if config.knowledge_repositories is not None:
        engine._knowledge_repositories_spec = config.knowledge_repositories
        engine._durable_records_spec = config.durable_records
        engine._artifacts_enabled = True
    elif config.durable_records is not None:
        engine._durable_records_spec = config.durable_records
        engine._artifacts_enabled = True
    return engine


def _setup_arbiter(
    actions: Sequence[SetupAction],
    progress: SetupProgress,
    *,
    quiet_agents: Sequence[AgentId] = (),
) -> MilestoneInterventionArbiter:
    milestones: list[MilestoneOverride] = []
    for action in actions:
        def _build(
            build: Callable[[SetupProgress], AgentCommand] = action.build,
        ) -> AgentCommand:
            return build(progress)

        milestones.append(
            MilestoneOverride(
                action.milestone_id,
                action.tick,
                action.actor,
                build_command=_build,
            )
        )
    acting = {action.actor for action in actions}
    tick = actions[0].tick if actions else 0
    for agent_id in quiet_agents:
        if agent_id in acting:
            continue
        milestones.append(
            MilestoneOverride(
                f"setup-quiet-{tick}-{agent_id.value}",
                tick,
                agent_id,
                build_command=Wait,
            )
        )
    return MilestoneInterventionArbiter(
        milestones, override_budget=max(1, len(milestones))
    )


def _scan_progress(events: Sequence[WorldEvent], progress: SetupProgress) -> None:
    for event in events:
        details = event.details
        if type(details) is ArtifactCreated and progress.artifact_id is None:
            progress.artifact_id = details.artifact_id.value
        elif (
            type(details) is RepositoryEstablished
            and progress.repository_id is None
        ):
            progress.repository_id = details.repository_id.value
        elif type(details) is ProjectCreated and progress.project_id is None:
            progress.project_id = details.project_id.value
        elif type(details) is InfrastructureConstructed and progress.asset_id is None:
            progress.asset_id = details.asset_id.value
        elif type(details) is ProjectCompleted:
            progress.extra["completed_project"] = details.project_id.value


def _resolve_payload(
    payload: InterventionPayload, targets: Mapping[str, str]
) -> tuple[InterventionPayload | None, str | None]:
    """Replace closed aliases with physical IDs; never search by best match."""
    values = {
        "repository_id": payload.repository_id,
        "agent_id": payload.agent_id,
        "origin_id": payload.origin_id,
        "destination_id": payload.destination_id,
        "artifact_id": payload.artifact_id,
        "asset_id": payload.asset_id,
    }
    resolved: dict[str, str | None] = {}
    for name, alias in values.items():
        if alias is None:
            resolved[name] = None
            continue
        physical = targets.get(alias)
        if physical is None:
            return None, "target_missing"
        resolved[name] = physical
    return (
        replace(
            payload,
            repository_id=resolved["repository_id"],
            agent_id=resolved["agent_id"],
            origin_id=resolved["origin_id"],
            destination_id=resolved["destination_id"],
            artifact_id=resolved["artifact_id"],
            asset_id=resolved["asset_id"],
        ),
        None,
    )


def _engine_snapshot_digest(engine: WorldEngine) -> str:
    from simulation.runner import _engine_snapshot

    snapshot = _engine_snapshot(
        engine,
        snapshot_id=SnapshotId(f"causal-boundary-{engine.run_id.value}"),
        next_tick=Tick(engine.tick.value),
    )
    return hash_snapshot(snapshot).value


def _terminal_evidence(
    engine: WorldEngine,
    *,
    targets: Mapping[str, str],
    horizon: int,
) -> CausalTerminalEvidence:
    state = engine._snapshot.world.state
    artifacts: dict[str, tuple[tuple[str, ...], str]] = {}
    for alias in ("record-source", "technology-source"):
        artifact_id = targets.get(alias)
        if artifact_id is None:
            continue
        artifact = state.artifacts.get(EntityId(artifact_id))
        if artifact is None:
            continue
        artifacts[artifact_id] = (
            tuple(artifact.content.marks),
            artifact.integrity.value,
        )
    infrastructure: dict[str, tuple[str | None, str | None, str]] = {}
    asset_alias = targets.get("road-asset")
    if asset_alias is not None:
        asset = (state.infrastructure or {}).get(EntityId(asset_alias))
        if asset is not None:
            infrastructure[asset_alias] = (
                asset.location_id.value,
                (
                    None
                    if asset.endpoint_location_id is None
                    else asset.endpoint_location_id.value
                ),
                asset.status.value,
            )
    repositories: dict[str, int] = {}
    repository_alias = targets.get("archive-main")
    if repository_alias is not None:
        repository = state.repositories.get(EntityId(repository_alias))
        if repository is not None:
            repositories[repository_alias] = len(repository.member_artifact_ids)
    return CausalTerminalEvidence(
        tick=engine.tick.value,
        revision=engine.revision.value,
        artifacts=artifacts,
        infrastructure=infrastructure,
        repositories=repositories,
    )


def _verify_prefix(
    checkpoint: RunnerForkCheckpoint, events: Sequence[WorldEvent]
) -> None:
    if hash_snapshot(checkpoint.snapshot) != checkpoint.snapshot.integrity_hash:
        raise CausalExecutionError("prefix_replay_mismatch")
    keys = [(event.tick, event.sequence) for event in events]
    if keys != sorted(keys):
        raise CausalExecutionError("prefix_replay_mismatch")
    if any(event.tick >= checkpoint.boundary_tick.value for event in events):
        raise CausalExecutionError("prefix_replay_mismatch")


async def _replay_prefix_twin(
    fixture: CausalFixtureSetup,
    *,
    fork_tick: int,
    seed: int,
    run_id: RunId,
    factories: RunnerDependencyFactories,
) -> RunnerForkCheckpoint:
    """Independent deterministic replay of the shared prefix."""
    twin = await SimulationRunner.from_config(
        fixture.config, run_id=run_id, factories=factories
    )
    progress = SetupProgress()
    try:
        if fixture.force_collective_success:
            twin.engine.force_collective_contribute_success(True)
        await twin.initialize_finalized_boundary()
        for tick in range(fork_tick):
            scheduled = tuple(
                action for action in fixture.actions if action.tick == tick
            )
            if scheduled:
                twin.set_intervention_arbiter(
                    _setup_arbiter(
                        scheduled,
                        progress,
                        quiet_agents=tuple(
                            agent.agent_id for agent in fixture.config.agents
                        ),
                    )
                )
            receipt = await twin.run_tick()
            if receipt.status.value != "finalized":
                raise CausalExecutionError("prefix_execution_aborted")
            tick_events = tuple(
                event
                for event in twin.engine.export_events().events
                if event.tick == tick
            )
            _scan_progress(tick_events, progress)
        return await twin.capture_fork_checkpoint()
    finally:
        await twin.aclose()


class CausalInterventionBatchRunner:
    async def run(
        self,
        manifest: CausalInterventionManifest,
        context: CausalExecutionContext | None = None,
    ) -> CausalExecutionSummary:
        if type(manifest) is not CausalInterventionManifest:
            raise TypeError("manifest must be CausalInterventionManifest")
        ctx = context or CausalExecutionContext()
        preset = get_causal_preset(manifest.descriptor.preset_id)
        factories = ctx.factories or RunnerDependencyFactories()
        materialize = ctx.materialize_engine or _materialize_default
        prefixes: list[CausalPrefixExecution] = []
        for seed in manifest.spec.seeds:
            if ctx.assignment_filter is not None and not any(
                row.seed == seed and row.assignment_id in ctx.assignment_filter
                for row in manifest.roster
            ):
                continue
            prefixes.append(
                await self._run_seed(
                    manifest,
                    preset,
                    seed,
                    factories=factories,
                    materialize=materialize,
                    assignment_filter=ctx.assignment_filter,
                )
            )
        summary = CausalExecutionSummary(
            ensemble_digest=manifest.ensemble_digest,
            spec_fingerprint=manifest.fixture_fingerprint,
            prefixes=tuple(prefixes),
        )
        if ctx.on_prefix is not None:
            for prefix in prefixes:
                ctx.on_prefix(prefix)
        return summary

    async def _run_seed(
        self,
        manifest: CausalInterventionManifest,
        preset: CausalInterventionPreset,
        seed: int,
        *,
        factories: RunnerDependencyFactories,
        materialize: Callable[[RunnerForkCheckpoint, RunId], Awaitable[WorldEngine]],
        assignment_filter: frozenset[str] | None = None,
    ) -> CausalPrefixExecution:
        fixture: CausalFixtureSetup = preset.build_fixture(seed)
        fork_tick = manifest.descriptor.fork_tick
        horizon = manifest.descriptor.horizon
        parent_row = next(row for row in manifest.roster if row.seed == seed)
        parent_run = RunId(parent_row.parent_run_id)
        parent = await SimulationRunner.from_config(
            fixture.config, run_id=parent_run, factories=factories
        )
        progress = SetupProgress()
        try:
            if fixture.force_collective_success:
                parent.engine.force_collective_contribute_success(True)
            await parent.initialize_finalized_boundary()
            for tick in range(fork_tick):
                scheduled = tuple(
                    action for action in fixture.actions if action.tick == tick
                )
                if scheduled:
                    parent.set_intervention_arbiter(
                        _setup_arbiter(
                            scheduled,
                            progress,
                            quiet_agents=tuple(
                                agent.agent_id for agent in fixture.config.agents
                            ),
                        )
                    )
                receipt = await parent.run_tick()
                if receipt.status.value != "finalized":
                    raise CausalExecutionError("prefix_execution_aborted")
                tick_events = tuple(
                    event
                    for event in parent.engine.export_events().events
                    if event.tick == tick
                )
                _scan_progress(tick_events, progress)
            checkpoint = await parent.capture_fork_checkpoint()
            prefix_digest = checkpoint.snapshot.integrity_hash.value
            checkpoint_digest = fork_state_digest(checkpoint)
            prefix_events = tuple(
                event
                for event in parent.engine.export_events().events
                if event.tick < fork_tick
            )
            _verify_prefix(checkpoint, prefix_events)
            twin = await _replay_prefix_twin(
                fixture,
                fork_tick=fork_tick,
                seed=seed,
                run_id=parent_run,
                factories=factories,
            )
            if (
                fork_state_digest(twin) != checkpoint_digest
                or twin.snapshot.integrity_hash != checkpoint.snapshot.integrity_hash
                or twin.boundary_revision != checkpoint.boundary_revision
            ):
                raise CausalExecutionError("prefix_replay_mismatch")
            targets = dict(fixture.resolve(progress))
            branches: list[CausalBranchExecution] = []
            for row in manifest.roster:
                if row.seed != seed:
                    continue
                if (
                    assignment_filter is not None
                    and row.assignment_id not in assignment_filter
                ):
                    continue
                branches.append(
                    await self._run_branch(
                        manifest,
                        fixture,
                        checkpoint,
                        row,
                        targets,
                        factories=factories,
                        materialize=materialize,
                    )
                )
            after = await parent.capture_fork_checkpoint()
            parent_unchanged = (
                after.snapshot.integrity_hash == checkpoint.snapshot.integrity_hash
                and after.boundary_revision == checkpoint.boundary_revision
            )
            from simulation.journal import encode_persistence

            return CausalPrefixExecution(
                seed=seed,
                parent_run_id=parent_run.value,
                fork_tick=fork_tick,
                horizon=horizon,
                prefix_objective_digest=prefix_digest,
                checkpoint_digest=checkpoint_digest,
                targets=targets,
                parent_unchanged=parent_unchanged,
                branches=tuple(branches),
                snapshot_bytes=encode_persistence(checkpoint.snapshot),
                bootstrap_bytes=encode_persistence(checkpoint.bootstrap_snapshot),
            )
        finally:
            await parent.aclose()

    async def _run_branch(
        self,
        manifest: CausalInterventionManifest,
        fixture: CausalFixtureSetup,
        checkpoint: RunnerForkCheckpoint,
        row: CausalRosterRow,
        targets: Mapping[str, str],
        *,
        factories: RunnerDependencyFactories,
        materialize: Callable[[RunnerForkCheckpoint, RunId], Awaitable[WorldEngine]],
    ) -> CausalBranchExecution:
        fork_tick = manifest.descriptor.fork_tick
        horizon = manifest.descriptor.horizon
        if row.role == "control":
            payload = None
        else:
            arm = next(
                item for item in manifest.spec.arms if item.arm_id == row.arm_id
            )
            if arm.payload is None:
                raise CausalExecutionError("control_as_treatment")
            payload, reason = _resolve_payload(arm.payload, targets)
            if payload is None:
                return CausalBranchExecution(
                    row=row,
                    status="ineligible",
                    reason_code=reason or "target_missing",
                    boundary=None,
                    endpoint=None,
                    events=(),
                    terminal=None,
                )
        child_run = RunId(row.child_run_id)
        child: SimulationRunner | None = None
        try:
            engine = await materialize(checkpoint, child_run)
            pre_digest = checkpoint.snapshot.integrity_hash.value
            if payload is None:
                result = None
                status = InterventionApplicationStatus.APPLIED
                reason_code = None
                post_digest = pre_digest
            else:
                result = engine.prepare_causal_fork_boundary(
                    payload,
                    fork_tick=Tick(fork_tick),
                    revision=checkpoint.boundary_revision,
                )
                status = InterventionApplicationStatus(result.status)
                reason_code = result.reason_code
                post_digest = hashlib.sha256(
                    (
                        f"causal-post|{pre_digest}|{payload_fingerprint(payload)}|"
                        f"{status.value}"
                    ).encode()
                ).hexdigest()
            boundary = CausalInterventionBoundary(
                schema="causal-intervention-boundary-v1",
                parent_run_id=row.parent_run_id,
                child_run_id=row.child_run_id,
                arm_id=row.arm_id,
                seed=row.seed,
                fork_tick=fork_tick,
                revision=checkpoint.boundary_revision.value,
                source_prefix_digest=checkpoint.snapshot.integrity_hash.value,
                checkpoint_digest=fork_state_digest(checkpoint),
                intervention_fingerprint=(
                    payload_fingerprint(payload)
                    if payload is not None
                    else payload_fingerprint(
                        InterventionPayload(kind=InterventionKind.CONTROL)
                    )
                ),
                child_pre_boundary_digest=pre_digest,
                child_post_boundary_digest=post_digest,
                parent_config_fingerprint=checkpoint.config_fingerprint,
                child_config_fingerprint=checkpoint.config_fingerprint,
                status=status,
                reason_code=reason_code,
            )
            if status is not InterventionApplicationStatus.APPLIED:
                return CausalBranchExecution(
                    row=row,
                    status=(
                        "no_effect"
                        if status is InterventionApplicationStatus.NO_EFFECT
                        else "ineligible"
                    ),
                    reason_code=reason_code,
                    boundary=boundary,
                    endpoint=None,
                    events=(),
                    terminal=None,
                )
            base_snapshot_bytes = encode_persistence(
                _engine_snapshot(
                    engine,
                    snapshot_id=SnapshotId(f"causal-base-{row.child_run_id}"),
                    next_tick=Tick(fork_tick),
                )
            )
            child = await SimulationRunner.from_fork_checkpoint(
                fixture.config,
                run_id=child_run,
                checkpoint=checkpoint,
                restored_engine=engine,
                factories=factories,
            )
            run_result = await child.run()
            if runner_stop_is_failure(run_result.stop_reason):
                return CausalBranchExecution(
                    row=row,
                    status="failed",
                    reason_code=run_result.stop_reason.value,
                    boundary=boundary,
                    endpoint=None,
                    events=(),
                    terminal=None,
                )
            boundary_export = cast(
                FinalizedResearchBoundary,
                await child.export_finalized_research_boundary(),
            )
            events = tuple(
                event
                for event in boundary_export.events
                if fork_tick <= event.tick < horizon
            )
            terminal = _terminal_evidence(
                child.engine, targets=targets, horizon=horizon
            )
            endpoint = evaluate_endpoint(
                manifest=manifest,
                targets=targets,
                events=events,
                terminal=terminal,
            )
            _LOG.info(
                "causal_branch_completed seed=%s arm_id=%s child_run_id=%s "
                "status=%s endpoint_value=%s",
                row.seed,
                row.arm_id,
                row.child_run_id,
                status.value,
                endpoint.value,
            )
            return CausalBranchExecution(
                row=row,
                status="completed",
                reason_code=None,
                boundary=boundary,
                endpoint=endpoint,
                events=events,
                terminal=terminal,
                base_snapshot_bytes=base_snapshot_bytes,
            )
        except CausalInterventionError as exc:
            return CausalBranchExecution(
                row=row,
                status="ineligible",
                reason_code=exc.code,
                boundary=None,
                endpoint=None,
                events=(),
                terminal=None,
            )
        except Exception:
            _LOG.exception(
                "causal_branch_failed seed=%s arm_id=%s reason_code=%s",
                row.seed,
                row.arm_id,
                "child_execution_failed",
            )
            return CausalBranchExecution(
                row=row,
                status="failed",
                reason_code="child_execution_failed",
                boundary=None,
                endpoint=None,
                events=(),
                terminal=None,
            )
        finally:
            if child is not None:
                await child.aclose()
