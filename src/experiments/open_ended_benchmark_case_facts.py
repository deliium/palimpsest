"""Shared case-fact readers and typed receipt builders for V4-67 cases."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from experiments.open_ended_benchmark_evidence import (
    OpenEndedObservation,
    observed_receipt,
    unavailable_receipt,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedCheckReceipt,
    OpenEndedCheckStatus,
    OpenEndedSourceKind,
)


class CaseFactError(RuntimeError):
    """A controlled case fact is missing or malformed."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(key)


def fact(observation: OpenEndedObservation, key: str) -> object:
    value = observation.fact(key)
    if value is None:
        raise CaseFactError(key)
    return value


def fact_bool(observation: OpenEndedObservation, key: str) -> bool:
    value = fact(observation, key)
    if type(value) is not bool:
        raise CaseFactError(key)
    return value


def fact_int(observation: OpenEndedObservation, key: str) -> int:
    value = fact(observation, key)
    if type(value) is not int or isinstance(value, bool):
        raise CaseFactError(key)
    return value


def fact_sequence(observation: OpenEndedObservation, key: str) -> tuple[object, ...]:
    value = fact(observation, key)
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise CaseFactError(key)
    return tuple(value)


def fact_mapping(observation: OpenEndedObservation, key: str) -> Mapping[str, object]:
    value = fact(observation, key)
    if not isinstance(value, Mapping):
        raise CaseFactError(key)
    return value


def fact_string(observation: OpenEndedObservation, key: str) -> str:
    value = fact(observation, key)
    if type(value) is not str:
        raise CaseFactError(key)
    return value


def receipt(
    check_id: str,
    observation: OpenEndedObservation,
    *,
    passed: bool,
    reason_code: str,
    source_kind: OpenEndedSourceKind = OpenEndedSourceKind.OBJECTIVE_EVENT,
    reference_id: str = "case-fact",
    owner_id: str | None = None,
    count: int | None = None,
    denominator: int | None = None,
) -> OpenEndedCheckReceipt:
    """Build a pass/fail receipt from a qualified case fact."""
    return observed_receipt(
        check_id,
        observation=observation,
        status=(OpenEndedCheckStatus.PASS if passed else OpenEndedCheckStatus.FAIL),
        reason_code=reason_code,
        source_kind=source_kind,
        reference_id=reference_id,
        owner_id=owner_id,
        count=count,
        denominator=denominator,
    )


def null_receipt(
    check_id: str,
    observation: OpenEndedObservation,
    *,
    reason_code: str = "legal_null",
    source_kind: OpenEndedSourceKind = OpenEndedSourceKind.ANALYTICAL_REPORT,
    reference_id: str = "case-fact-null",
) -> OpenEndedCheckReceipt:
    """Complete evidence for a legal absence of a phenomenon."""
    return observed_receipt(
        check_id,
        observation=observation,
        status=OpenEndedCheckStatus.NOT_OBSERVED,
        reason_code=reason_code,
        source_kind=source_kind,
        reference_id=reference_id,
    )


def unavailable(
    check_id: str,
    observation: OpenEndedObservation,
    *,
    reason_code: str = "case_fact_unavailable",
) -> OpenEndedCheckReceipt:
    return unavailable_receipt(
        check_id, observation=observation, reason_code=reason_code
    )


def distinct(values: Sequence[object]) -> tuple[str, ...]:
    return tuple(sorted({str(value) for value in values}))


__all__ = [
    "CaseFactError",
    "distinct",
    "fact",
    "fact_bool",
    "fact_int",
    "fact_mapping",
    "fact_sequence",
    "fact_string",
    "null_receipt",
    "receipt",
    "unavailable",
]
