"""Detached institutional-network evidence contracts (analysis-only).

Frozen narrow input models. No experiments or runner orchestration imports.
Trusted capture projects finalized receipts into these shapes after ordinary
execution; pure validation stays silent aside from safe reason codes.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from analysis.organization_contract import (
    OrganizationAnalysisError,
    require_organization_id,
)
from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "INSTITUTION_NETWORK_TOKEN_HEX_LEN",
    "INSTITUTION_NETWORK_TOKEN_NAMESPACE",
    "INSTITUTION_NETWORK_TOKEN_PREFIX",
    "MAX_INSTITUTION_NETWORK_ACTORS",
    "MAX_INSTITUTION_NETWORK_ATTRIBUTION_ROWS",
    "MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS",
    "MAX_INSTITUTION_NETWORK_HORIZON",
    "MAX_INSTITUTION_NETWORK_NODES",
    "MAX_INSTITUTION_NETWORK_PAIRED_TRIALS",
    "MAX_INSTITUTION_NETWORK_PROVIDER_SLOT_INCIDENCES",
    "MAX_INSTITUTION_NETWORK_USES",
    "MAX_INSTITUTION_NETWORK_WITNESSES",
    "InstitutionCoverageStatus",
    "InstitutionLane",
    "InstitutionLaneCoverage",
    "InstitutionLoss",
    "InstitutionLossBasis",
    "InstitutionNetworkEvidence",
    "InstitutionNetworkEvidenceError",
    "InstitutionRequirementSupport",
    "InstitutionRequirementWitness",
    "InstitutionSourceCoverageReason",
    "InstitutionUse",
    "derive_institution_network_token",
    "derive_institution_use_key",
    "require_institution_network_token",
    "validate_institution_network_evidence",
]

MAX_INSTITUTION_NETWORK_HORIZON: Final[int] = 512
MAX_INSTITUTION_NETWORK_ACTORS: Final[int] = 128
MAX_INSTITUTION_NETWORK_NODES: Final[int] = 64
MAX_INSTITUTION_NETWORK_PROVIDER_SLOT_INCIDENCES: Final[int] = 512
MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS: Final[int] = 8_192
MAX_INSTITUTION_NETWORK_ATTRIBUTION_ROWS: Final[int] = 32_768
MAX_INSTITUTION_NETWORK_WITNESSES: Final[int] = 8_192
MAX_INSTITUTION_NETWORK_USES: Final[int] = 4_096
MAX_INSTITUTION_NETWORK_PAIRED_TRIALS: Final[int] = 16

INSTITUTION_NETWORK_TOKEN_NAMESPACE: Final[str] = "institution-networks.v1"
INSTITUTION_NETWORK_TOKEN_PREFIX: Final[str] = "inet-"
INSTITUTION_NETWORK_TOKEN_HEX_LEN: Final[int] = 16

_TOKEN_PATTERN: Final[re.Pattern[str]] = re.compile(
    rf"^{INSTITUTION_NETWORK_TOKEN_PREFIX}[0-9a-f]{{{INSTITUTION_NETWORK_TOKEN_HEX_LEN}}}$"
)
_TOKEN_DOMAINS: Final[frozenset[str]] = frozenset(
    {
        "witness",
        "use",
        "requirement",
        "loss",
        "occurrence",
        "producer",
        "paired_trial",
    }
)
_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "institution_networks_invalid_input",
        "institution_networks_invalid_integer",
        "institution_networks_invalid_token",
        "institution_networks_invalid_enum",
        "institution_networks_invalid_domain",
        "institution_networks_run_mismatch",
        "institution_networks_clock_mismatch",
        "institution_networks_duplicate_key",
        "institution_networks_conflict",
        "institution_networks_order",
        "institution_networks_cap_overflow",
        "institution_networks_coverage_invalid",
    }
)


class InstitutionNetworkEvidenceError(ValueError):
    """Fail-closed evidence validation error with a stable reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "institution_networks_invalid_input"
        return str(self.args[0])


class InstitutionLane(StrEnum):
    """Closed dependency lanes from committed institutional operations."""

    RESOURCES = "resources"
    RECORDS = "records"
    ROLES = "roles"
    SKILLS = "skills"
    SERVICES = "services"


