"""Read-only evidence sampling and typed receipts for the V4-67 benchmark.

All values are detached observations produced by the ordinary runner.  This
module never imports private world authority, never mutates a runner and never
feeds a benchmark result back into cognition, memory, prompts or admission.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Protocol

from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedAuthority,
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedCoverage,
    OpenEndedEvidence,
    OpenEndedSourceKind,
    OpenEndedSourceReference,
)
from simulation.runner_models import (
    FinalizedTickReceipt,
    RunnerAttemptReceipt,
    SimulationRunnerResult,
)

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_evidence"
)


class OpenEndedEvidenceError(RuntimeError):
    """Fail-closed evidence error with a stable code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class RunnerSamplePort(Protocol):
    """Minimal read-only runner surface used by the boundary sampler."""

    @property
    def ticks_committed(self) -> int: ...

    @property
    def finalized_tick_receipts(self) -> tuple[FinalizedTickReceipt, ...]: ...

    @property
    def runtimes(self) -> tuple[object, ...]: ...


@dataclass(frozen=True, slots=True)
class OpenEndedBoundaryFacts:
    """One committed boundary sampled from ordinary public runner state."""

    tick: int
    objective_state_hash: str
    event_count: int
    owner_ids: tuple[str, ...]
    active_owner_count: int
    case_facts: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OpenEndedObservation:
    """Detached execution observation for one benchmark arm."""

    assignment: OpenEndedAssignment
    result: SimulationRunnerResult
    attempt_receipts: tuple[RunnerAttemptReceipt, ...]
    boundaries: tuple[OpenEndedBoundaryFacts, ...]
    probe_failures: tuple[str, ...]
    config_fingerprint: str
    schema_version: str
    wire_schema_version: str
    enabled_capabilities: tuple[str, ...]
    capture_support: Mapping[str, bool]
    case_facts: Mapping[str, object] = field(default_factory=dict)

    @property
    def ticks_committed(self) -> int:
        return self.result.ticks_committed

    @property
    def terminal_objective_hash(self) -> str:
        return self.result.objective_state_hash or ""

    def fact(self, key: str) -> object | None:
        return self.case_facts.get(key)


class OpenEndedBoundarySampler:
    """Boundary observer that records committed facts without changing execution."""

    def __init__(self) -> None:
        self._boundaries: list[OpenEndedBoundaryFacts] = []
        self._case_facts: dict[str, object] = {}

    @property
    def boundaries(self) -> tuple[OpenEndedBoundaryFacts, ...]:
        return tuple(self._boundaries)

    @property
    def case_facts(self) -> Mapping[str, object]:
        return dict(self._case_facts)

    def record_fact(self, key: str, value: object) -> None:
        self._case_facts[key] = value

    def record_boundary(self, boundary: OpenEndedBoundaryFacts) -> None:
        """Append one already-verified boundary (capture-wrapper path)."""
        if type(boundary) is not OpenEndedBoundaryFacts:
            raise TypeError("boundary must be OpenEndedBoundaryFacts")
        self._boundaries.append(boundary)

    async def __call__(
        self, runner: RunnerSamplePort, receipt: RunnerAttemptReceipt | None
    ) -> None:
        finalized = runner.finalized_tick_receipts
        if receipt is None:
            tick = 0
            objective_hash = ""
            event_count = 0
        else:
            if not finalized:
                raise OpenEndedEvidenceError("missing_finalized_receipt")
            latest = finalized[-1]
            if latest.tick != receipt.tick:
                raise OpenEndedEvidenceError("boundary_tick_mismatch")
            tick = latest.resulting_tick
            objective_hash = latest.objective_state_hash
            event_count = latest.event_count
        def owner_value(runtime: object) -> str | None:
            agent_id = getattr(runtime, "agent_id", None)
            if agent_id is None:
                return None
            return str(agent_id.value)

        owners = tuple(
            sorted(
                value
                for runtime in runner.runtimes
                if (value := owner_value(runtime)) is not None
            )
        )
        facts = OpenEndedBoundaryFacts(
            tick=tick,
            objective_state_hash=objective_hash,
            event_count=event_count,
            owner_ids=owners,
            active_owner_count=len(owners),
            case_facts=dict(self._case_facts),
        )
        self._boundaries.append(facts)
        _LOG.debug(
            "open_ended_boundary_sampled tick=%s event_count=%s active_owners=%s",
            tick,
            event_count,
            len(owners),
        )


Extractor = Callable[[OpenEndedObservation], OpenEndedCheckReceipt]


