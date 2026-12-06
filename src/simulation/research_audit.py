"""Immutable research-audit contracts, canonical codec, and neutral ports.

The audit sidecar binds a trusted native execution to the actual resolved
inputs that a researcher needs to interpret or reproduce it. It never changes
world state, replay codecs, runner/result schemas, observer semantics, or
provider behavior. Restricted native payloads are referenced by opaque,
content-addressed identifiers; prompt text, message bodies, and recording
contents never enter browser DTOs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass
from enum import StrEnum
from typing import Any, Final, NoReturn, Protocol, Self

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_RESEARCH_AUDIT_LIST_ITEMS",
    "MAX_RESEARCH_AUDIT_RECORD_BYTES",
    "RESEARCH_AUDIT_DISPOSITION_SCHEMA",
    "RESEARCH_AUDIT_POLICY_VERSION",
    "RESEARCH_AUDIT_REPORT_SCHEMA",
    "RESEARCH_AUDIT_START_SCHEMA",
    "RESEARCH_AUDIT_SUMMARY_SCHEMA",
    "ResearchAuditAgentArchitecture",
    "ResearchAuditBoolean",
    "ResearchAuditBuild",
    "ResearchAuditDatasetAnalysis",
    "ResearchAuditDigest",
    "ResearchAuditDigestList",
    "ResearchAuditDisposition",
    "ResearchAuditError",
    "ResearchAuditFieldState",
    "ResearchAuditFinality",
    "ResearchAuditInteger",
    "ResearchAuditInterventionLineage",
    "ResearchAuditModelPrompt",
    "ResearchAuditOutcome",
    "ResearchAuditPublisher",
    "ResearchAuditReader",
    "ResearchAuditReasonCode",
    "ResearchAuditRecording",
    "ResearchAuditReference",
    "ResearchAuditReferenceKind",
    "ResearchAuditReport",
    "ResearchAuditRosterStatus",
    "ResearchAuditSchemas",
    "ResearchAuditSeeds",
    "ResearchAuditSourceState",
    "ResearchAuditStart",
    "ResearchAuditSummary",
    "ResearchAuditText",
    "ResearchAuditTextList",
    "ResearchAuditUnitState",
    "ResearchAuditWorkflowKind",
    "ResearchAuditWorld",
    "canonical_research_audit_json",
    "decode_research_audit_disposition",
    "decode_research_audit_report",
    "decode_research_audit_start",
    "decode_research_audit_summary",
    "derive_research_audit_unit_state",
    "encode_research_audit_disposition",
    "encode_research_audit_report",
    "encode_research_audit_start",
    "encode_research_audit_summary",
    "research_audit_disposition_digest",
    "research_audit_record_digest",
    "research_audit_report_digest",
    "research_audit_science_input_digest",
    "research_audit_start_digest",
    "research_audit_summary_for",
    "validate_research_audit_disposition_for_start",
    "validate_research_audit_report_for_start",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.research_audit")

RESEARCH_AUDIT_START_SCHEMA: Final[str] = "research-audit-start-v1"
RESEARCH_AUDIT_DISPOSITION_SCHEMA: Final[str] = "research-audit-disposition-v1"
RESEARCH_AUDIT_REPORT_SCHEMA: Final[str] = "research-audit-report-v1"
RESEARCH_AUDIT_SUMMARY_SCHEMA: Final[str] = "research-audit-summary-v1"
RESEARCH_AUDIT_POLICY_VERSION: Final[str] = "research-audit-policy-v1"
MAX_RESEARCH_AUDIT_RECORD_BYTES: Final[int] = 1_048_576
MAX_RESEARCH_AUDIT_LIST_ITEMS: Final[int] = 128
_MAX_TEXT_LENGTH: Final[int] = 4_096
_HEX_DIGITS: Final[frozenset[str]] = frozenset("0123456789abcdef")


class ResearchAuditError(ValueError):
    """Fail-closed research-audit contract or codec violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "research_audit_invalid"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise ResearchAuditError(code)


def _mapping(value: object, code: str) -> Mapping[str, Any]:
    if type(value) is not dict:
        _fail(code)
    return value


def _exact_keys(
    payload: Mapping[str, Any], expected: frozenset[str], code: str
) -> None:
    if set(payload) != expected:
        _fail(code)


def _stable_id(name: str, value: object) -> str:
    try:
        return require_stable_id(name, value)
    except (TypeError, ValueError) as exc:
        raise ResearchAuditError("research_audit_invalid_identifier") from exc


def _bounded_text(name: str, value: object) -> str:
    if type(value) is not str:
        raise ResearchAuditError("research_audit_invalid_text")
    if not value or len(value) > _MAX_TEXT_LENGTH:
        raise ResearchAuditError("research_audit_invalid_text")
    if value != value.strip():
        raise ResearchAuditError("research_audit_invalid_text")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise ResearchAuditError("research_audit_invalid_text")
    return value


def _nonneg_int(name: str, value: object) -> int:
    try:
        return require_exact_nonneg_int(name, value)
    except (TypeError, ValueError) as exc:
        raise ResearchAuditError("research_audit_invalid_integer") from exc


def _digest(value: object) -> str:
    if type(value) is not str:
        _fail("research_audit_invalid_digest")
    if len(value) != 64 or any(char not in _HEX_DIGITS for char in value):
        _fail("research_audit_invalid_digest")
    return value


def _enum_value(enum_type: type[StrEnum], value: object) -> StrEnum:
    if isinstance(value, enum_type):
        return value
    if type(value) is str:
        try:
            return enum_type(value)
        except ValueError:
            _fail("research_audit_invalid_enum")
    _fail("research_audit_invalid_enum")


class ResearchAuditFieldState(StrEnum):
    """Availability of one provenance value."""

    PRESENT = "present"
    NOT_APPLICABLE = "not_applicable"
    UNAVAILABLE = "unavailable"


class ResearchAuditReasonCode(StrEnum):
    """Closed reasons for a non-present provenance value."""

    LEGACY = "legacy"
    NO_CALLS = "no_calls"
    NO_CAPTURE = "no_capture"
    NO_INTERVENTION = "no_intervention"
    NO_ANALYSIS = "no_analysis"
    INTERRUPTED = "interrupted"
    UNRECORDED = "unrecorded"
    ORIGIN_UNKNOWN = "origin_unknown"


class ResearchAuditWorkflowKind(StrEnum):
    """Closed trusted workflow families that can register audit units."""

    EXPERIMENT = "experiment"
    MATRIX = "matrix"
    GROUPED = "grouped"
    STATISTICAL = "statistical"
    CAUSAL_INTERVENTION = "causal_intervention"
    BENCHMARK = "benchmark"


class ResearchAuditUnitState(StrEnum):
    """Derived unit state; attempts never become independent replicates."""

    PLANNED = "planned"
    PROTOCOL_EXCLUDED = "protocol_excluded"
    DISPATCHED = "dispatched"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class ResearchAuditRosterStatus(StrEnum):
    """Frozen roster disposition of one registered unit before execution."""

    PLANNED = "planned"
    PROTOCOL_EXCLUDED = "protocol_excluded"


