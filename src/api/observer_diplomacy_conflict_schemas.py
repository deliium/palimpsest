"""Strict wire schemas for ``observer-diplomacy-conflict-v1``.

Rows are explicit projections. No speech payload, private source document or
owner field bag is accepted or echoed. Nullable event coordinates are only
present for events the ordinary observer projection can display.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from api.schemas import StrictModel
from observer.diplomacy_conflict import (
    MAX_OBSERVER_DIPLOMACY_CONFLICT_KEYS,
    MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS,
    MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS,
)

__all__ = [
    "ObserverDiplomacyConflictAnchorOut",
    "ObserverDiplomacyConflictCoverageOut",
    "ObserverDiplomacyConflictEnvelopeOut",
    "ObserverDiplomacyConflictEventOut",
    "ObserverDiplomacyConflictLineageLinkOut",
    "ObserverDiplomacyConflictLineageOut",
    "ObserverDiplomacyConflictLineageResponseOut",
    "ObserverDiplomacyConflictRowOut",
    "validate_observer_diplomacy_conflict_response",
]

_REVISION_RE = re.compile(r"^[a-f0-9]{64}$")
_KEY_RE = re.compile(r"^[\x21-\x7e]{1,128}$")
_COVERAGE_STATUSES = frozenset(
    {
        "available",
        "partial",
        "empty",
        "disabled",
        "not_captured",
        "outside_coverage",
        "unavailable",
    }
)
_COVERAGE_REASONS = frozenset(
    {
        "feature_disabled",
        "source_unconfigured",
        "source_missing",
        "boundary_not_retained",
        "unprovable_as_of",
        "event_unavailable",
        "read_budget",
        "cursor_key_missing",
        "overloaded",
    }
)
_ANCHOR_TYPES = frozenset(
    {"location_id", "border_location_token", "migration_location_token", "route_edge"}
)
_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_STATUS_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _check_key(value: str) -> str:
    if _KEY_RE.fullmatch(value) is None:
        raise ValueError("invalid_diplomacy_conflict_key")
    return value


class ObserverDiplomacyConflictAnchorOut(StrictModel):
    anchor_type: Literal[
        "location_id", "border_location_token", "migration_location_token", "route_edge"
    ]
    location_id: str | None = Field(default=None, max_length=128)
    token: str | None = Field(default=None, max_length=2048)
    route_key: str | None = Field(default=None, max_length=128)
    origin_id: str | None = Field(default=None, max_length=128)
    destination_id: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def validate_anchor(self) -> Self:
        if self.anchor_type == "location_id":
            if not self.location_id or self.route_key is not None:
                raise ValueError("location_anchor_incomplete")
            if self.origin_id is not None or self.destination_id is not None:
                raise ValueError("location_anchor_has_route")
        elif self.anchor_type == "route_edge":
            if (
                not self.route_key
                or not self.origin_id
                or not self.destination_id
                or self.location_id is not None
                or self.token is not None
            ):
                raise ValueError("route_anchor_incomplete")
        elif not self.token or self.location_id is not None:
            raise ValueError("token_anchor_incomplete")
        return self


class ObserverDiplomacyConflictRowOut(StrictModel):
    row_id: str = Field(min_length=1, max_length=MAX_OBSERVER_DIPLOMACY_CONFLICT_KEYS)
    kind: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=1, max_length=64)
    start_tick: int | None = Field(default=None, ge=0)
    end_tick: int | None = Field(default=None, ge=0)
    attribution: tuple[str, ...] = Field(default=(), max_length=8)
    anchors: tuple[ObserverDiplomacyConflictAnchorOut, ...] = Field(
        default=(), max_length=8
    )
    truncated: bool = False

    @field_validator("row_id")
    @classmethod
    def validate_row_id(cls, value: str) -> str:
        return _check_key(value)

    @field_validator("kind", "status")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if _KIND_RE.fullmatch(value) is None:
            raise ValueError("invalid_diplomacy_conflict_code")
        return value

    @field_validator("attribution")
    @classmethod
    def validate_attribution(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("duplicate_attribution")
        for item in value:
            _check_key(item)
        return value

    @model_validator(mode="after")
    def validate_ticks(self) -> Self:
        if self.end_tick is not None and self.start_tick is None:
            raise ValueError("end_tick_requires_start")
        if (
            self.start_tick is not None
            and self.end_tick is not None
            and self.end_tick < self.start_tick
        ):
            raise ValueError("end_tick_before_start")
        return self


class ObserverDiplomacyConflictCoverageOut(StrictModel):
    status: Literal[
        "available",
        "partial",
        "empty",
        "disabled",
        "not_captured",
        "outside_coverage",
        "unavailable",
    ]
    reason: str | None = Field(default=None, max_length=64)
    completeness: Literal["complete", "partial"] | None = None
    publication_boundary: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_coverage(self) -> Self:
        if self.status not in _COVERAGE_STATUSES:
            raise ValueError("invalid_diplomacy_conflict_coverage")
        if self.status in {"available", "partial", "empty"}:
            if self.reason is not None:
                raise ValueError("available_coverage_has_reason")
            if self.completeness is None:
                raise ValueError("available_coverage_incomplete")
            if self.status == "partial" and self.completeness != "partial":
                raise ValueError("partial_coverage_mismatch")
        else:
            if self.reason not in _COVERAGE_REASONS:
                raise ValueError("invalid_diplomacy_conflict_reason")
            if self.completeness is not None:
                raise ValueError("unavailable_coverage_has_completeness")
        return self


class ObserverDiplomacyConflictEnvelopeOut(StrictModel):
    schema_version: Literal["observer-diplomacy-conflict-envelope-v1"] = (
        "observer-diplomacy-conflict-envelope-v1"
    )
    run_id: str = Field(min_length=1, max_length=128)
    family: str = Field(min_length=1, max_length=64)
    authority: Literal["OBJECTIVE", "SUBJECTIVE", "ANALYTICAL"]
    tick: int | None = Field(default=None, ge=0)
    through_sequence: int | None = Field(default=None, ge=0)
    publication_boundary: int | None = Field(default=None, ge=0)
    revision: str | None = Field(default=None, max_length=64)
    coverage: ObserverDiplomacyConflictCoverageOut
    items: tuple[ObserverDiplomacyConflictRowOut, ...] = ()
    next_cursor: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_envelope(self) -> Self:
        if self.through_sequence is not None and self.tick is None:
            raise ValueError("incomplete_event_cursor")
        if len(self.items) > MAX_OBSERVER_DIPLOMACY_CONFLICT_ROWS:
            raise ValueError("diplomacy_conflict_row_limit")
        ids = [row.row_id for row in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate_diplomacy_conflict_row")
        if self.coverage.status in {"available", "partial", "empty"}:
            if self.revision is None or _REVISION_RE.fullmatch(self.revision) is None:
                raise ValueError("available_requires_revision")
            if self.tick is None:
                raise ValueError("available_requires_tick")
        else:
            if self.items:
                raise ValueError("unavailable_has_rows")
            if self.revision is not None:
                raise ValueError("unavailable_has_revision")
            if self.next_cursor is not None:
                raise ValueError("unavailable_has_cursor")
        return self


class ObserverDiplomacyConflictEventOut(StrictModel):
    tick: int = Field(ge=0)
    sequence: int = Field(ge=0)
    event_type: str = Field(min_length=1, max_length=64)
    display_code: str = Field(min_length=1, max_length=64)

    @field_validator("event_type", "display_code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        if _KIND_RE.fullmatch(value) is None:
            raise ValueError("invalid_diplomacy_conflict_event_code")
        return value


class ObserverDiplomacyConflictLineageLinkOut(StrictModel):
    relation: Literal[
        "predecessor_version", "declared", "responded", "reported", "committed_member"
    ]
    from_version_id: str | None = Field(default=None, max_length=128)
    to_version_id: str | None = Field(default=None, max_length=128)
    episode_id: str | None = Field(default=None, max_length=128)
    event: ObserverDiplomacyConflictEventOut | None = None

    @model_validator(mode="after")
    def validate_link(self) -> Self:
        if self.relation == "predecessor_version":
            if not self.from_version_id or not self.to_version_id:
                raise ValueError("predecessor_requires_versions")
            if self.event is not None:
                raise ValueError("predecessor_has_event")
        if self.relation == "committed_member" and not self.episode_id:
            raise ValueError("committed_member_requires_episode")
        return self


class ObserverDiplomacyConflictLineageOut(ObserverDiplomacyConflictEnvelopeOut):
    row_id: str = Field(min_length=1, max_length=MAX_OBSERVER_DIPLOMACY_CONFLICT_KEYS)
    links: tuple[ObserverDiplomacyConflictLineageLinkOut, ...] = ()
    unavailable_link_count: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_lineage(self) -> Self:
        if len(self.links) > MAX_OBSERVER_DIPLOMACY_CONFLICT_LINKS:
            raise ValueError("diplomacy_conflict_link_limit")
        identities = [
            (
                link.relation,
                link.from_version_id or "",
                link.to_version_id or "",
                link.episode_id or "",
                -1 if link.event is None else link.event.tick,
                -1 if link.event is None else link.event.sequence,
            )
            for link in self.links
        ]
        if len(set(identities)) != len(identities):
            raise ValueError("duplicate_diplomacy_conflict_link")
        return self


ObserverDiplomacyConflictLineageResponseOut = ObserverDiplomacyConflictLineageOut

ObserverDiplomacyConflictResponseOut = Annotated[
    ObserverDiplomacyConflictEnvelopeOut | ObserverDiplomacyConflictLineageOut,
    Field(discriminator=None),
]


def validate_observer_diplomacy_conflict_response(value: object) -> object:
    if isinstance(value, ObserverDiplomacyConflictLineageOut):
        return ObserverDiplomacyConflictLineageOut.model_validate(
            value.model_dump(mode="json")
        )
    if not isinstance(value, ObserverDiplomacyConflictEnvelopeOut):
        raise ValueError("invalid_diplomacy_conflict_response")
    return ObserverDiplomacyConflictEnvelopeOut.model_validate(
        value.model_dump(mode="json")
    )
