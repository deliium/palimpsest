"""Strict wire schemas for ``observer-economy-v1``."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator

from api.schemas import StrictModel

__all__ = [
    "OBSERVER_ECONOMY_PROTOCOL",
    "ObserverEconomyCatalogEntryOut",
    "ObserverEconomyEnvelopeOut",
]

OBSERVER_ECONOMY_PROTOCOL = "observer-economy-v1"

_REVISION_RE = re.compile(r"^[a-f0-9]{64}$")


class ObserverEconomyCatalogEntryOut(StrictModel):
    selector_key: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)


class ObserverEconomyEnvelopeOut(StrictModel):
    protocol: Literal["observer-economy-v1"] = "observer-economy-v1"
    run_id: str
    family: str
    authority: str
    coverage: str
    reason: str
    tick: int
    publication_cutoff: int
    window_index: int | None = None
    selector: str | None = None
    window_start: int | None = None
    window_end: int | None = None
    terminal_partial: bool | None = None
    publication_boundary: int | None = None
    revision: str | None = None
    rows: list[dict[str, object]] = Field(default_factory=list)
    selectors: list[ObserverEconomyCatalogEntryOut] = Field(default_factory=list)
    next_cursor: str | None = None

    @field_validator("revision")
    @classmethod
    def _revision(cls, value: str | None) -> str | None:
        if value is not None and _REVISION_RE.fullmatch(value) is None:
            raise ValueError("observer_economy_revision_invalid")
        return value
