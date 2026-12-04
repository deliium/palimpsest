"""Strict wire schemas for ``observer-institutions-v1``."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator

from api.schemas import StrictModel

__all__ = [
    "InstitutionOccurrenceTargetOut",
    "ObserverInstitutionOccurrenceOut",
    "ObserverInstitutionRowOut",
    "ObserverInstitutionsEnvelopeOut",
]

_REVISION_RE = re.compile(r"^[a-f0-9]{64}$")
_ROW_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_FAMILIES = frozenset(
    {
        "boundaries",
        "organizations",
        "membership",
        "roles",
        "resources",
        "procedures",
        "decisions",
        "lineage",
        "disputes_rules",
        "agreements",
        "timeline",
    }
)
_AVAILABILITY = frozenset({"complete", "partial", "unavailable"})
_REASONS = frozenset(
    {
        None,
        "not_captured",
        "unlinked",
        "ambiguous",
        "truncated",
        "legacy_version",
        "boundary_mismatch",
        "no_visible_occurrence",
    }
)
_EVIDENCE_CLASSES = frozenset(
    {"objective_receipt", "owner_claim", "analytical"}
)
_KINDS = frozenset(
    {
        "candidate",
        "membership",
        "role",
        "resource",
        "procedure",
        "decision",
        "lineage",
        "dispute_rule",
        "agreement",
        "boundary",
    }
)


def _check_row_id(value: str) -> str:
    if _ROW_ID_RE.fullmatch(value) is None:
        raise ValueError("invalid_institution_row_id")
    return value


class ObserverInstitutionRowOut(StrictModel):
    id: str = Field(min_length=1, max_length=128)
    organization_id: str = Field(min_length=1, max_length=128)
    kind: Literal[
        "candidate",
        "membership",
        "role",
        "resource",
        "procedure",
        "decision",
        "lineage",
        "dispute_rule",
        "agreement",
        "boundary",
    ]
    evidence_class: Literal["objective_receipt", "owner_claim", "analytical"]
    source: str = Field(min_length=1, max_length=64)
    first_tick: int = Field(ge=0)
    last_tick: int = Field(ge=0)
    recorded_boundary: int = Field(ge=0)
    data: dict[str, object]
    display_tick: int | None = Field(default=None, ge=0)
    family: str | None = Field(default=None, max_length=64)

    @field_validator("id", "organization_id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        return _check_row_id(value)


class InstitutionOccurrenceTargetOut(StrictModel):
    tick: int = Field(ge=0)
    sequence: int = Field(ge=0)
    event_type: str = Field(min_length=1, max_length=128)
    after_boundary: int = Field(ge=0)


class ObserverInstitutionsEnvelopeOut(StrictModel):
    schema_version: Literal["observer-institutions-page-v1"] = (
        "observer-institutions-page-v1"
    )
    run_id: str = Field(min_length=1, max_length=128)
    family: str = Field(min_length=1, max_length=64)
    organization_id: str | None = Field(default=None, max_length=128)
    boundary: int = Field(ge=0)
    lane: str | None = Field(default=None, max_length=64)
    revision: str | None = Field(default=None, max_length=64)
    availability: Literal["complete", "partial", "unavailable"]
    reason_code: str | None = Field(default=None, max_length=64)
    rows: tuple[ObserverInstitutionRowOut, ...] = ()
    next_cursor: str | None = Field(default=None, max_length=4096)

    @field_validator("family")
    @classmethod
    def _validate_family(cls, value: str) -> str:
        if value not in _FAMILIES:
            raise ValueError("invalid_institution_family")
        return value

    @field_validator("revision")
    @classmethod
    def _validate_revision(cls, value: str | None) -> str | None:
        if value is not None and _REVISION_RE.fullmatch(value) is None:
            raise ValueError("invalid_institution_revision")
        return value

    @field_validator("reason_code")
    @classmethod
    def _validate_reason(cls, value: str | None) -> str | None:
        if value not in _REASONS:
            raise ValueError("invalid_institution_reason")
        return value

    @field_validator("rows")
    @classmethod
    def _validate_rows(
        cls, value: tuple[ObserverInstitutionRowOut, ...]
    ) -> tuple[ObserverInstitutionRowOut, ...]:
        if len(value) > 25:
            raise ValueError("institution_page_overflow")
        if len({row.id for row in value}) != len(value):
            raise ValueError("institution_duplicate_row")
        for row in value:
            if row.kind not in _KINDS:
                raise ValueError("invalid_institution_kind")
            if row.evidence_class not in _EVIDENCE_CLASSES:
                raise ValueError("invalid_institution_evidence_class")
            if row.last_tick < row.first_tick:
                raise ValueError("invalid_institution_span")
            if row.last_tick > row.recorded_boundary:
                raise ValueError("institution_future_evidence")
        return value


class ObserverInstitutionOccurrenceOut(StrictModel):
    schema_version: Literal["observer-institutions-occurrence-v1"] = (
        "observer-institutions-occurrence-v1"
    )
    run_id: str = Field(min_length=1, max_length=128)
    organization_id: str = Field(min_length=1, max_length=128)
    row_id: str = Field(min_length=1, max_length=128)
    boundary: int = Field(ge=0)
    revision: str = Field(min_length=64, max_length=64)
    availability: Literal["available", "unavailable"]
    reason_code: str | None = Field(default=None, max_length=64)
    target: InstitutionOccurrenceTargetOut | None = None

    @field_validator("revision")
    @classmethod
    def _validate_revision(cls, value: str) -> str:
        if _REVISION_RE.fullmatch(value) is None:
            raise ValueError("invalid_institution_revision")
        return value

    @field_validator("reason_code")
    @classmethod
    def _validate_reason(cls, value: str | None) -> str | None:
        if value not in _REASONS:
            raise ValueError("invalid_institution_reason")
        return value
