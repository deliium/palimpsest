"""Immutable contracts for the V4-67 open-ended civilizations benchmark.

These documents are research-sidecar metadata only.  They never grant world
authority, install research outcomes into cognition, change a runner/result
schema, or treat an unqualified endpoint as a measured zero.  Execution,
evidence, phenomenon, coverage and publication remain separate fields so a
legal null cannot be confused with a missing observation.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from simulation.generational_seeds import canonical_sha256
from world.identifiers import require_stable_id

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_models"
)

OPEN_ENDED_SUITE_ID: Final[str] = "v4-67-open-ended-civilizations-benchmark"
OPEN_ENDED_SUITE_VERSION: Final[int] = 1
OPEN_ENDED_CONTROLLED_CASE_COUNT: Final[int] = 27
OPEN_ENDED_HISTORY_CASE_ID: Final[str] = "open-ended-history"
OPEN_ENDED_MECHANISM_SEED: Final[int] = 23
OPEN_ENDED_RESEARCH_SEEDS: Final[tuple[int, ...]] = (11, 23, 37, 53, 71)
OPEN_ENDED_TWIN_SEED: Final[int] = 23

OPEN_ENDED_MANIFEST_SCHEMA_ID: Final[str] = "open-ended-benchmark-manifest-v1"
OPEN_ENDED_CELL_SCHEMA_ID: Final[str] = "open-ended-benchmark-cell-v1"
OPEN_ENDED_REPORT_SCHEMA_ID: Final[str] = "open-ended-benchmark-report-v1"
OPEN_ENDED_QUALIFICATION_SCHEMA_ID: Final[str] = "open-ended-benchmark-qualification-v1"

CONTROLLED_HORIZON_TICKS: Final[int] = 192
AUTONOMOUS_HORIZON_TICKS: Final[int] = 384
HISTORY_HORIZON_TICKS: Final[int] = 1_024


class OpenEndedBenchmarkError(ValueError):
    """Fail-closed benchmark contract validation with a stable code."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = code
        super().__init__(message or code)
        _LOG.error("open_ended_benchmark_invalid reason_code=%s", code)


class OpenEndedProfile(StrEnum):
    """Predeclared profile roster."""

    MECHANISM = "mechanism"
    RESEARCH = "research"


class OpenEndedLane(StrEnum):
    """Controlled versus unassisted research lane."""

    MECHANISM = "mechanism"
    RESEARCH = "research"


class OpenEndedExecutionPolicy(StrEnum):
    """How an arm is allowed to be driven."""

    MECHANISM = "mechanism"
    AUTONOMOUS = "autonomous"
    DECLARED_TREATMENT = "declared_treatment"


class OpenEndedDomain(StrEnum):
    """Closed request-domain registry."""

    ORGANIZATIONS = "organizations"
    RULES = "rules"
    INTER_SOCIETY = "inter_society"
    ECONOMY = "economy"
    SCIENCE = "science"
    DISEASE = "disease"
    ECOLOGY = "ecology"
    SHOCKS = "shocks"
    HISTORY = "history"


class OpenEndedAuthority(StrEnum):
    """Authority that owns a check's evidence."""

    OBJECTIVE_WORLD = "objective_world"
    OWNER_SCOPED = "owner_scoped"
    DETACHED_ANALYSIS = "detached_analysis"
    PRESENTATION_ONLY = "presentation_only"


class OpenEndedSourceKind(StrEnum):
    """Qualified evidence channel backing one check."""

    OBJECTIVE_EVENT = "objective_event"
    REPLAY = "replay"
    OWNER_LEDGER = "owner_ledger"
    ANALYTICAL_REPORT = "analytical_report"
    CAPTURE = "capture"
    BROWSER = "browser"
    AUDIT = "audit"


class OpenEndedExecutionStatus(StrEnum):
    """Operational status, independent from evidence."""

    PENDING = "pending"
    INTERRUPTED = "interrupted"
    FAILED = "failed"
    COMPLETED = "completed"


