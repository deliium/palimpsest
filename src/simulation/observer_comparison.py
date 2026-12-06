"""Immutable observer comparison contract, canonical codec, and ports.

The comparison read model is deliberately neutral: ``experiments`` composes it
from finalized evidence, ``persistence`` stores it, and ``api`` serves bounded
authorized reads. This module never imports analysis, persistence, experiment,
or API code and never grants world authority.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

from simulation.macro_society_models import require_macro_society_id
from world.identifiers import (
    require_exact_nonneg_int,
    require_stable_id,
)

__all__ = [
    "COMPARISON_INDICATORS",
    "COMPARISON_METHOD_VERSION",
    "COMPARISON_PROTOCOL",
    "COMPARISON_SCHEMA_VERSION",
    "COMPARISON_STORE_VERSION",
    "MAX_COMPARISON_BYTES",
    "MAX_COMPARISON_CANDIDATES",
    "MAX_COMPARISON_SAMPLES",
    "MAX_COMPARISON_SERIES",
    "MAX_COMPARISON_SHOCKS",
    "MAX_COMPARISON_WINDOWS",
    "MAX_RESPONSE_BYTES",
    "ComparisonArtifactError",
    "ComparisonCoverage",
    "ComparisonCoverageSummary",
    "ComparisonEvidenceClass",
    "ComparisonFamily",
    "ComparisonIndicator",
    "ComparisonPublication",
    "ComparisonPublicationPort",
    "ComparisonReader",
    "ComparisonReason",
    "ComparisonSample",
    "ComparisonScope",
    "ComparisonScopeKind",
    "ComparisonSeries",
    "ComparisonShock",
    "ComparisonSnapshot",
    "ComparisonSnapshotRef",
    "ComparisonSourceRef",
    "ComparisonStratum",
    "ComparisonTemporalBasis",
    "ComparisonView",
    "comparison_digest",
    "comparison_registry_for_view",
    "comparison_scope_key",
    "decode_comparison_snapshot",
    "encode_comparison_snapshot",
    "require_comparison_indicator",
    "require_comparison_scope",
]

COMPARISON_SCHEMA_VERSION: Final[str] = "observer-comparison-snapshot-v1"
COMPARISON_STORE_VERSION: Final[str] = "observer-comparison-store-v1"
COMPARISON_METHOD_VERSION: Final[str] = "observer-comparison.v1"
COMPARISON_PROTOCOL: Final[str] = "observer-comparison.v1"

MAX_COMPARISON_BYTES: Final[int] = 16 * 1024 * 1024
MAX_COMPARISON_CANDIDATES: Final[int] = 64
MAX_COMPARISON_WINDOWS: Final[int] = 512
MAX_COMPARISON_SHOCKS: Final[int] = 32
MAX_COMPARISON_SERIES: Final[int] = 512
MAX_COMPARISON_SAMPLES: Final[int] = 65_536
MAX_RESPONSE_BYTES: Final[int] = 256 * 1024

_MAX_SAFE_JSON_INT: Final[int] = 9_007_199_254_740_991
_MAX_STABLE_TOKEN: Final[int] = 256
_DIGEST_HEX: Final[int] = 64

_LOG: Final[logging.Logger] = logging.getLogger("simulation.observer_comparison")


class ComparisonArtifactError(ValueError):
    """Fail-closed comparison error carrying a stable reason code only."""

    def __init__(self, reason_code: str) -> None:
        code = require_stable_id("reason_code", reason_code)
        self.reason_code = code
        _LOG.debug("observer_comparison_invalid reason_code=%s", code)
        super().__init__(code)


class ComparisonFamily(StrEnum):
    POPULATION = "population"
    INSTITUTIONS = "institutions"
    ECONOMY = "economy"
    TECHNOLOGY = "technology"
    SCIENTIFIC_MODELS = "scientific_models"
    CULTURE = "culture"
    RESOURCE_SUSTAINABILITY = "resource_sustainability"
    RESILIENCE = "resilience"


_FAMILY_ORDER: Final[dict[ComparisonFamily, int]] = {
    family: index for index, family in enumerate(ComparisonFamily)
}


class ComparisonView(StrEnum):
    OBJECTIVE = "objective"
    RESEARCHER = "researcher"


class ComparisonScopeKind(StrEnum):
    RUN = "run"
    CANDIDATE = "candidate"


class ComparisonCoverage(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class ComparisonReason(StrEnum):
    OBSERVED = "observed"
    UNDEFINED_RATIO = "undefined_ratio"
    CHANNEL_OFF = "channel_off"
    NOT_CAPTURED = "not_captured"
    NO_APPLIED_SHOCK = "no_applied_shock"
    BUDGET_SEALED = "budget_sealed"
    RIGHT_CENSORED = "right_censored"
    CANDIDATE_ABSENT = "candidate_absent"
    SCOPE_UNPROVEN = "scope_unproven"
    PROJECTION_GAP = "projection_gap"
    NO_MANAGED_STOCK = "no_managed_stock"
    INCOMPATIBLE_UNIT = "incompatible_unit"
    OWNER_COVERAGE_MISSING = "owner_coverage_missing"
    NO_INTERVAL_EVIDENCE = "no_interval_evidence"


class ComparisonTemporalBasis(StrEnum):
    BOUNDARY = "boundary"
    FLOW = "flow"
    SHOCK_OFFSET = "shock_offset"


class ComparisonEvidenceClass(StrEnum):
    OBJECTIVE = "objective"
    SUBJECTIVE = "subjective"
    ANALYTICAL = "analytical"


@dataclass(frozen=True, slots=True)
class ComparisonStratum:
    """Native unit stratum for a stock indicator (v1: kind and unit only)."""

    kind: str
    unit: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _token("stratum_kind", self.kind))
        object.__setattr__(self, "unit", _token("stratum_unit", self.unit))

    @property
    def key(self) -> str:
        return f"{self.kind}/{self.unit}"


@dataclass(frozen=True, slots=True)
class ComparisonIndicator:
    """One closed indicator definition."""

    indicator_id: str
    family: ComparisonFamily
    unit: str
    evidence_class: ComparisonEvidenceClass
    temporal_basis: ComparisonTemporalBasis
    scope_kinds: tuple[ComparisonScopeKind, ...]
    requires_stratum: bool = False
    requires_shock: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "indicator_id", _token("indicator_id", self.indicator_id)
        )
        if not isinstance(self.family, ComparisonFamily):
            raise ComparisonArtifactError("observer_comparison_invalid_family")
        object.__setattr__(self, "unit", _token("unit", self.unit))
        if not isinstance(self.evidence_class, ComparisonEvidenceClass):
            raise ComparisonArtifactError("observer_comparison_invalid_evidence")
        if not isinstance(self.temporal_basis, ComparisonTemporalBasis):
            raise ComparisonArtifactError("observer_comparison_invalid_temporal")
        scopes = tuple(self.scope_kinds)
        if not scopes or len(set(scopes)) != len(scopes):
            raise ComparisonArtifactError("observer_comparison_invalid_scope")
        for scope in scopes:
            if not isinstance(scope, ComparisonScopeKind):
                raise ComparisonArtifactError("observer_comparison_invalid_scope")
        object.__setattr__(
            self, "scope_kinds", tuple(sorted(scopes, key=lambda item: item.value))
        )
        if (
            type(self.requires_stratum) is not bool
            or type(self.requires_shock) is not bool
        ):
            raise ComparisonArtifactError("observer_comparison_invalid_value")
        if self.requires_shock != (
            self.temporal_basis is ComparisonTemporalBasis.SHOCK_OFFSET
        ):
            raise ComparisonArtifactError("observer_comparison_invalid_temporal")


def _token(name: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    try:
        token = require_stable_id(name, value)
    except ValueError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_value") from exc
    if len(token) > _MAX_STABLE_TOKEN:
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    return token


def _digest(name: str, value: object) -> str:
    token = _token(name, value)
    if len(token) != _DIGEST_HEX:
        raise ComparisonArtifactError("observer_comparison_invalid_digest")
    try:
        int(token, 16)
    except ValueError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_digest") from exc
    return token


def _optional_digest(name: str, value: object) -> str | None:
    if value is None:
        return None
    return _digest(name, value)


def _int(name: str, value: object, *, maximum: int = _MAX_SAFE_JSON_INT) -> int:
    try:
        number = require_exact_nonneg_int(name, value)
    except ValueError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_integer") from exc
    if number > maximum:
        raise ComparisonArtifactError("observer_comparison_invalid_integer")
    return number


def _optional_int(
    name: str, value: object, *, maximum: int = _MAX_SAFE_JSON_INT
) -> int | None:
    if value is None:
        return None
    return _int(name, value, maximum=maximum)


def _indicator(
    indicator_id: str,
    family: ComparisonFamily,
    unit: str,
    evidence_class: ComparisonEvidenceClass,
    temporal_basis: ComparisonTemporalBasis,
    *,
    requires_stratum: bool = False,
    requires_shock: bool = False,
) -> ComparisonIndicator:
    return ComparisonIndicator(
        indicator_id=indicator_id,
        family=family,
        unit=unit,
        evidence_class=evidence_class,
        temporal_basis=temporal_basis,
        scope_kinds=(
            ComparisonScopeKind.RUN,
            ComparisonScopeKind.CANDIDATE,
        ),
        requires_stratum=requires_stratum,
        requires_shock=requires_shock,
    )


COMPARISON_INDICATORS: Final[tuple[ComparisonIndicator, ...]] = (
    _indicator(
        "living_bodies",
        ComparisonFamily.POPULATION,
        "bodies",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
    ),
    _indicator(
        "owner_recognized_institution_concepts",
        ComparisonFamily.INSTITUTIONS,
        "owner_concepts",
        ComparisonEvidenceClass.SUBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
    ),
    _indicator(
        "completed_exchanges",
        ComparisonFamily.ECONOMY,
        "exchanges",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.FLOW,
    ),
    _indicator(
        "living_owner_technique_pairs",
        ComparisonFamily.TECHNOLOGY,
        "owner_technique_pairs",
        ComparisonEvidenceClass.SUBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
    ),
    _indicator(
        "issued_model_forecasts",
        ComparisonFamily.SCIENTIFIC_MODELS,
        "forecasts",
        ComparisonEvidenceClass.SUBJECTIVE,
        ComparisonTemporalBasis.FLOW,
    ),
    _indicator(
        "forecasts_with_observed_outcomes",
        ComparisonFamily.SCIENTIFIC_MODELS,
        "forecasts",
        ComparisonEvidenceClass.SUBJECTIVE,
        ComparisonTemporalBasis.FLOW,
    ),
    _indicator(
        "living_owner_cultural_trait_pairs",
        ComparisonFamily.CULTURE,
        "owner_trait_pairs",
        ComparisonEvidenceClass.SUBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
    ),
    _indicator(
        "managed_stock_quantity",
        ComparisonFamily.RESOURCE_SUSTAINABILITY,
        "tenths",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
        requires_stratum=True,
    ),
    _indicator(
        "managed_stock_effective_capacity",
        ComparisonFamily.RESOURCE_SUSTAINABILITY,
        "tenths",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.BOUNDARY,
        requires_stratum=True,
    ),
    _indicator(
        "pre_shock_cohort_retained",
        ComparisonFamily.RESILIENCE,
        "bodies",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.SHOCK_OFFSET,
        requires_shock=True,
    ),
    _indicator(
        "pre_shock_cohort_retention_milli",
        ComparisonFamily.RESILIENCE,
        "milli",
        ComparisonEvidenceClass.OBJECTIVE,
        ComparisonTemporalBasis.SHOCK_OFFSET,
        requires_shock=True,
    ),
)

_INDICATOR_BY_ID: Final[dict[str, ComparisonIndicator]] = {
    indicator.indicator_id: indicator for indicator in COMPARISON_INDICATORS
}

_OBJECTIVE_INDICATORS: Final[frozenset[str]] = frozenset(
    {
        "living_bodies",
        "completed_exchanges",
        "managed_stock_quantity",
        "managed_stock_effective_capacity",
        "pre_shock_cohort_retained",
        "pre_shock_cohort_retention_milli",
    }
)


def require_comparison_indicator(indicator_id: object) -> ComparisonIndicator:
    """Resolve one closed indicator id or fail closed."""
    token = _token("indicator_id", indicator_id)
    indicator = _INDICATOR_BY_ID.get(token)
    if indicator is None:
        raise ComparisonArtifactError("observer_comparison_unknown_indicator")
    return indicator


def comparison_registry_for_view(
    view: ComparisonView,
) -> tuple[ComparisonIndicator, ...]:
    """Return the closed catalogue visible to one view."""
    if not isinstance(view, ComparisonView):
        raise ComparisonArtifactError("observer_comparison_invalid_view")
    if view is ComparisonView.RESEARCHER:
        return COMPARISON_INDICATORS
    return tuple(
        indicator
        for indicator in COMPARISON_INDICATORS
        if indicator.indicator_id in _OBJECTIVE_INDICATORS
    )


@dataclass(frozen=True, slots=True)
class ComparisonScope:
    """A run or a run-qualified macro-society candidate."""

    kind: ComparisonScopeKind
    run_id: str
    candidate_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ComparisonScopeKind):
            raise ComparisonArtifactError("observer_comparison_invalid_scope")
        object.__setattr__(self, "run_id", _token("run_id", self.run_id))
        candidate = self.candidate_id
        if self.kind is ComparisonScopeKind.RUN:
            if candidate is not None:
                raise ComparisonArtifactError("observer_comparison_invalid_scope")
        else:
            if candidate is None:
                raise ComparisonArtifactError("observer_comparison_invalid_scope")
            try:
                candidate = require_macro_society_id(candidate)
            except ValueError as exc:
                raise ComparisonArtifactError(
                    "observer_comparison_invalid_scope"
                ) from exc
            object.__setattr__(self, "candidate_id", candidate)

    @property
    def key(self) -> str:
        return comparison_scope_key(self.kind, self.run_id, self.candidate_id)

    @property
    def evidence_class(self) -> ComparisonEvidenceClass:
        return (
            ComparisonEvidenceClass.OBJECTIVE
            if self.kind is ComparisonScopeKind.RUN
            else ComparisonEvidenceClass.ANALYTICAL
        )


def comparison_scope_key(
    kind: ComparisonScopeKind,
    run_id: str,
    candidate_id: str | None = None,
) -> str:
    """Canonical scope key used by the read model and signed continuations."""
    scope = ComparisonScope(kind=kind, run_id=run_id, candidate_id=candidate_id)
    if scope.kind is ComparisonScopeKind.RUN:
        return f"run:{scope.run_id}"
    return f"candidate:{scope.run_id}:{scope.candidate_id}"


def require_comparison_scope(value: object) -> ComparisonScope:
    if not isinstance(value, ComparisonScope):
        raise ComparisonArtifactError("observer_comparison_invalid_scope")
    return value


@dataclass(frozen=True, slots=True)
class ComparisonSourceRef:
    """A published source descriptor; never private text or raw rows."""

    name: str
    digest: str
    status: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _token("source_name", self.name))
        object.__setattr__(self, "digest", _digest("source_digest", self.digest))
        object.__setattr__(self, "status", _token("source_status", self.status))


@dataclass(frozen=True, slots=True)
class ComparisonShock:
    """One native applied shock selection."""

    shock_id: str
    tick: int
    kind: str
    origin: str
    event_token: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "shock_id", _token("shock_id", self.shock_id))
        object.__setattr__(self, "tick", _int("shock_tick", self.tick))
        object.__setattr__(self, "kind", _token("shock_kind", self.kind))
        object.__setattr__(self, "origin", _token("shock_origin", self.origin))
        object.__setattr__(
            self, "event_token", _token("shock_event_token", self.event_token)
        )


@dataclass(frozen=True, slots=True)
class ComparisonSample:
    """One clock-qualified value with explicit coverage and provenance."""

    indicator_id: str
    evidence_class: ComparisonEvidenceClass
    coverage: ComparisonCoverage
    reason: ComparisonReason
    value: int | None
    denominator: int | None = None
    observed: int | None = None
    boundary: int | None = None
    interval_start: int | None = None
    interval_end: int | None = None
    shock_id: str | None = None
    shock_offset: int | None = None
    source_ref: str | None = None

    def __post_init__(self) -> None:
        indicator = require_comparison_indicator(self.indicator_id)
        object.__setattr__(self, "indicator_id", indicator.indicator_id)
        if not isinstance(self.evidence_class, ComparisonEvidenceClass):
            raise ComparisonArtifactError("observer_comparison_invalid_evidence")
        if not isinstance(self.coverage, ComparisonCoverage):
            raise ComparisonArtifactError("observer_comparison_invalid_coverage")
        if not isinstance(self.reason, ComparisonReason):
            raise ComparisonArtifactError("observer_comparison_invalid_reason")
        value = _optional_int("value", self.value)
        denominator = _optional_int("denominator", self.denominator)
        observed = _optional_int("observed", self.observed)
        if observed is not None and denominator is not None and observed > denominator:
            raise ComparisonArtifactError("observer_comparison_invalid_coverage")
        boundary = _optional_int("boundary", self.boundary)
        start = _optional_int("interval_start", self.interval_start)
        end = _optional_int("interval_end", self.interval_end)
        shock_id = None if self.shock_id is None else _token("shock_id", self.shock_id)
        shock_offset = _optional_int("shock_offset", self.shock_offset)
        source_ref = _optional_digest("source_ref", self.source_ref)
        indicator_temporal = indicator.temporal_basis
        if indicator_temporal is ComparisonTemporalBasis.BOUNDARY:
            if boundary is None or start is not None or end is not None:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
            if shock_id is not None or shock_offset is not None:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
        elif indicator_temporal is ComparisonTemporalBasis.FLOW:
            if boundary is not None or start is None or end is None or end <= start:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
            if shock_id is not None or shock_offset is not None:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
        else:
            if shock_id is None or shock_offset is None:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
            if boundary is not None and shock_offset < 0:
                raise ComparisonArtifactError("observer_comparison_invalid_temporal")
        if self.coverage is ComparisonCoverage.COMPLETE:
            if self.reason is ComparisonReason.OBSERVED and value is None:
                raise ComparisonArtifactError("observer_comparison_invalid_value")
            if self.reason is ComparisonReason.UNDEFINED_RATIO and value is not None:
                raise ComparisonArtifactError("observer_comparison_invalid_value")
            if self.reason not in {
                ComparisonReason.OBSERVED,
                ComparisonReason.UNDEFINED_RATIO,
            }:
                raise ComparisonArtifactError("observer_comparison_invalid_reason")
        elif value is not None:
            raise ComparisonArtifactError("observer_comparison_invalid_value")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "denominator", denominator)
        object.__setattr__(self, "observed", observed)
        object.__setattr__(self, "boundary", boundary)
        object.__setattr__(self, "interval_start", start)
        object.__setattr__(self, "interval_end", end)
        object.__setattr__(self, "shock_id", shock_id)
        object.__setattr__(self, "shock_offset", shock_offset)
        object.__setattr__(self, "source_ref", source_ref)

    @property
    def temporal_key(self) -> tuple[int, int, int, int]:
        return (
            -1 if self.boundary is None else self.boundary,
            -1 if self.interval_start is None else self.interval_start,
            -1 if self.interval_end is None else self.interval_end,
            -1 if self.shock_offset is None else self.shock_offset,
        )

    def identity_key(self) -> tuple[object, ...]:
        return (
            self.indicator_id,
            self.boundary,
            self.interval_start,
            self.interval_end,
            self.shock_id,
            self.shock_offset,
        )


@dataclass(frozen=True, slots=True)
class ComparisonSeries:
    """Samples for one scope, family, indicator, stratum, and shock selection."""

    scope: ComparisonScope
    family: ComparisonFamily
    indicator_id: str
    samples: tuple[ComparisonSample, ...]
    stratum: ComparisonStratum | None = None
    shock_id: str | None = None

    def __post_init__(self) -> None:
        scope = require_comparison_scope(self.scope)
        indicator = require_comparison_indicator(self.indicator_id)
        if not isinstance(self.family, ComparisonFamily):
            raise ComparisonArtifactError("observer_comparison_invalid_family")
        if indicator.family is not self.family:
            raise ComparisonArtifactError("observer_comparison_indicator_family")
        if self.stratum is not None and type(self.stratum) is not ComparisonStratum:
            raise ComparisonArtifactError("observer_comparison_invalid_stratum")
        if indicator.requires_stratum != (self.stratum is not None):
            raise ComparisonArtifactError("observer_comparison_invalid_stratum")
        shock = None if self.shock_id is None else _token("shock_id", self.shock_id)
        if indicator.requires_shock != (shock is not None):
            raise ComparisonArtifactError("observer_comparison_invalid_shock")
        samples = tuple(self.samples)
        if not samples:
            raise ComparisonArtifactError("observer_comparison_empty_series")
        if len(samples) > MAX_COMPARISON_WINDOWS:
            raise ComparisonArtifactError("observer_comparison_size_limit")
        seen: set[tuple[object, ...]] = set()
        for sample in samples:
            if type(sample) is not ComparisonSample:
                raise ComparisonArtifactError("observer_comparison_invalid_value")
            if sample.indicator_id != indicator.indicator_id:
                raise ComparisonArtifactError("observer_comparison_indicator_mismatch")
            if sample.shock_id != shock:
                raise ComparisonArtifactError("observer_comparison_shock_mismatch")
            key = sample.identity_key()
            if key in seen:
                raise ComparisonArtifactError("observer_comparison_duplicate_sample")
            seen.add(key)
        object.__setattr__(self, "scope", scope)
        object.__setattr__(self, "indicator_id", indicator.indicator_id)
        object.__setattr__(self, "shock_id", shock)
        object.__setattr__(
            self,
            "samples",
            tuple(sorted(samples, key=lambda sample: sample.temporal_key)),
        )


@dataclass(frozen=True, slots=True)
class ComparisonCoverageSummary:
    """Aggregate observed-versus-expected coverage for one projection."""

    coverage: ComparisonCoverage
    observed: int
    expected: int

    def __post_init__(self) -> None:
        if not isinstance(self.coverage, ComparisonCoverage):
            raise ComparisonArtifactError("observer_comparison_invalid_coverage")
        observed = _int("observed", self.observed)
        expected = _int("expected", self.expected)
        if observed > expected:
            raise ComparisonArtifactError("observer_comparison_invalid_coverage")
        object.__setattr__(self, "observed", observed)
        object.__setattr__(self, "expected", expected)


@dataclass(frozen=True, slots=True)
class ComparisonSnapshot:
    """One immutable projection of one view for one run."""

    run_id: str
    view: ComparisonView
    head_boundary: int
    predecessor_commit_hash: str | None
    source_manifest: tuple[ComparisonSourceRef, ...]
    scopes: tuple[ComparisonScope, ...]
    indicators: tuple[ComparisonIndicator, ...]
    shocks: tuple[ComparisonShock, ...]
    series: tuple[ComparisonSeries, ...]
    coverage: ComparisonCoverageSummary
    revision: str
    schema_version: str = COMPARISON_SCHEMA_VERSION
    method_version: str = COMPARISON_METHOD_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != COMPARISON_SCHEMA_VERSION:
            raise ComparisonArtifactError("observer_comparison_unsupported_schema")
        if self.method_version != COMPARISON_METHOD_VERSION:
            raise ComparisonArtifactError("observer_comparison_unsupported_method")
        object.__setattr__(self, "run_id", _token("run_id", self.run_id))
        if not isinstance(self.view, ComparisonView):
            raise ComparisonArtifactError("observer_comparison_invalid_view")
        object.__setattr__(
            self, "head_boundary", _int("head_boundary", self.head_boundary)
        )
        predecessor = _optional_digest(
            "predecessor_commit_hash", self.predecessor_commit_hash
        )
        if self.head_boundary == 0 and predecessor is not None:
            raise ComparisonArtifactError("observer_comparison_invalid_commit")
        if self.head_boundary > 0 and predecessor is None:
            raise ComparisonArtifactError("observer_comparison_invalid_commit")
        object.__setattr__(self, "predecessor_commit_hash", predecessor)

        manifest = tuple(self.source_manifest)
        if not manifest:
            raise ComparisonArtifactError("observer_comparison_empty_manifest")
        names = [source.name for source in manifest]
        if len(set(names)) != len(names):
            raise ComparisonArtifactError("observer_comparison_duplicate_source")
        if any(type(source) is not ComparisonSourceRef for source in manifest):
            raise ComparisonArtifactError("observer_comparison_invalid_value")
        object.__setattr__(
            self, "source_manifest", tuple(sorted(manifest, key=lambda item: item.name))
        )

        scopes = tuple(self.scopes)
        if not scopes or len(scopes) > MAX_COMPARISON_CANDIDATES + 1:
            raise ComparisonArtifactError("observer_comparison_size_limit")
        if any(type(scope) is not ComparisonScope for scope in scopes):
            raise ComparisonArtifactError("observer_comparison_invalid_scope")
        scope_keys = [scope.key for scope in scopes]
        if len(set(scope_keys)) != len(scope_keys):
            raise ComparisonArtifactError("observer_comparison_duplicate_scope")
        for scope in scopes:
            if scope.run_id != self.run_id:
                raise ComparisonArtifactError("observer_comparison_scope_run_mismatch")
            if self.view is ComparisonView.OBJECTIVE and (
                scope.kind is not ComparisonScopeKind.RUN
            ):
                raise ComparisonArtifactError("observer_comparison_view_scope")
        object.__setattr__(
            self, "scopes", tuple(sorted(scopes, key=lambda scope: scope.key))
        )
        known_scopes = {scope.key for scope in self.scopes}

        indicators = tuple(self.indicators)
        expected_indicators = comparison_registry_for_view(self.view)
        if indicators != expected_indicators:
            raise ComparisonArtifactError("observer_comparison_invalid_registry")
        known_indicators = {item.indicator_id: item for item in indicators}

        shocks = tuple(self.shocks)
        if len(shocks) > MAX_COMPARISON_SHOCKS:
            raise ComparisonArtifactError("observer_comparison_size_limit")
        if any(type(shock) is not ComparisonShock for shock in shocks):
            raise ComparisonArtifactError("observer_comparison_invalid_value")
        shock_ids = [shock.shock_id for shock in shocks]
        if len(set(shock_ids)) != len(shock_ids):
            raise ComparisonArtifactError("observer_comparison_duplicate_shock")
        object.__setattr__(
            self, "shocks", tuple(sorted(shocks, key=lambda shock: shock.tick))
        )
        known_shocks = {shock.shock_id: shock for shock in shocks}

        series = tuple(self.series)
        if len(series) > MAX_COMPARISON_SERIES:
            raise ComparisonArtifactError("observer_comparison_size_limit")
        series_keys: set[tuple[object, ...]] = set()
        sample_count = 0
        for item in series:
            if type(item) is not ComparisonSeries:
                raise ComparisonArtifactError("observer_comparison_invalid_value")
            if (
                self.view is ComparisonView.OBJECTIVE
                and item.scope.kind is not ComparisonScopeKind.RUN
            ):
                raise ComparisonArtifactError("observer_comparison_view_scope")
            if item.scope.key not in known_scopes:
                raise ComparisonArtifactError("observer_comparison_unknown_scope")
            registry_item = known_indicators.get(item.indicator_id)
            if registry_item is None:
                raise ComparisonArtifactError("observer_comparison_view_indicator")
            if registry_item.family is not item.family:
                raise ComparisonArtifactError("observer_comparison_indicator_family")
            if item.shock_id is not None and item.shock_id not in known_shocks:
                raise ComparisonArtifactError("observer_comparison_unknown_shock")
            if item.shock_id is not None:
                shock = known_shocks[item.shock_id]
                for sample in item.samples:
                    if (
                        sample.boundary is not None
                        and sample.shock_offset is not None
                        and sample.boundary != shock.tick + sample.shock_offset
                    ):
                        raise ComparisonArtifactError(
                            "observer_comparison_invalid_temporal"
                        )
            key = (
                item.scope.key,
                item.family.value,
                item.indicator_id,
                "" if item.stratum is None else item.stratum.key,
                item.shock_id or "",
            )
            if key in series_keys:
                raise ComparisonArtifactError("observer_comparison_duplicate_series")
            series_keys.add(key)
            sample_count += len(item.samples)
        if sample_count > MAX_COMPARISON_SAMPLES:
            raise ComparisonArtifactError("observer_comparison_size_limit")
        object.__setattr__(
            self,
            "series",
            tuple(
                sorted(
                    series,
                    key=lambda item: (
                        item.scope.key,
                        _FAMILY_ORDER[item.family],
                        item.indicator_id,
                        "" if item.stratum is None else item.stratum.key,
                        item.shock_id or "",
                    ),
                )
            ),
        )
        if type(self.coverage) is not ComparisonCoverageSummary:
            raise ComparisonArtifactError("observer_comparison_invalid_coverage")
        revision = self.revision
        if revision == "":
            revision = comparison_digest(self)
        else:
            revision = _digest("revision", revision)
            if comparison_digest(self) != revision:
                raise ComparisonArtifactError("observer_comparison_digest_mismatch")
        object.__setattr__(self, "revision", revision)

    @property
    def scope_catalogue(self) -> tuple[str, ...]:
        return tuple(scope.key for scope in self.scopes)

    def require_scope(self, scope_key: str) -> ComparisonScope:
        wanted = _token("scope", scope_key)
        for scope in self.scopes:
            if scope.key == wanted:
                return scope
        raise ComparisonArtifactError("observer_comparison_unknown_scope")

    def require_shock(self, shock_id: str) -> ComparisonShock:
        wanted = _token("shock_id", shock_id)
        for shock in self.shocks:
            if shock.shock_id == wanted:
                return shock
        raise ComparisonArtifactError("observer_comparison_unknown_shock")


@dataclass(frozen=True, slots=True)
class ComparisonSnapshotRef:
    """Publication identity plus its immutable projection digest."""

    run_id: str
    view: ComparisonView
    revision: str
    head_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _token("run_id", self.run_id))
        if not isinstance(self.view, ComparisonView):
            raise ComparisonArtifactError("observer_comparison_invalid_view")
        object.__setattr__(self, "revision", _digest("revision", self.revision))
        object.__setattr__(
            self, "head_boundary", _int("head_boundary", self.head_boundary)
        )


@dataclass(frozen=True, slots=True)
class ComparisonPublication:
    """One encoded projection handed to the publication port."""

    snapshot: ComparisonSnapshot
    payload: bytes
    created_at_utc: str

    def __post_init__(self) -> None:
        if type(self.snapshot) is not ComparisonSnapshot:
            raise ComparisonArtifactError("observer_comparison_invalid_snapshot")
        if not isinstance(self.payload, (bytes, bytearray)) or not self.payload:
            raise ComparisonArtifactError("observer_comparison_invalid_value")
        if bytes(self.payload) != encode_comparison_snapshot(self.snapshot):
            raise ComparisonArtifactError("observer_comparison_digest_mismatch")
        object.__setattr__(self, "payload", bytes(self.payload))
        object.__setattr__(
            self, "created_at_utc", _token("created_at_utc", self.created_at_utc)
        )

    @property
    def revision(self) -> str:
        return self.snapshot.revision


@runtime_checkable
class ComparisonPublicationPort(Protocol):
    """Append one immutable projection."""

    def publish(self, publication: ComparisonPublication) -> ComparisonSnapshotRef: ...


@runtime_checkable
class ComparisonReader(Protocol):
    """Bounded immutable reads; never recomputes history."""

    def latest(
        self, run_id: str, view: ComparisonView
    ) -> ComparisonSnapshot | None: ...

    def read(
        self, run_id: str, view: ComparisonView, revision: str
    ) -> ComparisonSnapshot: ...

    def revisions(
        self, run_id: str, view: ComparisonView
    ) -> tuple[ComparisonSnapshotRef, ...]: ...


def _canonical(payload: object) -> bytes:
    _validate_json_value(payload)
    text = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"{text}\n".encode()


def _validate_json_value(value: object) -> None:
    if value is None or isinstance(value, (bool, str)):
        return
    if isinstance(value, int):
        if value < 0 or value > _MAX_SAFE_JSON_INT:
            raise ComparisonArtifactError("observer_comparison_invalid_integer")
        return
    if isinstance(value, float):
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    if isinstance(value, (list, tuple)):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ComparisonArtifactError("observer_comparison_invalid_value")
            _validate_json_value(item)
        return
    raise ComparisonArtifactError("observer_comparison_invalid_value")


def _source_payload(source: ComparisonSourceRef) -> dict[str, object]:
    return {"name": source.name, "digest": source.digest, "status": source.status}


def _scope_payload(scope: ComparisonScope) -> dict[str, object]:
    return {
        "kind": scope.kind.value,
        "run_id": scope.run_id,
        "candidate_id": scope.candidate_id,
    }


def _indicator_payload(indicator: ComparisonIndicator) -> dict[str, object]:
    return {
        "indicator_id": indicator.indicator_id,
        "family": indicator.family.value,
        "unit": indicator.unit,
        "evidence_class": indicator.evidence_class.value,
        "temporal_basis": indicator.temporal_basis.value,
        "scope_kinds": [scope.value for scope in indicator.scope_kinds],
        "requires_stratum": indicator.requires_stratum,
        "requires_shock": indicator.requires_shock,
    }


def _shock_payload(shock: ComparisonShock) -> dict[str, object]:
    return {
        "shock_id": shock.shock_id,
        "tick": shock.tick,
        "kind": shock.kind,
        "origin": shock.origin,
        "event_token": shock.event_token,
    }


def _sample_payload(sample: ComparisonSample) -> dict[str, object]:
    return {
        "indicator_id": sample.indicator_id,
        "evidence_class": sample.evidence_class.value,
        "coverage": sample.coverage.value,
        "reason": sample.reason.value,
        "value": sample.value,
        "denominator": sample.denominator,
        "observed": sample.observed,
        "boundary": sample.boundary,
        "interval_start": sample.interval_start,
        "interval_end": sample.interval_end,
        "shock_id": sample.shock_id,
        "shock_offset": sample.shock_offset,
        "source_ref": sample.source_ref,
    }


def _series_payload(series: ComparisonSeries) -> dict[str, object]:
    return {
        "scope": _scope_payload(series.scope),
        "family": series.family.value,
        "indicator_id": series.indicator_id,
        "stratum": (
            None
            if series.stratum is None
            else {"kind": series.stratum.kind, "unit": series.stratum.unit}
        ),
        "shock_id": series.shock_id,
        "samples": [_sample_payload(sample) for sample in series.samples],
    }


def _snapshot_payload(
    snapshot: ComparisonSnapshot, *, revision: str | None = None
) -> dict[str, object]:
    return {
        "schema_version": snapshot.schema_version,
        "method_version": snapshot.method_version,
        "run_id": snapshot.run_id,
        "view": snapshot.view.value,
        "head_boundary": snapshot.head_boundary,
        "predecessor_commit_hash": snapshot.predecessor_commit_hash,
        "source_manifest": [
            _source_payload(source) for source in snapshot.source_manifest
        ],
        "scopes": [_scope_payload(scope) for scope in snapshot.scopes],
        "indicators": [
            _indicator_payload(indicator) for indicator in snapshot.indicators
        ],
        "shocks": [_shock_payload(shock) for shock in snapshot.shocks],
        "series": [_series_payload(series) for series in snapshot.series],
        "coverage": {
            "coverage": snapshot.coverage.coverage.value,
            "observed": snapshot.coverage.observed,
            "expected": snapshot.coverage.expected,
        },
        "revision": snapshot.revision if revision is None else revision,
    }


def comparison_digest(snapshot: ComparisonSnapshot) -> str:
    """SHA-256 of canonical bytes with the revision field normalized away."""
    payload = _snapshot_payload(snapshot, revision="")
    return hashlib.sha256(_canonical(payload)).hexdigest()


def encode_comparison_snapshot(snapshot: ComparisonSnapshot) -> bytes:
    """Encode one projection and enforce its byte cap."""
    if type(snapshot) is not ComparisonSnapshot:
        raise ComparisonArtifactError("observer_comparison_invalid_snapshot")
    payload = _canonical(_snapshot_payload(snapshot))
    if len(payload) > MAX_COMPARISON_BYTES:
        raise ComparisonArtifactError("observer_comparison_size_limit")
    return payload


_SNAPSHOT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_version",
        "method_version",
        "run_id",
        "view",
        "head_boundary",
        "predecessor_commit_hash",
        "source_manifest",
        "scopes",
        "indicators",
        "shocks",
        "series",
        "coverage",
        "revision",
    }
)
_COVERAGE_KEYS: Final[frozenset[str]] = frozenset({"coverage", "observed", "expected"})
_SOURCE_KEYS: Final[frozenset[str]] = frozenset({"name", "digest", "status"})
_SCOPE_KEYS: Final[frozenset[str]] = frozenset({"kind", "run_id", "candidate_id"})
_INDICATOR_KEYS: Final[frozenset[str]] = frozenset(
    {
        "indicator_id",
        "family",
        "unit",
        "evidence_class",
        "temporal_basis",
        "scope_kinds",
        "requires_stratum",
        "requires_shock",
    }
)
_SHOCK_KEYS: Final[frozenset[str]] = frozenset(
    {"shock_id", "tick", "kind", "origin", "event_token"}
)
_SERIES_KEYS: Final[frozenset[str]] = frozenset(
    {"scope", "family", "indicator_id", "stratum", "shock_id", "samples"}
)
_STRATUM_KEYS: Final[frozenset[str]] = frozenset({"kind", "unit"})
_SAMPLE_KEYS: Final[frozenset[str]] = frozenset(
    {
        "indicator_id",
        "evidence_class",
        "coverage",
        "reason",
        "value",
        "denominator",
        "observed",
        "boundary",
        "interval_start",
        "interval_end",
        "shock_id",
        "shock_offset",
        "source_ref",
    }
)


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ComparisonArtifactError("observer_comparison_duplicate_key")
        result[key] = value
    return result


def _reject_constant(token: str) -> object:
    raise ComparisonArtifactError("observer_comparison_invalid_value")


def _decode_value(payload: bytes) -> object:
    if len(payload) > MAX_COMPARISON_BYTES:
        raise ComparisonArtifactError("observer_comparison_size_limit")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_value") from exc
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except ComparisonArtifactError:
        raise
    except json.JSONDecodeError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_value") from exc


def _exact(payload: object, keys: frozenset[str]) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    present = set(payload)
    if present - keys:
        raise ComparisonArtifactError("observer_comparison_unknown_field")
    if keys - present:
        raise ComparisonArtifactError("observer_comparison_missing_field")
    return payload


def _string(value: object, name: str = "value") -> str:
    return _token(name, value)


def _optional_string(value: object, name: str = "value") -> str | None:
    if value is None:
        return None
    return _token(name, value)


def _list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    return value


def _enum[E: StrEnum](value: object, expected: type[E]) -> E:
    if not isinstance(value, str):
        raise ComparisonArtifactError("observer_comparison_invalid_value")
    try:
        return expected(value)
    except ValueError as exc:
        raise ComparisonArtifactError("observer_comparison_invalid_value") from exc


def _source_from(value: object) -> ComparisonSourceRef:
    data = _exact(value, _SOURCE_KEYS)
    return ComparisonSourceRef(
        name=_string(data["name"], "name"),
        digest=_string(data["digest"], "digest"),
        status=_string(data["status"], "status"),
    )


def _scope_from(value: object) -> ComparisonScope:
    data = _exact(value, _SCOPE_KEYS)
    return ComparisonScope(
        kind=_enum(data["kind"], ComparisonScopeKind),
        run_id=_string(data["run_id"], "run_id"),
        candidate_id=_optional_string(data["candidate_id"], "candidate_id"),
    )


def _indicator_from(value: object) -> ComparisonIndicator:
    data = _exact(value, _INDICATOR_KEYS)
    raw_scopes = _list(data["scope_kinds"])
    return ComparisonIndicator(
        indicator_id=_string(data["indicator_id"], "indicator_id"),
        family=_enum(data["family"], ComparisonFamily),
        unit=_string(data["unit"], "unit"),
        evidence_class=_enum(data["evidence_class"], ComparisonEvidenceClass),
        temporal_basis=_enum(data["temporal_basis"], ComparisonTemporalBasis),
        scope_kinds=tuple(_enum(item, ComparisonScopeKind) for item in raw_scopes),
        requires_stratum=data["requires_stratum"],  # type: ignore[arg-type]
        requires_shock=data["requires_shock"],  # type: ignore[arg-type]
    )


def _shock_from(value: object) -> ComparisonShock:
    data = _exact(value, _SHOCK_KEYS)
    return ComparisonShock(
        shock_id=_string(data["shock_id"], "shock_id"),
        tick=data["tick"],  # type: ignore[arg-type]
        kind=_string(data["kind"], "kind"),
        origin=_string(data["origin"], "origin"),
        event_token=_string(data["event_token"], "event_token"),
    )


def _stratum_from(value: object) -> ComparisonStratum | None:
    if value is None:
        return None
    data = _exact(value, _STRATUM_KEYS)
    return ComparisonStratum(
        kind=_string(data["kind"], "kind"),
        unit=_string(data["unit"], "unit"),
    )


def _sample_from(value: object) -> ComparisonSample:
    data = _exact(value, _SAMPLE_KEYS)
    return ComparisonSample(
        indicator_id=_string(data["indicator_id"], "indicator_id"),
        evidence_class=_enum(data["evidence_class"], ComparisonEvidenceClass),
        coverage=_enum(data["coverage"], ComparisonCoverage),
        reason=_enum(data["reason"], ComparisonReason),
        value=data["value"],  # type: ignore[arg-type]
        denominator=data["denominator"],  # type: ignore[arg-type]
        observed=data["observed"],  # type: ignore[arg-type]
        boundary=data["boundary"],  # type: ignore[arg-type]
        interval_start=data["interval_start"],  # type: ignore[arg-type]
        interval_end=data["interval_end"],  # type: ignore[arg-type]
        shock_id=_optional_string(data["shock_id"], "shock_id"),
        shock_offset=data["shock_offset"],  # type: ignore[arg-type]
        source_ref=_optional_string(data["source_ref"], "source_ref"),
    )


def _series_from(value: object) -> ComparisonSeries:
    data = _exact(value, _SERIES_KEYS)
    return ComparisonSeries(
        scope=_scope_from(data["scope"]),
        family=_enum(data["family"], ComparisonFamily),
        indicator_id=_string(data["indicator_id"], "indicator_id"),
        stratum=_stratum_from(data["stratum"]),
        shock_id=_optional_string(data["shock_id"], "shock_id"),
        samples=tuple(_sample_from(item) for item in _list(data["samples"])),
    )


def decode_comparison_snapshot(payload: bytes) -> ComparisonSnapshot:
    """Strictly decode one canonical projection and verify its revision."""
    data = _exact(_decode_value(payload), _SNAPSHOT_KEYS)
    coverage_data = _exact(data["coverage"], _COVERAGE_KEYS)
    snapshot = ComparisonSnapshot(
        schema_version=_string(data["schema_version"], "schema_version"),
        method_version=_string(data["method_version"], "method_version"),
        run_id=_string(data["run_id"], "run_id"),
        view=_enum(data["view"], ComparisonView),
        head_boundary=data["head_boundary"],  # type: ignore[arg-type]
        predecessor_commit_hash=_optional_string(
            data["predecessor_commit_hash"], "predecessor_commit_hash"
        ),
        source_manifest=tuple(
            _source_from(item) for item in _list(data["source_manifest"])
        ),
        scopes=tuple(_scope_from(item) for item in _list(data["scopes"])),
        indicators=tuple(_indicator_from(item) for item in _list(data["indicators"])),
        shocks=tuple(_shock_from(item) for item in _list(data["shocks"])),
        series=tuple(_series_from(item) for item in _list(data["series"])),
        coverage=ComparisonCoverageSummary(
            coverage=_enum(coverage_data["coverage"], ComparisonCoverage),
            observed=coverage_data["observed"],  # type: ignore[arg-type]
            expected=coverage_data["expected"],  # type: ignore[arg-type]
        ),
        revision=_string(data["revision"], "revision"),
    )
    if encode_comparison_snapshot(snapshot) != bytes(payload):
        raise ComparisonArtifactError("observer_comparison_digest_mismatch")
    return snapshot