class InstitutionCoverageStatus(StrEnum):
    """Lane coverage for a sealed evidence prefix."""

    COMPLETE = "complete"
    UNAVAILABLE = "unavailable"
    PARTIAL = "partial"


class InstitutionSourceCoverageReason(StrEnum):
    """Canonical reasons that degrade lane coverage."""

    CHANNEL_OFF = "channel_off"
    MISSING_SOURCE = "missing_source"
    AMBIGUOUS_ATTRIBUTION = "ambiguous_attribution"
    HISTORY_TRUNCATED = "history_truncated"
    BUDGET = "budget"
    CAPTURE_FAILURE = "capture_failure"


class InstitutionRequirementSupport(StrEnum):
    """How a requirement slot was qualified."""

    OBSERVED_MISSING_INPUT = "observed_missing_input"
    CONTROLLED_WITHHOLDING = "controlled_withholding"


class InstitutionLossBasis(StrEnum):
    """Observed interruption seed bases retained for follow-up."""

    LAST_EXECUTOR_DEATH = "last_executor_death"
    ORGANIZATION_WIDE_EXECUTOR_LOSS = "organization_wide_executor_loss"
    SCOPED_FUNCTION_INTERRUPTION = "scoped_function_interruption"


def derive_institution_network_token(domain: str, *parts: str) -> str:
    """Derive one run-scoped opaque token in an explicit digest domain."""

    if domain not in _TOKEN_DOMAINS:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_domain")
    if not parts:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_token")
    material: list[str] = []
    for part in parts:
        if type(part) is not str or not part:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_token")
        material.append(part)
    payload = "\x1f".join((INSTITUTION_NETWORK_TOKEN_NAMESPACE, domain, *material))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    token_hex = digest[:INSTITUTION_NETWORK_TOKEN_HEX_LEN]
    return f"{INSTITUTION_NETWORK_TOKEN_PREFIX}{token_hex}"


def require_institution_network_token(value: object) -> str:
    """Validate one exact opaque institutional-network token."""

    if type(value) is not str or _TOKEN_PATTERN.match(value) is None:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_token")
    return value


def _require_org_id(value: object) -> str:
    if type(value) is not str:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_token")
    try:
        return require_organization_id(value)
    except OrganizationAnalysisError as exc:
        raise InstitutionNetworkEvidenceError(
            "institution_networks_invalid_token"
        ) from exc


def derive_institution_use_key(
    *,
    lane: InstitutionLane,
    provider_id: str,
    consumer_id: str,
    requirement_key: str,
    source_occurrence_ids: Sequence[str],
) -> str:
    """Derive a stable use key from normalized endpoints and source occurrences."""

    if type(lane) is not InstitutionLane:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
    provider = _require_org_id(provider_id)
    consumer = _require_org_id(consumer_id)
    slot = _require_requirement_key(requirement_key)
    occurrences = _canonical_token_tuple(
        "source_occurrence_ids", source_occurrence_ids, allow_empty=False
    )
    return derive_institution_network_token(
        "use",
        lane.value,
        provider,
        consumer,
        slot,
        *occurrences,
    )