class OpenEndedEvidence(StrEnum):
    """Completeness of retained source evidence."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class OpenEndedCoverage(StrEnum):
    """Whether the declared opportunity was actually exercised."""

    EXERCISED = "exercised"
    NOT_EXERCISED = "not_exercised"
    NOT_APPLICABLE = "not_applicable"


class OpenEndedCheckStatus(StrEnum):
    """Check outcome; absence remains a legal research observation."""

    PASS = "pass"
    FAIL = "fail"
    OBSERVED = "observed"
    NOT_OBSERVED = "not_observed"
    UNAVAILABLE = "unavailable"


class OpenEndedQualificationStatus(StrEnum):
    """Release-row status."""

    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    UNEXECUTED = "unexecuted"
    DIAGNOSTIC = "diagnostic"


def _require_bool(name: str, value: object) -> bool:
    if type(value) is not bool:
        raise OpenEndedBenchmarkError("invalid_boolean", f"{name} must be bool")
    return value


def _require_int(name: str, value: object, *, minimum: int = 0) -> int:
    if type(value) is not int or isinstance(value, bool):
        raise OpenEndedBenchmarkError("invalid_integer", f"{name} must be int")
    if value < minimum:
        raise OpenEndedBenchmarkError("invalid_integer", f"{name} must be >= {minimum}")
    return value


def _require_text(name: str, value: object) -> str:
    if type(value) is not str or not value.strip():
        raise OpenEndedBenchmarkError("invalid_text", f"{name} must be non-empty str")
    return value


def _ordered_str_tuple(
    name: str, value: object, *, allow_empty: bool = False
) -> tuple[str, ...]:
    if isinstance(value, (set, frozenset)):
        raise OpenEndedBenchmarkError(f"unordered_{name}", f"{name} must be ordered")
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise OpenEndedBenchmarkError(f"invalid_{name}", f"{name} must be a sequence")
    items = tuple(value)
    if not items and not allow_empty:
        raise OpenEndedBenchmarkError(f"empty_{name}", f"{name} must be non-empty")
    for item in items:
        if type(item) is not str or not item.strip():
            raise OpenEndedBenchmarkError(
                f"invalid_{name}_entry", f"{name} entries must be non-empty str"
            )
        require_stable_id(name, item)
    if len(set(items)) != len(items):
        raise OpenEndedBenchmarkError(
            f"duplicate_{name}", f"{name} entries must be unique"
        )
    return items


def _ordered_int_tuple(name: str, value: object) -> tuple[int, ...]:
    if isinstance(value, (set, frozenset)):
        raise OpenEndedBenchmarkError(f"unordered_{name}", f"{name} must be ordered")
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise OpenEndedBenchmarkError(f"invalid_{name}", f"{name} must be a sequence")
    items = tuple(_require_int("seed", item, minimum=1) for item in value)
    if len(set(items)) != len(items):
        raise OpenEndedBenchmarkError(
            f"duplicate_{name}", f"{name} entries must be unique"
        )
    return items


def _ordered_typed_tuple[T](
    name: str, value: object, enum_type: type[T], *, allow_empty: bool = False
) -> tuple[T, ...]:
    if isinstance(value, (set, frozenset)):
        raise OpenEndedBenchmarkError(f"unordered_{name}", f"{name} must be ordered")
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise OpenEndedBenchmarkError(f"invalid_{name}", f"{name} must be a sequence")
    items = tuple(value)
    if not items and not allow_empty:
        raise OpenEndedBenchmarkError(f"empty_{name}", f"{name} must be non-empty")
    for item in items:
        if type(item) is not enum_type:
            raise OpenEndedBenchmarkError(
                f"invalid_{name}_entry", f"{name} entries must be {enum_type.__name__}"
            )
    if len(set(items)) != len(items):
        raise OpenEndedBenchmarkError(
            f"duplicate_{name}", f"{name} entries must be unique"
        )
    return items


@dataclass(frozen=True, slots=True)
class OpenEndedCheckDefinition:
    """Frozen predeclared check and its native evidence authority."""

    check_id: str
    case_id: str
    authority: OpenEndedAuthority
    source_kind: OpenEndedSourceKind
    description: str
    requires_capture: bool = False
    negative_control: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "check_id", require_stable_id("check_id", self.check_id)
        )
        object.__setattr__(self, "case_id", require_stable_id("case_id", self.case_id))
        if type(self.authority) is not OpenEndedAuthority:
            raise OpenEndedBenchmarkError(
                "invalid_authority", "authority must be OpenEndedAuthority"
            )
        if type(self.source_kind) is not OpenEndedSourceKind:
            raise OpenEndedBenchmarkError(
                "invalid_source_kind", "source_kind must be OpenEndedSourceKind"
            )
        object.__setattr__(
            self, "description", _require_text("description", self.description)
        )
        object.__setattr__(
            self,
            "requires_capture",
            _require_bool("requires_capture", self.requires_capture),
        )
        object.__setattr__(
            self,
            "negative_control",
            _require_bool("negative_control", self.negative_control),
        )


@dataclass(frozen=True, slots=True)
class OpenEndedVariant:
    """One frozen executable variant of a case."""

    variant_id: str
    lane: OpenEndedLane
    execution_policy: OpenEndedExecutionPolicy
    fixture_id: str
    config_builder_id: str
    opportunity_id: str
    horizon_ticks: int
    required_checks: tuple[str, ...]
    negative_controls: tuple[str, ...] = ()
    seeds: tuple[int, ...] = ()
    declared_treatment: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "variant_id", require_stable_id("variant_id", self.variant_id)
        )
        if type(self.lane) is not OpenEndedLane:
            raise OpenEndedBenchmarkError("invalid_lane", "lane must be known")
        if type(self.execution_policy) is not OpenEndedExecutionPolicy:
            raise OpenEndedBenchmarkError(
                "invalid_execution_policy", "execution_policy must be known"
            )
        object.__setattr__(
            self, "fixture_id", require_stable_id("fixture_id", self.fixture_id)
        )
        object.__setattr__(
            self,
            "config_builder_id",
            require_stable_id("config_builder_id", self.config_builder_id),
        )
        object.__setattr__(
            self,
            "opportunity_id",
            require_stable_id("opportunity_id", self.opportunity_id),
        )
        object.__setattr__(
            self,
            "horizon_ticks",
            _require_int("horizon_ticks", self.horizon_ticks, minimum=1),
        )
        object.__setattr__(
            self,
            "required_checks",
            _ordered_str_tuple("required_checks", self.required_checks),
        )
        object.__setattr__(
            self,
            "negative_controls",
            _ordered_str_tuple(
                "negative_controls", self.negative_controls, allow_empty=True
            ),
        )
        seeds = _ordered_int_tuple("seeds", self.seeds)
        if self.lane is OpenEndedLane.MECHANISM:
            if self.execution_policy is not OpenEndedExecutionPolicy.MECHANISM:
                raise OpenEndedBenchmarkError(
                    "lane_policy_mismatch",
                    "mechanism lane requires the mechanism policy",
                )
            if seeds and seeds != (OPEN_ENDED_MECHANISM_SEED,):
                raise OpenEndedBenchmarkError(
                    "lane_seed_mismatch",
                    "mechanism lane is bound to seed 23",
                )
        else:
            if self.execution_policy not in {
                OpenEndedExecutionPolicy.AUTONOMOUS,
                OpenEndedExecutionPolicy.DECLARED_TREATMENT,
            }:
                raise OpenEndedBenchmarkError(
                    "lane_policy_mismatch",
                    "research lane requires autonomous or declared treatment",
                )
            if seeds and any(seed not in OPEN_ENDED_RESEARCH_SEEDS for seed in seeds):
                raise OpenEndedBenchmarkError(
                    "lane_seed_mismatch",
                    "research seeds are predeclared",
                )
        if self.execution_policy is OpenEndedExecutionPolicy.DECLARED_TREATMENT:
            if self.declared_treatment is None:
                raise OpenEndedBenchmarkError(
                    "missing_declared_treatment",
                    "declared treatment policy requires a treatment id",
                )
            object.__setattr__(
                self,
                "declared_treatment",
                require_stable_id("declared_treatment", self.declared_treatment),
            )
        elif self.declared_treatment is not None:
            raise OpenEndedBenchmarkError(
                "unexpected_declared_treatment",
                "only declared treatment policy names a treatment",
            )
        object.__setattr__(self, "seeds", seeds)

    def allows_seed(self, seed: int) -> bool:
        if self.lane is OpenEndedLane.MECHANISM:
            return seed == OPEN_ENDED_MECHANISM_SEED
        return not self.seeds or seed in self.seeds


@dataclass(frozen=True, slots=True)
class OpenEndedCaseSpec:
    """One closed case group and its controlled/research variants."""

    case_id: str
    domain: OpenEndedDomain
    title: str
    variants: tuple[OpenEndedVariant, ...]
    required_specs: tuple[str, ...]
    required_modes: tuple[str, ...]
    required_flags: tuple[str, ...]
    comparison_axis: str
    non_goals: tuple[str, ...]
    integration_case: bool = False
    off_v1_gate: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "case_id", require_stable_id("case_id", self.case_id))
        if type(self.domain) is not OpenEndedDomain:
            raise OpenEndedBenchmarkError("invalid_domain", "domain must be known")
        object.__setattr__(self, "title", _require_text("title", self.title))
        variants = _ordered_typed_tuple("variants", self.variants, OpenEndedVariant)
        if len({variant.variant_id for variant in variants}) != len(variants):
            raise OpenEndedBenchmarkError(
                "duplicate_variant", "variants must be unique per case"
            )
        lanes = {variant.lane for variant in variants}
        if self.case_id == OPEN_ENDED_HISTORY_CASE_ID:
            if self.integration_case is not True:
                raise OpenEndedBenchmarkError(
                    "history_case_requires_integration",
                    "open-ended-history is the integrated autonomous case",
                )
            if lanes != {OpenEndedLane.RESEARCH}:
                raise OpenEndedBenchmarkError(
                    "history_case_requires_research",
                    "open-ended-history is autonomous-only",
                )
        else:
            if self.integration_case is not False:
                raise OpenEndedBenchmarkError(
                    "unexpected_integration_case",
                    "only open-ended-history is the integrated case",
                )
            if lanes != {OpenEndedLane.MECHANISM, OpenEndedLane.RESEARCH}:
                raise OpenEndedBenchmarkError(
                    "missing_lane",
                    "controlled cases require mechanism and research lanes",
                )
        object.__setattr__(self, "variants", variants)
        object.__setattr__(
            self,
            "required_specs",
            _ordered_str_tuple("required_specs", self.required_specs),
        )
        object.__setattr__(
            self,
            "required_modes",
            _ordered_str_tuple("required_modes", self.required_modes, allow_empty=True),
        )
        object.__setattr__(
            self,
            "required_flags",
            _ordered_str_tuple("required_flags", self.required_flags, allow_empty=True),
        )
        object.__setattr__(
            self,
            "comparison_axis",
            _require_text("comparison_axis", self.comparison_axis),
        )
        object.__setattr__(
            self, "non_goals", _ordered_str_tuple("non_goals", self.non_goals)
        )
        object.__setattr__(
            self,
            "integration_case",
            _require_bool("integration_case", self.integration_case),
        )
        object.__setattr__(
            self, "off_v1_gate", _require_bool("off_v1_gate", self.off_v1_gate)
        )
        if self.off_v1_gate is not True:
            raise OpenEndedBenchmarkError(
                "off_v1_gate_required", "V4 benchmark cases stay off the V1 gate"
            )


@dataclass(frozen=True, slots=True)
class OpenEndedAssignment:
    """One frozen execution unit derived only from scientific identity."""

    suite_digest: str
    case_id: str
    variant_id: str
    lane: OpenEndedLane
    seed: int
    execution_policy: OpenEndedExecutionPolicy
    fixture_id: str
    horizon_ticks: int
    assignment_id: str

    def __post_init__(self) -> None:
        for name in ("suite_digest", "case_id", "variant_id", "fixture_id"):
            object.__setattr__(self, name, _require_text(name, getattr(self, name)))
        if type(self.lane) is not OpenEndedLane:
            raise OpenEndedBenchmarkError("invalid_lane", "lane must be known")
        object.__setattr__(self, "seed", _require_int("seed", self.seed, minimum=1))
        if type(self.execution_policy) is not OpenEndedExecutionPolicy:
            raise OpenEndedBenchmarkError(
                "invalid_execution_policy", "execution_policy must be known"
            )
        object.__setattr__(
            self,
            "horizon_ticks",
            _require_int("horizon_ticks", self.horizon_ticks, minimum=1),
        )
        expected = assignment_identity(
            suite_digest=self.suite_digest,
            case_id=self.case_id,
            variant_id=self.variant_id,
            lane=self.lane,
            seed=self.seed,
        )
        if self.assignment_id != expected:
            raise OpenEndedBenchmarkError(
                "assignment_identity_mismatch",
                "assignment id must be derived from its frozen key",
            )

    @property
    def native_run_id(self) -> str:
        return f"run-{self.assignment_id[:32]}"

    def canonical_payload(self) -> dict[str, object]:
        return {
            "assignment_id": self.assignment_id,
            "suite_digest": self.suite_digest,
            "case_id": self.case_id,
            "variant_id": self.variant_id,
            "lane": self.lane.value,
            "seed": self.seed,
            "execution_policy": self.execution_policy.value,
            "fixture_id": self.fixture_id,
            "horizon_ticks": self.horizon_ticks,
        }


def assignment_identity(
    *,
    suite_digest: str,
    case_id: str,
    variant_id: str,
    lane: OpenEndedLane,
    seed: int,
) -> str:
    """Stable hash of the frozen assignment key; never includes attempt state."""
    return canonical_sha256(
        {
            "suite_digest": suite_digest,
            "case_id": case_id,
            "variant_id": variant_id,
            "lane": lane.value,
            "seed": seed,
        }
    )


@dataclass(frozen=True, slots=True)
class OpenEndedSourceReference:
    """Qualified, bounded reference to retained source evidence."""

    source_kind: OpenEndedSourceKind
    reference_id: str
    owner_id: str | None = None
    tick: int | None = None

    def __post_init__(self) -> None:
        if type(self.source_kind) is not OpenEndedSourceKind:
            raise OpenEndedBenchmarkError(
                "invalid_source_kind", "source_kind must be known"
            )
        object.__setattr__(
            self, "reference_id", require_stable_id("reference_id", self.reference_id)
        )
        if self.owner_id is not None:
            object.__setattr__(
                self, "owner_id", require_stable_id("owner_id", self.owner_id)
            )
        if self.tick is not None:
            object.__setattr__(self, "tick", _require_int("tick", self.tick, minimum=0))


@dataclass(frozen=True, slots=True)
class OpenEndedCheckReceipt:
    """Typed result for one predeclared check."""

    check_id: str
    status: OpenEndedCheckStatus
    evidence: OpenEndedEvidence
    coverage: OpenEndedCoverage
    reason_code: str
    source_references: tuple[OpenEndedSourceReference, ...]
    count: int | None = None
    denominator: int | None = None
    boundary_start_tick: int | None = None
    boundary_end_tick: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "check_id", require_stable_id("check_id", self.check_id)
        )
        if type(self.status) is not OpenEndedCheckStatus:
            raise OpenEndedBenchmarkError(
                "invalid_check_status", "status must be known"
            )
        if type(self.evidence) is not OpenEndedEvidence:
            raise OpenEndedBenchmarkError("invalid_evidence", "evidence must be known")
        if type(self.coverage) is not OpenEndedCoverage:
            raise OpenEndedBenchmarkError("invalid_coverage", "coverage must be known")
        object.__setattr__(
            self, "reason_code", require_stable_id("reason_code", self.reason_code)
        )
        references = _ordered_typed_tuple(
            "source_references",
            self.source_references,
            OpenEndedSourceReference,
            allow_empty=True,
        )
        object.__setattr__(self, "source_references", references)
        if (self.count is None) != (self.denominator is None):
            raise OpenEndedBenchmarkError(
                "invalid_ratio", "count and denominator must both be set"
            )
        if self.count is not None:
            count = _require_int("count", self.count, minimum=0)
            denominator = _require_int("denominator", self.denominator, minimum=0)
            if count > denominator:
                raise OpenEndedBenchmarkError(
                    "invalid_ratio", "count must not exceed denominator"
                )
            if count == 0 and self.evidence is not OpenEndedEvidence.COMPLETE:
                raise OpenEndedBenchmarkError(
                    "false_zero",
                    "an unqualified endpoint may never be encoded as zero",
                )
            object.__setattr__(self, "count", count)
            object.__setattr__(self, "denominator", denominator)
        if (self.boundary_start_tick is None) != (self.boundary_end_tick is None):
            raise OpenEndedBenchmarkError(
                "invalid_boundary", "boundary start and end must both be set"
            )
        if self.boundary_start_tick is not None:
            start = _require_int(
                "boundary_start_tick", self.boundary_start_tick, minimum=0
            )
            end = _require_int("boundary_end_tick", self.boundary_end_tick, minimum=0)
            if end < start:
                raise OpenEndedBenchmarkError(
                    "invalid_boundary", "boundary end must not precede start"
                )
            object.__setattr__(self, "boundary_start_tick", start)
            object.__setattr__(self, "boundary_end_tick", end)
        if self.status is OpenEndedCheckStatus.PASS:
            if self.evidence is not OpenEndedEvidence.COMPLETE:
                raise OpenEndedBenchmarkError(
                    "pass_requires_complete_evidence",
                    "a passing check requires complete source evidence",
                )
            if self.coverage is not OpenEndedCoverage.EXERCISED:
                raise OpenEndedBenchmarkError(
                    "pass_requires_exercised_coverage",
                    "a passing check requires exercised coverage",
                )
            if not references:
                raise OpenEndedBenchmarkError(
                    "pass_requires_sources",
                    "a passing check requires at least one qualified source",
                )
        if (
            self.status
            in {
                OpenEndedCheckStatus.OBSERVED,
                OpenEndedCheckStatus.NOT_OBSERVED,
            }
            and self.evidence is not OpenEndedEvidence.COMPLETE
        ):
            raise OpenEndedBenchmarkError(
                "observation_requires_complete_evidence",
                "observed/not_observed require complete evidence",
            )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "check_id": self.check_id,
            "status": self.status.value,
            "evidence": self.evidence.value,
            "coverage": self.coverage.value,
            "reason_code": self.reason_code,
            "count": self.count,
            "denominator": self.denominator,
            "boundary_start_tick": self.boundary_start_tick,
            "boundary_end_tick": self.boundary_end_tick,
            "source_references": [
                {
                    "source_kind": reference.source_kind.value,
                    "reference_id": reference.reference_id,
                    "owner_id": reference.owner_id,
                    "tick": reference.tick,
                }
                for reference in self.source_references
            ],
        }


@dataclass(frozen=True, slots=True)
class OpenEndedRegistry:
    """Closed registry of cases, variants and checks."""

    suite_id: str
    suite_version: int
    cases: tuple[OpenEndedCaseSpec, ...]
    checks: tuple[OpenEndedCheckDefinition, ...]

    def __post_init__(self) -> None:
        if self.suite_id != OPEN_ENDED_SUITE_ID:
            raise OpenEndedBenchmarkError(
                "invalid_suite_id", f"suite_id must be {OPEN_ENDED_SUITE_ID!r}"
            )
        object.__setattr__(
            self,
            "suite_version",
            _require_int("suite_version", self.suite_version, minimum=1),
        )
        if self.suite_version != OPEN_ENDED_SUITE_VERSION:
            raise OpenEndedBenchmarkError(
                "unsupported_suite_version", "suite version is unsupported"
            )
        cases = _ordered_typed_tuple("cases", self.cases, OpenEndedCaseSpec)
        checks = _ordered_typed_tuple("checks", self.checks, OpenEndedCheckDefinition)
        if len({case.case_id for case in cases}) != len(cases):
            raise OpenEndedBenchmarkError("duplicate_case", "case ids must be unique")
        if len({check.check_id for check in checks}) != len(checks):
            raise OpenEndedBenchmarkError("duplicate_check", "check ids must be unique")
        case_ids = {case.case_id for case in cases}
        for check in checks:
            if check.case_id not in case_ids:
                raise OpenEndedBenchmarkError(
                    "orphan_check", f"check {check.check_id!r} has no case"
                )
        by_case: dict[str, list[str]] = {case_id: [] for case_id in case_ids}
        for check in checks:
            by_case[check.case_id].append(check.check_id)
        for case in cases:
            declared = {
                check_id
                for variant in case.variants
                for check_id in variant.required_checks
            }
            known = set(by_case[case.case_id])
            if declared != known:
                missing = sorted(known - declared)
                unknown = sorted(declared - known)
                if unknown:
                    raise OpenEndedBenchmarkError(
                        "unknown_check", f"{case.case_id}: {unknown!r}"
                    )
                raise OpenEndedBenchmarkError(
                    "erased_check", f"{case.case_id}: {missing!r}"
                )
            for variant in case.variants:
                unknown_negative = set(variant.negative_controls) - known
                if unknown_negative:
                    raise OpenEndedBenchmarkError(
                        "unknown_negative_control",
                        f"{variant.variant_id}: {unknown_negative!r}",
                    )
        controlled = [case for case in cases if not case.integration_case]
        if len(controlled) != OPEN_ENDED_CONTROLLED_CASE_COUNT:
            raise OpenEndedBenchmarkError(
                "incomplete_coverage",
                f"expected {OPEN_ENDED_CONTROLLED_CASE_COUNT} controlled cases, "
                f"found {len(controlled)}",
            )
        domains = {case.domain for case in controlled}
        expected_domains = set(OpenEndedDomain) - {OpenEndedDomain.HISTORY}
        if domains != expected_domains:
            raise OpenEndedBenchmarkError(
                "incomplete_domain_coverage",
                f"expected {sorted(item.value for item in expected_domains)!r}",
            )
        object.__setattr__(self, "cases", cases)
        object.__setattr__(self, "checks", checks)

    def case(self, case_id: str) -> OpenEndedCaseSpec:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise OpenEndedBenchmarkError("unknown_case", case_id)

    def variant(self, case_id: str, variant_id: str) -> OpenEndedVariant:
        for variant in self.case(case_id).variants:
            if variant.variant_id == variant_id:
                return variant
        raise OpenEndedBenchmarkError("unknown_variant", f"{case_id}/{variant_id}")

    def checks_for(self, case_id: str) -> tuple[OpenEndedCheckDefinition, ...]:
        return tuple(check for check in self.checks if check.case_id == case_id)

    def suite_digest(self) -> str:
        return canonical_sha256(self.canonical_payload())

    def registry_digest(self) -> str:
        return canonical_sha256(
            [
                {
                    "case_id": case.case_id,
                    "domain": case.domain.value,
                    "variants": [
                        {
                            "variant_id": variant.variant_id,
                            "lane": variant.lane.value,
                            "execution_policy": variant.execution_policy.value,
                            "fixture_id": variant.fixture_id,
                            "config_builder_id": variant.config_builder_id,
                            "opportunity_id": variant.opportunity_id,
                            "horizon_ticks": variant.horizon_ticks,
                            "required_checks": list(variant.required_checks),
                            "negative_controls": list(variant.negative_controls),
                            "seeds": list(variant.seeds),
                            "declared_treatment": variant.declared_treatment,
                        }
                        for variant in case.variants
                    ],
                    "checks": [
                        {
                            "check_id": check.check_id,
                            "authority": check.authority.value,
                            "source_kind": check.source_kind.value,
                            "requires_capture": check.requires_capture,
                            "negative_control": check.negative_control,
                        }
                        for check in self.checks_for(case.case_id)
                    ],
                }
                for case in self.cases
            ]
        )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "suite_id": self.suite_id,
            "suite_version": self.suite_version,
            "cases": [
                {
                    "case_id": case.case_id,
                    "domain": case.domain.value,
                    "integration_case": case.integration_case,
                    "variants": [
                        {
                            "variant_id": variant.variant_id,
                            "lane": variant.lane.value,
                            "execution_policy": variant.execution_policy.value,
                            "fixture_id": variant.fixture_id,
                            "config_builder_id": variant.config_builder_id,
                            "opportunity_id": variant.opportunity_id,
                            "horizon_ticks": variant.horizon_ticks,
                            "required_checks": list(variant.required_checks),
                            "negative_controls": list(variant.negative_controls),
                            "seeds": list(variant.seeds),
                            "declared_treatment": variant.declared_treatment,
                        }
                        for variant in case.variants
                    ],
                }
                for case in self.cases
            ],
            "checks": [
                {
                    "check_id": check.check_id,
                    "case_id": check.case_id,
                    "authority": check.authority.value,
                    "source_kind": check.source_kind.value,
                    "requires_capture": check.requires_capture,
                    "negative_control": check.negative_control,
                }
                for check in self.checks
            ],
        }

    def assignments(
        self,
        profile: OpenEndedProfile,
        *,
        case_ids: Sequence[str] | None = None,
        seeds: Sequence[int] | None = None,
    ) -> tuple[OpenEndedAssignment, ...]:
        if type(profile) is not OpenEndedProfile:
            raise OpenEndedBenchmarkError("invalid_profile", "profile must be known")
        selected = (
            set(self.cases) if case_ids is None else {self.case(c) for c in case_ids}
        )
        for case_id in case_ids or ():
            self.case(case_id)
        if profile is OpenEndedProfile.MECHANISM:
            if seeds is not None and tuple(seeds) != (OPEN_ENDED_MECHANISM_SEED,):
                raise OpenEndedBenchmarkError(
                    "invalid_seed_selection", "mechanism profile is bound to seed 23"
                )
            chosen_seeds: tuple[int, ...] = (OPEN_ENDED_MECHANISM_SEED,)
        else:
            chosen_seeds = OPEN_ENDED_RESEARCH_SEEDS if seeds is None else tuple(seeds)
            if not chosen_seeds or len(set(chosen_seeds)) != len(chosen_seeds):
                raise OpenEndedBenchmarkError(
                    "invalid_seed_selection", "research seeds must be unique"
                )
            if any(seed not in OPEN_ENDED_RESEARCH_SEEDS for seed in chosen_seeds):
                raise OpenEndedBenchmarkError(
                    "invalid_seed_selection", "research seeds are predeclared"
                )
        suite_digest = self.suite_digest()
        assignments: list[OpenEndedAssignment] = []
        for case in selected:
            for variant in case.variants:
                if profile is OpenEndedProfile.MECHANISM:
                    if variant.lane is not OpenEndedLane.MECHANISM:
                        continue
                elif variant.lane is not OpenEndedLane.RESEARCH:
                    continue
                for seed in chosen_seeds:
                    if not variant.allows_seed(seed):
                        continue
                    assignments.append(
                        OpenEndedAssignment(
                            suite_digest=suite_digest,
                            case_id=case.case_id,
                            variant_id=variant.variant_id,
                            lane=variant.lane,
                            seed=seed,
                            execution_policy=variant.execution_policy,
                            fixture_id=variant.fixture_id,
                            horizon_ticks=variant.horizon_ticks,
                            assignment_id=assignment_identity(
                                suite_digest=suite_digest,
                                case_id=case.case_id,
                                variant_id=variant.variant_id,
                                lane=variant.lane,
                                seed=seed,
                            ),
                        )
                    )
        assignments.sort(
            key=lambda item: (
                item.case_id,
                item.variant_id,
                item.lane.value,
                item.seed,
            )
        )
        keys = [
            (item.case_id, item.variant_id, item.lane, item.seed)
            for item in assignments
        ]
        if len(set(keys)) != len(keys):
            raise OpenEndedBenchmarkError(
                "duplicate_assignment", "assignments must be unique"
            )
        if not assignments:
            raise OpenEndedBenchmarkError("empty_assignment", "no assignments selected")
        return tuple(assignments)


# ---------------------------------------------------------------------------
# Canonical sibling documents
# ---------------------------------------------------------------------------

_MANIFEST_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_id",
        "suite_id",
        "suite_version",
        "suite_digest",
        "registry_digest",
        "profile",
        "source_identity",
        "selective",
        "diagnostic",
        "assignments",
        "checks",
        "artifact_hash",
    }
)
_CELL_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_id",
        "suite_id",
        "assignment",
        "run_id",
        "audit_id",
        "execution_status",
        "evidence",
        "coverage",
        "terminal_digest",
        "replay_status",
        "finalized_boundary",
        "checks",
        "artifact_hash",
    }
)
_REPORT_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_id",
        "suite_id",
        "profile",
        "contrast_id",
        "seeds",
        "values",
        "coverage",
        "exclusions",
        "artifact_hash",
    }
)
_QUALIFICATION_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema_id",
        "suite_id",
        "source_identity",
        "rows",
        "status",
        "artifact_hash",
    }
)


def _canonical_dumps(payload: object) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def encode_document(document: Mapping[str, object], *, schema_id: str) -> bytes:
    """Encode one canonical document, recomputing and validating its hash."""
    payload = {key: value for key, value in document.items() if key != "artifact_hash"}
    digest = canonical_sha256(payload)
    supplied = document.get("artifact_hash")
    if supplied is not None and supplied != digest:
        raise OpenEndedBenchmarkError("artifact_hash_mismatch", "document digest")
    enriched = dict(payload)
    enriched["artifact_hash"] = digest
    return _canonical_dumps(enriched)


def decode_document(payload: bytes, *, schema_id: str) -> dict[str, object]:
    """Strictly decode one canonical document and verify its digest."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OpenEndedBenchmarkError("invalid_json", "artifact") from exc
    if not isinstance(data, dict):
        raise OpenEndedBenchmarkError("invalid_object", "artifact")
    if data.get("schema_id") != schema_id:
        raise OpenEndedBenchmarkError("unknown_schema", str(data.get("schema_id")))
    expected = {
        OPEN_ENDED_MANIFEST_SCHEMA_ID: _MANIFEST_KEYS,
        OPEN_ENDED_CELL_SCHEMA_ID: _CELL_KEYS,
        OPEN_ENDED_REPORT_SCHEMA_ID: _REPORT_KEYS,
        OPEN_ENDED_QUALIFICATION_SCHEMA_ID: _QUALIFICATION_KEYS,
    }[schema_id]
    actual = frozenset(data)
    if actual != expected:
        raise OpenEndedBenchmarkError(
            "unknown_fields" if actual - expected else "missing_fields",
            f"expected={sorted(expected)!r} actual={sorted(actual)!r}",
        )
    supplied = data.get("artifact_hash")
    if type(supplied) is not str:
        raise OpenEndedBenchmarkError("missing_artifact_hash", "$")
    recomputed = canonical_sha256(
        {key: value for key, value in data.items() if key != "artifact_hash"}
    )
    if supplied != recomputed:
        raise OpenEndedBenchmarkError("artifact_hash_mismatch", "$")
    return data


