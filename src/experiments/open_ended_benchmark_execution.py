"""Ordinary-run execution and native preflight for the V4-67 benchmark.

The adapter constructs a normal ``SimulationRunner`` from a frozen native config,
drives it through the shared stepped helper, samples only public committed
boundaries, and publishes a canonical cell.  It never injects a target outcome,
forces a successful command, or feeds a report back into execution.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from typing import Final, Protocol, cast

from experiments.civilization_benchmark_execution import (
    execute_stepped_benchmark_runner,
)
from experiments.open_ended_benchmark_evidence import (
    Extractor,
    OpenEndedBoundarySampler,
    OpenEndedObservation,
    build_check_receipts,
    coverage_from_receipts,
    evidence_from_receipts,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedBenchmarkError,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedExecutionPolicy,
    OpenEndedExecutionStatus,
    build_cell,
)
from experiments.open_ended_benchmark_suite import get_case
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories, SimulationRunner
from simulation.runner_models import (
    RunnerAttemptReceipt,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    SimulationRunnerResult,
    runner_stop_is_failure,
)
from simulation.runner_serialization import (
    decode_runner_config,
    encode_runner_config,
    runner_config_fingerprint,
)

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_execution"
)

BoundaryObserver = Callable[[SimulationRunner, RunnerAttemptReceipt | None], object]


class OpenEndedExecutionError(RuntimeError):
    """Fail-closed execution error with a stable code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class OpenEndedPreflight:
    """Cheap native proof before expensive repetitions."""

    config_fingerprint: str
    schema_version: str
    wire_schema_version: str
    enabled_capabilities: tuple[str, ...]
    capture_support: Mapping[str, bool]
    committed_ticks: int
    objective_state_hash: str
    event_count: int


def enabled_capabilities(config: SimulationRunnerConfig) -> tuple[str, ...]:
    """Return closed capability names that are actually enabled."""
    names: list[str] = []
    for prefix, flags in (
        ("v2", config.capability_flags),
        ("v3", config.v3_capability_flags),
        ("v4", config.v4_capability_flags),
    ):
        for item in fields(flags):
            if getattr(flags, item.name) is True:
                names.append(f"{prefix}:{item.name}")
    return tuple(sorted(names))


def capture_support(config: SimulationRunnerConfig) -> Mapping[str, bool]:
    """Report which optional native channels are configured."""
    names = (
        "environmental_dynamics",
        "artifacts",
        "population_lifecycle",
        "new_agent_initialization",
        "kinship",
        "dependency_care",
        "developmental_learning",
        "mentorship",
        "cultural_feature_provenance",
        "historical_memory_layers",
        "durable_records",
        "knowledge_repositories",
        "knowledge_genealogy",
        "bounded_experimentation",
        "technique_lifecycle",
        "possession_succession",
        "structured_commitments",
        "subjective_valuation",
        "resource_exchange_profile",
        "collective_projects",
        "public_goods",
        "regions_migration",
        "cultural_contact",
        "generational_narratives",
        "generational_run",
        "measurement_instruments",
        "disease_mechanics",
        "medical_beliefs",
        "ecological_resources",
        "overexploitation",
        "commons_governance",
        "disasters",
        "cognitive_lod",
        "event_driven_cognition",
        "routine_policy",
        "hierarchical_scheduler",
        "model_routing",
    )
    support = {name: getattr(config, name, None) is not None for name in names}
    support["artifacts"] = bool(config.artifacts_enabled)
    return support


def _round_trip(config: SimulationRunnerConfig) -> SimulationRunnerConfig:
    if type(config) is not SimulationRunnerConfig:
        raise OpenEndedExecutionError("config_required")
    try:
        decoded = decode_runner_config(encode_runner_config(config))
    except Exception as exc:
        raise OpenEndedExecutionError("config_roundtrip_failed") from exc
    if decoded != config:
        raise OpenEndedExecutionError("config_roundtrip_mismatch")
    return decoded