def _require_tick(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise InstitutionNetworkEvidenceError(
            "institution_networks_invalid_integer"
        ) from exc


def _require_text(name: str, value: object) -> str:
    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise InstitutionNetworkEvidenceError(
            "institution_networks_invalid_token"
        ) from exc


def _require_requirement_key(value: object) -> str:
    return _require_text("requirement_key", value)


def _canonical_token_tuple(
    name: str, values: Sequence[object], *, allow_empty: bool
) -> tuple[str, ...]:
    if type(values) is not tuple and not isinstance(values, Sequence):
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    if type(values) is str:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    tokens: list[str] = []
    seen: set[str] = set()
    for item in values:
        token = require_institution_network_token(item)
        if token in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(token)
        tokens.append(token)
    if not allow_empty and not tokens:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    return tuple(sorted(tokens))


def _canonical_reason_tuple(
    values: Sequence[object],
) -> tuple[InstitutionSourceCoverageReason, ...]:
    if type(values) is not tuple and not isinstance(values, Sequence):
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    if type(values) is str:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    reasons: list[InstitutionSourceCoverageReason] = []
    seen: set[InstitutionSourceCoverageReason] = set()
    for item in values:
        if type(item) is not InstitutionSourceCoverageReason:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        if item in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(item)
        reasons.append(item)
    return tuple(sorted(reasons, key=lambda reason: reason.value))


@dataclass(frozen=True, slots=True)
class InstitutionLaneCoverage:
    """Per-lane coverage for a sealed evidence prefix."""

    lane: InstitutionLane
    status: InstitutionCoverageStatus
    reasons: tuple[InstitutionSourceCoverageReason, ...]
    interval_start: int | None
    interval_end: int | None

    def __post_init__(self) -> None:
        if type(self.lane) is not InstitutionLane:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        if type(self.status) is not InstitutionCoverageStatus:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        object.__setattr__(self, "reasons", _canonical_reason_tuple(self.reasons))
        if self.status is InstitutionCoverageStatus.COMPLETE:
            if self.reasons:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
            if self.interval_start is None or self.interval_end is None:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
        elif self.status is InstitutionCoverageStatus.UNAVAILABLE:
            if not self.reasons:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
            if self.interval_start is not None or self.interval_end is not None:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
        else:
            if not self.reasons:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
            if self.interval_start is None or self.interval_end is None:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_coverage_invalid"
                )
        if self.interval_start is not None:
            start = _require_tick("interval_start", self.interval_start)
            object.__setattr__(self, "interval_start", start)
        if self.interval_end is not None:
            end = _require_tick("interval_end", self.interval_end)
            object.__setattr__(self, "interval_end", end)
        if (
            self.interval_start is not None
            and self.interval_end is not None
            and self.interval_start > self.interval_end
        ):
            raise InstitutionNetworkEvidenceError("institution_networks_clock_mismatch")


@dataclass(frozen=True, slots=True)
class InstitutionUse:
    """One receipt-backed provider → consumer use observation."""

    use_key: str
    provider_id: str
    consumer_id: str
    lane: InstitutionLane
    requirement_key: str
    source_tokens: tuple[str, ...]
    last_source_tick: int
    run_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "use_key", require_institution_network_token(self.use_key)
        )
        object.__setattr__(self, "provider_id", _require_org_id(self.provider_id))
        object.__setattr__(self, "consumer_id", _require_org_id(self.consumer_id))
        if type(self.lane) is not InstitutionLane:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        object.__setattr__(
            self, "requirement_key", _require_requirement_key(self.requirement_key)
        )
        object.__setattr__(
            self,
            "source_tokens",
            _canonical_token_tuple(
                "source_tokens", self.source_tokens, allow_empty=False
            ),
        )
        object.__setattr__(
            self,
            "last_source_tick",
            _require_tick("last_source_tick", self.last_source_tick),
        )
        object.__setattr__(self, "run_id", _require_text("run_id", self.run_id))
        expected = derive_institution_use_key(
            lane=self.lane,
            provider_id=self.provider_id,
            consumer_id=self.consumer_id,
            requirement_key=self.requirement_key,
            source_occurrence_ids=self.source_tokens,
        )
        if self.use_key != expected:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")


@dataclass(frozen=True, slots=True)
class InstitutionRequirementWitness:
    """Qualified necessity for one consumer requirement slot."""

    witness_key: str
    consumer_id: str
    lane: InstitutionLane
    requirement_key: str
    support: InstitutionRequirementSupport
    compatible_use_key: str
    denial_or_comparison_token: str
    source_tick: int
    run_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "witness_key", require_institution_network_token(self.witness_key)
        )
        object.__setattr__(self, "consumer_id", _require_org_id(self.consumer_id))
        if type(self.lane) is not InstitutionLane:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        object.__setattr__(
            self, "requirement_key", _require_requirement_key(self.requirement_key)
        )
        if type(self.support) is not InstitutionRequirementSupport:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        object.__setattr__(
            self,
            "compatible_use_key",
            require_institution_network_token(self.compatible_use_key),
        )
        object.__setattr__(
            self,
            "denial_or_comparison_token",
            require_institution_network_token(self.denial_or_comparison_token),
        )
        object.__setattr__(
            self, "source_tick", _require_tick("source_tick", self.source_tick)
        )
        object.__setattr__(self, "run_id", _require_text("run_id", self.run_id))
        expected = derive_institution_network_token(
            "requirement",
            self.lane.value,
            self.consumer_id,
            self.requirement_key,
            self.support.value,
            self.compatible_use_key,
            self.denial_or_comparison_token,
        )
        if self.witness_key != expected:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")