class ResearchAuditOutcome(StrEnum):
    """Native attempt outcome."""

    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class ResearchAuditFinality(StrEnum):
    """Whether the attempt can be retried or is native-terminal."""

    RETRYABLE = "retryable"
    NATIVE_TERMINAL = "native_terminal"
    UNRESOLVED = "unresolved"


class ResearchAuditSourceState(StrEnum):
    """State of the source tree used for the launch."""

    CLEAN = "clean"
    DIRTY = "dirty"
    UNKNOWN = "unknown"


class ResearchAuditReferenceKind(StrEnum):
    """Closed kinds of restricted native recording objects."""

    RUNNER_CONFIG = "runner_config"
    RESULT = "result"
    LLM_RECORDING = "llm_recording"
    DATASET = "dataset"
    REPORT = "report"
    NATIVE_ARTIFACT = "native_artifact"


def _validate_optional(
    *,
    state: object,
    value: object,
    reason: object,
    present_value: bool,
) -> tuple[ResearchAuditFieldState, ResearchAuditReasonCode | None]:
    state = _enum_value(ResearchAuditFieldState, state)
    if state is ResearchAuditFieldState.PRESENT:
        if not present_value or reason is not None:
            _fail("research_audit_invalid_field")
        return state, None
    if present_value or reason is None:
        _fail("research_audit_invalid_field")
    reason = _enum_value(ResearchAuditReasonCode, reason)
    return state, reason


@dataclass(frozen=True, slots=True)
class ResearchAuditText:
    """One bounded text provenance value or an explicit gap."""

    state: ResearchAuditFieldState
    value: str | None = None
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = self.value is not None
        state, reason = _validate_optional(
            state=self.state,
            value=self.value,
            reason=self.reason_code,
            present_value=present,
        )
        if present:
            object.__setattr__(self, "value", _bounded_text("value", self.value))
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, value: str) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, value=value)

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


@dataclass(frozen=True, slots=True)
class ResearchAuditInteger:
    """One non-negative integer provenance value or an explicit gap."""

    state: ResearchAuditFieldState
    value: int | None = None
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = self.value is not None
        state, reason = _validate_optional(
            state=self.state,
            value=self.value,
            reason=self.reason_code,
            present_value=present,
        )
        if present:
            object.__setattr__(self, "value", _nonneg_int("value", self.value))
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, value: int) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, value=value)

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


@dataclass(frozen=True, slots=True)
class ResearchAuditBoolean:
    """One boolean provenance value or an explicit gap."""

    state: ResearchAuditFieldState
    value: bool | None = None
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = self.value is not None
        state, reason = _validate_optional(
            state=self.state,
            value=self.value,
            reason=self.reason_code,
            present_value=present,
        )
        if present and type(self.value) is not bool:
            _fail("research_audit_invalid_boolean")
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, value: bool) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, value=value)

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


def _canonical_texts(values: Sequence[str]) -> tuple[str, ...]:
    if type(values) not in {tuple, list}:
        _fail("research_audit_invalid_list")
    if len(values) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
        _fail("research_audit_limit_exceeded")
    normalized = {_bounded_text("value", value) for value in values}
    return tuple(sorted(normalized))


@dataclass(frozen=True, slots=True)
class ResearchAuditTextList:
    """One canonically ordered text list or an explicit gap."""

    state: ResearchAuditFieldState
    values: tuple[str, ...] = ()
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = bool(self.values)
        if self.state is ResearchAuditFieldState.PRESENT and not present:
            _fail("research_audit_invalid_list")
        state, reason = _validate_optional(
            state=self.state,
            value=self.values,
            reason=self.reason_code,
            present_value=present,
        )
        if present:
            object.__setattr__(self, "values", _canonical_texts(self.values))
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, values: Sequence[str]) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, values=tuple(values))

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


@dataclass(frozen=True, slots=True)
class ResearchAuditDigest:
    """One SHA-256 provenance value or an explicit gap."""

    state: ResearchAuditFieldState
    value: str | None = None
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = self.value is not None
        state, reason = _validate_optional(
            state=self.state,
            value=self.value,
            reason=self.reason_code,
            present_value=present,
        )
        if present:
            object.__setattr__(self, "value", _digest(self.value))
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, value: str) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, value=value)

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


@dataclass(frozen=True, slots=True)
class ResearchAuditDigestList:
    """One canonically ordered SHA-256 list or an explicit gap."""

    state: ResearchAuditFieldState
    values: tuple[str, ...] = ()
    reason_code: ResearchAuditReasonCode | None = None

    def __post_init__(self) -> None:
        present = bool(self.values)
        if self.state is ResearchAuditFieldState.PRESENT and not present:
            _fail("research_audit_invalid_list")
        state, reason = _validate_optional(
            state=self.state,
            value=self.values,
            reason=self.reason_code,
            present_value=present,
        )
        if present:
            if len(self.values) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
                _fail("research_audit_limit_exceeded")
            object.__setattr__(
                self,
                "values",
                tuple(sorted({_digest(value) for value in self.values})),
            )
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "reason_code", reason)

    @classmethod
    def present(cls, values: Sequence[str]) -> Self:
        return cls(state=ResearchAuditFieldState.PRESENT, values=tuple(values))

    @classmethod
    def not_applicable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.NOT_APPLICABLE, reason_code=reason)

    @classmethod
    def unavailable(cls, reason: ResearchAuditReasonCode) -> Self:
        return cls(state=ResearchAuditFieldState.UNAVAILABLE, reason_code=reason)


@dataclass(frozen=True, slots=True)
class ResearchAuditReference:
    """Opaque reference to a restricted native recording object."""

    reference_kind: ResearchAuditReferenceKind
    reference_id: str
    schema_version: str
    digest: str
    byte_size: int
    restricted: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "reference_kind",
            _enum_value(ResearchAuditReferenceKind, self.reference_kind),
        )
        object.__setattr__(
            self, "reference_id", _stable_id("reference_id", self.reference_id)
        )
        object.__setattr__(
            self,
            "schema_version",
            _bounded_text("schema_version", self.schema_version),
        )
        object.__setattr__(self, "digest", _digest(self.digest))
        object.__setattr__(self, "byte_size", _nonneg_int("byte_size", self.byte_size))
        if type(self.restricted) is not bool:
            _fail("research_audit_invalid_boolean")


@dataclass(frozen=True, slots=True)
class ResearchAuditBuild:
    """Build identity resolved once per trusted launch."""

    package_version: ResearchAuditText
    source_revision: ResearchAuditText
    build_digest: ResearchAuditDigest
    source_state: ResearchAuditSourceState
    runtime_platform: ResearchAuditText
    dependency_identity: ResearchAuditText

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "source_state",
            _enum_value(ResearchAuditSourceState, self.source_state),
        )


