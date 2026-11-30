"""Detached V4 objective projections extracted from a verified replay fold.

The types are intentionally separate from :mod:`simulation.observer_facts`:
these four families are not part of the legacy ``ObjectiveFacts`` contract and
must never widen a v1 observer frame. Rows are copied inside the engine and
contain no engine reference, raw snapshot or private world type.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = [
    "ObserverV4DiseaseTotalsRow",
    "ObserverV4EcologicalRow",
    "ObserverV4FactAvailability",
    "ObserverV4FactFamily",
    "ObserverV4Facts",
    "ObserverV4InfrastructureRow",
    "ObserverV4ReplayProof",
    "ObserverV4ReplaySelection",
    "ObserverV4RouteRow",
]


class ObserverV4FactFamily(StrEnum):
    """Closed objective fact families exposed by the V4 extension."""

    INFRASTRUCTURE = "infrastructure"
    ROUTES = "routes"
    ECOLOGICAL_STATE = "ecological-state"
    DISEASE_RESEARCHER_STATE = "disease-researcher-state"


class ObserverV4FactAvailability(StrEnum):
    """Whether the restored channel was active at the selected boundary."""

    AVAILABLE = "available"
    FEATURE_DISABLED = "feature_disabled"


@dataclass(frozen=True, slots=True)
class ObserverV4ReplaySelection:
    """Explicit opt-in for the V4 replay seam.

    ``family=None`` requests the detached cursor proof only; a family also
    asks the engine to copy that projection before the restored engine is
    dropped.
    """

    family: ObserverV4FactFamily | None = None

    def __post_init__(self) -> None:
        if self.family is not None and type(self.family) is not ObserverV4FactFamily:
            raise TypeError("family must be ObserverV4FactFamily or None")


@dataclass(frozen=True, slots=True)
class ObserverV4ReplayProof:
    """Cursor proof produced by the same verified fold as the selected facts.

    Only public resolved cursor values and a predecessor commit digest leave
    the seam. An incomplete event prefix has no full-boundary predecessor.
    """

    resolved_tick: int
    resolved_through_sequence: int | None
    predecessor_commit_hash: str | None

    def __post_init__(self) -> None:
        if isinstance(self.resolved_tick, bool) or type(self.resolved_tick) is not int:
            raise TypeError("resolved_tick must be int")
        if self.resolved_tick < 0:
            raise ValueError("resolved_tick must be >= 0")
        if (
            self.resolved_through_sequence is not None
            and (
                isinstance(self.resolved_through_sequence, bool)
                or type(self.resolved_through_sequence) is not int
                or self.resolved_through_sequence < 0
            )
        ):
            raise ValueError("resolved_through_sequence must be a nonnegative int")
        if self.predecessor_commit_hash is not None and (
            type(self.predecessor_commit_hash) is not str
            or len(self.predecessor_commit_hash) != 64
            or any(ch not in "0123456789abcdef" for ch in self.predecessor_commit_hash)
        ):
            raise ValueError("predecessor_commit_hash must be lowercase sha256")


@dataclass(frozen=True, slots=True)
class ObserverV4InfrastructureRow:
    key: str
    asset_id: str
    kind: str
    status: str
    integrity: float
    location_id: str
    endpoint_location_id: str | None


@dataclass(frozen=True, slots=True)
class ObserverV4RouteRow:
    key: str
    origin_id: str
    destination_id: str
    status: str
    seasonal_availability: str
    blockage_cause: str
    duration_ticks: int
    capacity: int
    risk: float
    infrastructure_quality: float


@dataclass(frozen=True, slots=True)
class ObserverV4EcologicalRow:
    key: str
    resource_id: str
    location_id: str
    minimum_capacity_tenths: int
    damage_tenths: int
    effective_capacity_tenths: int


@dataclass(frozen=True, slots=True)
class ObserverV4DiseaseTotalsRow:
    key: str
    latent_count: int
    active_count: int
    immune_count: int
    symptomatic_active_count: int


ObserverV4FactRow = (
    ObserverV4InfrastructureRow
    | ObserverV4RouteRow
    | ObserverV4EcologicalRow
    | ObserverV4DiseaseTotalsRow
)


@dataclass(frozen=True, slots=True)
class ObserverV4Facts:
    """One selected family with its ordered rows and channel availability."""

    family: ObserverV4FactFamily
    availability: ObserverV4FactAvailability
    rows: tuple[ObserverV4FactRow, ...]

    def __post_init__(self) -> None:
        if type(self.family) is not ObserverV4FactFamily:
            raise TypeError("family must be ObserverV4FactFamily")
        if type(self.availability) is not ObserverV4FactAvailability:
            raise TypeError("availability must be ObserverV4FactAvailability")
        if self.availability is ObserverV4FactAvailability.FEATURE_DISABLED:
            if self.rows:
                raise ValueError("disabled_v4_facts_have_rows")
        row_type: type[object]
        if self.family is ObserverV4FactFamily.INFRASTRUCTURE:
            row_type = ObserverV4InfrastructureRow
        elif self.family is ObserverV4FactFamily.ROUTES:
            row_type = ObserverV4RouteRow
        elif self.family is ObserverV4FactFamily.ECOLOGICAL_STATE:
            row_type = ObserverV4EcologicalRow
        else:
            row_type = ObserverV4DiseaseTotalsRow
        if any(type(row) is not row_type for row in self.rows):
            raise TypeError("v4 fact rows must match the selected family")
        keys = [row.key for row in self.rows]
        if keys != sorted(keys) or len(set(keys)) != len(keys):
            raise ValueError("v4 fact rows must be uniquely key-ordered")