@dataclass(frozen=True, slots=True)
class InstitutionLoss:
    """Observed interruption or organization-wide seed for follow-up."""

    loss_key: str
    node_id: str
    tick: int
    basis: InstitutionLossBasis
    source_tokens: tuple[str, ...]
    run_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "loss_key", require_institution_network_token(self.loss_key)
        )
        object.__setattr__(self, "node_id", _require_org_id(self.node_id))
        object.__setattr__(self, "tick", _require_tick("tick", self.tick))
        if type(self.basis) is not InstitutionLossBasis:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_enum")
        object.__setattr__(
            self,
            "source_tokens",
            _canonical_token_tuple(
                "source_tokens", self.source_tokens, allow_empty=False
            ),
        )
        object.__setattr__(self, "run_id", _require_text("run_id", self.run_id))
        expected = derive_institution_network_token(
            "loss",
            self.node_id,
            str(self.tick),
            self.basis.value,
            *self.source_tokens,
        )
        if self.loss_key != expected:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")


@dataclass(frozen=True, slots=True)
class InstitutionNetworkEvidence:
    """Sealed finalized prefix ready for detached network reduction."""

    run_id: str
    config_fingerprint: str
    finalized_high_water_tick: int
    lane_coverage: tuple[InstitutionLaneCoverage, ...]
    uses: tuple[InstitutionUse, ...]
    requirements: tuple[InstitutionRequirementWitness, ...]
    losses: tuple[InstitutionLoss, ...]
    actor_count: int
    buffered_event_count: int
    attribution_row_count: int
    paired_trial_count: int
    seal_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _require_text("run_id", self.run_id))
        object.__setattr__(
            self,
            "config_fingerprint",
            _require_text("config_fingerprint", self.config_fingerprint),
        )
        object.__setattr__(
            self,
            "finalized_high_water_tick",
            _require_tick("finalized_high_water_tick", self.finalized_high_water_tick),
        )
        object.__setattr__(
            self, "actor_count", _require_tick("actor_count", self.actor_count)
        )
        object.__setattr__(
            self,
            "buffered_event_count",
            _require_tick("buffered_event_count", self.buffered_event_count),
        )
        object.__setattr__(
            self,
            "attribution_row_count",
            _require_tick("attribution_row_count", self.attribution_row_count),
        )
        object.__setattr__(
            self,
            "paired_trial_count",
            _require_tick("paired_trial_count", self.paired_trial_count),
        )
        if self.seal_reason is not None:
            object.__setattr__(
                self, "seal_reason", _require_text("seal_reason", self.seal_reason)
            )
        if type(self.lane_coverage) is not tuple:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if type(self.uses) is not tuple:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if type(self.requirements) is not tuple:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if type(self.losses) is not tuple:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        object.__setattr__(
            self,
            "lane_coverage",
            _canonical_lane_coverage(self.lane_coverage),
        )
        object.__setattr__(self, "uses", _canonical_uses(self.uses))
        object.__setattr__(
            self, "requirements", _canonical_requirements(self.requirements)
        )
        object.__setattr__(self, "losses", _canonical_losses(self.losses))
        validate_institution_network_evidence(self)


def _canonical_lane_coverage(
    rows: Sequence[InstitutionLaneCoverage],
) -> tuple[InstitutionLaneCoverage, ...]:
    if len(rows) != len(InstitutionLane):
        raise InstitutionNetworkEvidenceError("institution_networks_coverage_invalid")
    seen: set[InstitutionLane] = set()
    ordered: list[InstitutionLaneCoverage] = []
    for row in sorted(rows, key=lambda item: item.lane.value):
        if type(row) is not InstitutionLaneCoverage:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if row.lane in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(row.lane)
        ordered.append(row)
    if seen != set(InstitutionLane):
        raise InstitutionNetworkEvidenceError("institution_networks_coverage_invalid")
    return tuple(ordered)


