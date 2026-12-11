"""Closed V4-67 legacy regression inventory and receipt evaluator.

The inventory is the executable definition of the release regression lanes.
Receipts are metadata-only and bind one execution to an exact source identity,
argument vector, node selection, JUnit digest and environment. A skipped test is
never a pass unless the lane declares that exact node as an allowed diagnostic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

_SHA256: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
_MODES: Final[frozenset[str]] = frozenset({"pytest", "command"})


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
    mode: str = "pytest"
    requires_database: bool = False
    requires_compose: bool = False
    requires_godot: bool = False
    requires_node: bool = False
    requires_playwright: bool = False
    required_artifacts: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.lane_id or not self.version:
            raise RegressionReceiptError("invalid_lane_identity")
        if self.mode not in _MODES:
            raise RegressionReceiptError("invalid_lane_mode")
        if self.mode == "pytest" and not self.required_node_prefixes:
            raise RegressionReceiptError("missing_required_nodes")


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
        "tests/unit/test_v1_regression_gate.py",
        "tests/unit/test_v2_scientific_invariants.py",
        "tests/unit/test_benchmark_suite_registry.py",
        "tests/unit/test_benchmark_matrix_manifest.py",
        "tests/unit/test_benchmark_research_ui_artifacts.py",
        "tests/architecture/test_benchmark_suite_isolation.py",
        "tests/unit/test_v2_v1_replay_compat.py",
    ),
    required_node_prefixes=(
        "tests/unit/test_v1_regression_gate.py",
        "tests/unit/test_v2_scientific_invariants.py",
        "tests/unit/test_benchmark_suite_registry.py",
        "tests/unit/test_benchmark_matrix_manifest.py",
        "tests/unit/test_benchmark_research_ui_artifacts.py",
        "tests/architecture/test_benchmark_suite_isolation.py",
        "tests/unit/test_v2_v1_replay_compat.py",
    ),
)
V2_MATRIX_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v2-matrix",
    version="v2",
    command=(
        "palimpsest-matrix",
        "run",
        "--matrix",
        "tests/fixtures/matrices/v2-benchmark-suite.json",
        "--manifest-root",
        "{output}",
    ),
    required_node_prefixes=(),
    mode="command",
    required_artifacts=("manifest.json",),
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
V3_BENCHMARK_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v3-benchmark",
    version="v3",
    command=(
        "pytest",
        "-m",
        "integration and scale",
        "-q",
        "tests/benchmarks/test_v3_civilization_benchmark.py",
    ),
    required_node_prefixes=("tests/benchmarks/test_v3_civilization_benchmark.py",),
    requires_database=True,
)
V3_SCALE_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="v3-scale",
    version="v3",
    command=(
        "pytest",
        "-m",
        "integration and scale",
        "-q",
        "tests/benchmarks/test_v3_long_horizon.py",
        "tests/benchmarks/test_v3_historical_queries.py",
        "tests/integration/test_generational_scale.py",
    ),
    required_node_prefixes=(
        "tests/benchmarks/test_v3_long_horizon.py",
        "tests/benchmarks/test_v3_historical_queries.py",
        "tests/integration/test_generational_scale.py",
    ),
    requires_database=True,
)
INTEGRATION_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="integration",
    version="v1-v3",
    command=("pytest", "-m", "integration and not scale", "-q"),
    required_node_prefixes=("tests/integration/",),
    requires_database=True,
)
COMPOSE_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="compose",
    version="v1-v3",
    command=("pytest", "-m", "compose", "-q"),
    required_node_prefixes=("tests/compose/",),
    requires_compose=True,
    requires_database=True,
    requires_playwright=True,
    allowed_diagnostics=(
        "tests/compose/test_observer_render_performance_browser.py::"
        "test_v463_dense_web_responsiveness",
    ),
)
GODOT_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="godot",
    version="client",
    command=(
        "godot",
        "--headless",
        "--path",
        "clients/godot-observer",
        "--script",
        "res://tests/run_protocol.gd",
    ),
    required_node_prefixes=(),
    mode="command",
    requires_godot=True,
)
RESEARCH_UI_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="research-ui",
    version="client",
    command=("pnpm", "--dir", "clients/research-ui", "test", "--run"),
    required_node_prefixes=(),
    mode="command",
    requires_node=True,
)
FULL_DEFAULT_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="full-default",
    version="all",
    command=("pytest", "-q"),
    required_node_prefixes=("tests/",),
    allowed_diagnostics=(
        "tests/benchmarks/test_cultural_publication_rss.py::"
        "test_streamed_publication_rss_stays_below_artifact_size",
        "tests/benchmarks/test_incremental_trait_analysis.py::"
        "test_incremental_trait_analysis_parity_and_footprint",
        "tests/benchmarks/test_v4_scale_contract.py::"
        "test_v4_scale_contract_partition_mapping",
        "tests/unit/test_economic_cascades_routes.py::"
        "test_cursor_from_another_window_is_rejected",
        "tests/unit/test_open_ended_benchmark_coverage_manifest.py::"
        "test_overlay_row_endpoints_exist_on_the_server[research-ui-deep-link]",
    ),
)
RUFF_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="ruff",
    version="all",
    command=("ruff", "check", "src", "tests"),
    required_node_prefixes=(),
    mode="command",
)
MYPY_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="mypy",
    version="all",
    command=("mypy", "src", "tests"),
    required_node_prefixes=(),
    mode="command",
)
IMPORT_LINTER_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="import-linter",
    version="all",
    command=("lint-imports",),
    required_node_prefixes=(),
    mode="command",
)
DIFF_CHECK_LANE: Final[RegressionLane] = RegressionLane(
    lane_id="diff-check",
    version="all",
    command=("git", "diff", "--check"),
    required_node_prefixes=(),
    mode="command",
)

REGRESSION_LANES: Final[tuple[RegressionLane, ...]] = (
    FULL_DEFAULT_LANE,
    V1_LANE,
    V2_LANE,
    V2_MATRIX_LANE,
    V3_LANE,
    V3_BENCHMARK_LANE,
    V3_SCALE_LANE,
    INTEGRATION_LANE,
    COMPOSE_LANE,
    GODOT_LANE,
    RESEARCH_UI_LANE,
    RUFF_LANE,
    MYPY_LANE,
    IMPORT_LINTER_LANE,
    DIFF_CHECK_LANE,
)

LANE_IDS: Final[tuple[str, ...]] = tuple(lane.lane_id for lane in REGRESSION_LANES)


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
    skipped_nodes: tuple[str, ...] = ()
    environment: dict[str, object] = field(default_factory=dict)
    artifact_digests: dict[str, str] = field(default_factory=dict)
    mode: str = "pytest"

    def __post_init__(self) -> None:
        if self.mode not in _MODES:
            raise RegressionReceiptError("invalid_receipt_mode")
        if any(
            type(value) is not int
            for value in (
                self.exit_code,
                self.collected,
                self.selected,
                self.passed,
                self.failed,
                self.skipped,
                self.xfailed,
            )
        ):
            raise RegressionReceiptError("invalid_receipt_count")
        if any(
            value < 0
            for value in (
                self.exit_code,
                self.collected,
                self.selected,
                self.passed,
                self.failed,
                self.skipped,
                self.xfailed,
            )
        ):
            raise RegressionReceiptError("invalid_receipt_count")


def evaluate_receipt(
    receipt: RegressionReceipt,
    lane: RegressionLane,
    *,
    expected_source: dict[str, object],
) -> str:
    """Return passed/failed/diagnostic/blocked without masking skips."""
    if type(receipt) is not RegressionReceipt:
        raise TypeError("receipt must be RegressionReceipt")
    if receipt.lane_id != lane.lane_id or receipt.mode != lane.mode:
        return "failed"
    if receipt.source_identity != expected_source:
        return "failed"
    if not _SHA256.match(receipt.junit_digest) and lane.mode == "pytest":
        return "failed"
    if receipt.exit_code != 0:
        return "failed"
    if lane.mode == "command":
        for artifact in lane.required_artifacts:
            if artifact not in receipt.artifact_digests:
                return "failed"
            if not _SHA256.match(receipt.artifact_digests[artifact]):
                return "failed"
        return "passed"
    if receipt.collected <= 0 or receipt.selected <= 0 or receipt.passed <= 0:
        return "failed"
    if receipt.failed > 0 or receipt.xfailed > 0:
        return "failed"
    if receipt.selected != receipt.collected:
        return "failed"
    if receipt.selected != receipt.passed + receipt.skipped:
        return "failed"
    if not _SHA256.match(receipt.junit_digest):
        return "failed"
    if len(receipt.skipped_nodes) != receipt.skipped:
        return "failed"
    if not set(receipt.skipped_nodes) <= set(receipt.allowed_diagnostics):
        return "failed"
    if not set(receipt.allowed_diagnostics) <= set(lane.allowed_diagnostics):
        return "failed"
    if lane.required_node_prefixes and not all(
        any(node.startswith(prefix) for node in receipt.node_ids)
        for prefix in lane.required_node_prefixes
    ):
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
    skipped_nodes: tuple[str, ...] = (),
    environment: dict[str, object] | None = None,
    artifact_digests: dict[str, str] | None = None,
) -> RegressionReceipt:
    if lane.lane_id not in set(LANE_IDS):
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
        skipped_nodes=tuple(skipped_nodes),
        environment=dict(environment or {}),
        artifact_digests=dict(artifact_digests or {}),
        mode=lane.mode,
    )


def receipt_document(
    receipt: RegressionReceipt, lane: RegressionLane, status: str
) -> dict[str, object]:
    return {
        "schema": "open-ended-regression-receipt-v2",
        "lane_id": receipt.lane_id,
        "version": lane.version,
        "mode": receipt.mode,
        "status": status,
        "source_identity": receipt.source_identity,
        "args": list(receipt.args),
        "exit_code": receipt.exit_code,
        "collected": receipt.collected,
        "selected": receipt.selected,
        "passed": receipt.passed,
        "failed": receipt.failed,
        "skipped": receipt.skipped,
        "xfailed": receipt.xfailed,
        "node_count": len(receipt.node_ids),
        "skipped_nodes": list(receipt.skipped_nodes),
        "allowed_diagnostics": list(receipt.allowed_diagnostics),
        "junit_digest": receipt.junit_digest,
        "duration_seconds": receipt.duration_seconds,
        "environment": receipt.environment,
        "artifact_digests": receipt.artifact_digests,
    }


__all__ = [
    "COMPOSE_LANE",
    "DIFF_CHECK_LANE",
    "FULL_DEFAULT_LANE",
    "GODOT_LANE",
    "IMPORT_LINTER_LANE",
    "INTEGRATION_LANE",
    "LANE_IDS",
    "MYPY_LANE",
    "REGRESSION_LANES",
    "RESEARCH_UI_LANE",
    "RUFF_LANE",
    "V1_LANE",
    "V2_LANE",
    "V2_MATRIX_LANE",
    "V3_BENCHMARK_LANE",
    "V3_LANE",
    "V3_SCALE_LANE",
    "RegressionLane",
    "RegressionReceipt",
    "RegressionReceiptError",
    "build_receipt",
    "evaluate_receipt",
    "receipt_document",
]
