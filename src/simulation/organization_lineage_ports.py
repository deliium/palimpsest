"""Neutral organization-lineage publication and read ports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from simulation.organization_lineage_models import (
    OrganizationLineageSnapshot,
    OrganizationLineageSnapshotError,
)
from world.identifiers import require_stable_id

__all__ = [
    "OrganizationLineagePublicationError",
    "OrganizationLineagePublicationPort",
    "OrganizationLineageReadPort",
    "OrganizationLineageReadResult",
]


class OrganizationLineagePublicationError(OrganizationLineageSnapshotError):
    """Fail-closed publication or store contract violation."""


@dataclass(frozen=True, slots=True)
class OrganizationLineageReadResult:
    """Immutable loaded snapshot plus verified digest."""

    snapshot: OrganizationLineageSnapshot
    snapshot_digest: str

    def __post_init__(self) -> None:
        if type(self.snapshot) is not OrganizationLineageSnapshot:
            raise OrganizationLineagePublicationError(
                "organization_lineage_publication_invalid"
            )
        object.__setattr__(
            self,
            "snapshot_digest",
            require_stable_id("snapshot_digest", self.snapshot_digest),
        )
        if len(self.snapshot_digest) != 64:
            raise OrganizationLineagePublicationError(
                "organization_lineage_publication_invalid"
            )


class OrganizationLineagePublicationPort(Protocol):
    """Write-only surface for one completed-run lineage snapshot."""

    def publish(self, snapshot: OrganizationLineageSnapshot) -> str:
        """Publish one snapshot; return the verified snapshot digest."""


class OrganizationLineageReadPort(Protocol):
    """Read-only surface over one committed lineage publication."""

    def load(self, run_id: str) -> OrganizationLineageReadResult | None: ...
