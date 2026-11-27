"""Strict response schemas for read-only civilization-analytics routes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "CivilizationAnalyticsCandidateOut",
    "CivilizationAnalyticsCandidatesOut",
    "CivilizationAnalyticsCoverageOut",
    "CivilizationAnalyticsHistoryOut",
    "CivilizationAnalyticsPanelOut",
    "CivilizationAnalyticsSourceOut",
    "CivilizationAnalyticsSummaryOut",
    "CivilizationAnalyticsTransitionOut",
    "CivilizationAnalyticsTransitionsOut",
    "CivilizationAnalyticsWindowOut",
    "CivilizationAnalyticsWindowsOut",
    "CivilizationAnalyticsWitnessOut",
]

_MODEL = ConfigDict(extra="forbid", frozen=True)


class CivilizationAnalyticsCoverageOut(BaseModel):
    model_config = _MODEL

    lane: str
    status: str
    expected: int = Field(ge=0)
    observed: int = Field(ge=0)
    reason_code: str | None = None


class CivilizationAnalyticsSourceOut(BaseModel):
    model_config = _MODEL

    lane: str
    source_kind: str
    source_version: str
    covered_start: int = Field(ge=0)
    covered_end: int = Field(ge=0)
    status: str
    digest: str | None = None
    reason_code: str | None = None


class CivilizationAnalyticsPanelOut(BaseModel):
    model_config = _MODEL

    region_id: str
    occupant_count: int = Field(ge=0)
    cohort_counts: tuple[tuple[str, int], ...]
    institution_count: int = Field(ge=0)
    institution_owner_denominator: int = Field(ge=0)
    exchange_counts: tuple[tuple[str, int], ...]
    exchange_receipt_denominator: int = Field(ge=0)
    cultural_counts: tuple[tuple[str, int], ...]
    cultural_owner_denominator: int = Field(ge=0)


class CivilizationAnalyticsWindowOut(BaseModel):
    model_config = _MODEL

    window_index: int = Field(ge=0)
    tick_start: int = Field(ge=0)
    tick_end: int = Field(ge=0)
    status: str
    coverage: tuple[CivilizationAnalyticsCoverageOut, ...]


class CivilizationAnalyticsCandidateOut(BaseModel):
    model_config = _MODEL

    civilization_id: str
    window_index: int = Field(ge=0)
    window_start: int = Field(ge=0)
    window_end: int = Field(ge=0)
    annotation: str | None = None
    region_ids: tuple[str, ...]
    panels: tuple[CivilizationAnalyticsPanelOut, ...]
    proof_witness_ids: tuple[str, ...]


class CivilizationAnalyticsTransitionOut(BaseModel):
    model_config = _MODEL

    transition_id: str
    source_id: str
    target_id: str
    source_window_start: int = Field(ge=0)
    target_window_start: int = Field(ge=0)
    labels: tuple[str, ...]
    added_region_ids: tuple[str, ...]
    removed_region_ids: tuple[str, ...]
    shared_owner_count: int = Field(ge=0)
    previous_owner_count: int = Field(ge=0)
    current_owner_count: int = Field(ge=0)
    institution_witness_id: str | None = None
    cultural_witness_id: str | None = None


class CivilizationAnalyticsWitnessOut(BaseModel):
    model_config = _MODEL

    witness_id: str
    lane: str
    carrier_kind: str
    window_start: int = Field(ge=0)
    window_end: int = Field(ge=0)
    region_ids: tuple[str, ...]


class CivilizationAnalyticsSummaryOut(BaseModel):
    model_config = _MODEL

    snapshot_digest: str
    run_id: str
    study_id: str
    policy_version: str
    ticks_committed: int = Field(ge=0)
    region_ids: tuple[str, ...]
    window_count: int = Field(ge=0)
    candidate_count: int = Field(ge=0)
    transition_count: int = Field(ge=0)
    source_manifest: tuple[CivilizationAnalyticsSourceOut, ...]


class CivilizationAnalyticsWindowsOut(BaseModel):
    model_config = _MODEL

    snapshot_digest: str
    run_id: str
    study_id: str
    ticks_committed: int = Field(ge=0)
    through_tick: int | None = None
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    items: tuple[CivilizationAnalyticsWindowOut, ...]
    next_cursor: str | None = None


class CivilizationAnalyticsCandidatesOut(BaseModel):
    model_config = _MODEL

    snapshot_digest: str
    run_id: str
    study_id: str
    as_of_tick: int = Field(ge=0)
    selection_status: str
    window_index: int | None = None
    region_id: str | None = None
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    items: tuple[CivilizationAnalyticsCandidateOut, ...]
    next_cursor: str | None = None


class CivilizationAnalyticsHistoryOut(BaseModel):
    model_config = _MODEL

    snapshot_digest: str
    run_id: str
    civilization_id: str
    through_tick: int | None = None
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    items: tuple[CivilizationAnalyticsCandidateOut, ...]
    next_cursor: str | None = None


class CivilizationAnalyticsTransitionsOut(BaseModel):
    model_config = _MODEL

    snapshot_digest: str
    run_id: str
    civilization_id: str | None = None
    through_tick: int | None = None
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    items: tuple[CivilizationAnalyticsTransitionOut, ...]
    next_cursor: str | None = None