@dataclass(frozen=True, slots=True)
class ResearchAuditSchemas:
    """Actual selected schema and observer contract identities."""

    runner_schema: ResearchAuditText
    result_schema: ResearchAuditText
    replay_schema: ResearchAuditText
    codec_version: ResearchAuditText
    detached_schemas: ResearchAuditTextList
    observer_protocol: ResearchAuditText
    observer_representations: ResearchAuditText
    capture_client_build: ResearchAuditText


@dataclass(frozen=True, slots=True)
class ResearchAuditWorld:
    """Exact native world/runner input identity."""

    runner_config_schema: ResearchAuditText
    runner_config_digest: ResearchAuditDigest
    runner_config_reference: ResearchAuditReference | None = None
    world_config_digest: ResearchAuditDigest | None = None
    world_config_reference: ResearchAuditReference | None = None

    def __post_init__(self) -> None:
        for reference in (
            self.runner_config_reference,
            self.world_config_reference,
        ):
            if reference is not None and (
                reference.reference_kind is not ResearchAuditReferenceKind.RUNNER_CONFIG
            ):
                _fail("research_audit_invalid_reference")


@dataclass(frozen=True, slots=True)
class ResearchAuditSeeds:
    """Root seed and the complete derived seed/identity hierarchy."""

    root_seed: ResearchAuditInteger
    study_seed: ResearchAuditInteger
    arm_seed: ResearchAuditInteger
    replicate_seed: ResearchAuditInteger
    effective_stochastic_identity: ResearchAuditText
    effective_comparison_identity: ResearchAuditText
    stream_namespaces: ResearchAuditTextList
    derivation_version: ResearchAuditText
    prefix_identity: ResearchAuditText
    branch_identity: ResearchAuditText
    agent_initialization_origin: ResearchAuditText


@dataclass(frozen=True, slots=True)
class ResearchAuditAgentArchitecture:
    """Declared and resolved architecture, modes, and injected strategies."""

    named_variant: ResearchAuditText
    founder_strategies: ResearchAuditTextList
    per_agent_modes: ResearchAuditTextList
    capability_config: ResearchAuditTextList
    initialization_profile: ResearchAuditText
    scheduler_policy: ResearchAuditText
    routing_policy: ResearchAuditText
    implementation_ids: ResearchAuditTextList


@dataclass(frozen=True, slots=True)
class ResearchAuditModelPrompt:
    """Resolved provider/model/options and prompt identities."""

    adapter: ResearchAuditText
    provider: ResearchAuditText
    model: ResearchAuditText
    task_routes: ResearchAuditTextList
    effective_options_identity: ResearchAuditText
    prompt_ids: ResearchAuditTextList
    prompt_versions: ResearchAuditTextList
    prompt_digests: ResearchAuditDigestList
    declared_coverage: ResearchAuditText
    observed_coverage: ResearchAuditText


@dataclass(frozen=True, slots=True)
class ResearchAuditRecording:
    """Configured recording mode and observed per-call capture evidence."""

    mode: ResearchAuditText
    outcomes: ResearchAuditTextList
    declared_coverage: ResearchAuditText
    observed_coverage: ResearchAuditText
    references: tuple[ResearchAuditReference, ...] = ()

    def __post_init__(self) -> None:
        if len(self.references) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
            _fail("research_audit_limit_exceeded")
        ordered = tuple(
            sorted(
                self.references,
                key=lambda row: (row.reference_kind.value, row.reference_id),
            )
        )
        seen = {(row.reference_kind, row.reference_id): row.digest for row in ordered}
        if len(seen) != len(ordered):
            _fail("research_audit_invalid_reference")
        for reference in ordered:
            if reference.reference_kind is not ResearchAuditReferenceKind.LLM_RECORDING:
                _fail("research_audit_invalid_reference")
        object.__setattr__(self, "references", ordered)


@dataclass(frozen=True, slots=True)
class ResearchAuditInterventionLineage:
    """Native fork/treatment lineage; explicit gaps for single runs."""

    parent_run: ResearchAuditText
    control_unit_id: ResearchAuditText
    treatment_unit_ids: ResearchAuditTextList
    fork_boundary: ResearchAuditInteger
    fork_hash: ResearchAuditDigest
    native_fingerprint: ResearchAuditDigest
    lineage_references: tuple[ResearchAuditReference, ...] = ()

    def __post_init__(self) -> None:
        if len(self.lineage_references) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
            _fail("research_audit_limit_exceeded")
        object.__setattr__(
            self,
            "lineage_references",
            tuple(
                sorted(
                    self.lineage_references,
                    key=lambda row: (row.reference_kind.value, row.reference_id),
                )
            ),
        )


@dataclass(frozen=True, slots=True)
class ResearchAuditDatasetAnalysis:
    """Dataset identity, method, report identity, and native re-verification."""

    native_source_ids: ResearchAuditTextList
    native_source_schema: ResearchAuditText
    native_source_digests: ResearchAuditDigestList
    finalized_anchor: ResearchAuditInteger
    window_start: ResearchAuditInteger
    window_end: ResearchAuditInteger
    coverage: ResearchAuditText
    method_id: ResearchAuditText
    method_version: ResearchAuditText
    implementation_build: ResearchAuditText
    seed_pairing: ResearchAuditTextList
    exclusions: ResearchAuditTextList
    report_reference: ResearchAuditReference | None = None
    report_digest: ResearchAuditDigest | None = None

    def __post_init__(self) -> None:
        if self.report_reference is not None and (
            self.report_reference.reference_kind
            is not ResearchAuditReferenceKind.REPORT
        ):
            _fail("research_audit_invalid_reference")


@dataclass(frozen=True, slots=True)
class ResearchAuditStart:
    """Frozen start record for one registered audit unit."""

    schema_version: str
    run_id: str
    workflow_kind: ResearchAuditWorkflowKind
    experiment_id: str
    native_execution_id: str
    unit_id: str
    roster_status: ResearchAuditRosterStatus
    plan_id: ResearchAuditText
    fixture_id: ResearchAuditText
    fixture_version: ResearchAuditText
    build: ResearchAuditBuild
    schemas: ResearchAuditSchemas
    world: ResearchAuditWorld
    seeds: ResearchAuditSeeds
    architecture: ResearchAuditAgentArchitecture
    model_prompt: ResearchAuditModelPrompt
    recording: ResearchAuditRecording
    interventions: ResearchAuditInterventionLineage
    science_input_digest: ResearchAuditDigest

    def __post_init__(self) -> None:
        if self.schema_version != RESEARCH_AUDIT_START_SCHEMA:
            _fail("research_audit_unsupported_start_schema")
        object.__setattr__(self, "run_id", _stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "workflow_kind",
            _enum_value(ResearchAuditWorkflowKind, self.workflow_kind),
        )
        for name in ("experiment_id", "native_execution_id", "unit_id"):
            object.__setattr__(self, name, _stable_id(name, getattr(self, name)))
        object.__setattr__(
            self,
            "roster_status",
            _enum_value(ResearchAuditRosterStatus, self.roster_status),
        )

    @property
    def unit_key(self) -> tuple[str, str, str, str]:
        return (
            self.workflow_kind.value,
            self.experiment_id,
            self.native_execution_id,
            self.unit_id,
        )