def build_manifest(
    registry: OpenEndedRegistry,
    *,
    profile: OpenEndedProfile,
    source_identity: Mapping[str, object],
    assignments: Sequence[OpenEndedAssignment],
    selective: bool,
    diagnostic: bool,
) -> dict[str, object]:
    """Build a frozen manifest and reject erased checks or duplicate units."""
    if type(registry) is not OpenEndedRegistry:
        raise OpenEndedBenchmarkError("invalid_registry", "registry required")
    if type(profile) is not OpenEndedProfile:
        raise OpenEndedBenchmarkError("invalid_profile", "profile must be known")
    assignment_items = tuple(assignments)
    if not assignment_items:
        raise OpenEndedBenchmarkError("empty_assignment", "manifest needs assignments")
    keys = [
        (item.case_id, item.variant_id, item.lane, item.seed)
        for item in assignment_items
    ]
    if len(set(keys)) != len(keys):
        raise OpenEndedBenchmarkError("duplicate_assignment", "manifest assignments")
    suite_digest = registry.suite_digest()
    for item in assignment_items:
        if item.suite_digest != suite_digest:
            raise OpenEndedBenchmarkError("suite_digest_mismatch", item.assignment_id)
        registry.variant(item.case_id, item.variant_id)
    selected_cases = {item.case_id for item in assignment_items}
    required_checks: dict[str, dict[str, object]] = {}
    for case_id in sorted(selected_cases):
        case = registry.case(case_id)
        selected_variants = {
            item.variant_id for item in assignment_items if item.case_id == case_id
        }
        for variant in case.variants:
            if variant.variant_id not in selected_variants:
                continue
            for check_id in variant.required_checks:
                definition = next(
                    check
                    for check in registry.checks_for(case_id)
                    if check.check_id == check_id
                )
                required_checks[definition.check_id] = {
                    "check_id": definition.check_id,
                    "case_id": definition.case_id,
                    "authority": definition.authority.value,
                    "source_kind": definition.source_kind.value,
                    "requires_capture": definition.requires_capture,
                    "negative_control": definition.negative_control,
                }
    if not required_checks:
        raise OpenEndedBenchmarkError("erased_check", "manifest has no checks")
    document: dict[str, object] = {
        "schema_id": OPEN_ENDED_MANIFEST_SCHEMA_ID,
        "suite_id": OPEN_ENDED_SUITE_ID,
        "suite_version": OPEN_ENDED_SUITE_VERSION,
        "suite_digest": suite_digest,
        "registry_digest": registry.registry_digest(),
        "profile": profile.value,
        "source_identity": dict(source_identity),
        "selective": _require_bool("selective", selective),
        "diagnostic": _require_bool("diagnostic", diagnostic),
        "assignments": [
            item.canonical_payload()
            for item in sorted(
                assignment_items,
                key=lambda value: (
                    value.case_id,
                    value.variant_id,
                    value.lane.value,
                    value.seed,
                ),
            )
        ],
        "checks": [required_checks[check_id] for check_id in sorted(required_checks)],
    }
    document["artifact_hash"] = canonical_sha256(document)
    encode_document(document, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID)
    return document


