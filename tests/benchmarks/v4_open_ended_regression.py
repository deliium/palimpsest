"""Closed V4-67 legacy regression inventory and receipt evaluator."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

_SHA256: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")


class RegressionReceiptError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class RegressionLane:
    lane_id: str
    version: str
    command: tuple[str, ...]
    required_node_prefixes: tuple[str, ...]
    allowed_diagnostics: tuple[str, ...] = ()
    requires_database: bool = False
    requires_compose: bool = False


V1_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v1",
    version="v1",
    command=("pytest", "-q", "tests/unit/test_v1_regression_gate.py"),
    required_node_prefixes=("tests/unit/test_v1_regression_gate.py",),
)
V2_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v2",
    version="v2",
    command=(
        "pytest",
        "-q",
        "tests/unit/test_v2_scientific_invariants.py",
        "tests/unit/test_v2_v1_replay_compat.py",
    ),
    required_node_prefixes=(
        "tests/unit/test_v2_scientific_invariants.py",
        "tests/unit/test_v2_v1_replay_compat.py",
    ),
)
V3_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v3",
    version="v3",
    command=(
        "pytest",
        "-q",
        "tests/unit/test_v3_generational_scientific_invariants.py",
        "tests/unit/test_v3_v2_replay_compat.py",
    ),
    required_node_prefixes=(
        "tests/unit/test_v3_generational_scientific_invariants.py",
        "tests/unit/test_v3_v2_replay_compat.py",
    ),
)
COMPOSE_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="compose",
    version="v1-v3",
    command=("pytest", "-m", "compose"),
    required_node_prefixes=("tests/compose/",),
    requires_compose=True,
)
STATIC_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="static",
    version="all",
    command=("ruff", "check", "src", "tests"),
    required_node_prefixes=(),
)

REGRESSION_LANES: Final[tuple[RegressionLane, ...]] = (
    V1_LANE,
    V2_LANE,
    V3_LANE,
    COMPOSE_LANE,
    STATIC_LANE,
)


@dataclass(frozen=True, slots=True)
class RegressionReceipt:
    lane_id: str
    source_identity: dict[str, object]
    args: tuple[str, ...]
    exit_code: int
    collected: int
    selected: int
    passed: int
    failed: int
    skipped: int
    xfailed: int
    node_ids: tuple[str, ...]
    junit_digest: str
    duration_seconds: float
    allowed_diagnostics: tuple[str, ...] = field(default_factory=tuple)


def evaluate_receipt(
    receipt: RegressionReceipt,
    lane: RegressionLane,
    *,
    expected_source: dict[str, object],
) -> str:
    """Return passed/failed/blocked/diagnostic without masking skips."""
    if type(receipt) is not RegressionReceipt:
        raise TypeError("receipt must be RegressionReceipt")
    if receipt.lane_id != lane.lane_id:
        return "failed"
    if receipt.source_identity != expected_source:
        return "failed"
    if not _SHA256.match(receipt.junit_digest):
        return "failed"
    if receipt.exit_code != 0:
        return "failed"
    if receipt.collected <= 0 or receipt.selected <= 0 or receipt.passed <= 0:
        return "failed"
    if receipt.failed > 0 or receipt.xfailed > 0:
        return "failed"
    if receipt.selected != receipt.collected:
        return "failed"
    if receipt.skipped > len(receipt.allowed_diagnostics):
        return "failed"
    if not set(receipt.allowed_diagnostics) <= set(lane.allowed_diagnostics):
        return "failed"
    if lane.required_node_prefixes and not all(
        any(node.startswith(prefix) for node in receipt.node_ids)
        for prefix in lane.required_node_prefixes
    ):
        return "failed"
    if receipt.selected != receipt.passed + receipt.skipped:
        return "failed"
    if receipt.skipped > 0:
        return "diagnostic"
    return "passed"


def build_receipt(
    *,
    lane: RegressionLane,
    source_identity: dict[str, object],
    exit_code: int,
    collected: int,
    selected: int,
    passed: int,
    failed: int,
    skipped: int,
    xfailed: int,
    node_ids: tuple[str, ...],
    junit_digest: str,
    duration_seconds: float,
    allowed_diagnostics: tuple[str, ...] = (),
) -> RegressionReceipt:
    if lane.lane_id not in {item.lane_id for item in REGRESSION_LANES}:
        raise RegressionReceiptError("unknown_lane")
    if exit_code < 0 or collected < 0 or selected < 0 or passed < 0:
        raise RegressionReceiptError("invalid_counts")
    if failed < 0 or skipped < 0 or xfailed < 0:
        raise RegressionReceiptError("invalid_counts")
    if selected > collected:
        raise RegressionReceiptError("selection_exceeds_collection")
    return RegressionReceipt(
        lane_id=lane.lane_id,
        source_identity=dict(source_identity),
        args=lane.command,
        exit_code=exit_code,
        collected=collected,
        selected=selected,
        passed=passed,
        failed=failed,
        skipped=skipped,
        xfailed=xfailed,
        node_ids=tuple(node_ids),
        junit_digest=junit_digest,
        duration_seconds=duration_seconds,
        allowed_diagnostics=tuple(allowed_diagnostics),
    )


__all__ = [
    "COMPOSE_LANE",
    "REGRESSION_LANES",
    "STATIC_LANE",
    "V1_LANE",
    "V2_LANE",
    "V3_LANE",
    "RegressionLane",
    "RegressionReceipt",
    "RegressionReceiptError",
    "build_receipt",
    "evaluate_receipt",
]
