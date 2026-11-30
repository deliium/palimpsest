"""Strict wire schemas for ``observer-v4-representations-v1``.

Each channel/family pair has its own response variant and its own row type.
Rows are explicit projections: no source document is serialized wholesale and
no field bag is accepted. Legacy observer models are not widened here.
"""

from __future__ import annotations

import re
from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from api.schemas import StrictModel
from observer.v4_representations import (
    MAX_OBSERVER_V4_KEY_CHARS,
    MAX_OBSERVER_V4_ROWS,
    ObserverV4EvidenceBasis,
)

__all__ = [
    "AgreementInstrumentRowOut",
    "AgreementRowOut",
    "AgreementTreatyRowOut",
    "AnalyticalMacroSocietyResponseOut",
    "AnalyticalOrganizationsResponseOut",
    "AnalyticalSupplyNetworksResponseOut",
    "AnalyticalTradeResponseOut",
    "DiseaseResearcherStateRowOut",
    "EcologicalStateRowOut",
    "InfrastructureRowOut",
    "ObjectiveDiseaseResponseOut",
    "ObjectiveEcologicalStateResponseOut",
    "ObjectiveInfrastructureResponseOut",
    "ObjectiveRoutesResponseOut",
    "ObserverV4CoverageOut",
    "ObserverV4CursorOut",
    "ObserverV4ResponseOut",
    "RoutesRowOut",
    "ScientificModelRowOut",
    "SubjectiveAgreementsResponseOut",
    "SubjectiveDisputesResponseOut",
    "SubjectiveRepresentativesResponseOut",
    "SubjectiveScientificModelsResponseOut",
    "validate_observer_v4_response",
]

_REVISION_RE = re.compile(r"^[a-f0-9]{64}$")
_KEY_RE = re.compile(r"^[\x21-\x7e]{1,256}$")
_COVERAGE_STATUSES = frozenset(
    {"available", "disabled", "not_captured", "outside_coverage"}
)
_COVERAGE_REASONS = frozenset(
    {
        "feature_disabled",
        "source_unconfigured",
        "source_missing",
        "boundary_not_retained",
        "unprovable_as_of",
    }
)
_DISABLED_REASONS = frozenset({"feature_disabled", "source_unconfigured"})
_NOT_CAPTURED_REASONS = frozenset({"source_missing"})
_OUTSIDE_REASONS = frozenset({"boundary_not_retained", "unprovable_as_of"})


def _key_field() -> object:
    return Field(min_length=1, max_length=MAX_OBSERVER_V4_KEY_CHARS)


def _check_key(value: str) -> str:
    if _KEY_RE.fullmatch(value) is None:
        raise ValueError("invalid_representation_key")
    return value


class ObserverV4CursorOut(StrictModel):
    tick: int | None = Field(default=None, ge=0)
    through_sequence: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def complete_pair(self) -> Self:
        if self.through_sequence is not None and self.tick is None:
            raise ValueError("incomplete_event_cursor")
        return self


class ObserverV4CoverageOut(StrictModel):
    status: Literal[
        "available", "disabled", "not_captured", "outside_coverage"
    ]
    reason: str | None = Field(default=None, max_length=64)
    basis: Literal["objective_fold", "retained_publication"] | None = None
    completeness: Literal["complete", "partial"] | None = None
    evidence_from_tick: int | None = Field(default=None, ge=0)
    evidence_through_tick: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_coverage(self) -> Self:
        if self.status not in _COVERAGE_STATUSES:
            raise ValueError("invalid_representation_coverage")
        if self.status == "available":
            if self.reason is not None:
                raise ValueError("available_coverage_has_reason")
            if self.basis is None or self.completeness is None:
                raise ValueError("available_coverage_incomplete")
            if (
                self.basis == ObserverV4EvidenceBasis.OBJECTIVE_FOLD.value
                and self.completeness == "complete"
            ):
                if (
                    self.evidence_from_tick is None
                    or self.evidence_through_tick is None
                    or self.evidence_from_tick != self.evidence_through_tick
                ):
                    raise ValueError("boundary_coverage_requires_equal_anchors")
            if (
                self.basis == ObserverV4EvidenceBasis.OBJECTIVE_FOLD.value
                and self.completeness == "partial"
            ):
                if (
                    self.evidence_from_tick is not None
                    or self.evidence_through_tick is not None
                ):
                    raise ValueError("partial_coverage_has_no_full_boundary")
            if self.basis == ObserverV4EvidenceBasis.RETAINED_PUBLICATION.value:
                if (
                    self.evidence_from_tick is None
                    or self.evidence_through_tick is None
                    or self.evidence_from_tick != self.evidence_through_tick
                ):
                    raise ValueError("retained_coverage_requires_boundary_anchor")
            return self
        if self.reason not in _COVERAGE_REASONS:
            raise ValueError("invalid_representation_reason")
        if self.basis is not None or self.completeness is not None:
            raise ValueError("unavailable_coverage_has_basis")
        if (
            self.evidence_from_tick is not None
            or self.evidence_through_tick is not None
        ):
            raise ValueError("unavailable_coverage_has_evidence")
        if self.status == "disabled" and self.reason not in _DISABLED_REASONS:
            raise ValueError("disabled_coverage_reason")
        if (
            self.status == "not_captured"
            and self.reason not in _NOT_CAPTURED_REASONS
        ):
            raise ValueError("not_captured_coverage_reason")
        if (
            self.status == "outside_coverage"
            and self.reason not in _OUTSIDE_REASONS
        ):
            raise ValueError("outside_coverage_reason")
        return self