@dataclass(frozen=True, slots=True)
class ResearchAuditDisposition:
    """One immutable native-attempt disposition for a registered unit."""

    schema_version: str
    start_digest: str
    run_id: str
    workflow_kind: ResearchAuditWorkflowKind
    experiment_id: str
    native_execution_id: str
    unit_id: str
    native_attempt_ordinal: int
    outcome: ResearchAuditOutcome
    finality: ResearchAuditFinality
    selected_schemas: ResearchAuditSchemas
    coverage: ResearchAuditText
    finalized_anchor: ResearchAuditInteger
    model_prompt: ResearchAuditModelPrompt
    recording: ResearchAuditRecording
    native_artifacts: tuple[ResearchAuditReference, ...]
    result_reference: ResearchAuditReference | None = None
    reason_code: ResearchAuditText | None = None

    def __post_init__(self) -> None:
        if self.schema_version != RESEARCH_AUDIT_DISPOSITION_SCHEMA:
            _fail("research_audit_unsupported_disposition_schema")
        object.__setattr__(self, "start_digest", _digest(self.start_digest))
        object.__setattr__(self, "run_id", _stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "workflow_kind",
            _enum_value(ResearchAuditWorkflowKind, self.workflow_kind),
        )
        for name in ("experiment_id", "native_execution_id", "unit_id"):
            object.__setattr__(self, name, _stable_id(name, getattr(self, name)))
        ordinal = _nonneg_int("native_attempt_ordinal", self.native_attempt_ordinal)
        if ordinal < 1:
            _fail("research_audit_invalid_attempt_ordinal")
        object.__setattr__(self, "native_attempt_ordinal", ordinal)
        object.__setattr__(
            self, "outcome", _enum_value(ResearchAuditOutcome, self.outcome)
        )
        object.__setattr__(
            self, "finality", _enum_value(ResearchAuditFinality, self.finality)
        )
        if (
            self.outcome is ResearchAuditOutcome.COMPLETED
            and self.finality is not ResearchAuditFinality.NATIVE_TERMINAL
        ):
            _fail("research_audit_invalid_finality")
        if len(self.native_artifacts) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
            _fail("research_audit_limit_exceeded")
        object.__setattr__(
            self,
            "native_artifacts",
            tuple(
                sorted(
                    self.native_artifacts,
                    key=lambda row: (row.reference_kind.value, row.reference_id),
                )
            ),
        )
        if self.result_reference is not None and (
            self.result_reference.reference_kind
            is not ResearchAuditReferenceKind.RESULT
        ):
            _fail("research_audit_invalid_reference")

    @property
    def unit_key(self) -> tuple[str, str, str, str]:
        return (
            self.workflow_kind.value,
            self.experiment_id,
            self.native_execution_id,
            self.unit_id,
        )


@dataclass(frozen=True, slots=True)
class ResearchAuditReport:
    """Analysis/report identity bound to a native terminal execution."""

    schema_version: str
    start_digest: str
    run_id: str
    workflow_kind: ResearchAuditWorkflowKind
    experiment_id: str
    native_execution_id: str
    unit_id: str
    native_input_digest: str
    native_terminal_digest: str
    analysis: ResearchAuditDatasetAnalysis

    def __post_init__(self) -> None:
        if self.schema_version != RESEARCH_AUDIT_REPORT_SCHEMA:
            _fail("research_audit_unsupported_report_schema")
        object.__setattr__(self, "start_digest", _digest(self.start_digest))
        object.__setattr__(
            self, "native_input_digest", _digest(self.native_input_digest)
        )
        object.__setattr__(
            self, "native_terminal_digest", _digest(self.native_terminal_digest)
        )
        object.__setattr__(self, "run_id", _stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "workflow_kind",
            _enum_value(ResearchAuditWorkflowKind, self.workflow_kind),
        )
        for name in ("experiment_id", "native_execution_id", "unit_id"):
            object.__setattr__(self, name, _stable_id(name, getattr(self, name)))

    @property
    def unit_key(self) -> tuple[str, str, str, str]:
        return (
            self.workflow_kind.value,
            self.experiment_id,
            self.native_execution_id,
            self.unit_id,
        )


@dataclass(frozen=True, slots=True)
class ResearchAuditSummary:
    """Redacted, revision-pinned index row safe for authorized reads."""

    schema_version: str
    run_id: str
    workflow_kind: ResearchAuditWorkflowKind
    experiment_id: str
    native_execution_id: str
    unit_id: str
    roster_status: ResearchAuditRosterStatus
    unit_state: ResearchAuditUnitState
    start_digest: str
    latest_disposition_digest: str | None
    latest_report_digest: str | None
    attempt_count: int
    outcome: ResearchAuditOutcome | None
    finality: ResearchAuditFinality | None
    coverage: str
    has_recording_references: bool
    provider_present: bool
    prompt_present: bool

    def __post_init__(self) -> None:
        if self.schema_version != RESEARCH_AUDIT_SUMMARY_SCHEMA:
            _fail("research_audit_unsupported_summary_schema")
        object.__setattr__(self, "run_id", _stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "workflow_kind",
            _enum_value(ResearchAuditWorkflowKind, self.workflow_kind),
        )
        for name in ("experiment_id", "native_execution_id", "unit_id"):
            object.__setattr__(self, name, _stable_id(name, getattr(self, name)))
        object.__setattr__(
            self,
            "roster_status",
            _enum_value(ResearchAuditRosterStatus, self.roster_status),
        )
        object.__setattr__(
            self,
            "unit_state",
            _enum_value(ResearchAuditUnitState, self.unit_state),
        )
        object.__setattr__(self, "start_digest", _digest(self.start_digest))
        for name in ("latest_disposition_digest", "latest_report_digest"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _digest(value))
        object.__setattr__(
            self, "attempt_count", _nonneg_int("attempt_count", self.attempt_count)
        )
        if self.outcome is not None:
            object.__setattr__(
                self, "outcome", _enum_value(ResearchAuditOutcome, self.outcome)
            )
        if self.finality is not None:
            object.__setattr__(
                self, "finality", _enum_value(ResearchAuditFinality, self.finality)
            )
        object.__setattr__(self, "coverage", _bounded_text("coverage", self.coverage))
        for name in ("has_recording_references", "provider_present", "prompt_present"):
            if type(getattr(self, name)) is not bool:
                _fail("research_audit_invalid_boolean")

    @property
    def unit_key(self) -> tuple[str, str, str, str]:
        return (
            self.workflow_kind.value,
            self.experiment_id,
            self.native_execution_id,
            self.unit_id,
        )


