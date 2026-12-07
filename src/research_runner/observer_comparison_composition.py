"""Opt-in producer for the observer comparison sidecar."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from experiments.coordinator import ExperimentAssignment
from experiments.observer_comparison_capture import (
    ComparisonCaptureResult,
    run_with_observer_comparison_capture,
)
from experiments.observer_comparison_publication import (
    build_observer_comparison_snapshots,
    publish_observer_comparison,
)
from persistence.observer_comparison_filesystem import create_comparison_publisher
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_comparison import (
    ComparisonArtifactError,
    encode_comparison_snapshot,
)
from simulation.persistence import ReplayFallbackPolicy, ReplayRequest, ReplayStatus
from simulation.replay import ReplayService
from simulation.research_audit import (
    ResearchAuditFinality,
    ResearchAuditOutcome,
    ResearchAuditStart,
    ResearchAuditWorkflowKind,
    research_audit_start_digest,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerResult, runner_stop_is_failure

__all__ = [
    "ComparisonProducerOptions",
    "publish_observer_comparison_capture",
    "run_and_publish_observer_comparison",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.observer_comparison_composition"
)
_MAX_EVENTS: Final[int] = 100_000
_INCOMPLETE_STOP_CODES: Final[frozenset[str]] = frozenset(
    {
        "cancelled",
        "cognition_failure",
        "authority_failure",
        "finalization_recovery_required",
        "experiment_criterion_failure",
        "historical_artifact_failure",
    }
)
_AUDIT_EXPERIMENT_ID: Final[str] = "observer_comparison@1"
_AUDIT_METHOD_ID: Final[str] = "observer-comparison"
_AUDIT_FIXTURE_ID: Final[str] = "observer-comparison"


@dataclass(frozen=True, slots=True)
class ComparisonProducerOptions:
    root: Path | None

    @property
    def enabled(self) -> bool:
        return self.root is not None


def _stop_code(result: SimulationRunnerResult) -> str:
    value = getattr(result.stop_reason, "value", result.stop_reason)
    return value if type(value) is str else ""


def _audit_assignment(runner: SimulationRunner) -> ExperimentAssignment:
    config = runner.config
    return ExperimentAssignment(
        experiment_id=_AUDIT_EXPERIMENT_ID,
        condition_id="observer",
        condition_ordinal=0,
        seed=config.seed,
        seed_ordinal=0,
        replicate_index=0,
        run_id=runner.run_id,
        runner_config=config,
    )


def _anchor_digest(run_id: str, boundary: int, predecessor: str | None) -> str:
    payload = json.dumps(
        {
            "schema_version": "observer-comparison-anchor-v1",
            "run_id": run_id,
            "boundary": boundary,
            "predecessor_commit_hash": predecessor,
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _source_audit_digest(start: object | None, fallback: str) -> str:
    if type(start) is ResearchAuditStart:
        return research_audit_start_digest(start)
    return fallback


def _finish_native_run(
    audit_writer: object,
    start: object,
    result: SimulationRunnerResult,
) -> None:
    failed = runner_stop_is_failure(result.stop_reason)
    audit_writer.finish(  # type: ignore[attr-defined]
        start,
        outcome=(
            ResearchAuditOutcome.FAILED
            if failed
            else ResearchAuditOutcome.COMPLETED
        ),
        finality=ResearchAuditFinality.NATIVE_TERMINAL,
        result=result,
        reason_code=_stop_code(result) if failed else None,
    )


def _terminal_boundary(captured: ComparisonCaptureResult) -> int | None:
    result = captured.result
    evidence = captured.evidence
    if type(result) is not SimulationRunnerResult or evidence is None:
        return None
    if _stop_code(result) in _INCOMPLETE_STOP_CODES:
        return None
    if result.run_id.value != evidence.run_id:
        return None
    if result.ticks_committed != evidence.head_boundary:
        return None
    if evidence.head_boundary > 0 and not result.finalized_tick_receipts:
        return None
    if evidence.head_boundary > 0:
        receipt = result.finalized_tick_receipts[-1]
        if (
            receipt.resulting_tick != evidence.head_boundary
            or result.objective_state_hash != receipt.objective_state_hash
        ):
            return None
    return evidence.head_boundary


async def publish_observer_comparison_capture(
    captured: ComparisonCaptureResult,
    replay: ReplayService,
    publisher: object,
    *,
    created_at_utc: str | None = None,
    audit_writer: object | None = None,
    audit_start: object | None = None,
) -> dict[str, object]:
    """Verify exact retained boundaries and publish both projections."""

    if type(captured) is not ComparisonCaptureResult:
        return {"status": "failed", "reason": "observer_comparison_capture"}
    if not hasattr(publisher, "publish"):
        return {"status": "failed", "reason": "observer_comparison_publisher"}
    evidence = captured.evidence
    if evidence is None:
        return {
            "status": captured.status,
            "reason": captured.reason_code or "observer_comparison_capture",
        }
    boundary = _terminal_boundary(captured)
    if boundary is None:
        return {
            "status": "unavailable",
            "reason": "observer_comparison_terminal_proof",
        }
    run_id = RunId(evidence.run_id)
    head = await replay.head(run_id)
    if head.next_tick.value != boundary:
        return {"status": "unavailable", "reason": "observer_comparison_head"}
    if head.last_commit_hash is not None:
        evidence = replace(
            evidence, predecessor_commit_hash=head.last_commit_hash.value
        )
    for frame in evidence.frames:
        outcome = await replay.replay(
            ReplayRequest(
                run_id=run_id,
                target_tick=Tick(frame.boundary_tick),
                fallback_policy=ReplayFallbackPolicy.LATEST_AT_OR_BEFORE,
            )
        )
        if outcome.result.status is not ReplayStatus.OK or outcome.engine is None:
            return {
                "status": "unavailable",
                "reason": "observer_comparison_sample_proof",
            }
        if outcome.result.target_tick is None:
            return {
                "status": "unavailable",
                "reason": "observer_comparison_sample_proof",
            }
        if outcome.result.target_tick.value != frame.boundary_tick:
            return {
                "status": "unavailable",
                "reason": "observer_comparison_sample_proof",
            }
        if outcome.engine.revision.value != frame.revision:
            return {
                "status": "unavailable",
                "reason": "observer_comparison_sample_proof",
            }
        if frame.boundary_tick > 0 and outcome.predecessor_commit_hash is None:
            return {
                "status": "unavailable",
                "reason": "observer_comparison_sample_proof",
            }
    try:
        events = await replay.read_verified_event_prefix(
            run_id, head=head, max_events=_MAX_EVENTS
        )
    except ValueError:
        return {
            "status": "unavailable",
            "reason": "observer_comparison_event_cap",
        }
    captured_events = sum(batch.event_count for batch in evidence.batches)
    if evidence.seal_reason is None and len(events) != captured_events:
        return {
            "status": "unavailable",
            "reason": "observer_comparison_event_mismatch",
        }
    timestamp = created_at_utc or datetime.now(UTC).isoformat()
    try:
        objective, researcher = publish_observer_comparison(
            evidence=evidence,
            port=publisher,
            created_at_utc=timestamp,
        )
    except (ComparisonArtifactError, ValueError, OSError) as exc:
        _LOG.warning(
            "observer_comparison_publish_failed run_id=%s reason=%s code=%s",
            evidence.run_id,
            type(exc).__name__,
            getattr(exc, "reason_code", ""),
        )
        return {"status": "failed", "reason": "observer_comparison_publication"}
    if audit_writer is not None:
        source_digest = _source_audit_digest(
            audit_start,
            _anchor_digest(
                evidence.run_id,
                boundary,
                evidence.predecessor_commit_hash,
            ),
        )
        bundle = build_observer_comparison_snapshots(evidence)
        for snapshot in (bundle.objective, bundle.researcher):
            payload = encode_comparison_snapshot(snapshot)
            digest = hashlib.sha256(payload).hexdigest()
            report_start = audit_writer.begin_detached(  # type: ignore[attr-defined]
                run_id=evidence.run_id,
                experiment_id=_AUDIT_EXPERIMENT_ID,
                native_execution_id=f"{evidence.run_id}:{boundary}",
                unit_id=f"report:{snapshot.view.value}",
                workflow_kind=ResearchAuditWorkflowKind.GROUPED,
                fixture_id=_AUDIT_FIXTURE_ID,
            )
            audit_writer.publish_report(  # type: ignore[attr-defined]
                report_start,
                native_input_digest=source_digest,
                native_terminal_digest=snapshot.revision,
                dataset_schema=snapshot.schema_version,
                dataset_digest=digest,
                dataset_payload=payload,
                report_digest=digest,
                report_payload=payload,
                method_id=f"{_AUDIT_METHOD_ID}-{snapshot.view.value}",
                method_version=snapshot.method_version,
                coverage=(
                    f"{snapshot.coverage.coverage.value}:"
                    f"{snapshot.coverage.observed}/{snapshot.coverage.expected}"
                ),
            )
    _LOG.info(
        "observer_comparison_complete run_id=%s boundary=%s objective=%s "
        "researcher=%s seal_reason=%s",
        evidence.run_id,
        boundary,
        objective.revision,
        researcher.revision,
        evidence.seal_reason,
    )
    return {
        "status": "published",
        "run_id": evidence.run_id,
        "boundary": boundary,
        "objective_revision": objective.revision,
        "researcher_revision": researcher.revision,
        "seal_reason": evidence.seal_reason,
    }


async def run_and_publish_observer_comparison(
    runner: SimulationRunner,
    *,
    replay: ReplayService,
    root: Path | None,
    capture: bool = True,
    created_at_utc: str | None = None,
    audit_writer: object | None = None,
) -> dict[str, object]:
    """Capture one run, then publish only after successful completion."""

    audit_start = (
        None
        if audit_writer is None
        else audit_writer.begin(_audit_assignment(runner))  # type: ignore[attr-defined]
    )
    try:
        captured = await run_with_observer_comparison_capture(runner, capture=capture)
    except asyncio.CancelledError:
        if audit_start is not None:
            assert audit_writer is not None
            audit_writer.finish(  # type: ignore[attr-defined]
                audit_start,
                outcome=ResearchAuditOutcome.INTERRUPTED,
                finality=ResearchAuditFinality.RETRYABLE,
                reason_code="cancelled",
            )
        raise
    except Exception as exc:
        if audit_start is not None:
            assert audit_writer is not None
            audit_writer.finish(  # type: ignore[attr-defined]
                audit_start,
                outcome=ResearchAuditOutcome.FAILED,
                finality=ResearchAuditFinality.RETRYABLE,
                reason_code=type(exc).__name__,
            )
        raise
    if audit_start is not None:
        assert audit_writer is not None
        if type(captured.result) is SimulationRunnerResult:
            _finish_native_run(audit_writer, audit_start, captured.result)
        else:
            audit_writer.finish(  # type: ignore[attr-defined]
                audit_start,
                outcome=ResearchAuditOutcome.FAILED,
                finality=ResearchAuditFinality.UNRESOLVED,
                reason_code="observer_comparison_result_invalid",
            )
    if root is None:
        return {"status": "disabled", "reason": "observer_comparison_disabled"}
    if captured.evidence is None:
        return {
            "status": captured.status,
            "reason": captured.reason_code or "observer_comparison_capture",
        }
    publisher = create_comparison_publisher(root)
    if publisher is None:
        return {"status": "disabled", "reason": "observer_comparison_disabled"}
    return await publish_observer_comparison_capture(
        captured,
        replay,
        publisher,
        created_at_utc=created_at_utc,
        audit_writer=audit_writer,
        audit_start=audit_start,
    )