class _RowOut(StrictModel):
    key: str = Field(min_length=1, max_length=MAX_OBSERVER_V4_KEY_CHARS)

    @model_validator(mode="after")
    def validate_key(self) -> Self:
        _check_key(self.key)
        return self


class InfrastructureRowOut(_RowOut):
    asset_id: str = Field(min_length=1, max_length=128)
    kind: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=1, max_length=64)
    integrity: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    location_id: str = Field(min_length=1, max_length=128)
    endpoint_location_id: str | None = Field(default=None, max_length=128)


class RoutesRowOut(_RowOut):
    origin_id: str = Field(min_length=1, max_length=128)
    destination_id: str = Field(min_length=1, max_length=128)
    status: str = Field(min_length=1, max_length=64)
    seasonal_availability: str = Field(min_length=1, max_length=64)
    blockage_cause: str = Field(min_length=1, max_length=64)
    duration_ticks: int = Field(ge=1)
    capacity: int = Field(ge=0)
    risk: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    infrastructure_quality: float = Field(
        ge=0.0, le=1.0, allow_inf_nan=False
    )


class EcologicalStateRowOut(_RowOut):
    resource_id: str = Field(min_length=1, max_length=128)
    location_id: str = Field(min_length=1, max_length=128)
    minimum_capacity_tenths: int = Field(ge=1, le=10_000)
    damage_tenths: int = Field(ge=0)
    effective_capacity_tenths: int = Field(ge=0)


class DiseaseResearcherStateRowOut(_RowOut):
    latent_count: int = Field(ge=0)
    active_count: int = Field(ge=0)
    immune_count: int = Field(ge=0)
    symptomatic_active_count: int = Field(ge=0)


class RepresentativeRowOut(_RowOut):
    mandate_id: str = Field(min_length=1, max_length=128)
    owner_token: str = Field(min_length=1, max_length=128)
    principal_kind: str = Field(min_length=1, max_length=64)
    principal_token: str | None = Field(default=None, max_length=128)
    representative_token: str = Field(min_length=1, max_length=128)
    scope_kind: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=1, max_length=64)
    recognition_basis: str = Field(min_length=1, max_length=64)


class AgreementInstrumentRowOut(_RowOut):
    record_kind: Literal["instrument"] = "instrument"
    record_id: str = Field(min_length=1, max_length=128)
    owner_token: str = Field(min_length=1, max_length=128)
    party_tokens: tuple[str, ...] = Field(min_length=2, max_length=64)
    instrument_kind: str = Field(min_length=1, max_length=64)
    term_kind: str = Field(min_length=1, max_length=64)


class AgreementTreatyRowOut(_RowOut):
    record_kind: Literal["treaty"] = "treaty"
    record_id: str = Field(min_length=1, max_length=128)
    owner_token: str = Field(min_length=1, max_length=128)
    party_tokens: tuple[str, ...] = Field(min_length=2, max_length=64)
    subject_kind: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=1, max_length=64)
    current_version_id: str = Field(min_length=1, max_length=128)


AgreementRowOut = Annotated[
    AgreementInstrumentRowOut | AgreementTreatyRowOut,
    Field(discriminator="record_kind"),
]


