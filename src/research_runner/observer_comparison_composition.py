"""Opt-in producer for the observer comparison sidecar."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from experiments.observer_comparison_capture import (
    ComparisonCaptureResult,
    run_with_observer_comparison_capture,
)
from experiments.observer_comparison_publication import publish_observer_comparison
from persistence.observer_comparison_filesystem import create_comparison_publisher
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_comparison import ComparisonArtifactError
from simulation.persistence import ReplayFallbackPolicy, ReplayRequest, ReplayStatus
from simulation.replay import ReplayService
from simulation.runner import SimulationRunner
from simulation.runner_models import SimulationRunnerResult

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


@dataclass(frozen=True, slots=True)
class ComparisonProducerOptions:
    root: Path | None

    @property
    def enabled(self) -> bool:
        return self.root is not None


def _stop_code(result: SimulationRunnerResult) -> str:
    value = getattr(result.stop_reason, "value", result.stop_reason)
    return value if type(value) is str else ""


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
) -> dict[str, object]:
    """Capture one run, then publish only after successful completion."""

    captured = await run_with_observer_comparison_capture(runner, capture=capture)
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
    )