def _canonical_uses(rows: Sequence[InstitutionUse]) -> tuple[InstitutionUse, ...]:
    ordered = sorted(
        rows,
        key=lambda row: (
            row.lane.value,
            row.provider_id,
            row.consumer_id,
            row.requirement_key,
            row.use_key,
        ),
    )
    seen: set[str] = set()
    for row in ordered:
        if type(row) is not InstitutionUse:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if row.use_key in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(row.use_key)
    return tuple(ordered)


def _canonical_requirements(
    rows: Sequence[InstitutionRequirementWitness],
) -> tuple[InstitutionRequirementWitness, ...]:
    ordered = sorted(
        rows,
        key=lambda row: (
            row.lane.value,
            row.consumer_id,
            row.requirement_key,
            row.support.value,
            row.witness_key,
        ),
    )
    seen: set[str] = set()
    for row in ordered:
        if type(row) is not InstitutionRequirementWitness:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if row.witness_key in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(row.witness_key)
    return tuple(ordered)


def _canonical_losses(rows: Sequence[InstitutionLoss]) -> tuple[InstitutionLoss, ...]:
    ordered = sorted(
        rows,
        key=lambda row: (row.tick, row.node_id, row.basis.value, row.loss_key),
    )
    seen: set[str] = set()
    for row in ordered:
        if type(row) is not InstitutionLoss:
            raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
        if row.loss_key in seen:
            raise InstitutionNetworkEvidenceError("institution_networks_duplicate_key")
        seen.add(row.loss_key)
    return tuple(ordered)


def validate_institution_network_evidence(evidence: InstitutionNetworkEvidence) -> None:
    """Validate sealed evidence identity, clocks, caps and cross-references."""

    if evidence.finalized_high_water_tick > MAX_INSTITUTION_NETWORK_HORIZON:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    if evidence.actor_count > MAX_INSTITUTION_NETWORK_ACTORS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    if evidence.buffered_event_count > MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    if evidence.attribution_row_count > MAX_INSTITUTION_NETWORK_ATTRIBUTION_ROWS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    if evidence.paired_trial_count > MAX_INSTITUTION_NETWORK_PAIRED_TRIALS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    if len(evidence.uses) > MAX_INSTITUTION_NETWORK_USES:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")
    witness_total = (
        len(evidence.uses) + len(evidence.requirements) + len(evidence.losses)
    )
    if witness_total > MAX_INSTITUTION_NETWORK_WITNESSES:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    use_by_key: dict[str, InstitutionUse] = {}
    nodes: set[str] = set()
    for use in evidence.uses:
        if use.run_id != evidence.run_id:
            raise InstitutionNetworkEvidenceError("institution_networks_run_mismatch")
        if use.last_source_tick > evidence.finalized_high_water_tick:
            raise InstitutionNetworkEvidenceError("institution_networks_clock_mismatch")
        use_by_key[use.use_key] = use
        nodes.add(use.provider_id)
        nodes.add(use.consumer_id)

    for requirement in evidence.requirements:
        if requirement.run_id != evidence.run_id:
            raise InstitutionNetworkEvidenceError("institution_networks_run_mismatch")
        if requirement.source_tick > evidence.finalized_high_water_tick:
            raise InstitutionNetworkEvidenceError("institution_networks_clock_mismatch")
        compatible = use_by_key.get(requirement.compatible_use_key)
        if compatible is None:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")
        if compatible.consumer_id != requirement.consumer_id:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")
        if compatible.lane is not requirement.lane:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")
        if compatible.requirement_key != requirement.requirement_key:
            raise InstitutionNetworkEvidenceError("institution_networks_conflict")
        nodes.add(requirement.consumer_id)

    for loss in evidence.losses:
        if loss.run_id != evidence.run_id:
            raise InstitutionNetworkEvidenceError("institution_networks_run_mismatch")
        if loss.tick > evidence.finalized_high_water_tick:
            raise InstitutionNetworkEvidenceError("institution_networks_clock_mismatch")
        nodes.add(loss.node_id)

    if len(nodes) > MAX_INSTITUTION_NETWORK_NODES:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    for coverage in evidence.lane_coverage:
        if coverage.interval_end is not None:
            if coverage.interval_end > evidence.finalized_high_water_tick:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_clock_mismatch"
                )
        if coverage.status is InstitutionCoverageStatus.COMPLETE:
            # Complete with zero uses is captured-empty, never unknown-empty.
            continue