def build_cell(
    *,
    assignment: OpenEndedAssignment,
    run_id: str,
    audit_id: str | None,
    execution_status: OpenEndedExecutionStatus,
    evidence: OpenEndedEvidence,
    coverage: OpenEndedCoverage,
    terminal_digest: str | None,
    replay_status: str,
    finalized_boundary: int | None,
    checks: Sequence[OpenEndedCheckReceipt],
) -> dict[str, object]:
    """Build one canonical cell; incomplete execution cannot claim complete evidence."""
    if type(assignment) is not OpenEndedAssignment:
        raise OpenEndedBenchmarkError("invalid_assignment", "assignment required")
    object_id = require_stable_id("run_id", run_id)
    if audit_id is not None:
        require_stable_id("audit_id", audit_id)
    if type(execution_status) is not OpenEndedExecutionStatus:
        raise OpenEndedBenchmarkError(
            "invalid_execution_status", "status must be known"
        )
    if type(evidence) is not OpenEndedEvidence:
        raise OpenEndedBenchmarkError("invalid_evidence", "evidence must be known")
    if type(coverage) is not OpenEndedCoverage:
        raise OpenEndedBenchmarkError("invalid_coverage", "coverage must be known")
    if execution_status is OpenEndedExecutionStatus.COMPLETED:
        if terminal_digest is None or finalized_boundary is None:
            raise OpenEndedBenchmarkError(
                "completed_requires_terminal",
                "completed cells require a terminal digest and boundary",
            )
    elif evidence is OpenEndedEvidence.COMPLETE:
        raise OpenEndedBenchmarkError(
            "complete_evidence_requires_completion",
            "complete evidence requires completed execution",
        )
    if terminal_digest is not None:
        require_stable_id("terminal_digest", terminal_digest)
    boundary = (
        None
        if finalized_boundary is None
        else _require_int("finalized_boundary", finalized_boundary, minimum=0)
    )
    receipts = _ordered_typed_tuple(
        "checks", tuple(checks), OpenEndedCheckReceipt, allow_empty=False
    )
    if len({receipt.check_id for receipt in receipts}) != len(receipts):
        raise OpenEndedBenchmarkError("duplicate_check", "cell checks must be unique")
    document: dict[str, object] = {
        "schema_id": OPEN_ENDED_CELL_SCHEMA_ID,
        "suite_id": OPEN_ENDED_SUITE_ID,
        "assignment": assignment.canonical_payload(),
        "run_id": object_id,
        "audit_id": audit_id,
        "execution_status": execution_status.value,
        "evidence": evidence.value,
        "coverage": coverage.value,
        "terminal_digest": terminal_digest,
        "replay_status": require_stable_id("replay_status", replay_status),
        "finalized_boundary": boundary,
        "checks": [receipt.canonical_payload() for receipt in receipts],
    }
    document["artifact_hash"] = canonical_sha256(document)
    encode_document(document, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
    return document


def build_report(
    *,
    profile: OpenEndedProfile,
    contrast_id: str,
    seeds: Sequence[int],
    values: Sequence[Mapping[str, object]],
    coverage: Mapping[str, object],
    exclusions: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    """Build a conditional matched report; one seed never establishes inference."""
    if type(profile) is not OpenEndedProfile:
        raise OpenEndedBenchmarkError("invalid_profile", "profile must be known")
    seed_items = _ordered_int_tuple("seeds", seeds)
    if profile is OpenEndedProfile.RESEARCH and len(seed_items) < 2:
        raise OpenEndedBenchmarkError(
            "insufficient_independent_seeds",
            "paired research reports require at least two independent seeds",
        )
    document: dict[str, object] = {
        "schema_id": OPEN_ENDED_REPORT_SCHEMA_ID,
        "suite_id": OPEN_ENDED_SUITE_ID,
        "profile": profile.value,
        "contrast_id": require_stable_id("contrast_id", contrast_id),
        "seeds": list(seed_items),
        "values": [dict(value) for value in values],
        "coverage": dict(coverage),
        "exclusions": [dict(item) for item in exclusions],
    }
    document["artifact_hash"] = canonical_sha256(document)
    encode_document(document, schema_id=OPEN_ENDED_REPORT_SCHEMA_ID)
    return document


def build_qualification(
    *,
    source_identity: Mapping[str, object],
    rows: Sequence[Mapping[str, object]],
    status: str,
) -> dict[str, object]:
    """Build one canonical qualification document with closed row statuses."""
    if not rows:
        raise OpenEndedBenchmarkError("empty_qualification", "rows are required")
    normalized: list[dict[str, object]] = []
    for row in rows:
        row_status = row.get("status")
        if row_status not in {item.value for item in OpenEndedQualificationStatus}:
            raise OpenEndedBenchmarkError(
                "invalid_qualification_status", str(row_status)
            )
        normalized.append(dict(row))
    if status not in {item.value for item in OpenEndedQualificationStatus}:
        raise OpenEndedBenchmarkError("invalid_qualification_status", status)
    document: dict[str, object] = {
        "schema_id": OPEN_ENDED_QUALIFICATION_SCHEMA_ID,
        "suite_id": OPEN_ENDED_SUITE_ID,
        "source_identity": dict(source_identity),
        "rows": normalized,
        "status": status,
    }
    document["artifact_hash"] = canonical_sha256(document)
    encode_document(document, schema_id=OPEN_ENDED_QUALIFICATION_SCHEMA_ID)
    return document


__all__ = [
    "AUTONOMOUS_HORIZON_TICKS",
    "CONTROLLED_HORIZON_TICKS",
    "HISTORY_HORIZON_TICKS",
    "OPEN_ENDED_CELL_SCHEMA_ID",
    "OPEN_ENDED_CONTROLLED_CASE_COUNT",
    "OPEN_ENDED_HISTORY_CASE_ID",
    "OPEN_ENDED_MANIFEST_SCHEMA_ID",
    "OPEN_ENDED_MECHANISM_SEED",
    "OPEN_ENDED_QUALIFICATION_SCHEMA_ID",
    "OPEN_ENDED_REPORT_SCHEMA_ID",
    "OPEN_ENDED_RESEARCH_SEEDS",
    "OPEN_ENDED_SUITE_ID",
    "OPEN_ENDED_SUITE_VERSION",
    "OPEN_ENDED_TWIN_SEED",
    "OpenEndedAssignment",
    "OpenEndedAuthority",
    "OpenEndedBenchmarkError",
    "OpenEndedCaseSpec",
    "OpenEndedCheckDefinition",
    "OpenEndedCheckReceipt",
    "OpenEndedCheckStatus",
    "OpenEndedCoverage",
    "OpenEndedDomain",
    "OpenEndedEvidence",
    "OpenEndedExecutionPolicy",
    "OpenEndedExecutionStatus",
    "OpenEndedLane",
    "OpenEndedProfile",
    "OpenEndedQualificationStatus",
    "OpenEndedRegistry",
    "OpenEndedSourceKind",
    "OpenEndedSourceReference",
    "OpenEndedVariant",
    "assignment_identity",
    "build_cell",
    "build_manifest",
    "build_qualification",
    "build_report",
    "decode_document",
    "encode_document",
]