class DisputeRowOut(_RowOut):
    claim_id: str = Field(min_length=1, max_length=128)
    case_ref: str = Field(min_length=1, max_length=128)
    claimant_id: str = Field(min_length=1, max_length=128)
    respondent_id: str = Field(min_length=1, max_length=128)
    role: str = Field(min_length=1, max_length=64)
    claim_kind: str = Field(min_length=1, max_length=64)
    polarity: str = Field(min_length=1, max_length=64)
    evidence_count: int = Field(ge=0)


class ScientificModelRowOut(_RowOut):
    owner_token: str = Field(min_length=1, max_length=128)
    model_token: str = Field(min_length=1, max_length=128)
    hypothesis_token: str = Field(min_length=1, max_length=128)
    target_kind: str = Field(min_length=1, max_length=64)
    horizon_ticks: int = Field(ge=1)
    predictor_variant: str = Field(min_length=1, max_length=64)
    lifecycle: str = Field(min_length=1, max_length=64)


class OrganizationRowOut(_RowOut):
    organization_id: str = Field(min_length=1, max_length=128)
    status: str = Field(min_length=1, max_length=64)
    first_tick: int = Field(ge=0)
    last_tick: int = Field(ge=0)


class TradeRowOut(_RowOut):
    corridor_id: str = Field(min_length=1, max_length=128)
    window_index: int = Field(ge=0)
    origin_id: str = Field(min_length=1, max_length=128)
    destination_id: str = Field(min_length=1, max_length=128)
    transfer_count: int = Field(ge=0)


class SupplyNetworkRowOut(_RowOut):
    edge_token: str = Field(min_length=1, max_length=128)
    window_index: int = Field(ge=0)
    from_kind: str = Field(min_length=1, max_length=64)
    from_token: str = Field(min_length=1, max_length=128)
    to_kind: str = Field(min_length=1, max_length=64)
    to_token: str = Field(min_length=1, max_length=128)
    edge_kind: str = Field(min_length=1, max_length=64)
    observed_count: int = Field(ge=0)
    completed_count: int = Field(ge=0)


class MacroSocietyRowOut(_RowOut):
    window_index: int = Field(ge=0)
    tick_start: int = Field(ge=0)
    tick_end: int = Field(ge=0)
    candidate_count: int = Field(ge=0)
    overlap_person_count: int = Field(ge=0)
    known_person_count: int = Field(ge=0)


class _EnvelopeOut(StrictModel):
    _requires_publication: ClassVar[bool] = False

    schema_version: Literal["observer-v4-representation-v1"] = (
        "observer-v4-representation-v1"
    )
    run_id: str = Field(min_length=1, max_length=128)
    requested_cursor: ObserverV4CursorOut | None = None
    resolved_cursor: ObserverV4CursorOut
    coverage: ObserverV4CoverageOut
    revision: str | None = Field(default=None, max_length=64)
    publication_id: str | None = Field(default=None, max_length=128)
    next_after_key: str | None = Field(
        default=None, max_length=MAX_OBSERVER_V4_KEY_CHARS
    )

    @model_validator(mode="after")
    def validate_envelope(self) -> Self:
        rows = tuple(self.rows)  # type: ignore[attr-defined]
        if len(rows) > MAX_OBSERVER_V4_ROWS:
            raise ValueError("representation_row_limit")
        keys = [row.key for row in rows]
        if len(set(keys)) != len(keys):
            raise ValueError("representation_duplicate_key")
        if self.coverage.status == "available":
            if self.revision is None or _REVISION_RE.fullmatch(self.revision) is None:
                raise ValueError("available_representation_requires_revision")
            if self._requires_publication:
                if self.publication_id is None:
                    raise ValueError("available_representation_requires_publication")
            elif self.publication_id is not None:
                raise ValueError("unexpected_representation_publication")
            if self.next_after_key is not None:
                if not rows or self.next_after_key != rows[-1].key:
                    raise ValueError("representation_continuation_requires_last_key")
            if self.resolved_cursor.tick is None:
                raise ValueError("available_representation_requires_tick")
        else:
            if rows:
                raise ValueError("unavailable_representation_has_rows")
            if self.revision is not None:
                raise ValueError("unavailable_representation_has_revision")
            if self.next_after_key is not None:
                raise ValueError("unavailable_representation_has_continuation")
            if self.publication_id is not None:
                raise ValueError("unavailable_representation_has_publication")
        return self


