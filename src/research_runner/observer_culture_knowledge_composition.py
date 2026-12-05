"""Opt-in producer for the observer culture-and-knowledge sidecar."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final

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
)
from simulation.persistence import ReplayFallbackPolicy, ReplayRequest, ReplayStatus
from simulation.replay import ReplayService
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerResult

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


@dataclass(frozen=True, slots=True)
class CultureKnowledgeProducerOptions:
    root: Path | None

    @property
    def enabled(self) -> bool:
        return self.root is not None


def _stop_code(result: SimulationRunnerResult) -> str:
    value = getattr(result.stop_reason, "value", result.stop_reason)
    return value if type(value) is str else ""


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
) -> dict[str, object]:
    """Capture one run, then publish only after successful completion."""

    captured: CultureKnowledgeCaptureResult = await run_with_culture_knowledge_capture(
        runner, options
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
    )
