"""Neutral finalized-boundary evidence for observer comparison capture.

The DTOs are inspect-only. They carry native identifiers, clocks, and bounded
metadata; never owner text, prompts, memories, speech bodies, or raw events.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from simulation.resilience_evidence import (
    OwnerLaneState,
    ResilienceBodyRow,
    ResilienceExchangeRow,
    ResilienceOwnerKeys,
    ResilienceShockReceiptRow,
    ResilienceStockRow,
    project_resilience_batch_events,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "ComparisonBatchEvents",
    "ComparisonBoundaryFrame",
    "ComparisonEdge",
    "ComparisonEvidenceError",
    "ComparisonForecastRow",
    "ComparisonOwnerFrame",
    "comparison_evidence_digest",
    "project_comparison_batch_events",
]

_MAX_EDGES_PER_BATCH: Final[int] = 4_096
_MAX_FORECASTS_PER_FRAME: Final[int] = 4_096
_MAX_OWNER_ROWS_PER_FRAME: Final[int] = 4_096

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.observer_comparison_evidence"
)


class ComparisonEvidenceError(ValueError):
    """Fail-closed evidence error with a stable reason code."""

    def __init__(self, reason_code: str) -> None:
        code = require_stable_id("reason_code", reason_code)
        self.reason_code = code
        super().__init__(code)


def _count(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except ValueError as exc:
        raise ComparisonEvidenceError(
            "observer_comparison_evidence_invalid_integer"
        ) from exc


def _token(name: str, value: object) -> str:
    try:
        return require_stable_id(name, value)
    except ValueError as exc:
        raise ComparisonEvidenceError(
            "observer_comparison_evidence_invalid_token"
        ) from exc


@dataclass(frozen=True, slots=True)
class ComparisonForecastRow:
    """One owner forecast issuance and whether its outcome was observed."""

    owner_id: str
    case_id: str
    issued_tick: int
    target_tick: int
    observed: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "owner_id", _token("owner_id", self.owner_id))
        object.__setattr__(self, "case_id", _token("case_id", self.case_id))
        object.__setattr__(self, "issued_tick", _count("issued_tick", self.issued_tick))
        object.__setattr__(self, "target_tick", _count("target_tick", self.target_tick))
        if type(self.observed) is not bool:
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        if self.target_tick <= self.issued_tick:
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_clock")


@dataclass(frozen=True, slots=True)
class ComparisonOwnerFrame:
    """Owner-scoped inventories sampled at a comparison boundary."""

    owners: tuple[ResilienceOwnerKeys, ...]
    cultural_traits: tuple[tuple[str, str], ...]
    cultural_observed_owner_ids: tuple[str, ...]
    culture_channel: OwnerLaneState
    forecasts: tuple[ComparisonForecastRow, ...]
    science_observed_owner_ids: tuple[str, ...]
    science_channel: OwnerLaneState

    def __post_init__(self) -> None:
        owners = tuple(self.owners)
        if len(owners) > _MAX_OWNER_ROWS_PER_FRAME:
            raise ComparisonEvidenceError("observer_comparison_evidence_size_limit")
        for owner in owners:
            if type(owner) is not ResilienceOwnerKeys:
                raise ComparisonEvidenceError(
                    "observer_comparison_evidence_invalid_input"
                )
        traits = tuple(
            (_token("owner_id", owner), _token("trait_key", key))
            for owner, key in self.cultural_traits
        )
        observed = tuple(
            sorted(
                {_token("owner_id", item) for item in self.cultural_observed_owner_ids}
            )
        )
        if len(traits) > _MAX_OWNER_ROWS_PER_FRAME:
            raise ComparisonEvidenceError("observer_comparison_evidence_size_limit")
        if not isinstance(self.culture_channel, OwnerLaneState):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        forecasts = tuple(self.forecasts)
        if len(forecasts) > _MAX_FORECASTS_PER_FRAME:
            raise ComparisonEvidenceError("observer_comparison_evidence_size_limit")
        for row in forecasts:
            if type(row) is not ComparisonForecastRow:
                raise ComparisonEvidenceError(
                    "observer_comparison_evidence_invalid_input"
                )
        science_observed = tuple(
            sorted(
                {_token("owner_id", item) for item in self.science_observed_owner_ids}
            )
        )
        if not isinstance(self.science_channel, OwnerLaneState):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        object.__setattr__(self, "owners", owners)
        object.__setattr__(self, "cultural_traits", tuple(sorted(traits)))
        object.__setattr__(self, "cultural_observed_owner_ids", observed)
        object.__setattr__(
            self,
            "forecasts",
            tuple(sorted(forecasts, key=lambda item: (item.issued_tick, item.case_id))),
        )
        object.__setattr__(self, "science_observed_owner_ids", science_observed)


@dataclass(frozen=True, slots=True)
class ComparisonBoundaryFrame:
    """Sanitized physical and owner witness at one finalized boundary."""

    boundary_tick: int
    revision: int
    body_projection_hash: str | None
    history_length: int
    ecology_channel: OwnerLaneState
    bodies: tuple[ResilienceBodyRow, ...]
    stocks: tuple[ResilienceStockRow, ...]
    owner: ComparisonOwnerFrame | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "boundary_tick", _count("boundary_tick", self.boundary_tick)
        )
        object.__setattr__(self, "revision", _count("revision", self.revision))
        object.__setattr__(
            self, "history_length", _count("history_length", self.history_length)
        )
        if self.body_projection_hash is not None:
            object.__setattr__(
                self,
                "body_projection_hash",
                _token("body_projection_hash", self.body_projection_hash),
            )
        if not isinstance(self.ecology_channel, OwnerLaneState):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        bodies = tuple(self.bodies)
        stocks = tuple(self.stocks)
        if not all(type(row) is ResilienceBodyRow for row in bodies):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        if not all(type(row) is ResilienceStockRow for row in stocks):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        if self.owner is not None and type(self.owner) is not ComparisonOwnerFrame:
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        object.__setattr__(self, "bodies", bodies)
        object.__setattr__(self, "stocks", stocks)


@dataclass(frozen=True, slots=True)
class ComparisonEdge:
    """One undirected pairwise evidence edge in a closed lane."""

    lane: str
    source: str
    target: str
    tick: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "lane", _token("lane", self.lane))
        object.__setattr__(self, "source", _token("source", self.source))
        object.__setattr__(self, "target", _token("target", self.target))
        object.__setattr__(self, "tick", _count("tick", self.tick))
        if self.source == self.target:
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")


@dataclass(frozen=True, slots=True)
class ComparisonBatchEvents:
    """Typed committed event projection for one tick."""

    tick: int
    resulting_revision: int
    edges: tuple[ComparisonEdge, ...]
    exchanges: tuple[ResilienceExchangeRow, ...]
    shocks: tuple[ResilienceShockReceiptRow, ...]
    event_count: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "tick", _count("tick", self.tick))
        object.__setattr__(
            self,
            "resulting_revision",
            _count("resulting_revision", self.resulting_revision),
        )
        object.__setattr__(self, "event_count", _count("event_count", self.event_count))
        edges = tuple(self.edges)
        if len(edges) > _MAX_EDGES_PER_BATCH:
            raise ComparisonEvidenceError("observer_comparison_evidence_size_limit")
        if not all(type(edge) is ComparisonEdge for edge in edges):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        object.__setattr__(self, "edges", tuple(_sorted_edges(edges)))
        if not all(type(row) is ResilienceExchangeRow for row in self.exchanges):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        if not all(type(row) is ResilienceShockReceiptRow for row in self.shocks):
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        object.__setattr__(
            self,
            "exchanges",
            tuple(sorted(self.exchanges, key=lambda item: (item.tick, item.sequence))),
        )
        object.__setattr__(
            self,
            "shocks",
            tuple(sorted(self.shocks, key=lambda item: (item.tick, item.sequence))),
        )


def _sorted_edges(edges: Sequence[ComparisonEdge]) -> tuple[ComparisonEdge, ...]:
    unique: dict[tuple[str, str, str, int], ComparisonEdge] = {}
    for edge in edges:
        key = (edge.lane, edge.source, edge.target, edge.tick)
        unique.setdefault(key, edge)
    return tuple(unique[key] for key in sorted(unique))


def _edge(
    lane: str,
    source: object,
    target: object,
    tick: int,
) -> ComparisonEdge | None:
    if (
        not isinstance(source, str)
        or not source
        or not isinstance(target, str)
        or not target
    ):
        return None
    if source == target:
        return None
    try:
        return ComparisonEdge(
            lane=lane,
            source=source,
            target=target,
            tick=tick,
        )
    except ValueError:
        return None


def project_comparison_batch_events(
    events: Sequence[object],
    *,
    tick: int,
    resulting_revision: int,
) -> ComparisonBatchEvents:
    """Project allowlisted committed events from one tick batch."""
    require_exact_nonneg_int("tick", tick)
    require_exact_nonneg_int("resulting_revision", resulting_revision)
    resilience = project_resilience_batch_events(
        events, tick=tick, resulting_revision=resulting_revision
    )
    edges: list[ComparisonEdge] = []
    journeys: dict[str, list[str]] = {}
    for event in events:
        if getattr(event, "tick", None) != tick:
            raise ComparisonEvidenceError("observer_comparison_evidence_invalid_input")
        details = getattr(event, "details", None)
        kind = getattr(details, "kind", None)
        actor = getattr(getattr(event, "actor_id", None), "value", None)
        if not isinstance(kind, str):
            continue
        if kind in {"talk", "ask", "tell"}:
            edge = _edge(
                "communication",
                actor,
                getattr(getattr(details, "recipient_id", None), "value", None),
                tick,
            )
            if edge is not None:
                edges.append(edge)
        elif kind in {"help", "feed", "transport", "attack"}:
            edge = _edge(
                "interaction",
                actor,
                getattr(getattr(details, "target_id", None), "value", None),
                tick,
            )
            if edge is not None:
                edges.append(edge)
        elif kind == "give":
            edge = _edge(
                "exchange",
                actor,
                getattr(getattr(details, "recipient_id", None), "value", None),
                tick,
            )
            if edge is not None:
                edges.append(edge)
        elif kind == "journey_arrived":
            participants = getattr(details, "participant_body_ids", ()) or ()
            for participant in participants:
                person = getattr(participant, "value", None)
                if isinstance(person, str) and person:
                    journey_raw = getattr(details, "journey_id", f"journey@{tick}")
                    journey_id = getattr(journey_raw, "value", journey_raw)
                    journeys.setdefault(
                        _token("journey_id", journey_id),
                        [],
                    ).append(person)
    for persons in journeys.values():
        ordered = sorted(set(persons))
        for index, source in enumerate(ordered):
            for target in ordered[index + 1 :]:
                edge = _edge("migration", source, target, tick)
                if edge is not None:
                    edges.append(edge)
    _LOG.debug(
        "comparison_batch_projected tick=%s events=%s edges=%s exchanges=%s shocks=%s",
        tick,
        len(events),
        len(edges),
        len(resilience.exchanges),
        len(resilience.shock_receipts),
    )
    return ComparisonBatchEvents(
        tick=tick,
        resulting_revision=resilience.resulting_revision,
        edges=tuple(edges),
        exchanges=resilience.exchanges,
        shocks=resilience.shock_receipts,
        event_count=resilience.event_count,
    )


def comparison_evidence_digest(value: object) -> str:
    """SHA-256 over bounded canonical JSON for source descriptors."""
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
