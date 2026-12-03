"""Immutable detached economy-evidence publication for the observer sidecar.

The document is a closed, bounded projection over one verified completed run.
It carries only analytical, allowlisted rows and stable selector keys. It never
carries speech, owner payloads, coordinates, prices, balances, or a world
mutation. The API-only ``catalog`` selector is a read-time view of the closed
research families declared here.

The canonical bytes of this document are the external revision. The filesystem
store records that revision separately from the payload so an accidentally
rewritten-but-canonical file is still rejected on read.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import ClassVar, Final, Protocol, runtime_checkable

from world.identifiers import require_stable_id

__all__ = [
    "OBSERVER_ECONOMY_EVIDENCE_SCHEMA",
    "OBSERVER_ECONOMY_MAX_BYTES",
    "OBSERVER_ECONOMY_MAX_DISPLAY_BYTES",
    "OBSERVER_ECONOMY_MAX_ROW_BYTES",
    "OBSERVER_ECONOMY_MAX_ROWS_PER_LANE",
    "OBSERVER_ECONOMY_MAX_SELECTORS",
    "OBSERVER_ECONOMY_MAX_WINDOWS",
    "OBSERVER_ECONOMY_WINDOW_TICKS",
    "ObserverEconomyCoverage",
    "ObserverEconomyCoverageReason",
    "ObserverEconomyCreditRow",
    "ObserverEconomyEvidence",
    "ObserverEconomyEvidenceReadPort",
    "ObserverEconomyEvidenceWritePort",
    "ObserverEconomyFamily",
    "ObserverEconomyInequalityRow",
    "ObserverEconomyLane",
    "ObserverEconomyMarketRow",
    "ObserverEconomyProductionChainRow",
    "ObserverEconomyProductionSiteRow",
    "ObserverEconomyRead",
    "ObserverEconomyReason",
    "ObserverEconomyResourceActivityRow",
    "ObserverEconomyResourceMovementRow",
    "ObserverEconomySelector",
    "ObserverEconomySourceAnchor",
    "ObserverEconomySupplyDependencyRow",
    "ObserverEconomyTradeRow",
    "ObserverEconomyWindow",
    "mint_economy_row_id",
    "product_selector_key",
    "resource_selector_key",
]

OBSERVER_ECONOMY_EVIDENCE_SCHEMA: Final[str] = "observer-economy-evidence-v1"
OBSERVER_ECONOMY_WINDOW_TICKS: Final[int] = 32
OBSERVER_ECONOMY_MAX_WINDOWS: Final[int] = 512
OBSERVER_ECONOMY_MAX_BOUNDARY_TICK: Final[int] = (
    OBSERVER_ECONOMY_MAX_WINDOWS * OBSERVER_ECONOMY_WINDOW_TICKS
)
OBSERVER_ECONOMY_MAX_BYTES: Final[int] = 8 * 1024 * 1024
OBSERVER_ECONOMY_MAX_ROWS_PER_LANE: Final[int] = 100
OBSERVER_ECONOMY_MAX_SELECTORS: Final[int] = 100
OBSERVER_ECONOMY_MAX_DISPLAY_BYTES: Final[int] = 128
OBSERVER_ECONOMY_MAX_ROW_BYTES: Final[int] = 8 * 1024

_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_SELECTOR_RE: Final[re.Pattern[str]] = re.compile(
    r"^(product|resource):(?P<digest>[a-f0-9]{64})$"
)
_TOP_SHARE_RE: Final[re.Pattern[str]] = re.compile(r"^\d+$")


class ObserverEconomyFamily(StrEnum):
    """Closed research lanes carried by the sidecar."""

    TRADE = "trade"
    RESOURCE_FLOWS = "resource-flows"
    SUPPLY_DEPENDENCIES = "supply-dependencies"
    PRODUCTION_CHAINS = "production-chains"
    MARKET_LOCATIONS = "market-locations"
    CREDIT_DEBT = "credit-debt"
    INEQUALITY = "inequality"


_FAMILY_ORDER: Final[tuple[ObserverEconomyFamily, ...]] = tuple(
    ObserverEconomyFamily
)


class ObserverEconomyCoverage(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"


class ObserverEconomyReason(StrEnum):
    NONE = "none"
    NOT_CAPTURED = "not_captured"
    SOURCE_PARTIAL = "source_partial"
    LIMIT_REACHED = "limit_reached"


# The plan's terminology; kept as an alias so callers can use either name.
ObserverEconomyCoverageReason = ObserverEconomyReason


_ACTIVITY_KINDS: Final[frozenset[str]] = frozenset(
    {"harvested", "crafted", "local_transfer", "unplaced_transfer"}
)
_ENDPOINT_KINDS: Final[frozenset[str]] = frozenset(
    {
        "resource",
        "item",
        "structure",
        "storage",
        "transport",
        "location",
        "infrastructure",
        "organization",
        "tool",
        "skill",
    }
)
_AVAILABILITY: Final[frozenset[str]] = frozenset(
    {"available", "insufficient_sample", "unavailable", "not_applicable"}
)


def _digest(name: str, value: object) -> str:
    if type(value) is not str or _DIGEST_RE.fullmatch(value) is None:
        raise ValueError(f"{name}_invalid")
    return value


def _text(name: str, value: object, *, max_bytes: int = 128) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name}_invalid")
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError(f"{name}_too_long")
    if value != value.strip():
        raise ValueError(f"{name}_invalid")
    return value


def _optional_text(name: str, value: object) -> str | None:
    if value is None:
        return None
    return _text(name, value)


def _count(name: str, value: object, *, maximum: int | None = None) -> int:
    if isinstance(value, bool) or type(value) is not int or value < 0:
        raise ValueError(f"{name}_invalid")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name}_invalid")
    return value


def _optional_count(name: str, value: object) -> int | None:
    if value is None:
        return None
    return _count(name, value)


def _ratio(name: str, value: object) -> int:
    return _count(name, value, maximum=1_000)


def _check_row_bounds(row: object) -> None:
    payload = row.payload()  # type: ignore[attr-defined]
    material = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(material) > OBSERVER_ECONOMY_MAX_ROW_BYTES:
        raise ValueError("observer_economy_row_oversize")
    for name, value in payload.items():
        if isinstance(value, str) and name not in {
            "row_id",
            "corridor_id",
            "chain_id",
            "relationship_id",
            "venue_id",
            "edge_token",
        }:
            if len(value.encode("utf-8")) > OBSERVER_ECONOMY_MAX_DISPLAY_BYTES:
                raise ValueError("observer_economy_display_oversize")
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and len(
                    item.encode("utf-8")
                ) > OBSERVER_ECONOMY_MAX_DISPLAY_BYTES:
                    raise ValueError("observer_economy_display_oversize")


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def product_selector_key(item_kind: str, output_name: str) -> str:
    """Stable typed selector for one exact product identity."""

    _text("item_kind", item_kind)
    _text("output_name", output_name)
    digest = hashlib.sha256(
        _canonical([item_kind, output_name])
    ).hexdigest()
    return f"product:{digest}"


def resource_selector_key(resource_input_name: str) -> str:
    """Stable typed selector for one exact resource identity."""

    _text("resource_input_name", resource_input_name)
    digest = hashlib.sha256(
        _canonical([resource_input_name])
    ).hexdigest()
    return f"resource:{digest}"


def mint_economy_row_id(
    family: ObserverEconomyFamily, source_key: object, window_index: int
) -> str:
    """Mint one stable ``eco-`` row identity over family, key and window."""

    _count("window_index", window_index)
    material = _canonical(
        [family.value if isinstance(family, ObserverEconomyFamily) else str(family),
         source_key, window_index]
    )
    return "eco-" + hashlib.sha256(material).hexdigest()


@dataclass(frozen=True, slots=True)
class ObserverEconomySelector:
    key: str
    label: str

    def __post_init__(self) -> None:
        if type(self.key) is not str or _SELECTOR_RE.fullmatch(self.key) is None:
            raise ValueError("observer_economy_selector_key")
        _text("selector_label", self.label)

    @property
    def selector_type(self) -> str:
        return self.key.split(":", 1)[0]

    def payload(self) -> dict[str, object]:
        return {"key": self.key, "label": self.label}

    def sort_key(self) -> tuple[str, str, str]:
        return (self.selector_type, self.label, self.key)


@dataclass(frozen=True, slots=True)
class ObserverEconomySourceAnchor:
    source_family: ObserverEconomyFamily
    policy: str
    digest: str

    def __post_init__(self) -> None:
        if type(self.source_family) is not ObserverEconomyFamily:
            raise TypeError("source_family must be ObserverEconomyFamily")
        _text("source_policy", self.policy)
        _digest("source_digest", self.digest)

    def payload(self) -> dict[str, object]:
        return {
            "source_family": self.source_family.value,
            "policy": self.policy,
            "digest": self.digest,
        }


class _Row:
    discriminator: ClassVar[str]
    family: ClassVar[ObserverEconomyFamily]
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage

    def source_key(self) -> str:  # pragma: no cover - overridden
        raise NotImplementedError

    def payload(self) -> dict[str, object]:  # pragma: no cover - overridden
        raise NotImplementedError

    def sort_key(self) -> tuple[str, str]:
        return (self.row_id, self.source_key())


def _validate_row_base(row: object) -> None:
    _text("row_id", row.row_id, max_bytes=128)  # type: ignore[attr-defined]
    if not row.row_id.startswith("eco-"):  # type: ignore[attr-defined]
        raise ValueError("observer_economy_row_id")
    _count("window_index", row.window_index)  # type: ignore[attr-defined]
    if type(row.coverage) is not ObserverEconomyCoverage:  # type: ignore[attr-defined]
        raise TypeError("row coverage must be ObserverEconomyCoverage")


@dataclass(frozen=True, slots=True)
class ObserverEconomyTradeRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    from_location_id: str
    to_location_id: str
    corridor_id: str
    transfer_count: int
    flow_counts: tuple[tuple[str, int], ...] = ()

    discriminator: ClassVar[str] = "trade_corridor"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.TRADE

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _text("from_location_id", self.from_location_id)
        _text("to_location_id", self.to_location_id)
        _text("corridor_id", self.corridor_id)
        _count("transfer_count", self.transfer_count)
        counts = tuple(self.flow_counts)
        if tuple(sorted(set(counts))) != counts:
            raise ValueError("observer_economy_flow_counts")
        for name, count in counts:
            _text("flow_class", name)
            _count("flow_count", count)

    def source_key(self) -> str:
        return f"{self.from_location_id}|{self.to_location_id}|{self.corridor_id}"

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "from_location_id": self.from_location_id,
            "to_location_id": self.to_location_id,
            "corridor_id": self.corridor_id,
            "transfer_count": self.transfer_count,
            "flow_counts": [[name, count] for name, count in self.flow_counts],
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyResourceMovementRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    selector_keys: tuple[str, ...]
    origin_location_id: str | None
    destination_location_id: str | None
    observed_item_count: int

    discriminator: ClassVar[str] = "resource_movement"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.RESOURCE_FLOWS

    def __post_init__(self) -> None:
        _validate_row_base(self)
        selectors = tuple(self.selector_keys)
        if not selectors or tuple(sorted(set(selectors))) != selectors:
            raise ValueError("observer_economy_selector_keys")
        for key in selectors:
            if _SELECTOR_RE.fullmatch(key) is None:
                raise ValueError("observer_economy_selector_key")
        _optional_text("origin_location_id", self.origin_location_id)
        _optional_text("destination_location_id", self.destination_location_id)
        _count("observed_item_count", self.observed_item_count)
        if self.observed_item_count < 1:
            raise ValueError("observer_economy_observed_item_count")

    def source_key(self) -> str:
        return (
            f"{self.origin_location_id or ''}|"
            f"{self.destination_location_id or ''}|"
            + ",".join(self.selector_keys)
        )

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "selector_keys": list(self.selector_keys),
            "origin_location_id": self.origin_location_id,
            "destination_location_id": self.destination_location_id,
            "observed_item_count": self.observed_item_count,
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyResourceActivityRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    selector_keys: tuple[str, ...]
    location_id: str | None
    activity: str
    observed_item_count: int

    discriminator: ClassVar[str] = "resource_activity"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.RESOURCE_FLOWS

    def __post_init__(self) -> None:
        _validate_row_base(self)
        selectors = tuple(self.selector_keys)
        if not selectors or tuple(sorted(set(selectors))) != selectors:
            raise ValueError("observer_economy_selector_keys")
        for key in selectors:
            if _SELECTOR_RE.fullmatch(key) is None:
                raise ValueError("observer_economy_selector_key")
        _optional_text("location_id", self.location_id)
        if self.activity not in _ACTIVITY_KINDS:
            raise ValueError("observer_economy_activity")
        _count("observed_item_count", self.observed_item_count)
        if self.observed_item_count < 1:
            raise ValueError("observer_economy_observed_item_count")

    def source_key(self) -> str:
        return (
            f"{self.location_id or ''}|{self.activity}|"
            + ",".join(self.selector_keys)
        )

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "selector_keys": list(self.selector_keys),
            "location_id": self.location_id,
            "activity": self.activity,
            "observed_item_count": self.observed_item_count,
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomySupplyDependencyRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    from_kind: str
    from_token: str
    to_kind: str
    to_token: str
    edge_kind: str
    recipe_id: str
    observed_count: int
    completed_count: int
    share_milli: int
    created_elsewhere_count: int
    filter_keys: tuple[str, ...] = ()

    discriminator: ClassVar[str] = "supply_dependency"
    family: ClassVar[ObserverEconomyFamily] = (
        ObserverEconomyFamily.SUPPLY_DEPENDENCIES
    )

    def __post_init__(self) -> None:
        _validate_row_base(self)
        for name in ("from_kind", "to_kind"):
            value = getattr(self, name)
            if value not in _ENDPOINT_KINDS:
                raise ValueError("observer_economy_endpoint_kind")
        _text("from_token", self.from_token)
        _text("to_token", self.to_token)
        _text("edge_kind", self.edge_kind)
        _text("recipe_id", self.recipe_id)
        _count("observed_count", self.observed_count)
        _count("completed_count", self.completed_count)
        _ratio("share_milli", self.share_milli)
        _count("created_elsewhere_count", self.created_elsewhere_count)
        keys = tuple(self.filter_keys)
        if tuple(sorted(set(keys))) != keys:
            raise ValueError("observer_economy_filter_keys")
        for key in keys:
            if _SELECTOR_RE.fullmatch(key) is None:
                raise ValueError("observer_economy_selector_key")

    def source_key(self) -> str:
        return (
            f"{self.from_kind}:{self.from_token}|{self.to_kind}:{self.to_token}|"
            f"{self.edge_kind}|{self.recipe_id}"
        )

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "from_kind": self.from_kind,
            "from_token": self.from_token,
            "to_kind": self.to_kind,
            "to_token": self.to_token,
            "edge_kind": self.edge_kind,
            "recipe_id": self.recipe_id,
            "observed_count": self.observed_count,
            "completed_count": self.completed_count,
            "share_milli": self.share_milli,
            "created_elsewhere_count": self.created_elsewhere_count,
            "filter_keys": list(self.filter_keys),
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyProductionSiteRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    location_id: str | None
    recipe_id: str
    action: str
    output_label: str
    attempts: int
    completions: int
    filter_keys: tuple[str, ...] = ()

    discriminator: ClassVar[str] = "production_site"
    family: ClassVar[ObserverEconomyFamily] = (
        ObserverEconomyFamily.PRODUCTION_CHAINS
    )

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _optional_text("location_id", self.location_id)
        _text("recipe_id", self.recipe_id)
        _text("action", self.action)
        _text("output_label", self.output_label)
        _count("attempts", self.attempts)
        _count("completions", self.completions)
        keys = tuple(self.filter_keys)
        if tuple(sorted(set(keys))) != keys:
            raise ValueError("observer_economy_filter_keys")
        for key in keys:
            if _SELECTOR_RE.fullmatch(key) is None:
                raise ValueError("observer_economy_selector_key")

    def source_key(self) -> str:
        return f"{self.location_id or ''}|{self.recipe_id}|{self.action}"

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "location_id": self.location_id,
            "recipe_id": self.recipe_id,
            "action": self.action,
            "output_label": self.output_label,
            "attempts": self.attempts,
            "completions": self.completions,
            "filter_keys": list(self.filter_keys),
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyProductionChainEdge:
    edge_token: str
    recipe_id: str
    edge_kind: str
    from_kind: str
    from_token: str
    to_kind: str
    to_token: str

    def __post_init__(self) -> None:
        _text("edge_token", self.edge_token)
        _text("recipe_id", self.recipe_id)
        _text("edge_kind", self.edge_kind)
        for name in ("from_kind", "to_kind"):
            value = getattr(self, name)
            if value not in _ENDPOINT_KINDS:
                raise ValueError("observer_economy_endpoint_kind")
        _text("from_token", self.from_token)
        _text("to_token", self.to_token)

    def payload(self) -> dict[str, object]:
        return {
            "edge_token": self.edge_token,
            "recipe_id": self.recipe_id,
            "edge_kind": self.edge_kind,
            "from_kind": self.from_kind,
            "from_token": self.from_token,
            "to_kind": self.to_kind,
            "to_token": self.to_token,
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyProductionChainRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    chain_id: str
    depth: int
    completed_count: int
    edges: tuple[ObserverEconomyProductionChainEdge, ...] = ()
    filter_keys: tuple[str, ...] = ()

    discriminator: ClassVar[str] = "production_chain"
    family: ClassVar[ObserverEconomyFamily] = (
        ObserverEconomyFamily.PRODUCTION_CHAINS
    )

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _text("chain_id", self.chain_id)
        _count("depth", self.depth)
        _count("completed_count", self.completed_count)
        edges = tuple(self.edges)
        if len(edges) > 8:
            raise ValueError("observer_economy_chain_edges")
        if any(type(edge) is not ObserverEconomyProductionChainEdge for edge in edges):
            raise TypeError("chain edges must be neutral chain edges")
        keys = tuple(self.filter_keys)
        if tuple(sorted(set(keys))) != keys:
            raise ValueError("observer_economy_filter_keys")
        for key in keys:
            if _SELECTOR_RE.fullmatch(key) is None:
                raise ValueError("observer_economy_selector_key")

    def source_key(self) -> str:
        return self.chain_id

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "chain_id": self.chain_id,
            "depth": self.depth,
            "completed_count": self.completed_count,
            "edges": [edge.payload() for edge in self.edges],
            "filter_keys": list(self.filter_keys),
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyMarketRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    venue_id: str
    location_id: str | None
    status: str
    market_like: bool
    exchange_count: int
    proposal_count: int
    recurrence_milli: int

    discriminator: ClassVar[str] = "market_venue"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.MARKET_LOCATIONS

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _text("venue_id", self.venue_id)
        _optional_text("location_id", self.location_id)
        _text("status", self.status)
        if type(self.market_like) is not bool:
            raise ValueError("observer_economy_market_like")
        _count("exchange_count", self.exchange_count)
        _count("proposal_count", self.proposal_count)
        _ratio("recurrence_milli", self.recurrence_milli)

    def source_key(self) -> str:
        return f"{self.venue_id}|{self.location_id or ''}"

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "venue_id": self.venue_id,
            "location_id": self.location_id,
            "status": self.status,
            "market_like": self.market_like,
            "exchange_count": self.exchange_count,
            "proposal_count": self.proposal_count,
            "recurrence_milli": self.recurrence_milli,
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyCreditRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    relationship_id: str
    owner_token: str
    counterparty_token: str
    direction: str
    status: str
    principal_kind: str
    principal_quantity: int
    repayment_kind: str
    repayment_quantity: int
    due_tick: int | None

    discriminator: ClassVar[str] = "credit_relationship"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.CREDIT_DEBT

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _text("relationship_id", self.relationship_id)
        _text("owner_token", self.owner_token)
        _text("counterparty_token", self.counterparty_token)
        _text("direction", self.direction)
        _text("status", self.status)
        _text("principal_kind", self.principal_kind)
        _count("principal_quantity", self.principal_quantity)
        _text("repayment_kind", self.repayment_kind)
        _count("repayment_quantity", self.repayment_quantity)
        _optional_count("due_tick", self.due_tick)

    def source_key(self) -> str:
        return self.relationship_id

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "relationship_id": self.relationship_id,
            "owner_token": self.owner_token,
            "counterparty_token": self.counterparty_token,
            "direction": self.direction,
            "status": self.status,
            "principal_kind": self.principal_kind,
            "principal_quantity": self.principal_quantity,
            "repayment_kind": self.repayment_kind,
            "repayment_quantity": self.repayment_quantity,
            "due_tick": self.due_tick,
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyInequalityRow(_Row):
    row_id: str
    window_index: int
    coverage: ObserverEconomyCoverage
    dimension: str
    measure: str
    source_window_tick: int
    observed_owner_count: int
    total_owner_count: int
    p25: int | None
    median: int | None
    p75: int | None
    gini_milli: int | None
    theil_t_milli: int | None
    atkinson_milli: int | None
    top_share_milli: int | None
    availability: str

    discriminator: ClassVar[str] = "inequality_dimension"
    family: ClassVar[ObserverEconomyFamily] = ObserverEconomyFamily.INEQUALITY

    def __post_init__(self) -> None:
        _validate_row_base(self)
        _text("dimension", self.dimension)
        _text("measure", self.measure)
        _count("source_window_tick", self.source_window_tick)
        _count("observed_owner_count", self.observed_owner_count)
        _count("total_owner_count", self.total_owner_count)
        for name in ("p25", "median", "p75"):
            _optional_count(name, getattr(self, name))
        for name in (
            "gini_milli",
            "theil_t_milli",
            "atkinson_milli",
            "top_share_milli",
        ):
            value = getattr(self, name)
            if value is not None:
                _ratio(name, value)
        if self.availability not in _AVAILABILITY:
            raise ValueError("observer_economy_availability")
        if (
            self.availability == "available"
            and self.observed_owner_count < 1
            and self.total_owner_count > 0
        ):
            raise ValueError("observer_economy_inequality_sample")

    def source_key(self) -> str:
        return f"{self.dimension}|{self.measure}"

    def payload(self) -> dict[str, object]:
        return {
            "row_type": self.discriminator,
            "row_type": self.discriminator,
            "row_id": self.row_id,
            "window_index": self.window_index,
            "coverage": self.coverage.value,
            "dimension": self.dimension,
            "measure": self.measure,
            "source_window_tick": self.source_window_tick,
            "observed_owner_count": self.observed_owner_count,
            "total_owner_count": self.total_owner_count,
            "p25": self.p25,
            "median": self.median,
            "p75": self.p75,
            "gini_milli": self.gini_milli,
            "theil_t_milli": self.theil_t_milli,
            "atkinson_milli": self.atkinson_milli,
            "top_share_milli": self.top_share_milli,
            "availability": self.availability,
        }


ObserverEconomyRow = (
    ObserverEconomyTradeRow
    | ObserverEconomyResourceMovementRow
    | ObserverEconomyResourceActivityRow
    | ObserverEconomySupplyDependencyRow
    | ObserverEconomyProductionSiteRow
    | ObserverEconomyProductionChainRow
    | ObserverEconomyMarketRow
    | ObserverEconomyCreditRow
    | ObserverEconomyInequalityRow
)

_ROW_TYPES: Final[dict[str, type[object]]] = {
    "trade_corridor": ObserverEconomyTradeRow,
    "resource_movement": ObserverEconomyResourceMovementRow,
    "resource_activity": ObserverEconomyResourceActivityRow,
    "supply_dependency": ObserverEconomySupplyDependencyRow,
    "production_site": ObserverEconomyProductionSiteRow,
    "production_chain": ObserverEconomyProductionChainRow,
    "market_venue": ObserverEconomyMarketRow,
    "credit_relationship": ObserverEconomyCreditRow,
    "inequality_dimension": ObserverEconomyInequalityRow,
}


@dataclass(frozen=True, slots=True)
class ObserverEconomyLane:
    family: ObserverEconomyFamily
    coverage: ObserverEconomyCoverage = ObserverEconomyCoverage.MISSING
    reason: ObserverEconomyReason = ObserverEconomyReason.NOT_CAPTURED
    rows: tuple[ObserverEconomyRow, ...] = ()

    def __post_init__(self) -> None:
        if type(self.family) is not ObserverEconomyFamily:
            raise TypeError("lane family must be ObserverEconomyFamily")
        if type(self.coverage) is not ObserverEconomyCoverage:
            raise TypeError("lane coverage must be ObserverEconomyCoverage")
        if type(self.reason) is not ObserverEconomyReason:
            raise TypeError("lane reason must be ObserverEconomyReason")
        rows = tuple(self.rows)
        if any(type(row) not in _ROW_TYPES.values() for row in rows):
            raise TypeError("lane rows must be neutral economy rows")
        if any(row.family is not self.family for row in rows):
            raise ValueError("observer_economy_row_family")
        if self.coverage is ObserverEconomyCoverage.MISSING:
            if rows:
                raise ValueError("observer_economy_missing_rows")
            if self.reason is ObserverEconomyReason.NONE:
                raise ValueError("observer_economy_missing_reason")
        if self.coverage is ObserverEconomyCoverage.COMPLETE:
            if self.reason is not ObserverEconomyReason.NONE:
                raise ValueError("observer_economy_complete_reason")
        if len({row.row_id for row in rows}) != len(rows):
            raise ValueError("observer_economy_row_duplicate")
        rows = tuple(sorted(rows, key=lambda row: row.sort_key()))
        keys = [row.row_id for row in rows]
        if len(set(keys)) != len(keys):
            raise ValueError("observer_economy_row_duplicate")
        for row in rows:
            _check_row_bounds(row)
        object.__setattr__(self, "rows", rows)

    def payload(self) -> dict[str, object]:
        return {
            "family": self.family.value,
            "coverage": self.coverage.value,
            "reason": self.reason.value,
            "rows": [row.payload() for row in self.rows],
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyWindow:
    window_index: int
    start_tick: int
    end_tick: int
    terminal_partial: bool
    lanes: tuple[ObserverEconomyLane, ...]
    selectors: tuple[ObserverEconomySelector, ...] = ()

    def __post_init__(self) -> None:
        _count("window_index", self.window_index)
        _count("start_tick", self.start_tick)
        _count("end_tick", self.end_tick)
        if self.end_tick <= self.start_tick:
            raise ValueError("observer_economy_window_bounds")
        if self.end_tick - self.start_tick > OBSERVER_ECONOMY_WINDOW_TICKS:
            raise ValueError("observer_economy_window_bounds")
        if type(self.terminal_partial) is not bool:
            raise TypeError("terminal_partial must be bool")
        if self.terminal_partial is not (
            self.end_tick - self.start_tick < OBSERVER_ECONOMY_WINDOW_TICKS
        ):
            raise ValueError("observer_economy_terminal_partial")
        lanes = tuple(self.lanes)
        if tuple(lane.family for lane in lanes) != _FAMILY_ORDER:
            raise ValueError("observer_economy_lane_order")
        for lane in lanes:
            if any(row.window_index != self.window_index for row in lane.rows):
                raise ValueError("observer_economy_row_window")
        selectors = tuple(sorted(self.selectors, key=lambda item: item.sort_key()))
        if len(selectors) > OBSERVER_ECONOMY_MAX_SELECTORS:
            raise ValueError("observer_economy_selectors")
        if len({item.key for item in selectors}) != len(selectors):
            raise ValueError("observer_economy_selector_duplicate")
        object.__setattr__(self, "lanes", lanes)
        object.__setattr__(self, "selectors", selectors)

    def lane(self, family: ObserverEconomyFamily) -> ObserverEconomyLane:
        for lane in self.lanes:
            if lane.family is family:
                return lane
        raise KeyError(family)

    def payload(self) -> dict[str, object]:
        return {
            "window_index": self.window_index,
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "terminal_partial": self.terminal_partial,
            "lanes": [lane.payload() for lane in self.lanes],
            "selectors": [item.payload() for item in self.selectors],
        }


@dataclass(frozen=True, slots=True)
class ObserverEconomyEvidence:
    run_id: str
    boundary_tick: int
    predecessor_commit_hash: str
    source_window_ticks: int = OBSERVER_ECONOMY_WINDOW_TICKS
    sources: tuple[ObserverEconomySourceAnchor, ...] = ()
    windows: tuple[ObserverEconomyWindow, ...] = ()
    schema_version: str = OBSERVER_ECONOMY_EVIDENCE_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != OBSERVER_ECONOMY_EVIDENCE_SCHEMA:
            raise ValueError("observer_economy_evidence_schema")
        require_stable_id("run_id", self.run_id)
        _count("boundary_tick", self.boundary_tick)
        if self.boundary_tick < 1 or self.boundary_tick > (
            OBSERVER_ECONOMY_MAX_WINDOWS * OBSERVER_ECONOMY_WINDOW_TICKS
        ):
            raise ValueError("observer_economy_boundary")
        _digest("predecessor_commit_hash", self.predecessor_commit_hash)
        if self.source_window_ticks != OBSERVER_ECONOMY_WINDOW_TICKS:
            raise ValueError("observer_economy_source_window_ticks")
        sources = tuple(self.sources)
        if len(sources) > len(_FAMILY_ORDER):
            raise ValueError("observer_economy_sources")
        if tuple(sorted(item.source_family.value for item in sources)) != tuple(
            item.source_family.value for item in sources
        ):
            raise ValueError("observer_economy_source_order")
        if len({item.source_family for item in sources}) != len(sources):
            raise ValueError("observer_economy_source_duplicate")
        windows = tuple(self.windows)
        expected = math.ceil(self.boundary_tick / OBSERVER_ECONOMY_WINDOW_TICKS)
        if len(windows) != expected:
            raise ValueError("observer_economy_windows")
        row_ids: set[str] = set()
        for index, window in enumerate(windows):
            start = index * OBSERVER_ECONOMY_WINDOW_TICKS
            end = min(start + OBSERVER_ECONOMY_WINDOW_TICKS, self.boundary_tick)
            if (
                window.window_index != index
                or window.start_tick != start
                or window.end_tick != end
            ):
                raise ValueError("observer_economy_window_sequence")
            for lane in window.lanes:
                for row in lane.rows:
                    if row.row_id in row_ids:
                        raise ValueError("observer_economy_row_duplicate")
                    row_ids.add(row.row_id)
        object.__setattr__(self, "sources", sources)
        object.__setattr__(self, "windows", windows)

    def source(self, family: ObserverEconomyFamily) -> ObserverEconomySourceAnchor | None:
        for item in self.sources:
            if item.source_family is family:
                return item
        return None

    def payload(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "boundary_tick": self.boundary_tick,
            "predecessor_commit_hash": self.predecessor_commit_hash,
            "source_window_ticks": self.source_window_ticks,
            "sources": [item.payload() for item in self.sources],
            "windows": [item.payload() for item in self.windows],
        }

    def canonical_bytes(self) -> bytes:
        return _canonical(self.payload())

    def digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()

    def with_publication_cap(self) -> ObserverEconomyEvidence:
        """Trim oversized lanes/selectors deterministically and mark partial."""

        changed = False
        capped: list[ObserverEconomyWindow] = []
        for window in self.windows:
            lanes: list[ObserverEconomyLane] = []
            for lane in window.lanes:
                rows = lane.rows
                coverage = lane.coverage
                reason = lane.reason
                if len(rows) > OBSERVER_ECONOMY_MAX_ROWS_PER_LANE:
                    rows = rows[:OBSERVER_ECONOMY_MAX_ROWS_PER_LANE]
                    coverage = ObserverEconomyCoverage.PARTIAL
                    reason = ObserverEconomyReason.LIMIT_REACHED
                    changed = True
                kept: list[ObserverEconomyRow] = []
                for row in rows:
                    try:
                        _check_row_bounds(row)
                    except ValueError:
                        coverage = ObserverEconomyCoverage.PARTIAL
                        reason = ObserverEconomyReason.LIMIT_REACHED
                        changed = True
                        continue
                    kept.append(row)
                lanes.append(
                    ObserverEconomyLane(
                        family=lane.family,
                        coverage=coverage,
                        reason=reason,
                        rows=tuple(kept),
                    )
                )
            selectors = window.selectors
            if len(selectors) > OBSERVER_ECONOMY_MAX_SELECTORS:
                selectors = selectors[:OBSERVER_ECONOMY_MAX_SELECTORS]
                changed = True
            capped.append(
                ObserverEconomyWindow(
                    window_index=window.window_index,
                    start_tick=window.start_tick,
                    end_tick=window.end_tick,
                    terminal_partial=window.terminal_partial,
                    lanes=tuple(lanes),
                    selectors=tuple(selectors),
                )
            )
        if not changed:
            return self
        return replace(self, windows=tuple(capped))


@dataclass(frozen=True, slots=True)
class ObserverEconomyRead:
    evidence: ObserverEconomyEvidence
    revision: str

    def __post_init__(self) -> None:
        if type(self.evidence) is not ObserverEconomyEvidence:
            raise TypeError("evidence must be ObserverEconomyEvidence")
        _digest("revision", self.revision)
        if self.revision != self.evidence.digest():
            raise ValueError("observer_economy_revision_mismatch")


@runtime_checkable
class ObserverEconomyEvidenceReadPort(Protocol):
    def read(self, run_id: str) -> ObserverEconomyRead | None: ...


@runtime_checkable
class ObserverEconomyEvidenceWritePort(Protocol):
    def publish(self, evidence: ObserverEconomyEvidence) -> str: ...
