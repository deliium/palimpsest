"""Separate neutral read and publication ports for analytical revisions."""

from __future__ import annotations

from typing import Protocol

from simulation.civilization_analytics_models import (
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotError,
    CivilizationAnalyticsSnapshotRef,
)

__all__ = [
    "CivilizationAnalyticsPublicationError",
    "CivilizationAnalyticsPublisher",
    "CivilizationAnalyticsReader",
    "civilization_analytics_ref",
]

_MAX_DIGEST: int = 64


class CivilizationAnalyticsPublicationError(CivilizationAnalyticsSnapshotError):
    """Fail-closed store or publication contract violation."""


def civilization_analytics_ref(
    run_id: str, digest: str
) -> CivilizationAnalyticsSnapshotRef:
    """Build a strict explicit revision selector."""

    if not isinstance(digest, str) or len(digest) != _MAX_DIGEST:
        raise CivilizationAnalyticsPublicationError(
            "civilization_analytics_invalid_snapshot"
        )
    return CivilizationAnalyticsSnapshotRef(run_id=run_id, digest=digest)


class CivilizationAnalyticsPublisher(Protocol):
    """Write-only surface for one immutable analytical revision."""

    def publish(
        self, snapshot: CivilizationAnalyticsSnapshot
    ) -> CivilizationAnalyticsSnapshotRef: ...


class CivilizationAnalyticsReader(Protocol):
    """Read-only surface over one explicitly selected revision."""

    def load(
        self, ref: CivilizationAnalyticsSnapshotRef
    ) -> CivilizationAnalyticsSnapshot | None: ...