def research_audit_summary_for(
    start: ResearchAuditStart,
    dispositions: Sequence[ResearchAuditDisposition],
    report: ResearchAuditReport | None = None,
) -> ResearchAuditSummary:
    """Build the redacted summary row for one unit's verified records."""

    state = derive_research_audit_unit_state(start, dispositions)
    ordered = sorted(dispositions, key=lambda row: row.native_attempt_ordinal)
    latest = ordered[-1] if ordered else None
    coverage = "planned"
    if latest is not None:
        coverage = (
            latest.coverage.value
            if latest.coverage.state is ResearchAuditFieldState.PRESENT
            and latest.coverage.value is not None
            else latest.coverage.state.value
        )
    return ResearchAuditSummary(
        schema_version=RESEARCH_AUDIT_SUMMARY_SCHEMA,
        run_id=start.run_id,
        workflow_kind=start.workflow_kind,
        experiment_id=start.experiment_id,
        native_execution_id=start.native_execution_id,
        unit_id=start.unit_id,
        roster_status=start.roster_status,
        unit_state=state,
        start_digest=research_audit_start_digest(start),
        latest_disposition_digest=(
            None if latest is None else research_audit_disposition_digest(latest)
        ),
        latest_report_digest=(
            None if report is None else research_audit_report_digest(report)
        ),
        attempt_count=len(ordered),
        outcome=None if latest is None else latest.outcome,
        finality=None if latest is None else latest.finality,
        coverage=coverage,
        has_recording_references=bool(start.recording.references),
        provider_present=(
            start.model_prompt.provider.state is ResearchAuditFieldState.PRESENT
        ),
        prompt_present=bool(start.model_prompt.prompt_ids.values),
    )


def encode_research_audit_summary(summary: ResearchAuditSummary) -> bytes:
    """Encode one redacted summary to canonical UTF-8 JSON bytes."""

    if type(summary) is not ResearchAuditSummary:
        _fail("research_audit_invalid_summary")
    encoded = canonical_research_audit_json(
        {"summary": summary}  # type: ignore[dict-item]
    ).encode("utf-8")
    if len(encoded) > MAX_RESEARCH_AUDIT_RECORD_BYTES:
        _fail("research_audit_limit_exceeded")
    return encoded


def decode_research_audit_summary(payload: bytes) -> ResearchAuditSummary:
    """Decode and strictly validate canonical summary bytes."""

    root = _mapping(_load(payload), "research_audit_invalid_summary")
    if set(root) != {"summary"}:
        _fail("research_audit_invalid_summary")
    row = _mapping(root["summary"], "research_audit_invalid_summary")
    expected = frozenset(
        {
            "schema_version",
            "run_id",
            "workflow_kind",
            "experiment_id",
            "native_execution_id",
            "unit_id",
            "roster_status",
            "unit_state",
            "start_digest",
            "latest_disposition_digest",
            "latest_report_digest",
            "attempt_count",
            "outcome",
            "finality",
            "coverage",
            "has_recording_references",
            "provider_present",
            "prompt_present",
        }
    )
    _exact_keys(row, expected, "research_audit_invalid_summary")
    outcome = row["outcome"]
    finality = row["finality"]
    return ResearchAuditSummary(
        schema_version=_text(row["schema_version"]),
        run_id=_identifier(row["run_id"]),
        workflow_kind=_enum_value(ResearchAuditWorkflowKind, row["workflow_kind"]),
        experiment_id=_identifier(row["experiment_id"]),
        native_execution_id=_identifier(row["native_execution_id"]),
        unit_id=_identifier(row["unit_id"]),
        roster_status=_enum_value(ResearchAuditRosterStatus, row["roster_status"]),
        unit_state=_enum_value(ResearchAuditUnitState, row["unit_state"]),
        start_digest=_text(row["start_digest"]),
        latest_disposition_digest=(
            None
            if row["latest_disposition_digest"] is None
            else _text(row["latest_disposition_digest"])
        ),
        latest_report_digest=(
            None
            if row["latest_report_digest"] is None
            else _text(row["latest_report_digest"])
        ),
        attempt_count=row["attempt_count"],  # type: ignore[arg-type]
        outcome=(
            None if outcome is None else _enum_value(ResearchAuditOutcome, outcome)
        ),
        finality=(
            None if finality is None else _enum_value(ResearchAuditFinality, finality)
        ),
        coverage=_text(row["coverage"]),
        has_recording_references=_bool(row["has_recording_references"]),
        provider_present=_bool(row["provider_present"]),
        prompt_present=_bool(row["prompt_present"]),
    )


def _bool(value: object) -> bool:
    if type(value) is not bool:
        _fail("research_audit_invalid_boolean")
    return value


