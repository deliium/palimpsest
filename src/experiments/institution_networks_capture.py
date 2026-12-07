"""Opt-in institutional-network capture over finalized runs.

Trusted experiments wrapper only. Never installs an arbiter, stop selector,
observer mode, runtime callback, or runner-config sibling.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

from analysis.institution_networks_evidence import (
    MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS,
    MAX_INSTITUTION_NETWORK_HORIZON,
    InstitutionLossBasis,
    InstitutionNetworkEvidence,
)
from analysis.institution_networks_report import (
    InstitutionNetworkReport,
    InstitutionNetworkReportCodecError,
    build_institution_network_report,
    encode_institution_network_report,
)
from analysis.organizations import harvest_organization_rows
from experiments.institution_networks_evidence import (
    InstitutionKnowledgeProvenanceRow,
    InstitutionMandateRow,
    InstitutionNetworkOwnerSnapshot,
    InstitutionNetworkProjectionRequest,
    InstitutionNetworkTickBatch,
    InstitutionStudySpec,
    project_institution_network_evidence,
)
from simulation.institution_networks_evidence import (
    InstitutionNetworkBoundaryFacts,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RunnerAttemptStatus,
    RunnerStopReasonCode,
    SimulationRunnerResult,
    is_failure_stop_reason,
)
from world.events import WorldEvent

__all__ = [
    "InstitutionNetworkCaptureResult",
    "InstitutionNetworkReportCollector",
    "run_with_institution_network_capture",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.institution_networks_capture"
)

CaptureStatus = Literal[
    "disabled",
    "unsupported",
    "captured",
    "partial",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class InstitutionNetworkCaptureResult:
    """Original runner result plus closed capture status and optional report."""

    result: object
    status: CaptureStatus
    report: InstitutionNetworkReport | None
    reason_code: str | None = None
    evidence: InstitutionNetworkEvidence | None = None


def _capture_supported(runner: SimulationRunner) -> tuple[bool, str | None]:
    config = runner.config
    max_ticks = config.stop_policy.max_ticks
    if (
        type(max_ticks) is not int
        or isinstance(max_ticks, bool)
        or max_ticks < 1
        or max_ticks > MAX_INSTITUTION_NETWORK_HORIZON
    ):
        return False, "horizon_unsupported"
    flags = getattr(config, "v4_capability_flags", None)
    if flags is None or not bool(getattr(flags, "organizations", False)):
        return False, "organizations_required"
    if runner.ticks_committed != 0 or runner.engine.tick.value != 0:
        return False, "pre_start_required"
    if runner.engine.history_length != 0:
        return False, "history_not_empty"
    return True, None


def _snapshot_from_boundary(
    facts: InstitutionNetworkBoundaryFacts,
) -> InstitutionNetworkOwnerSnapshot:
    ledgers = [
        bundle.organization_concepts
        for bundle in facts.owner_ledgers
        if bundle.organization_concepts is not None
    ]
    harvest = harvest_organization_rows(ledgers)
    mandates = tuple(
        InstitutionMandateRow(
            owner_agent_id=row.owner_agent_id,
            representative_entity_id=row.representative_entity_id,
            status=row.status,
            scope_subject=row.scope_subject,
            first_tick=row.first_tick,
            last_tick=row.last_tick,
        )
        for row in facts.mandates
    )
    knowledge = tuple(
        InstitutionKnowledgeProvenanceRow(
            owner_agent_id=row.owner_agent_id,
            teacher_agent_id=row.teacher_agent_id,
            capability_anchor=row.capability_anchor,
            teach_occurrence_id=row.teach_occurrence_id,
            acquired_tick=row.acquired_tick,
            active=row.active,
            recipe_id=row.recipe_id,
        )
        for row in facts.knowledge
    )
    living = tuple(row.entity_id for row in facts.registrations if row.living)
    return InstitutionNetworkOwnerSnapshot(
        standing_before_tick=facts.boundary_tick,
        harvest_rows=harvest,
        mandates=mandates,
        knowledge=knowledge,
        living_entity_ids=living,
    )


def _study_from_arg(study: object | None) -> InstitutionStudySpec | None:
    if study is None:
        return None
    if type(study) is InstitutionStudySpec:
        return study
    raise TypeError("study must be InstitutionStudySpec or None")


@dataclass
class _Accumulator:
    run_id: str
    config_fingerprint: str
    batches: list[InstitutionNetworkTickBatch]
    snapshots: list[InstitutionNetworkOwnerSnapshot]
    entity_to_agent: dict[str, str]
    event_count: int = 0
    seal_reason: str | None = None
    _seal_warned: bool = False

    @property
    def sealed(self) -> bool:
        return self.seal_reason is not None

    def seal(self, reason: str, *, stage: str) -> None:
        if self.seal_reason is not None:
            return
        self.seal_reason = reason
        if not self._seal_warned:
            self._seal_warned = True
            _LOG.warning(
                "institution_networks_capture_sealed reason=%s stage=%s run_id=%s "
                "batches=%s events=%s",
                reason,
                stage,
                self.run_id,
                len(self.batches),
                self.event_count,
            )


async def _sample_boundary(
    runner: SimulationRunner,
    *,
    accumulator: _Accumulator,
    expect_batch: bool,
    include_controlled_custody: bool,
) -> bool:
    facts = await runner.export_institution_network_boundary(
        include_controlled_custody=include_controlled_custody
    )
    if type(facts) is not InstitutionNetworkBoundaryFacts:
        raise TypeError(
            "export_institution_network_boundary must return "
            "InstitutionNetworkBoundaryFacts"
        )
    for row in facts.registrations:
        accumulator.entity_to_agent[row.entity_id] = row.agent_id

    if expect_batch:
        tick_result = runner.engine.last_tick_result
        if tick_result is None:
            accumulator.seal("batch_missing", stage="sample")
            return False
        if tick_result.tick.value + 1 != facts.boundary_tick:
            accumulator.seal("batch_tick_mismatch", stage="sample")
            return False
        if tick_result.resulting_revision.value != facts.revision:
            accumulator.seal("batch_revision_mismatch", stage="sample")
            return False
        if runner.ticks_committed != facts.boundary_tick:
            accumulator.seal("batch_tick_mismatch", stage="committed")
            return False
        remaining = MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS - accumulator.event_count
        if len(tick_result.events) > remaining:
            accumulator.seal("capture_cap", stage="batch_budget")
            return False
        world_events: list[WorldEvent] = []
        seen_ids: set[str] = set()
        for record in tick_result.events:
            event = record.event
            if event.run_id != accumulator.run_id:
                accumulator.seal("run_mismatch", stage="event")
                return False
            if event.tick != tick_result.tick.value:
                accumulator.seal("batch_tick_mismatch", stage="event")
                return False
            if event.resulting_revision.value != tick_result.resulting_revision.value:
                accumulator.seal("batch_revision_mismatch", stage="event")
                return False
            if event.event_id.value in seen_ids:
                accumulator.seal("duplicate_event", stage="event")
                return False
            seen_ids.add(event.event_id.value)
            world_events.append(event)
        accumulator.batches.append(
            InstitutionNetworkTickBatch(
                tick=tick_result.tick.value,
                resulting_revision=tick_result.resulting_revision.value,
                events=tuple(world_events),
            )
        )
        accumulator.event_count += len(world_events)

    snapshot = _snapshot_from_boundary(facts)
    if (
        accumulator.snapshots
        and accumulator.snapshots[-1].standing_before_tick
        == snapshot.standing_before_tick
    ):
        accumulator.snapshots[-1] = snapshot
    else:
        accumulator.snapshots.append(snapshot)
    _LOG.debug(
        "institution_networks_boundary_accepted run_id=%s tick=%s "
        "registration_count=%s event_count=%s",
        accumulator.run_id,
        facts.boundary_tick,
        len(facts.registrations),
        accumulator.event_count,
    )
    return True


def _observed_losses(
    evidence: InstitutionNetworkEvidence,
) -> tuple[tuple[int, tuple[str, ...]], ...]:
    by_tick: dict[int, list[str]] = {}
    for loss in evidence.losses:
        if loss.basis not in {
            InstitutionLossBasis.LAST_EXECUTOR_DEATH,
            InstitutionLossBasis.ORGANIZATION_WIDE_EXECUTOR_LOSS,
        }:
            continue
        by_tick.setdefault(loss.tick, []).append(loss.node_id)
    return tuple(
        (tick, tuple(sorted(set(nodes)))) for tick, nodes in sorted(by_tick.items())
    )


async def run_with_institution_network_capture(
    runner: SimulationRunner,
    *,
    capture: bool = False,
    baseline_end: int | None = None,
    seed_ids: Sequence[str] = (),
    study: object | None = None,
) -> InstitutionNetworkCaptureResult:
    """Run once with optional finalized institutional-network capture."""

    from simulation.runner_serialization import runner_config_fingerprint

    if type(capture) is not bool:
        raise TypeError("capture must be an exact bool")
    study_spec = _study_from_arg(study)

    if not capture:
        result = await runner.run()
        _LOG.info(
            "institution_networks_capture_disabled run_id=%s",
            result.run_id.value,
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="disabled",
            report=None,
            reason_code="capture_disabled",
        )

    supported, reason = _capture_supported(runner)
    if not supported:
        result = await runner.run()
        _LOG.info(
            "institution_networks_capture_unsupported run_id=%s reason=%s",
            result.run_id.value,
            reason,
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="unsupported",
            report=None,
            reason_code=reason,
        )

    await runner.initialize_finalized_boundary()
    accumulator = _Accumulator(
        run_id=runner.run_id.value,
        config_fingerprint=runner_config_fingerprint(runner.config),
        batches=[],
        snapshots=[],
        entity_to_agent={},
    )
    status: CaptureStatus = "captured"
    aborted = False
    include_controlled = bool(study_spec is not None and study_spec.paired_trials)

    try:
        await _sample_boundary(
            runner,
            accumulator=accumulator,
            expect_batch=False,
            include_controlled_custody=include_controlled,
        )
    except Exception:
        accumulator.seal("capture_failed", stage="baseline")
        status = "partial"

    stop_reason: RunnerStopReasonCode | None = None
    while stop_reason is None:
        receipt = await runner.run_tick()
        if receipt.status is RunnerAttemptStatus.ABORTED:
            aborted = True
            stop_reason = (
                receipt.stop_reason
                if receipt.stop_reason is not None
                else RunnerStopReasonCode.AUTHORITY_FAILURE
            )
            break
        stop_reason = receipt.stop_reason
        if (
            stop_reason is None
            and runner.ticks_committed >= runner.config.stop_policy.max_ticks
        ):
            stop_reason = RunnerStopReasonCode.MAX_TICKS
        if accumulator.sealed or stop_reason is not None:
            continue
        try:
            accepted = await _sample_boundary(
                runner,
                accumulator=accumulator,
                expect_batch=True,
                include_controlled_custody=include_controlled,
            )
            if not accepted:
                status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="tick")
            status = "partial"

    result = await runner.finish_run(stop_reason)
    result_stop = getattr(result, "stop_reason", None)
    if aborted or (
        type(result_stop) is RunnerStopReasonCode
        and is_failure_stop_reason(result_stop)
    ):
        _LOG.info(
            "institution_networks_capture_aborted run_id=%s batches=%s",
            result.run_id.value,
            len(accumulator.batches),
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="unavailable",
            report=None,
            reason_code="scientific_abort",
        )

    if not accumulator.sealed:
        try:
            if (
                not accumulator.snapshots
                or accumulator.snapshots[-1].standing_before_tick
                != result.ticks_committed
            ):
                accepted = await _sample_boundary(
                    runner,
                    accumulator=accumulator,
                    expect_batch=True,
                    include_controlled_custody=include_controlled,
                )
                if not accepted:
                    status = "partial"
        except Exception:
            accumulator.seal("capture_failed", stage="terminal")
            status = "partial"

    try:
        evidence = project_institution_network_evidence(
            InstitutionNetworkProjectionRequest(
                run_id=accumulator.run_id,
                config_fingerprint=accumulator.config_fingerprint,
                batches=tuple(accumulator.batches),
                snapshots=tuple(accumulator.snapshots),
                entity_to_agent=dict(accumulator.entity_to_agent),
                study=study_spec,
                seal_reason=accumulator.seal_reason,
            )
        )
    except Exception:
        _LOG.warning(
            "institution_networks_evidence_seal_failed run_id=%s",
            result.run_id.value,
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="unavailable",
            report=None,
            reason_code=accumulator.seal_reason or "evidence_invalid",
        )

    if accumulator.sealed and status == "captured":
        status = "partial"

    bindings: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = ()
    inventory: tuple[str, ...] = ()
    if study_spec is not None:
        inventory = study_spec.slot_inventory
        bindings = tuple(
            (
                bundle.node_id,
                bundle.indispensable_slot_keys,
                bundle.outgoing_slot_keys,
            )
            for bundle in study_spec.bundles
        )

    try:
        report = build_institution_network_report(
            evidence,
            committed_through=result.ticks_committed,
            captured_through=evidence.finalized_high_water_tick,
            capture_status=status,
            capture_reason=accumulator.seal_reason,
            baseline_end=baseline_end,
            seed_ids=seed_ids,
            study_slot_inventory=inventory,
            bundle_bindings=bindings,
            observed_losses=_observed_losses(evidence),
        )
        encode_institution_network_report(report)
    except InstitutionNetworkReportCodecError as exc:
        _LOG.warning(
            "institution_networks_report_failed run_id=%s reason=%s",
            result.run_id.value,
            exc.reason_code,
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="unavailable",
            report=None,
            reason_code=exc.reason_code,
            evidence=evidence,
        )
    except Exception:
        _LOG.warning(
            "institution_networks_report_failed run_id=%s",
            result.run_id.value,
        )
        return InstitutionNetworkCaptureResult(
            result=result,
            status="unavailable",
            report=None,
            reason_code="report_failed",
            evidence=evidence,
        )

    if report.capture_status == "unavailable" and report.selected_baseline_end is None:
        status = "unavailable"
    elif report.observed_truncated or any(
        row.get("status") != "complete" for row in report.lane_coverage
    ):
        status = "partial"

    _LOG.info(
        "institution_networks_capture_complete run_id=%s status=%s "
        "batches=%s events=%s baseline_end=%s scenarios=%s",
        result.run_id.value,
        status,
        len(accumulator.batches),
        accumulator.event_count,
        report.selected_baseline_end,
        len(report.scenarios),
    )
    return InstitutionNetworkCaptureResult(
        result=result,
        status=status,
        report=report,
        reason_code=accumulator.seal_reason,
        evidence=evidence,
    )


class InstitutionNetworkReportCollector:
    """Composable collector extracted from the standalone institution loop."""

    def __init__(
        self,
        runner: SimulationRunner,
        *,
        baseline_end: int | None = None,
        seed_ids: Sequence[str] = (),
        study: object | None = None,
    ) -> None:
        from simulation.runner_serialization import runner_config_fingerprint

        self.runner = runner
        self.baseline_end = baseline_end
        self.seed_ids = tuple(seed_ids)
        self.study_spec = _study_from_arg(study)
        self.include_controlled = bool(
            self.study_spec is not None and self.study_spec.paired_trials
        )
        self.accumulator = _Accumulator(
            run_id=runner.run_id.value,
            config_fingerprint=runner_config_fingerprint(runner.config),
            batches=[],
            snapshots=[],
            entity_to_agent={},
        )
        self.status: CaptureStatus = "captured"

    def supported(self) -> tuple[bool, str | None]:
        return _capture_supported(self.runner)

    @property
    def sealed(self) -> bool:
        return self.accumulator.sealed

    @property
    def seal_reason(self) -> str | None:
        return self.accumulator.seal_reason

    @property
    def last_anchor(self) -> int | None:
        if not self.accumulator.snapshots:
            return None
        return self.accumulator.snapshots[-1].standing_before_tick

    @property
    def anchors(self) -> tuple[int, ...]:
        return tuple(row.standing_before_tick for row in self.accumulator.snapshots)

    def seal(self, reason: str, *, stage: str) -> None:
        self.accumulator.seal(reason, stage=stage)
        if self.accumulator.sealed:
            self.status = "partial"

    async def sample(self, *, expect_batch: bool) -> bool:
        accepted = await _sample_boundary(
            self.runner,
            accumulator=self.accumulator,
            expect_batch=expect_batch,
            include_controlled_custody=self.include_controlled,
        )
        if not accepted:
            self.status = "partial"
        return accepted

    def needs_terminal(self, result: SimulationRunnerResult) -> bool:
        return not self.sealed and self.last_anchor != result.ticks_committed

    def seal_evidence(
        self, *, result: SimulationRunnerResult
    ) -> InstitutionNetworkEvidence | None:
        try:
            evidence = project_institution_network_evidence(
                InstitutionNetworkProjectionRequest(
                    run_id=self.accumulator.run_id,
                    config_fingerprint=self.accumulator.config_fingerprint,
                    batches=tuple(self.accumulator.batches),
                    snapshots=tuple(self.accumulator.snapshots),
                    entity_to_agent=dict(self.accumulator.entity_to_agent),
                    study=self.study_spec,
                    seal_reason=self.accumulator.seal_reason,
                )
            )
        except Exception:
            _LOG.warning(
                "institution_networks_evidence_seal_failed run_id=%s",
                self.runner.run_id.value,
            )
            self.status = "unavailable"
            self.accumulator.seal(
                self.accumulator.seal_reason or "evidence_invalid",
                stage="seal",
            )
            return None
        if self.accumulator.sealed and self.status == "captured":
            self.status = "partial"
        return evidence

    def build_report(
        self,
        evidence: InstitutionNetworkEvidence,
        *,
        result: SimulationRunnerResult,
    ) -> InstitutionNetworkReport | None:
        bindings: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = ()
        inventory: tuple[str, ...] = ()
        if self.study_spec is not None:
            inventory = self.study_spec.slot_inventory
            bindings = tuple(
                (
                    bundle.node_id,
                    bundle.indispensable_slot_keys,
                    bundle.outgoing_slot_keys,
                )
                for bundle in self.study_spec.bundles
            )
        try:
            report = build_institution_network_report(
                evidence,
                committed_through=result.ticks_committed,
                captured_through=evidence.finalized_high_water_tick,
                capture_status=self.status,
                capture_reason=self.accumulator.seal_reason,
                baseline_end=self.baseline_end,
                seed_ids=self.seed_ids,
                study_slot_inventory=inventory,
                bundle_bindings=bindings,
                observed_losses=_observed_losses(evidence),
            )
            encode_institution_network_report(report)
        except InstitutionNetworkReportCodecError as exc:
            _LOG.warning(
                "institution_networks_report_failed run_id=%s reason=%s",
                self.runner.run_id.value,
                exc.reason_code,
            )
            self.status = "unavailable"
            return None
        except Exception:
            _LOG.warning(
                "institution_networks_report_failed run_id=%s",
                self.runner.run_id.value,
            )
            self.status = "unavailable"
            return None
        if (
            report.capture_status == "unavailable"
            and report.selected_baseline_end is None
        ):
            self.status = "unavailable"
        elif report.observed_truncated or any(
            row.get("status") != "complete" for row in report.lane_coverage
        ):
            self.status = "partial"
        return report