async def preflight_config(
    config: SimulationRunnerConfig,
    *,
    run_id: str | None = None,
    factories: RunnerDependencyFactories | None = None,
) -> OpenEndedPreflight:
    """Prove codec, construction, initialization and one committed tick."""
    decoded = _round_trip(config)
    fingerprint = runner_config_fingerprint(decoded)
    active_run_id = run_id or f"preflight-{fingerprint[:24]}"
    async with await SimulationRunner.from_config(
        decoded, run_id=RunId(active_run_id), factories=factories
    ) as runner:
        await runner.initialize_finalized_boundary()
        receipt = await runner.run_tick()
        result = await runner.finish_run(RunnerStopReasonCode.MAX_TICKS)
        finalized = runner.finalized_tick_receipts
    if result.ticks_committed < 1 or not finalized:
        raise OpenEndedExecutionError("preflight_no_committed_tick")
    if receipt.tick != finalized[-1].tick:
        raise OpenEndedExecutionError("preflight_receipt_mismatch")
    preflight = OpenEndedPreflight(
        config_fingerprint=fingerprint,
        schema_version=decoded.schema_version,
        wire_schema_version=decoded.wire_schema_version,
        enabled_capabilities=enabled_capabilities(decoded),
        capture_support=capture_support(decoded),
        committed_ticks=result.ticks_committed,
        objective_state_hash=result.objective_state_hash or "",
        event_count=finalized[-1].event_count,
    )
    _LOG.info(
        "open_ended_preflight_passed fingerprint=%s schema=%s wire_schema=%s "
        "ticks=%s event_count=%s capability_count=%s",
        fingerprint[:16],
        preflight.schema_version,
        preflight.wire_schema_version,
        preflight.committed_ticks,
        preflight.event_count,
        len(preflight.enabled_capabilities),
    )
    return preflight


class CaseDriver(Protocol):
    """Controlled opportunity driver and read-only case-fact provider."""

    def maybe_replace(
        self, *, tick: int, agent_id: object, proposed_command: object
    ) -> object: ...

    def facts(
        self, runner: SimulationRunner, receipt: RunnerAttemptReceipt | None
    ) -> Mapping[str, object]: ...

    def final_facts(self, result: SimulationRunnerResult) -> Mapping[str, object]: ...


class FactCollector(Protocol):
    """Read-only case-fact provider that never replaces agent commands."""

    def facts(
        self, runner: SimulationRunner, receipt: RunnerAttemptReceipt | None
    ) -> Mapping[str, object]: ...

    def final_facts(self, result: SimulationRunnerResult) -> Mapping[str, object]: ...


