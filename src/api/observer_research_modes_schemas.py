"""Strict wire schemas for ``observer-research-modes-v1``.

Every family accepts only its own row variants.  Rows are explicit projections:
no raw source document, event payload or owner ledger is serialized.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from api.schemas import StrictModel
from simulation.observer_research_modes import (
    MAX_RESEARCH_PAGE_BYTES,
    MAX_RESEARCH_ROWS,
    EcologyChangeRow,
    EcologyDisasterRow,
    EpidemicInfectionRow,
    EpidemicSpreadRow,
    EpidemicSymptomRow,
    ObserverResearchFamily,
    ScienceDiffusionRow,
    ScienceHypothesisRow,
    ScienceModelRow,
    ScienceTheoryRow,
)

__all__ = [
    "EcologyChangeRowOut",
    "EcologyDisasterRowOut",
    "EpidemicInfectionRowOut",
    "EpidemicSpreadRowOut",
    "EpidemicSymptomRowOut",
    "ObserverResearchEnvelopeOut",
    "ObserverResearchModeRowOut",
    "ScienceDiffusionRowOut",
    "ScienceHypothesisRowOut",
    "ScienceModelRowOut",
    "ScienceTheoryRowOut",
    "project_research_row",
    "validate_observer_research_response",
]

_REVISION_RE = re.compile(r"^[a-f0-9]{64}$")
_TOKEN_RE = re.compile(r"^[\x21-\x7e]{1,256}$")
_AVAILABILITY = frozenset(
    {"available", "partial", "disabled", "not_captured", "boundary_unavailable"}
)
_EVIDENCE = frozenset(
    {"objective", "subjective_evidence", "analytical", "restricted_objective"}
)


def _token(value: str) -> str:
    if _TOKEN_RE.fullmatch(value) is None:
        raise ValueError("invalid_research_token")
    return value


class _RowOut(StrictModel):
    row_id: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def _row_id(self) -> Self:
        _token(self.row_id)
        return self


class ScienceHypothesisRowOut(_RowOut):
    row_kind: Literal["science_hypothesis"] = "science_hypothesis"
    hypothesis_token: str = Field(min_length=1, max_length=256)
    status: str = Field(min_length=1, max_length=64)
    window_index: int = Field(ge=0)
    declared_location_id: str | None = Field(default=None, max_length=128)
    coverage: str = Field(min_length=1, max_length=32)


class ScienceModelRowOut(_RowOut):
    row_kind: Literal["science_model"] = "science_model"
    owner_token: str = Field(min_length=1, max_length=256)
    model_token: str = Field(min_length=1, max_length=256)
    lifecycle: str = Field(min_length=1, max_length=64)


class ScienceDiffusionRowOut(_RowOut):
    row_kind: Literal["science_diffusion"] = "science_diffusion"
    source_ref: str = Field(min_length=1, max_length=256)
    target_ref: str = Field(min_length=1, max_length=256)
    stage: str = Field(min_length=1, max_length=64)
    transformation: str = Field(min_length=1, max_length=64)
    confirmation_boundary: int = Field(ge=0)
    coverage: str = Field(min_length=1, max_length=32)


class ScienceTheoryRowOut(_RowOut):
    row_kind: Literal["science_theory"] = "science_theory"
    theory_ref: str = Field(min_length=1, max_length=256)
    support_type: str = Field(min_length=1, max_length=64)
    stance: str | None = Field(default=None, max_length=64)
    supporter_ref: str | None = Field(default=None, max_length=256)
    window_start: int = Field(ge=0)
    window_end: int = Field(ge=0)
    coverage: str = Field(min_length=1, max_length=32)


class EpidemicInfectionRowOut(_RowOut):
    row_kind: Literal["epidemic_infection"] = "epidemic_infection"
    body_id: str = Field(min_length=1, max_length=256)
    phase: Literal["latent", "active", "immune"]
    location_id: str | None = Field(default=None, max_length=128)


class EpidemicSymptomRowOut(_RowOut):
    row_kind: Literal["epidemic_symptom"] = "epidemic_symptom"
    body_id: str = Field(min_length=1, max_length=256)
    transition: Literal["onset", "end", "state_removed"]
    receipt_tick: int = Field(ge=0)
    location_id: str | None = Field(default=None, max_length=128)


class EpidemicSpreadRowOut(_RowOut):
    row_kind: Literal["epidemic_spread"] = "epidemic_spread"
    receipt_tick: int = Field(ge=0)
    new_latent_count: int = Field(ge=0)
    activation_count: int = Field(ge=0)
    immunity_count: int = Field(ge=0)


class EcologyChangeRowOut(_RowOut):
    row_kind: Literal["ecology_change"] = "ecology_change"
    receipt_tick: int = Field(ge=0)
    resource_id: str = Field(min_length=1, max_length=128)
    location_id: str | None = Field(default=None, max_length=128)
    change_kind: Literal["depleted", "recovered", "capacity_damage", "pressure"]
    resulting_quantity: float | None = Field(default=None, allow_inf_nan=False)
    before_damage_tenths: int | None = Field(default=None, ge=0, le=10_000)
    after_damage_tenths: int | None = Field(default=None, ge=0, le=10_000)
    start_tenths: int | None = Field(default=None, ge=0, le=10_000)
    post_action_tenths: int | None = Field(default=None, ge=0, le=10_000)
    regenerated_tenths: int | None = Field(default=None, ge=0, le=10_000)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.change_kind in {"depleted", "recovered"}:
            if self.resulting_quantity is None:
                raise ValueError("resulting_quantity_missing")
            if any(
                value is not None
                for value in (
                    self.before_damage_tenths,
                    self.after_damage_tenths,
                    self.start_tenths,
                    self.post_action_tenths,
                    self.regenerated_tenths,
                )
            ):
                raise ValueError("unexpected_ecology_fields")
        elif self.change_kind == "capacity_damage":
            if (
                self.before_damage_tenths is None
                or self.after_damage_tenths is None
                or self.resulting_quantity is not None
                or any(
                    value is not None
                    for value in (
                        self.start_tenths,
                        self.post_action_tenths,
                        self.regenerated_tenths,
                    )
                )
            ):
                raise ValueError("invalid_ecology_damage_shape")
        else:
            if (
                self.start_tenths is None
                or self.post_action_tenths is None
                or self.regenerated_tenths is None
                or self.resulting_quantity is not None
                or self.before_damage_tenths is not None
                or self.after_damage_tenths is not None
            ):
                raise ValueError("invalid_ecology_pressure_shape")
        return self


class EcologyDisasterRowOut(_RowOut):
    row_kind: Literal["ecology_disaster"] = "ecology_disaster"
    receipt_tick: int = Field(ge=0)
    disaster_kind: Literal[
        "flood_like",
        "fire",
        "drought",
        "resource_collapse",
        "infrastructure_destruction",
    ]
    outcome: Literal[
        "applied",
        "no_effect",
        "weather_ineligible",
        "no_live_asset",
        "asset_ambiguous",
    ]
    target_kind: Literal["resource", "infrastructure", "location"]
    location_id: str | None = Field(default=None, max_length=128)
    resource_id: str | None = Field(default=None, max_length=128)
    infrastructure_kind: str | None = Field(default=None, max_length=64)
    asset_id: str | None = Field(default=None, max_length=128)
    quantity_before_tenths: int | None = Field(default=None, ge=0, le=10_000)
    quantity_after_tenths: int | None = Field(default=None, ge=0, le=10_000)
    damage_before_tenths: int | None = Field(default=None, ge=0, le=10_000)
    damage_after_tenths: int | None = Field(default=None, ge=0, le=10_000)

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if self.target_kind == "resource" and self.resource_id is None:
            raise ValueError("resource_id_missing")
        if self.target_kind == "infrastructure" and (
            self.infrastructure_kind is None or self.location_id is None
        ):
            raise ValueError("infrastructure_target_incomplete")
        if self.outcome != "applied":
            if any(
                value is not None
                for value in (
                    self.quantity_before_tenths,
                    self.quantity_after_tenths,
                    self.damage_before_tenths,
                    self.damage_after_tenths,
                    self.asset_id,
                )
            ):
                raise ValueError("unexpected_disaster_effect")
        elif self.target_kind == "resource":
            if (
                self.quantity_before_tenths is None
                or self.quantity_after_tenths is None
                or self.damage_before_tenths is None
                or self.damage_after_tenths is None
            ):
                raise ValueError("stock_effect_missing")
        elif self.target_kind == "infrastructure" and self.asset_id is None:
            raise ValueError("asset_id_missing")
        return self


ObserverResearchModeRowOut = Annotated[
    ScienceHypothesisRowOut
    | ScienceModelRowOut
    | ScienceDiffusionRowOut
    | ScienceTheoryRowOut
    | EpidemicInfectionRowOut
    | EpidemicSymptomRowOut
    | EpidemicSpreadRowOut
    | EcologyChangeRowOut
    | EcologyDisasterRowOut,
    Field(discriminator="row_kind"),
]

_ROW_KINDS: dict[ObserverResearchFamily, frozenset[str]] = {
    ObserverResearchFamily.SCIENCE_HYPOTHESES: frozenset({"science_hypothesis"}),
    ObserverResearchFamily.SCIENCE_MODELS: frozenset({"science_model"}),
    ObserverResearchFamily.SCIENCE_DIFFUSION: frozenset({"science_diffusion"}),
    ObserverResearchFamily.SCIENCE_THEORIES: frozenset({"science_theory"}),
    ObserverResearchFamily.EPIDEMIC_INFECTIONS: frozenset({"epidemic_infection"}),
    ObserverResearchFamily.EPIDEMIC_SYMPTOMS: frozenset({"epidemic_symptom"}),
    ObserverResearchFamily.EPIDEMIC_SPREAD: frozenset({"epidemic_spread"}),
    ObserverResearchFamily.ECOLOGY_CHANGES: frozenset({"ecology_change"}),
    ObserverResearchFamily.ECOLOGY_DISASTERS: frozenset({"ecology_disaster"}),
}


class ObserverResearchEnvelopeOut(StrictModel):
    schema_version: Literal["observer-research-mode-v1"] = (
        "observer-research-mode-v1"
    )
    family: str = Field(min_length=1, max_length=64)
    run_id: str = Field(min_length=1, max_length=128)
    boundary: int = Field(ge=0)
    window_start: int | None = Field(default=None, ge=0)
    evidence_class: Literal[
        "objective",
        "subjective_evidence",
        "analytical",
        "restricted_objective",
    ]
    availability: Literal[
        "available",
        "partial",
        "disabled",
        "not_captured",
        "boundary_unavailable",
    ]
    reason: str | None = Field(default=None, max_length=64)
    revision: str | None = Field(default=None, max_length=64)
    publication_id: str | None = Field(default=None, max_length=256)
    rows: tuple[ObserverResearchModeRowOut, ...] = ()
    next_after_key: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def _envelope(self) -> Self:
        if self.availability not in _AVAILABILITY:
            raise ValueError("invalid_research_availability")
        if self.evidence_class not in _EVIDENCE:
            raise ValueError("invalid_research_evidence_class")
        try:
            family = ObserverResearchFamily(self.family)
        except ValueError as exc:
            raise ValueError("invalid_research_family") from exc
        if len(self.rows) > MAX_RESEARCH_ROWS:
            raise ValueError("research_row_limit")
        allowed = _ROW_KINDS[family]
        if any(row.row_kind not in allowed for row in self.rows):
            raise ValueError("research_row_family_mismatch")
        keys = [row.row_id for row in self.rows]
        if len(set(keys)) != len(keys):
            raise ValueError("research_duplicate_row")
        if self.availability in {
            "disabled",
            "not_captured",
            "boundary_unavailable",
        }:
            if self.rows or self.revision is not None:
                raise ValueError("unavailable_research_has_rows")
            if self.next_after_key is not None or self.publication_id is not None:
                raise ValueError("unavailable_research_has_continuation")
            if self.reason is None:
                raise ValueError("unavailable_research_requires_reason")
        else:
            if self.revision is None or _REVISION_RE.fullmatch(self.revision) is None:
                raise ValueError("available_research_requires_revision")
            if self.availability == "partial" and self.reason is None:
                raise ValueError("partial_research_requires_reason")
            if self.next_after_key is not None:
                if not self.rows or self.next_after_key != self.rows[-1].row_id:
                    raise ValueError("research_continuation_requires_last_key")
        if self.window_start is not None and self.window_start > self.boundary:
            raise ValueError("research_window_inverted")
        return self


def project_research_row(row: object) -> ObserverResearchModeRowOut:
    """Map one detached contract row onto its closed wire variant."""

    from dataclasses import asdict

    mapping: dict[type[object], type[StrictModel]] = {
        ScienceHypothesisRow: ScienceHypothesisRowOut,
        ScienceModelRow: ScienceModelRowOut,
        ScienceDiffusionRow: ScienceDiffusionRowOut,
        ScienceTheoryRow: ScienceTheoryRowOut,
        EpidemicInfectionRow: EpidemicInfectionRowOut,
        EpidemicSymptomRow: EpidemicSymptomRowOut,
        EpidemicSpreadRow: EpidemicSpreadRowOut,
        EcologyChangeRow: EcologyChangeRowOut,
        EcologyDisasterRow: EcologyDisasterRowOut,
    }
    target = mapping.get(type(row))
    if target is None:
        raise ValueError("observer_research_row_unknown")
    return target.model_validate(asdict(row))  # type: ignore[call-overload,return-value]


_RESPONSE_ADAPTER: TypeAdapter[ObserverResearchEnvelopeOut] = TypeAdapter(
    ObserverResearchEnvelopeOut
)


def validate_observer_research_response(
    value: object,
) -> ObserverResearchEnvelopeOut:
    """Validate the closed response and the encoded page bound."""

    response = _RESPONSE_ADAPTER.validate_python(value)
    if len(response.model_dump_json().encode("utf-8")) > MAX_RESEARCH_PAGE_BYTES:
        raise ValueError("research_response_too_large")
    return response