def unavailable_receipt(
    check_id: str,
    *,
    observation: OpenEndedObservation,
    reason_code: str = "extractor_unavailable",
    authority: OpenEndedAuthority | None = None,
) -> OpenEndedCheckReceipt:
    """Explicit unavailable evidence; never encoded as a zero count."""
    del authority
    boundary_end = observation.ticks_committed
    return OpenEndedCheckReceipt(
        check_id=check_id,
        status=OpenEndedCheckStatus.UNAVAILABLE,
        evidence=(
            OpenEndedEvidence.PARTIAL
            if observation.boundaries
            else OpenEndedEvidence.UNAVAILABLE
        ),
        coverage=(
            OpenEndedCoverage.EXERCISED
            if observation.boundaries
            else OpenEndedCoverage.NOT_EXERCISED
        ),
        reason_code=reason_code,
        source_references=(),
        boundary_start_tick=0,
        boundary_end_tick=boundary_end,
    )


def observed_receipt(
    check_id: str,
    *,
    observation: OpenEndedObservation,
    status: OpenEndedCheckStatus,
    reason_code: str,
    source_kind: OpenEndedSourceKind,
    reference_id: str,
    owner_id: str | None = None,
    count: int | None = None,
    denominator: int | None = None,
) -> OpenEndedCheckReceipt:
    """Build a receipt with a mandatory qualified source reference."""
    return OpenEndedCheckReceipt(
        check_id=check_id,
        status=status,
        evidence=OpenEndedEvidence.COMPLETE,
        coverage=OpenEndedCoverage.EXERCISED,
        reason_code=reason_code,
        source_references=(
            OpenEndedSourceReference(
                source_kind=source_kind,
                reference_id=reference_id,
                owner_id=owner_id,
                tick=observation.ticks_committed,
            ),
        ),
        count=count,
        denominator=denominator,
        boundary_start_tick=0,
        boundary_end_tick=observation.ticks_committed,
    )


def build_check_receipts(
    observation: OpenEndedObservation,
    *,
    required_checks: Sequence[str],
    extractors: Mapping[str, Extractor] | None = None,
) -> tuple[OpenEndedCheckReceipt, ...]:
    """Evaluate every required check, retaining explicit unavailable rows."""
    mapping = dict(extractors or {})
    receipts: list[OpenEndedCheckReceipt] = []
    for check_id in required_checks:
        extractor = mapping.get(check_id)
        if extractor is None:
            receipts.append(unavailable_receipt(check_id, observation=observation))
            continue
        try:
            receipt = extractor(observation)
        except Exception:
            _LOG.warning(
                "open_ended_extractor_unavailable check_id=%s reason_code=%s",
                check_id,
                "extractor_error",
            )
            receipts.append(
                unavailable_receipt(
                    check_id, observation=observation, reason_code="extractor_error"
                )
            )
            continue
        if type(receipt) is not OpenEndedCheckReceipt:
            raise OpenEndedEvidenceError("extractor_result_invalid")
        if receipt.check_id != check_id:
            raise OpenEndedEvidenceError("extractor_check_mismatch")
        receipts.append(receipt)
    return tuple(receipts)


def evidence_from_receipts(
    receipts: Sequence[OpenEndedCheckReceipt],
) -> OpenEndedEvidence:
    """Fold receipt completeness without turning absence into a pass."""
    if not receipts:
        return OpenEndedEvidence.UNAVAILABLE
    if any(item.evidence is OpenEndedEvidence.UNAVAILABLE for item in receipts):
        return OpenEndedEvidence.UNAVAILABLE
    if any(item.evidence is OpenEndedEvidence.PARTIAL for item in receipts):
        return OpenEndedEvidence.PARTIAL
    return OpenEndedEvidence.COMPLETE


def coverage_from_receipts(
    receipts: Sequence[OpenEndedCheckReceipt],
) -> OpenEndedCoverage:
    if not receipts:
        return OpenEndedCoverage.NOT_EXERCISED
    if any(item.coverage is OpenEndedCoverage.EXERCISED for item in receipts):
        return OpenEndedCoverage.EXERCISED
    if any(item.coverage is OpenEndedCoverage.NOT_APPLICABLE for item in receipts):
        return OpenEndedCoverage.NOT_APPLICABLE
    return OpenEndedCoverage.NOT_EXERCISED


__all__ = [
    "Extractor",
    "OpenEndedBoundaryFacts",
    "OpenEndedBoundarySampler",
    "OpenEndedEvidenceError",
    "OpenEndedObservation",
    "build_check_receipts",
    "coverage_from_receipts",
    "evidence_from_receipts",
    "observed_receipt",
    "unavailable_receipt",
]