async def execute_open_ended_assignment(
    assignment: OpenEndedAssignment,
    config: SimulationRunnerConfig,
    *,
    configurator: Callable[[SimulationRunner], None] | None = None,
    boundary_observer: BoundaryObserver | None = None,
    case_driver: CaseDriver | None = None,
    fact_collector: FactCollector | None = None,
    factories: RunnerDependencyFactories | None = None,
    run_id: str | None = None,
) -> OpenEndedObservation:
    """Execute one arm through the ordinary runner and sample boundaries."""
    if type(assignment) is not OpenEndedAssignment:
        raise OpenEndedExecutionError("assignment_required")
    if assignment.execution_policy is OpenEndedExecutionPolicy.AUTONOMOUS:
        if configurator is not None:
            raise OpenEndedExecutionError("autonomous_lane_forbids_driver")
        if case_driver is not None:
            raise OpenEndedExecutionError("autonomous_lane_forbids_driver")
    decoded = _round_trip(config)
    fingerprint = runner_config_fingerprint(decoded)
    sampler = OpenEndedBoundarySampler()
    if case_driver is not None and configurator is None:

        def install_driver(runner: SimulationRunner) -> None:
            runner.set_intervention_arbiter(case_driver)
            configure = getattr(case_driver, "configure", None)
            if callable(configure):
                configure(runner)

        configurator = install_driver

    async def _observe(
        runner: SimulationRunner, receipt: RunnerAttemptReceipt | None
    ) -> None:
        await sampler(runner, receipt)
        if case_driver is not None:
            for key, value in case_driver.facts(runner, receipt).items():
                sampler.record_fact(key, value)
        if fact_collector is not None:
            for key, value in fact_collector.facts(runner, receipt).items():
                sampler.record_fact(key, value)
        if boundary_observer is not None:
            maybe_awaitable = boundary_observer(runner, receipt)
            if hasattr(maybe_awaitable, "__await__"):
                await maybe_awaitable

    capture_lineage = bool(getattr(case_driver, "capture_lineage", False))
    snapshot: object | None = None
    attempt_receipts: tuple[RunnerAttemptReceipt, ...] = ()
    probe_failures: tuple[str, ...] = ()
    async with await SimulationRunner.from_config(
        decoded,
        run_id=RunId(run_id or assignment.native_run_id),
        factories=factories,
    ) as runner:
        if configurator is not None:
            configurator(runner)
        if capture_lineage:
            from experiments.organization_lineage_capture import (
                run_with_organization_lineage_capture,
            )

            captured = await run_with_organization_lineage_capture(
                runner, capture=True
            )
            result = cast(SimulationRunnerResult, captured.result)
            snapshot = captured.snapshot
            owners = tuple(
                sorted(
                    str(runtime.agent_id.value)
                    for runtime in runner.runtimes
                    if getattr(runtime, "agent_id", None) is not None
                )
            )
            from experiments.open_ended_benchmark_evidence import (
                OpenEndedBoundaryFacts,
            )

            for latest in runner.finalized_tick_receipts:
                sampler.record_boundary(
                    OpenEndedBoundaryFacts(
                        tick=latest.resulting_tick,
                        objective_state_hash=latest.objective_state_hash,
                        event_count=latest.event_count,
                        owner_ids=owners,
                        active_owner_count=len(owners),
                    )
                )
        else:
            stepped = await execute_stepped_benchmark_runner(
                runner, boundary_observer=_observe
            )
            result = stepped.result
            attempt_receipts = stepped.attempt_receipts
            probe_failures = stepped.probe_failures
    final_facts: dict[str, object] = {}
    if case_driver is not None:
        with_snapshot = getattr(case_driver, "final_facts_with_snapshot", None)
        if snapshot is not None and callable(with_snapshot):
            final_facts.update(with_snapshot(result, snapshot))
        else:
            final_facts.update(case_driver.final_facts(result))
    if fact_collector is not None:
        final_facts.update(fact_collector.final_facts(result))
    observation = OpenEndedObservation(
        assignment=assignment,
        result=result,
        attempt_receipts=attempt_receipts,
        boundaries=sampler.boundaries,
        probe_failures=probe_failures,
        config_fingerprint=fingerprint,
        schema_version=decoded.schema_version,
        wire_schema_version=decoded.wire_schema_version,
        enabled_capabilities=enabled_capabilities(decoded),
        capture_support=capture_support(decoded),
        case_facts={**sampler.case_facts, **final_facts},
    )
    _LOG.info(
        "open_ended_assignment_executed case_id=%s variant_id=%s lane=%s "
        "seed=%s ticks=%s horizon=%s boundaries=%s probe_failures=%s",
        assignment.case_id,
        assignment.variant_id,
        assignment.lane.value,
        assignment.seed,
        observation.ticks_committed,
        assignment.horizon_ticks,
        len(observation.boundaries),
        len(observation.probe_failures),
    )
    return observation


def execution_status(observation: OpenEndedObservation) -> OpenEndedExecutionStatus:
    """Classify execution separately from evidence and check status."""
    if runner_stop_is_failure(observation.result.stop_reason):
        return OpenEndedExecutionStatus.FAILED
    if observation.ticks_committed < observation.assignment.horizon_ticks:
        return OpenEndedExecutionStatus.INTERRUPTED
    return OpenEndedExecutionStatus.COMPLETED


