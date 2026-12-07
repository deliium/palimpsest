"""Opt-in producer for the observer culture-and-knowledge sidecar."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from experiments.coordinator import ExperimentAssignment
from experiments.observer_culture_knowledge_capture import (
    CultureKnowledgeCapture,
    CultureKnowledgeCaptureOptions,
    CultureKnowledgeCaptureResult,
    run_with_culture_knowledge_capture,
)
from experiments.observer_culture_knowledge_publication import (
    CultureObjectiveExecution,
    compile_culture_knowledge,
    extract_objective_executions,
)
from persistence.observer_culture_knowledge_filesystem import (
    create_culture_knowledge_writer,
)
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_culture_knowledge import (
    CultureBoundaryAnchor,
    CultureKnowledgeError,
    CultureKnowledgeManifest,
    CultureTerminalProof,
    encode_culture_knowledge_manifest,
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
    "CultureKnowledgeProducerOptions",
    "publish_observer_culture_knowledge",
    "run_and_publish_observer_culture_knowledge",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.observer_culture_knowledge_composition"
)
_MAX_EVENTS: Final[int] = 16_384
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
_AUDIT_EXPERIMENT_ID: Final[str] = "observer_culture_knowledge@1"
_AUDIT_METHOD_ID: Final[str] = "observer-culture-knowledge"
_AUDIT_FIXTURE_ID: Final[str] = "observer-culture-knowledge"


@dataclass(frozen=True, slots=True)
class CultureKnowledgeProducerOptions:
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


def _anchor_digest(run_id: str, boundary: int, predecessor: str) -> str:
    payload = json.dumps(
        {
            "schema_version": "observer-culture-anchor-v1",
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


def _verified_terminal(
    capture: CultureKnowledgeCapture,
) -> CultureTerminalProof | None:
    result = capture.result
    if type(result) is not SimulationRunnerResult:
        return None
    if _stop_code(result) in _INCOMPLETE_STOP_CODES:
        return None
    if result.run_id.value != capture.run_id:
        return None
    if result.ticks_committed != capture.terminal_boundary:
        return None
    if not result.finalized_tick_receipts:
        return None
    receipt = result.finalized_tick_receipts[-1]
    if (
        receipt.resulting_tick != capture.terminal_boundary
        or result.objective_state_hash != receipt.objective_state_hash
    ):
        return None
    return CultureTerminalProof(
        boundary=capture.terminal_boundary,
        predecessor_commit_hash="0" * 64,
        state_revision=receipt.resulting_revision,
        event_count=receipt.event_count,
    )


async def publish_observer_culture_knowledge(
    capture: CultureKnowledgeCapture,
    replay: ReplayService,
    writer: object,
    *,
    audit_writer: object | None = None,
    audit_start: object | None = None,
) -> dict[str, object]:
    """Verify exact retained samples and publish one immutable sidecar."""

    if type(capture) is not CultureKnowledgeCapture:
        return {"status": "failed", "reason": "culture_knowledge_capture"}
    if not hasattr(writer, "publish"):
        return {"status": "failed", "reason": "culture_knowledge_writer"}
    terminal_proof = _verified_terminal(capture)
    if terminal_proof is None:
        return {"status": "unavailable", "reason": "culture_knowledge_terminal_proof"}
    run_id = RunId(capture.run_id)
    head = await replay.head(run_id)
    if head.next_tick.value != capture.terminal_boundary:
        return {"status": "unavailable", "reason": "culture_knowledge_head"}
    terminal_proof = CultureTerminalProof(
        boundary=capture.terminal_boundary,
        predecessor_commit_hash=(
            head.last_commit_hash.value
            if head.last_commit_hash is not None
            else terminal_proof.predecessor_commit_hash
        ),
        state_revision=terminal_proof.state_revision,
        event_count=terminal_proof.event_count,
    )
    anchors: list[CultureBoundaryAnchor] = []
    for sample in sorted(capture.samples, key=lambda item: item.boundary_tick):
        outcome = await replay.replay(
            ReplayRequest(
                run_id=run_id,
                target_tick=Tick(sample.boundary_tick),
                fallback_policy=ReplayFallbackPolicy.LATEST_AT_OR_BEFORE,
            )
        )
        if outcome.result.status is not ReplayStatus.OK or outcome.engine is None:
            return {
                "status": "unavailable",
                "reason": "culture_knowledge_sample_proof",
            }
        if outcome.result.target_tick is None:
            return {
                "status": "unavailable",
                "reason": "culture_knowledge_sample_proof",
            }
        if outcome.result.target_tick.value != sample.boundary_tick:
            return {
                "status": "unavailable",
                "reason": "culture_knowledge_sample_proof",
            }
        if outcome.predecessor_commit_hash is None:
            return {
                "status": "unavailable",
                "reason": "culture_knowledge_sample_proof",
            }
        if outcome.engine.revision.value != sample.state_revision:
            return {
                "status": "unavailable",
                "reason": "culture_knowledge_sample_proof",
            }
        anchors.append(
            CultureBoundaryAnchor(
                boundary=sample.boundary_tick,
                predecessor_commit_hash=outcome.predecessor_commit_hash.value,
                state_revision=outcome.engine.revision.value,
            )
        )
    objective_executions: tuple[CultureObjectiveExecution, ...] = ()
    try:
        events = await replay.read_verified_event_prefix(
            run_id, head=head, max_events=_MAX_EVENTS
        )
        objective_executions = extract_objective_executions(
            events, capture.terminal_boundary
        )
    except ValueError:
        _LOG.warning(
            "culture_knowledge_objective_cap run_id=%s boundary=%s",
            capture.run_id,
            capture.terminal_boundary,
        )
    try:
        compiled = compile_culture_knowledge(
            capture,
            anchors=tuple(anchors),
            objective_executions=objective_executions,
        )
        manifest = CultureKnowledgeManifest(
            run_id=capture.run_id,
            terminal=terminal_proof,
            projections=compiled.projections,
        )
        writer.publish(manifest)
    except (CultureKnowledgeError, ValueError, OSError) as exc:
        _LOG.warning(
            "culture_knowledge_publish_failed run_id=%s reason=%s code=%s",
            capture.run_id,
            type(exc).__name__,
            getattr(exc, "code", ""),
        )
        return {"status": "failed", "reason": "culture_knowledge_publication_failed"}
    if audit_writer is not None:
        report_start = audit_start
        if report_start is None:
            report_start = audit_writer.begin_detached(  # type: ignore[attr-defined]
                run_id=manifest.run_id,
                experiment_id=_AUDIT_EXPERIMENT_ID,
                native_execution_id=(
                    f"{manifest.run_id}:{manifest.terminal.boundary}"
                ),
                unit_id="report",
                workflow_kind=ResearchAuditWorkflowKind.GROUPED,
                fixture_id=_AUDIT_FIXTURE_ID,
            )
        payload = encode_culture_knowledge_manifest(manifest)
        digest = hashlib.sha256(payload).hexdigest()
        source_digest = _source_audit_digest(
            audit_start,
            _anchor_digest(
                manifest.run_id,
                manifest.terminal.boundary,
                manifest.terminal.predecessor_commit_hash,
            ),
        )
        audit_writer.publish_report(  # type: ignore[attr-defined]
            report_start,
            native_input_digest=source_digest,
            native_terminal_digest=digest,
            dataset_schema=manifest.schema_version,
            dataset_digest=digest,
            dataset_payload=payload,
            report_digest=digest,
            report_payload=payload,
            method_id=_AUDIT_METHOD_ID,
            method_version="1",
            coverage=(
                "complete"
                if not capture.failed_boundaries
                else "partial"
            ),
        )
    _LOG.info(
        "culture_knowledge_published run_id=%s boundary=%s projections=%s",
        manifest.run_id,
        manifest.terminal.boundary,
        len(manifest.projections),
    )
    return {
        "status": "published",
        "run_id": manifest.run_id,
        "boundary": manifest.terminal.boundary,
        "internal_digest": manifest.internal_digest,
        "projections": len(manifest.projections),
    }


async def run_and_publish_observer_culture_knowledge(
    runner: SimulationRunner,
    *,
    replay: ReplayService,
    root: Path | None,
    options: CultureKnowledgeCaptureOptions | None,
    audit_writer: object | None = None,
) -> dict[str, object]:
    """Capture one run, then publish only after successful completion."""

    audit_start = (
        None
        if audit_writer is None
        else audit_writer.begin(_audit_assignment(runner))  # type: ignore[attr-defined]
    )
    try:
        captured: CultureKnowledgeCaptureResult = (
            await run_with_culture_knowledge_capture(runner, options)
        )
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
                reason_code="culture_knowledge_result_invalid",
            )
    if root is None:
        return {"status": "disabled", "reason": "culture_knowledge_disabled"}
    if captured.capture is None:
        return {
            "status": captured.status,
            "reason": captured.reason_code or "culture_knowledge_capture",
        }
    return await publish_observer_culture_knowledge(
        captured.capture,
        replay,
        create_culture_knowledge_writer(root),
        audit_writer=audit_writer,
        audit_start=audit_start,
    )