class ObjectiveInfrastructureResponseOut(_EnvelopeOut):
    channel: Literal["OBJECTIVE"] = "OBJECTIVE"
    family: Literal["infrastructure"] = "infrastructure"
    rows: tuple[InfrastructureRowOut, ...] = ()


class ObjectiveRoutesResponseOut(_EnvelopeOut):
    channel: Literal["OBJECTIVE"] = "OBJECTIVE"
    family: Literal["routes"] = "routes"
    rows: tuple[RoutesRowOut, ...] = ()


class ObjectiveEcologicalStateResponseOut(_EnvelopeOut):
    channel: Literal["OBJECTIVE"] = "OBJECTIVE"
    family: Literal["ecological-state"] = "ecological-state"
    rows: tuple[EcologicalStateRowOut, ...] = ()


class ObjectiveDiseaseResponseOut(_EnvelopeOut):
    channel: Literal["OBJECTIVE"] = "OBJECTIVE"
    family: Literal["disease-researcher-state"] = "disease-researcher-state"
    rows: tuple[DiseaseResearcherStateRowOut, ...] = ()


class SubjectiveRepresentativesResponseOut(_EnvelopeOut):
    channel: Literal["SUBJECTIVE"] = "SUBJECTIVE"
    family: Literal["representatives"] = "representatives"
    rows: tuple[RepresentativeRowOut, ...] = ()


class SubjectiveAgreementsResponseOut(_EnvelopeOut):
    channel: Literal["SUBJECTIVE"] = "SUBJECTIVE"
    family: Literal["agreements"] = "agreements"
    rows: tuple[AgreementRowOut, ...] = ()


class SubjectiveDisputesResponseOut(_EnvelopeOut):
    channel: Literal["SUBJECTIVE"] = "SUBJECTIVE"
    family: Literal["disputes"] = "disputes"
    rows: tuple[DisputeRowOut, ...] = ()


class SubjectiveScientificModelsResponseOut(_EnvelopeOut):
    _requires_publication: ClassVar[bool] = True
    channel: Literal["SUBJECTIVE"] = "SUBJECTIVE"
    family: Literal["scientific-models"] = "scientific-models"
    rows: tuple[ScientificModelRowOut, ...] = ()


class AnalyticalOrganizationsResponseOut(_EnvelopeOut):
    channel: Literal["ANALYTICAL"] = "ANALYTICAL"
    family: Literal["organizations"] = "organizations"
    rows: tuple[OrganizationRowOut, ...] = ()


class AnalyticalTradeResponseOut(_EnvelopeOut):
    _requires_publication: ClassVar[bool] = True
    channel: Literal["ANALYTICAL"] = "ANALYTICAL"
    family: Literal["trade"] = "trade"
    rows: tuple[TradeRowOut, ...] = ()


class AnalyticalSupplyNetworksResponseOut(_EnvelopeOut):
    _requires_publication: ClassVar[bool] = True
    channel: Literal["ANALYTICAL"] = "ANALYTICAL"
    family: Literal["supply-networks"] = "supply-networks"
    rows: tuple[SupplyNetworkRowOut, ...] = ()


class AnalyticalMacroSocietyResponseOut(_EnvelopeOut):
    _requires_publication: ClassVar[bool] = True
    channel: Literal["ANALYTICAL"] = "ANALYTICAL"
    family: Literal["macro-society-analytics"] = "macro-society-analytics"
    rows: tuple[MacroSocietyRowOut, ...] = ()


ObserverV4ResponseOut = Annotated[
    ObjectiveInfrastructureResponseOut
    | ObjectiveRoutesResponseOut
    | ObjectiveEcologicalStateResponseOut
    | ObjectiveDiseaseResponseOut
    | SubjectiveRepresentativesResponseOut
    | SubjectiveAgreementsResponseOut
    | SubjectiveDisputesResponseOut
    | SubjectiveScientificModelsResponseOut
    | AnalyticalOrganizationsResponseOut
    | AnalyticalTradeResponseOut
    | AnalyticalSupplyNetworksResponseOut
    | AnalyticalMacroSocietyResponseOut,
    Field(discriminator="family"),
]

_RESPONSE_ADAPTER: TypeAdapter[object] = TypeAdapter(ObserverV4ResponseOut)


def validate_observer_v4_response(value: object) -> object:
    """Validate the closed variant before serialization; no raw input echoed."""

    return _RESPONSE_ADAPTER.validate_python(value)