def build_cell_from_observation(
    observation: OpenEndedObservation,
    *,
    audit_id: str | None = None,
    extractors: Mapping[str, Extractor] | None = None,
    replay_status: str = "not_verified",
) -> dict[str, object]:
    """Fold one observation into a canonical cell with explicit evidence."""
    assignment = observation.assignment
    case = get_case(assignment.case_id)
    variant = next(
        item for item in case.variants if item.variant_id == assignment.variant_id
    )
    receipts = build_check_receipts(
        observation,
        required_checks=variant.required_checks,
        extractors=extractors,
    )
    status = execution_status(observation)
    evidence = evidence_from_receipts(receipts)
    coverage = coverage_from_receipts(receipts)
    if status is not OpenEndedExecutionStatus.COMPLETED:
        if evidence is OpenEndedEvidence.COMPLETE:
            evidence = OpenEndedEvidence.PARTIAL
        if not observation.boundaries:
            evidence = OpenEndedEvidence.UNAVAILABLE
            coverage = OpenEndedCoverage.NOT_EXERCISED
    terminal_digest = (
        observation.terminal_objective_hash
        if status is OpenEndedExecutionStatus.COMPLETED and observation.boundaries
        else None
    )
    finalized_boundary = observation.ticks_committed if observation.boundaries else None
    try:
        return build_cell(
            assignment=assignment,
            run_id=assignment.native_run_id,
            audit_id=audit_id,
            execution_status=status,
            evidence=evidence,
            coverage=coverage,
            terminal_digest=terminal_digest,
            replay_status=replay_status,
            finalized_boundary=finalized_boundary,
            checks=receipts,
        )
    except OpenEndedBenchmarkError as exc:
        raise OpenEndedExecutionError(exc.code) from exc


def verify_objective_twin(
    first: OpenEndedObservation,
    second: OpenEndedObservation,
) -> None:
    """Fail closed unless two independent roots replay the same objective run."""
    if first.assignment.assignment_id != second.assignment.assignment_id:
        raise OpenEndedExecutionError("twin_assignment_mismatch")
    if first.config_fingerprint != second.config_fingerprint:
        raise OpenEndedExecutionError("twin_config_mismatch")
    if first.ticks_committed != second.ticks_committed:
        raise OpenEndedExecutionError("twin_horizon_mismatch")
    if first.terminal_objective_hash != second.terminal_objective_hash:
        raise OpenEndedExecutionError("twin_objective_mismatch")
    _LOG.info(
        "open_ended_objective_twin_verified assignment_id=%s ticks=%s hash=%s",
        first.assignment.assignment_id[:16],
        first.ticks_committed,
        first.terminal_objective_hash[:16],
    )


async def execute_and_build_cell(
    assignment: OpenEndedAssignment,
    config: SimulationRunnerConfig,
    *,
    configurator: Callable[[SimulationRunner], None] | None = None,
    audit_id: str | None = None,
    extractors: Mapping[str, Extractor] | None = None,
    replay_status: str = "not_verified",
) -> dict[str, object]:
    """Convenience path: execute once and return its canonical cell."""
    observation = await execute_open_ended_assignment(
        assignment, config, configurator=configurator
    )
    return build_cell_from_observation(
        observation,
        audit_id=audit_id,
        extractors=extractors,
        replay_status=replay_status,
    )


__all__ = [
    "BoundaryObserver",
    "CaseDriver",
    "FactCollector",
    "OpenEndedExecutionError",
    "OpenEndedPreflight",
    "build_cell_from_observation",
    "capture_support",
    "enabled_capabilities",
    "execute_and_build_cell",
    "execute_open_ended_assignment",
    "execution_status",
    "preflight_config",
    "verify_objective_twin",
]