def _to_json(value: object) -> Any:
    if isinstance(value, StrEnum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _to_json(getattr(value, field.name)) for field in fields(value)
        }
    if isinstance(value, tuple):
        return [_to_json(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _to_json(item) for key, item in value.items()}
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail("research_audit_non_finite")
        return value
    return value


def canonical_research_audit_json(payload: Mapping[str, object]) -> str:
    """Serialize a JSON-safe provenance mapping in canonical form."""

    return json.dumps(
        _to_json(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    )


def research_audit_science_input_digest(payload: Mapping[str, object]) -> str:
    """Hash only canonical executable inputs, never outputs, IDs, or timings."""

    if type(payload) is not dict:
        _fail("research_audit_invalid_input")
    encoded = canonical_research_audit_json(payload).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _encode_record(record: object) -> bytes:
    encoded = canonical_research_audit_json(
        {"record": record}  # type: ignore[dict-item]
    ).encode("utf-8")
    if len(encoded) > MAX_RESEARCH_AUDIT_RECORD_BYTES:
        _fail("research_audit_limit_exceeded")
    return encoded


def encode_research_audit_start(start: ResearchAuditStart) -> bytes:
    """Encode one start record to canonical UTF-8 JSON bytes."""

    if type(start) is not ResearchAuditStart:
        _fail("research_audit_invalid_start")
    return _encode_record(start)


def encode_research_audit_disposition(
    disposition: ResearchAuditDisposition,
) -> bytes:
    """Encode one disposition record to canonical UTF-8 JSON bytes."""

    if type(disposition) is not ResearchAuditDisposition:
        _fail("research_audit_invalid_disposition")
    return _encode_record(disposition)


def encode_research_audit_report(report: ResearchAuditReport) -> bytes:
    """Encode one report record to canonical UTF-8 JSON bytes."""

    if type(report) is not ResearchAuditReport:
        _fail("research_audit_invalid_report")
    return _encode_record(report)


def research_audit_start_digest(start: ResearchAuditStart) -> str:
    return hashlib.sha256(encode_research_audit_start(start)).hexdigest()


def research_audit_disposition_digest(
    disposition: ResearchAuditDisposition,
) -> str:
    return hashlib.sha256(encode_research_audit_disposition(disposition)).hexdigest()


def research_audit_report_digest(report: ResearchAuditReport) -> str:
    return hashlib.sha256(encode_research_audit_report(report)).hexdigest()


def research_audit_record_digest(
    record: ResearchAuditStart | ResearchAuditDisposition | ResearchAuditReport,
) -> str:
    """Return the canonical digest for any supported audit record."""

    if type(record) is ResearchAuditStart:
        return research_audit_start_digest(record)
    if type(record) is ResearchAuditDisposition:
        return research_audit_disposition_digest(record)
    if type(record) is ResearchAuditReport:
        return research_audit_report_digest(record)
    _fail("research_audit_invalid_record")


def _record_payload(payload: object, expected: frozenset[str]) -> Mapping[str, Any]:
    root = _mapping(payload, "research_audit_invalid_record")
    if set(root) != {"record"}:
        _fail("research_audit_invalid_record")
    record = _mapping(root["record"], "research_audit_invalid_record")
    _exact_keys(record, expected, "research_audit_invalid_record")
    return record


def _decode_text(value: object) -> ResearchAuditText:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "value", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditText(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        value=_text_or_none(row["value"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_integer(value: object) -> ResearchAuditInteger:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "value", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditInteger(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        value=_int_or_none(row["value"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_boolean(value: object) -> ResearchAuditBoolean:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "value", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditBoolean(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        value=_bool_or_none(row["value"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_text_list(value: object) -> ResearchAuditTextList:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "values", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditTextList(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        values=_texts_or_empty(row["values"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_digest(value: object) -> ResearchAuditDigest:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "value", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditDigest(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        value=_text_or_none(row["value"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_digest_list(value: object) -> ResearchAuditDigestList:
    row = _mapping(value, "research_audit_invalid_field")
    _exact_keys(
        row,
        frozenset({"state", "values", "reason_code"}),
        "research_audit_invalid_field",
    )
    return ResearchAuditDigestList(
        state=_enum_value(ResearchAuditFieldState, row["state"]),
        values=_texts_or_empty(row["values"]),
        reason_code=_reason_or_none(row["reason_code"]),
    )


def _decode_reference(value: object) -> ResearchAuditReference:
    row = _mapping(value, "research_audit_invalid_reference")
    _exact_keys(
        row,
        frozenset(
            {
                "reference_kind",
                "reference_id",
                "schema_version",
                "digest",
                "byte_size",
                "restricted",
            }
        ),
        "research_audit_invalid_reference",
    )
    restricted = row["restricted"]
    if type(restricted) is not bool:
        _fail("research_audit_invalid_reference")
    return ResearchAuditReference(
        reference_kind=_enum_value(ResearchAuditReferenceKind, row["reference_kind"]),
        reference_id=row["reference_id"],  # type: ignore[arg-type]
        schema_version=row["schema_version"],  # type: ignore[arg-type]
        digest=row["digest"],  # type: ignore[arg-type]
        byte_size=row["byte_size"],  # type: ignore[arg-type]
        restricted=restricted,
    )


def _decode_reference_list(value: object) -> tuple[ResearchAuditReference, ...]:
    if type(value) is not list:
        _fail("research_audit_invalid_reference")
    if len(value) > MAX_RESEARCH_AUDIT_LIST_ITEMS:
        _fail("research_audit_limit_exceeded")
    return tuple(_decode_reference(item) for item in value)


def _decode_build(value: object) -> ResearchAuditBuild:
    row = _mapping(value, "research_audit_invalid_build")
    _exact_keys(
        row,
        frozenset(
            {
                "package_version",
                "source_revision",
                "build_digest",
                "source_state",
                "runtime_platform",
                "dependency_identity",
            }
        ),
        "research_audit_invalid_build",
    )
    return ResearchAuditBuild(
        package_version=_decode_text(row["package_version"]),
        source_revision=_decode_text(row["source_revision"]),
        build_digest=_decode_digest(row["build_digest"]),
        source_state=_enum_value(ResearchAuditSourceState, row["source_state"]),
        runtime_platform=_decode_text(row["runtime_platform"]),
        dependency_identity=_decode_text(row["dependency_identity"]),
    )


def _decode_schemas(value: object) -> ResearchAuditSchemas:
    row = _mapping(value, "research_audit_invalid_schemas")
    _exact_keys(
        row,
        frozenset(
            {
                "runner_schema",
                "result_schema",
                "replay_schema",
                "codec_version",
                "detached_schemas",
                "observer_protocol",
                "observer_representations",
                "capture_client_build",
            }
        ),
        "research_audit_invalid_schemas",
    )
    return ResearchAuditSchemas(
        runner_schema=_decode_text(row["runner_schema"]),
        result_schema=_decode_text(row["result_schema"]),
        replay_schema=_decode_text(row["replay_schema"]),
        codec_version=_decode_text(row["codec_version"]),
        detached_schemas=_decode_text_list(row["detached_schemas"]),
        observer_protocol=_decode_text(row["observer_protocol"]),
        observer_representations=_decode_text(row["observer_representations"]),
        capture_client_build=_decode_text(row["capture_client_build"]),
    )


def _decode_world(value: object) -> ResearchAuditWorld:
    row = _mapping(value, "research_audit_invalid_world")
    _exact_keys(
        row,
        frozenset(
            {
                "runner_config_schema",
                "runner_config_digest",
                "runner_config_reference",
                "world_config_digest",
                "world_config_reference",
            }
        ),
        "research_audit_invalid_world",
    )
    return ResearchAuditWorld(
        runner_config_schema=_decode_text(row["runner_config_schema"]),
        runner_config_digest=_decode_digest(row["runner_config_digest"]),
        runner_config_reference=_reference_or_none(row["runner_config_reference"]),
        world_config_digest=_digest_or_none(row["world_config_digest"]),
        world_config_reference=_reference_or_none(row["world_config_reference"]),
    )


def _decode_seeds(value: object) -> ResearchAuditSeeds:
    row = _mapping(value, "research_audit_invalid_seeds")
    _exact_keys(
        row,
        frozenset(
            {
                "root_seed",
                "study_seed",
                "arm_seed",
                "replicate_seed",
                "effective_stochastic_identity",
                "effective_comparison_identity",
                "stream_namespaces",
                "derivation_version",
                "prefix_identity",
                "branch_identity",
                "agent_initialization_origin",
            }
        ),
        "research_audit_invalid_seeds",
    )
    return ResearchAuditSeeds(
        root_seed=_decode_integer(row["root_seed"]),
        study_seed=_decode_integer(row["study_seed"]),
        arm_seed=_decode_integer(row["arm_seed"]),
        replicate_seed=_decode_integer(row["replicate_seed"]),
        effective_stochastic_identity=_decode_text(
            row["effective_stochastic_identity"]
        ),
        effective_comparison_identity=_decode_text(
            row["effective_comparison_identity"]
        ),
        stream_namespaces=_decode_text_list(row["stream_namespaces"]),
        derivation_version=_decode_text(row["derivation_version"]),
        prefix_identity=_decode_text(row["prefix_identity"]),
        branch_identity=_decode_text(row["branch_identity"]),
        agent_initialization_origin=_decode_text(row["agent_initialization_origin"]),
    )


def _decode_architecture(value: object) -> ResearchAuditAgentArchitecture:
    row = _mapping(value, "research_audit_invalid_architecture")
    _exact_keys(
        row,
        frozenset(
            {
                "named_variant",
                "founder_strategies",
                "per_agent_modes",
                "capability_config",
                "initialization_profile",
                "scheduler_policy",
                "routing_policy",
                "implementation_ids",
            }
        ),
        "research_audit_invalid_architecture",
    )
    return ResearchAuditAgentArchitecture(
        named_variant=_decode_text(row["named_variant"]),
        founder_strategies=_decode_text_list(row["founder_strategies"]),
        per_agent_modes=_decode_text_list(row["per_agent_modes"]),
        capability_config=_decode_text_list(row["capability_config"]),
        initialization_profile=_decode_text(row["initialization_profile"]),
        scheduler_policy=_decode_text(row["scheduler_policy"]),
        routing_policy=_decode_text(row["routing_policy"]),
        implementation_ids=_decode_text_list(row["implementation_ids"]),
    )


def _decode_model_prompt(value: object) -> ResearchAuditModelPrompt:
    row = _mapping(value, "research_audit_invalid_model_prompt")
    _exact_keys(
        row,
        frozenset(
            {
                "adapter",
                "provider",
                "model",
                "task_routes",
                "effective_options_identity",
                "prompt_ids",
                "prompt_versions",
                "prompt_digests",
                "declared_coverage",
                "observed_coverage",
            }
        ),
        "research_audit_invalid_model_prompt",
    )
    return ResearchAuditModelPrompt(
        adapter=_decode_text(row["adapter"]),
        provider=_decode_text(row["provider"]),
        model=_decode_text(row["model"]),
        task_routes=_decode_text_list(row["task_routes"]),
        effective_options_identity=_decode_text(row["effective_options_identity"]),
        prompt_ids=_decode_text_list(row["prompt_ids"]),
        prompt_versions=_decode_text_list(row["prompt_versions"]),
        prompt_digests=_decode_digest_list(row["prompt_digests"]),
        declared_coverage=_decode_text(row["declared_coverage"]),
        observed_coverage=_decode_text(row["observed_coverage"]),
    )


def _decode_recording(value: object) -> ResearchAuditRecording:
    row = _mapping(value, "research_audit_invalid_recording")
    _exact_keys(
        row,
        frozenset(
            {
                "mode",
                "outcomes",
                "declared_coverage",
                "observed_coverage",
                "references",
            }
        ),
        "research_audit_invalid_recording",
    )
    return ResearchAuditRecording(
        mode=_decode_text(row["mode"]),
        outcomes=_decode_text_list(row["outcomes"]),
        declared_coverage=_decode_text(row["declared_coverage"]),
        observed_coverage=_decode_text(row["observed_coverage"]),
        references=_decode_reference_list(row["references"]),
    )


def _decode_interventions(value: object) -> ResearchAuditInterventionLineage:
    row = _mapping(value, "research_audit_invalid_interventions")
    _exact_keys(
        row,
        frozenset(
            {
                "parent_run",
                "control_unit_id",
                "treatment_unit_ids",
                "fork_boundary",
                "fork_hash",
                "native_fingerprint",
                "lineage_references",
            }
        ),
        "research_audit_invalid_interventions",
    )
    return ResearchAuditInterventionLineage(
        parent_run=_decode_text(row["parent_run"]),
        control_unit_id=_decode_text(row["control_unit_id"]),
        treatment_unit_ids=_decode_text_list(row["treatment_unit_ids"]),
        fork_boundary=_decode_integer(row["fork_boundary"]),
        fork_hash=_decode_digest(row["fork_hash"]),
        native_fingerprint=_decode_digest(row["native_fingerprint"]),
        lineage_references=_decode_reference_list(row["lineage_references"]),
    )


def _decode_analysis(value: object) -> ResearchAuditDatasetAnalysis:
    row = _mapping(value, "research_audit_invalid_analysis")
    _exact_keys(
        row,
        frozenset(
            {
                "native_source_ids",
                "native_source_schema",
                "native_source_digests",
                "finalized_anchor",
                "window_start",
                "window_end",
                "coverage",
                "method_id",
                "method_version",
                "implementation_build",
                "seed_pairing",
                "exclusions",
                "report_reference",
                "report_digest",
            }
        ),
        "research_audit_invalid_analysis",
    )
    return ResearchAuditDatasetAnalysis(
        native_source_ids=_decode_text_list(row["native_source_ids"]),
        native_source_schema=_decode_text(row["native_source_schema"]),
        native_source_digests=_decode_digest_list(row["native_source_digests"]),
        finalized_anchor=_decode_integer(row["finalized_anchor"]),
        window_start=_decode_integer(row["window_start"]),
        window_end=_decode_integer(row["window_end"]),
        coverage=_decode_text(row["coverage"]),
        method_id=_decode_text(row["method_id"]),
        method_version=_decode_text(row["method_version"]),
        implementation_build=_decode_text(row["implementation_build"]),
        seed_pairing=_decode_text_list(row["seed_pairing"]),
        exclusions=_decode_text_list(row["exclusions"]),
        report_reference=_reference_or_none(row["report_reference"]),
        report_digest=_digest_or_none(row["report_digest"]),
    )


_START_KEYS: Final[frozenset[str]] = frozenset(
    field.name for field in fields(ResearchAuditStart)
)
_DISPOSITION_KEYS: Final[frozenset[str]] = frozenset(
    field.name for field in fields(ResearchAuditDisposition)
)
_REPORT_KEYS: Final[frozenset[str]] = frozenset(
    field.name for field in fields(ResearchAuditReport)
)


def decode_research_audit_start(payload: bytes) -> ResearchAuditStart:
    """Decode and strictly validate canonical start bytes."""

    record = _record_payload(_load(payload), _START_KEYS)
    return ResearchAuditStart(
        schema_version=_text(record["schema_version"]),
        run_id=_identifier(record["run_id"]),
        workflow_kind=_enum_value(ResearchAuditWorkflowKind, record["workflow_kind"]),
        experiment_id=_identifier(record["experiment_id"]),
        native_execution_id=_identifier(record["native_execution_id"]),
        unit_id=_identifier(record["unit_id"]),
        roster_status=_enum_value(ResearchAuditRosterStatus, record["roster_status"]),
        plan_id=_decode_text(record["plan_id"]),
        fixture_id=_decode_text(record["fixture_id"]),
        fixture_version=_decode_text(record["fixture_version"]),
        build=_decode_build(record["build"]),
        schemas=_decode_schemas(record["schemas"]),
        world=_decode_world(record["world"]),
        seeds=_decode_seeds(record["seeds"]),
        architecture=_decode_architecture(record["architecture"]),
        model_prompt=_decode_model_prompt(record["model_prompt"]),
        recording=_decode_recording(record["recording"]),
        interventions=_decode_interventions(record["interventions"]),
        science_input_digest=_decode_digest(record["science_input_digest"]),
    )


def decode_research_audit_disposition(payload: bytes) -> ResearchAuditDisposition:
    """Decode and strictly validate canonical disposition bytes."""

    record = _record_payload(_load(payload), _DISPOSITION_KEYS)
    return ResearchAuditDisposition(
        schema_version=_text(record["schema_version"]),
        start_digest=_text(record["start_digest"]),
        run_id=_identifier(record["run_id"]),
        workflow_kind=_enum_value(ResearchAuditWorkflowKind, record["workflow_kind"]),
        experiment_id=_identifier(record["experiment_id"]),
        native_execution_id=_identifier(record["native_execution_id"]),
        unit_id=_identifier(record["unit_id"]),
        native_attempt_ordinal=record["native_attempt_ordinal"],  # type: ignore[arg-type]
        outcome=_enum_value(ResearchAuditOutcome, record["outcome"]),
        finality=_enum_value(ResearchAuditFinality, record["finality"]),
        selected_schemas=_decode_schemas(record["selected_schemas"]),
        coverage=_decode_text(record["coverage"]),
        finalized_anchor=_decode_integer(record["finalized_anchor"]),
        model_prompt=_decode_model_prompt(record["model_prompt"]),
        recording=_decode_recording(record["recording"]),
        native_artifacts=_decode_reference_list(record["native_artifacts"]),
        result_reference=_reference_or_none(record["result_reference"]),
        reason_code=(
            None
            if record["reason_code"] is None
            else _decode_text(record["reason_code"])
        ),
    )


def decode_research_audit_report(payload: bytes) -> ResearchAuditReport:
    """Decode and strictly validate canonical report bytes."""

    record = _record_payload(_load(payload), _REPORT_KEYS)
    return ResearchAuditReport(
        schema_version=_text(record["schema_version"]),
        start_digest=_text(record["start_digest"]),
        run_id=_identifier(record["run_id"]),
        workflow_kind=_enum_value(ResearchAuditWorkflowKind, record["workflow_kind"]),
        experiment_id=_identifier(record["experiment_id"]),
        native_execution_id=_identifier(record["native_execution_id"]),
        unit_id=_identifier(record["unit_id"]),
        native_input_digest=_text(record["native_input_digest"]),
        native_terminal_digest=_text(record["native_terminal_digest"]),
        analysis=_decode_analysis(record["analysis"]),
    )


def _load(payload: bytes) -> object:
    if type(payload) not in {bytes, bytearray}:
        _fail("research_audit_invalid_record")
    if len(payload) > MAX_RESEARCH_AUDIT_RECORD_BYTES:
        _fail("research_audit_limit_exceeded")
    try:
        return json.loads(bytes(payload).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ResearchAuditError("research_audit_invalid_record") from exc


def _text(value: object) -> str:
    return _bounded_text("value", value)


def _identifier(value: object) -> str:
    return _stable_id("value", value)


def _text_or_none(value: object) -> str | None:
    if value is None:
        return None
    return _text(value)


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    return _nonneg_int("value", value)


def _bool_or_none(value: object) -> bool | None:
    if value is None:
        return None
    if type(value) is not bool:
        _fail("research_audit_invalid_boolean")
    return value


def _texts_or_empty(value: object) -> tuple[str, ...]:
    if type(value) is not list:
        _fail("research_audit_invalid_list")
    return tuple(value)


def _reason_or_none(value: object) -> ResearchAuditReasonCode | None:
    if value is None:
        return None
    return _enum_value(ResearchAuditReasonCode, value)  # type: ignore[return-value]


def _digest_or_none(value: object) -> ResearchAuditDigest | None:
    if value is None:
        return None
    return _decode_digest(value)


def _reference_or_none(value: object) -> ResearchAuditReference | None:
    if value is None:
        return None
    return _decode_reference(value)


def derive_research_audit_unit_state(
    start: ResearchAuditStart,
    dispositions: Sequence[ResearchAuditDisposition],
) -> ResearchAuditUnitState:
    """Derive one unit state from its roster entry and latest native attempt."""

    if type(start) is not ResearchAuditStart:
        _fail("research_audit_invalid_start")
    if start.roster_status is ResearchAuditRosterStatus.PROTOCOL_EXCLUDED:
        if dispositions:
            _fail("research_audit_protocol_excluded_dispatched")
        return ResearchAuditUnitState.PROTOCOL_EXCLUDED
    if not dispositions:
        return ResearchAuditUnitState.PLANNED
    ordered = sorted(dispositions, key=lambda row: row.native_attempt_ordinal)
    ordinals = [row.native_attempt_ordinal for row in ordered]
    if ordinals != list(range(1, len(ordered) + 1)):
        _fail("research_audit_attempt_gap")
    for disposition in ordered:
        if disposition.unit_key != start.unit_key:
            _fail("research_audit_unit_mismatch")
    latest = ordered[-1]
    if latest.outcome is ResearchAuditOutcome.COMPLETED:
        return ResearchAuditUnitState.COMPLETED
    if latest.outcome is ResearchAuditOutcome.INTERRUPTED:
        return ResearchAuditUnitState.INTERRUPTED
    return ResearchAuditUnitState.FAILED


def validate_research_audit_disposition_for_start(
    start: ResearchAuditStart,
    disposition: ResearchAuditDisposition,
    *,
    start_digest: str | None = None,
) -> None:
    """Reject a disposition that does not bind the exact start and unit."""

    expected = start_digest or research_audit_start_digest(start)
    if disposition.start_digest != expected:
        _fail("research_audit_start_mismatch")
    if disposition.unit_key != start.unit_key:
        _fail("research_audit_unit_mismatch")


def validate_research_audit_report_for_start(
    start: ResearchAuditStart,
    report: ResearchAuditReport,
    *,
    start_digest: str | None = None,
) -> None:
    """Reject a report that does not bind the exact start and unit."""

    expected = start_digest or research_audit_start_digest(start)
    if report.start_digest != expected:
        _fail("research_audit_start_mismatch")
    if report.unit_key != start.unit_key:
        _fail("research_audit_unit_mismatch")


class ResearchAuditPublisher(Protocol):
    """Write-only surface for immutable audit records."""

    def publish_start(self, start: ResearchAuditStart) -> str: ...

    def publish_disposition(self, disposition: ResearchAuditDisposition) -> str: ...

    def publish_report(self, report: ResearchAuditReport) -> str: ...


class ResearchAuditReader(Protocol):
    """Read-only surface over published redacted summaries."""

    def list_for_run(
        self, run_id: str, *, revision: str | None = None
    ) -> tuple[ResearchAuditSummary, ...]: ...

    def read_for_run(
        self,
        run_id: str,
        unit_key: tuple[str, str, str, str],
        *,
        revision: str | None = None,
    ) -> ResearchAuditSummary | None: ...

    def list_experiments(self) -> tuple[str, ...]: ...

    def read_experiment(
        self, experiment_id: str, *, revision: str | None = None
    ) -> tuple[ResearchAuditSummary, ...]: ...

    def read_start(
        self, run_id: str, unit_key: tuple[str, str, str, str]
    ) -> ResearchAuditStart | None: ...


_LOG.debug("research_audit_contracts_loaded policy=%s", RESEARCH_AUDIT_POLICY_VERSION)
