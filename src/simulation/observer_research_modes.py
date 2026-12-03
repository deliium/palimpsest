"""Detached contracts for the read-only ``observer-research-modes-v1`` sidecar.

The module is deliberately wire-independent.  It owns the closed family
vocabulary, evidence classes, availability states and the data-minimized row
contracts that the API projects.  No Pydantic model, FastAPI type, replay engine
or private world object is referenced here.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

__all__ = [
    "DEFAULT_RESEARCH_WINDOW_TICKS",
    "MAX_RESEARCH_PAGE_BYTES",
    "MAX_RESEARCH_RECEIPTS",
    "MAX_RESEARCH_ROWS",
    "MAX_RESEARCH_WINDOW_TICKS",
    "OBSERVER_RESEARCH_MODES_PROTOCOL",
    "OBSERVER_RESEARCH_MODES_SCHEMA",
    "EcologyChangeRow",
    "EcologyDisasterRow",
    "EpidemicInfectionRow",
    "EpidemicSpreadRow",
    "EpidemicSymptomRow",
    "ObserverResearchAvailability",
    "ObserverResearchEvidenceClass",
    "ObserverResearchFamily",
    "ObserverResearchRow",
    "ResearchBudgetExceeded",
    "ResearchModeProjection",
    "ResearchModeSelection",
    "ScienceDiffusionRow",
    "ScienceHypothesisRow",
    "ScienceModelRow",
    "ScienceTheoryRow",
    "compute_research_revision",
    "history_families",
]

OBSERVER_RESEARCH_MODES_PROTOCOL: Final[str] = "observer-research-modes-v1"
OBSERVER_RESEARCH_MODES_SCHEMA: Final[str] = "observer-research-mode-v1"
MAX_RESEARCH_ROWS: Final[int] = 25
MAX_RESEARCH_PAGE_BYTES: Final[int] = 256 * 1024
DEFAULT_RESEARCH_WINDOW_TICKS: Final[int] = 32
MAX_RESEARCH_WINDOW_TICKS: Final[int] = 32
MAX_RESEARCH_RECEIPTS: Final[int] = 10_000
_REVISION_VERSION: Final[str] = "observer-research-mode-revision-v1"


class ObserverResearchFamily(StrEnum):
    """Closed families served by the research-mode sidecar."""

    SCIENCE_HYPOTHESES = "science_hypotheses"
    SCIENCE_MODELS = "science_models"
    SCIENCE_DIFFUSION = "science_diffusion"
    SCIENCE_THEORIES = "science_theories"
    EPIDEMIC_INFECTIONS = "epidemic_infections"
    EPIDEMIC_SYMPTOMS = "epidemic_symptoms"
    EPIDEMIC_SPREAD = "epidemic_spread"
    ECOLOGY_CHANGES = "ecology_changes"
    ECOLOGY_DISASTERS = "ecology_disasters"


class ObserverResearchEvidenceClass(StrEnum):
    """Authority label carried beside every row."""

    OBJECTIVE = "objective"
    SUBJECTIVE_EVIDENCE = "subjective_evidence"
    ANALYTICAL = "analytical"
    RESTRICTED_OBJECTIVE = "restricted_objective"


class ObserverResearchAvailability(StrEnum):
    """Explicit availability; absence never stands in for zero evidence."""

    AVAILABLE = "available"
    PARTIAL = "partial"
    DISABLED = "disabled"
    NOT_CAPTURED = "not_captured"
    BOUNDARY_UNAVAILABLE = "boundary_unavailable"


_EVIDENCE_CLASS: Final[dict[ObserverResearchFamily, ObserverResearchEvidenceClass]] = {
    ObserverResearchFamily.SCIENCE_HYPOTHESES: (
        ObserverResearchEvidenceClass.SUBJECTIVE_EVIDENCE
    ),
    ObserverResearchFamily.SCIENCE_MODELS: (
        ObserverResearchEvidenceClass.SUBJECTIVE_EVIDENCE
    ),
    ObserverResearchFamily.SCIENCE_DIFFUSION: (
        ObserverResearchEvidenceClass.ANALYTICAL
    ),
    ObserverResearchFamily.SCIENCE_THEORIES: (
        ObserverResearchEvidenceClass.ANALYTICAL
    ),
    ObserverResearchFamily.EPIDEMIC_INFECTIONS: (
        ObserverResearchEvidenceClass.RESTRICTED_OBJECTIVE
    ),
    ObserverResearchFamily.EPIDEMIC_SYMPTOMS: (
        ObserverResearchEvidenceClass.RESTRICTED_OBJECTIVE
    ),
    ObserverResearchFamily.EPIDEMIC_SPREAD: (
        ObserverResearchEvidenceClass.RESTRICTED_OBJECTIVE
    ),
    ObserverResearchFamily.ECOLOGY_CHANGES: ObserverResearchEvidenceClass.OBJECTIVE,
    ObserverResearchFamily.ECOLOGY_DISASTERS: ObserverResearchEvidenceClass.OBJECTIVE,
}

_HISTORY: Final[frozenset[ObserverResearchFamily]] = frozenset(
    {
        ObserverResearchFamily.EPIDEMIC_SYMPTOMS,
        ObserverResearchFamily.EPIDEMIC_SPREAD,
        ObserverResearchFamily.ECOLOGY_CHANGES,
        ObserverResearchFamily.ECOLOGY_DISASTERS,
    }
)


def history_families() -> frozenset[ObserverResearchFamily]:
    """Return the families that read a verified receipt window."""

    return _HISTORY


def evidence_class(family: ObserverResearchFamily) -> ObserverResearchEvidenceClass:
    if type(family) is not ObserverResearchFamily:
        raise TypeError("family must be ObserverResearchFamily")
    return _EVIDENCE_CLASS[family]


def _token(value: object, name: str, *, maximum: int = 256) -> str:
    if type(value) is not str or not value or len(value) > maximum:
        raise ValueError(f"{name}_invalid")
    if any(ord(ch) < 0x21 or ord(ch) > 0x7E for ch in value):
        raise ValueError(f"{name}_invalid")
    return value


def _optional_token(value: object, name: str, *, maximum: int = 128) -> str | None:
    if value is None or value == "":
        return None
    return _token(value, name, maximum=maximum)


def _count(value: object, name: str) -> int:
    if isinstance(value, bool) or type(value) is not int or value < 0:
        raise ValueError(f"{name}_invalid")
    return value


def _finite(value: object, name: str) -> float:
    if isinstance(value, bool) or type(value) not in {int, float}:
        raise ValueError(f"{name}_invalid")
    parsed = float(cast(int | float, value))
    if not math.isfinite(parsed):
        raise ValueError(f"{name}_invalid")
    return parsed


def _tenths(value: object, name: str) -> int:
    parsed = _count(value, name)
    if parsed > 10_000:
        raise ValueError(f"{name}_invalid")
    return parsed


def _enum(value: object, name: str, allowed: frozenset[str]) -> str:
    if type(value) is not str or value not in allowed:
        raise ValueError(f"{name}_invalid")
    return value


def compute_research_revision(
    *,
    run_id: str,
    family: ObserverResearchFamily,
    boundary: int,
    window_start: int | None,
    limit: int,
    projection_fingerprint: str,
) -> str:
    """Hash the exact authorized scope and projection without exposing inputs."""

    payload = {
        "v": _REVISION_VERSION,
        "schema": OBSERVER_RESEARCH_MODES_SCHEMA,
        "run_id": run_id,
        "family": family.value,
        "boundary": boundary,
        "window_start": window_start,
        "limit": limit,
        "projection": projection_fingerprint,
    }
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class ScienceHypothesisRow:
    row_id: str
    hypothesis_token: str
    status: str
    window_index: int
    declared_location_id: str | None = None
    coverage: str = "complete"

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.hypothesis_token, "hypothesis_token")
        _token(self.status, "status", maximum=64)
        _count(self.window_index, "window_index")
        _optional_token(self.declared_location_id, "declared_location_id")
        _token(self.coverage, "coverage", maximum=32)


@dataclass(frozen=True, slots=True)
class ScienceModelRow:
    row_id: str
    owner_token: str
    model_token: str
    lifecycle: str

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.owner_token, "owner_token")
        _token(self.model_token, "model_token")
        _token(self.lifecycle, "lifecycle", maximum=64)


@dataclass(frozen=True, slots=True)
class ScienceDiffusionRow:
    row_id: str
    source_ref: str
    target_ref: str
    stage: str
    transformation: str
    confirmation_boundary: int
    coverage: str

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.source_ref, "source_ref")
        _token(self.target_ref, "target_ref")
        _token(self.stage, "stage", maximum=64)
        _token(self.transformation, "transformation", maximum=64)
        _count(self.confirmation_boundary, "confirmation_boundary")
        _token(self.coverage, "coverage", maximum=32)


@dataclass(frozen=True, slots=True)
class ScienceTheoryRow:
    row_id: str
    theory_ref: str
    support_type: str
    stance: str | None
    supporter_ref: str | None
    window_start: int
    window_end: int
    coverage: str

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.theory_ref, "theory_ref")
        _token(self.support_type, "support_type", maximum=64)
        _optional_token(self.stance, "stance", maximum=64)
        _optional_token(self.supporter_ref, "supporter_ref")
        _count(self.window_start, "window_start")
        _count(self.window_end, "window_end")
        if self.window_end < self.window_start:
            raise ValueError("window_invalid")
        _token(self.coverage, "coverage", maximum=32)


@dataclass(frozen=True, slots=True)
class EpidemicInfectionRow:
    row_id: str
    body_id: str
    phase: str
    location_id: str | None

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.body_id, "body_id")
        _enum(self.phase, "phase", frozenset({"latent", "active", "immune"}))
        _optional_token(self.location_id, "location_id")


@dataclass(frozen=True, slots=True)
class EpidemicSymptomRow:
    row_id: str
    body_id: str
    transition: str
    receipt_tick: int
    location_id: str | None

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _token(self.body_id, "body_id")
        _enum(
            self.transition,
            "transition",
            frozenset({"onset", "end", "state_removed"}),
        )
        _count(self.receipt_tick, "receipt_tick")
        _optional_token(self.location_id, "location_id")


@dataclass(frozen=True, slots=True)
class EpidemicSpreadRow:
    row_id: str
    receipt_tick: int
    new_latent_count: int
    activation_count: int
    immunity_count: int

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _count(self.receipt_tick, "receipt_tick")
        _count(self.new_latent_count, "new_latent_count")
        _count(self.activation_count, "activation_count")
        _count(self.immunity_count, "immunity_count")


@dataclass(frozen=True, slots=True)
class EcologyChangeRow:
    row_id: str
    receipt_tick: int
    resource_id: str
    location_id: str | None
    change_kind: str
    resulting_quantity: float | None = None
    before_damage_tenths: int | None = None
    after_damage_tenths: int | None = None
    start_tenths: int | None = None
    post_action_tenths: int | None = None
    regenerated_tenths: int | None = None

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _count(self.receipt_tick, "receipt_tick")
        _token(self.resource_id, "resource_id")
        _optional_token(self.location_id, "location_id")
        kind = _enum(
            self.change_kind,
            "change_kind",
            frozenset({"depleted", "recovered", "capacity_damage", "pressure"}),
        )
        if kind in {"depleted", "recovered"}:
            if self.resulting_quantity is None:
                raise ValueError("resulting_quantity_missing")
            _finite(self.resulting_quantity, "resulting_quantity")
        elif kind == "capacity_damage":
            if self.before_damage_tenths is None or self.after_damage_tenths is None:
                raise ValueError("damage_missing")
            _tenths(self.before_damage_tenths, "before_damage_tenths")
            _tenths(self.after_damage_tenths, "after_damage_tenths")
        else:
            if (
                self.start_tenths is None
                or self.post_action_tenths is None
                or self.regenerated_tenths is None
            ):
                raise ValueError("pressure_missing")
            _tenths(self.start_tenths, "start_tenths")
            _tenths(self.post_action_tenths, "post_action_tenths")
            _tenths(self.regenerated_tenths, "regenerated_tenths")


@dataclass(frozen=True, slots=True)
class EcologyDisasterRow:
    row_id: str
    receipt_tick: int
    disaster_kind: str
    outcome: str
    target_kind: str
    location_id: str | None
    resource_id: str | None = None
    infrastructure_kind: str | None = None
    asset_id: str | None = None
    quantity_before_tenths: int | None = None
    quantity_after_tenths: int | None = None
    damage_before_tenths: int | None = None
    damage_after_tenths: int | None = None

    def __post_init__(self) -> None:
        _token(self.row_id, "row_id")
        _count(self.receipt_tick, "receipt_tick")
        _enum(
            self.disaster_kind,
            "disaster_kind",
            frozenset(
                {
                    "flood_like",
                    "fire",
                    "drought",
                    "resource_collapse",
                    "infrastructure_destruction",
                }
            ),
        )
        _enum(
            self.outcome,
            "outcome",
            frozenset(
                {
                    "applied",
                    "no_effect",
                    "weather_ineligible",
                    "no_live_asset",
                    "asset_ambiguous",
                }
            ),
        )
        target_kind = _enum(
            self.target_kind,
            "target_kind",
            frozenset({"resource", "infrastructure", "location"}),
        )
        _optional_token(self.location_id, "location_id")
        _optional_token(self.resource_id, "resource_id")
        _optional_token(self.infrastructure_kind, "infrastructure_kind", maximum=64)
        _optional_token(self.asset_id, "asset_id")
        if target_kind == "resource" and self.resource_id is None:
            raise ValueError("resource_id_missing")
        if target_kind == "infrastructure" and self.infrastructure_kind is None:
            raise ValueError("infrastructure_kind_missing")
        for name in (
            "quantity_before_tenths",
            "quantity_after_tenths",
            "damage_before_tenths",
            "damage_after_tenths",
        ):
            value = getattr(self, name)
            if value is not None:
                _tenths(value, name)


@dataclass(frozen=True, slots=True)
class ResearchModeSelection:
    """Opt-in request for one detached research projection during replay."""

    family: ObserverResearchFamily

    def __post_init__(self) -> None:
        if type(self.family) is not ObserverResearchFamily:
            raise TypeError("family must be ObserverResearchFamily")


@dataclass(frozen=True, slots=True)
class ResearchModeProjection:
    """Detached projection returned by the verified research replay seam."""

    availability: ObserverResearchAvailability
    reason: str
    rows: tuple[object, ...]
    source_fingerprint: str

    def __post_init__(self) -> None:
        if type(self.availability) is not ObserverResearchAvailability:
            raise TypeError("availability must be ObserverResearchAvailability")
        if type(self.reason) is not str or not self.reason:
            raise ValueError("research_reason_invalid")
        if type(self.rows) is not tuple:
            raise TypeError("rows must be a tuple")
        if (
            type(self.source_fingerprint) is not str
            or len(self.source_fingerprint) != 64
        ):
            raise ValueError("research_fingerprint_invalid")


class ResearchBudgetExceeded(ValueError):
    """The verified receipt window exceeded the bounded research budget."""

    def __init__(self) -> None:
        super().__init__("observer_research_budget_exceeded")


ObserverResearchRow = (
    ScienceHypothesisRow
    | ScienceModelRow
    | ScienceDiffusionRow
    | ScienceTheoryRow
    | EpidemicInfectionRow
    | EpidemicSymptomRow
    | EpidemicSpreadRow
    | EcologyChangeRow
    | EcologyDisasterRow
)
