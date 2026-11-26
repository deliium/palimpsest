"""Explicit bridge from lineage capture results to publication ports.

Never auto-publishes from capture. Callers may withhold partial snapshots.
"""

from __future__ import annotations

import logging
from typing import Final, NoReturn

from experiments.organization_lineage_capture import (
    OrganizationLineageCaptureResult,
)
from simulation.organization_lineage_models import OrganizationLineageSnapshot
from simulation.organization_lineage_ports import (
    OrganizationLineagePublicationError,
    OrganizationLineagePublicationPort,
)
from simulation.runner_models import (
    SimulationRunnerResult,
    is_failure_stop_reason,
)

__all__ = [
    "publish_organization_lineage",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.organization_lineage_publication"
)


def _fail(code: str) -> NoReturn:
    raise OrganizationLineagePublicationError(code)


def publish_organization_lineage(
    capture_result: OrganizationLineageCaptureResult,
    publisher: OrganizationLineagePublicationPort,
) -> str:
    """Publish one validated capture snapshot through an explicit publisher."""

    if type(capture_result) is not OrganizationLineageCaptureResult:
        _fail("organization_lineage_publication_invalid")
    if capture_result.status not in {"complete", "partial"}:
        _fail("organization_lineage_publication_unavailable")
    snapshot = capture_result.snapshot
    if type(snapshot) is not OrganizationLineageSnapshot:
        _fail("organization_lineage_publication_missing_snapshot")

    result = capture_result.result
    if type(result) is not SimulationRunnerResult:
        _fail("organization_lineage_publication_invalid_result")
    if is_failure_stop_reason(result.stop_reason):
        _fail("organization_lineage_publication_failed_run")
    if result.run_id.value != snapshot.run_id:
        _fail("organization_lineage_publication_run_mismatch")
    if result.ticks_committed != snapshot.ticks_committed:
        _fail("organization_lineage_publication_tick_mismatch")

    if capture_result.status == "complete":
        if snapshot.coverage_reason != "complete":
            _fail("organization_lineage_publication_status_mismatch")
        if snapshot.last_covered_boundary != snapshot.ticks_committed:
            _fail("organization_lineage_publication_high_water_mismatch")
    else:
        if snapshot.coverage_reason != "partial":
            _fail("organization_lineage_publication_status_mismatch")
        if snapshot.last_covered_boundary > snapshot.ticks_committed:
            _fail("organization_lineage_publication_high_water_mismatch")

    digest = publisher.publish(snapshot)
    _LOG.debug(
        "organization_lineage_publication_bridge run_id=%s status=%s "
        "nodes=%s transitions=%s",
        snapshot.run_id,
        capture_result.status,
        len(snapshot.nodes),
        len(snapshot.transitions),
    )
    return digest
