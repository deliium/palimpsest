"""Bounded detached research-report view contracts.

A report view is a presentation projection over an already-finalized native run.
It never recomputes analysis, never feeds cognition, and never contains prompts,
messages, raw event payloads, credentials, or absolute paths.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass, fields
from enum import StrEnum
from typing import Any, Final, NoReturn

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_RESEARCH_REPORT_VIEW_BYTES",
    "RESEARCH_REPORT_VIEW_SCHEMA",
    "ResearchReportEvidenceClass",
    "ResearchReportFamily",
    "ResearchReportRow",
    "ResearchReportSection",
    "ResearchReportView",
    "ResearchReportViewError",
    "decode_research_report_view",
    "encode_research_report_view",
    "research_report_view_revision",
]

RESEARCH_REPORT_VIEW_SCHEMA: Final[str] = "research-report-view-v1"
MAX_RESEARCH_REPORT_VIEW_BYTES: Final[int] = 1_048_576
_MAX_TEXT: Final[int] = 512
_HEX: Final[frozenset[str]] = frozenset("0123456789abcdef")


class ResearchReportViewError(ValueError):
    """Fail-closed report-view contract violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "research_report_view_invalid"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise ResearchReportViewError(code)


def _text(value: object) -> str:
    if (
        type(value) is not str
        or not value
        or len(value) > _MAX_TEXT
        or value != value.strip()
        or any(unicodedata.category(ch) == "Cc" for ch in value)
    ):
        _fail("research_report_view_invalid_text")
    return value


def _stable(value: object) -> str:
    try:
        return require_stable_id("value", value)
    except (TypeError, ValueError) as exc:
        raise ResearchReportViewError(
            "research_report_view_invalid_identifier"
        ) from exc


def _tick(value: object) -> int:
    try:
        return require_exact_nonneg_int("value", value)
    except (TypeError, ValueError) as exc:
        raise ResearchReportViewError("research_report_view_invalid_tick") from exc


def _digest(value: object) -> str:
    if (
        type(value) is not str
        or len(value) != 64
        or any(ch not in _HEX for ch in value)
    ):
        _fail("research_report_view_invalid_digest")
    return value


class ResearchReportFamily(StrEnum):
    """Closed detached report families."""

    RESILIENCE = "resilience"
    COLLAPSE_RECOVERY = "collapse-recovery"
    INSTITUTION_NETWORKS = "institution-networks"
    IDEOLOGY_LIKE = "ideology-like"
    RELIGION_LIKE = "religion-like"


class ResearchReportEvidenceClass(StrEnum):
    """Authority layer of one report section."""

    OBJECTIVE = "objective"
    OWNER_SCOPED = "owner_scoped"
    ANALYTICAL = "analytical"


@dataclass(frozen=True, slots=True)
class ResearchReportRow:
    """One bounded presentation row with native units and coverage."""

    row_id: str
    label: str
    values: tuple[tuple[str, str], ...]
    window_start: int
    window_end: int
    coverage_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "row_id", _stable(self.row_id))
        object.__setattr__(self, "label", _text(self.label))
        if type(self.values) is not tuple:
            _fail("research_report_view_invalid_row")
        pairs: list[tuple[str, str]] = []
        for item in self.values:
            if not isinstance(item, tuple) or len(item) != 2:
                _fail("research_report_view_invalid_row")
            pairs.append((_text(item[0]), _text(item[1])))
        keys = [item[0] for item in pairs]
        if len(keys) != len(set(keys)):
            _fail("research_report_view_invalid_row")
        object.__setattr__(self, "values", tuple(pairs))
        object.__setattr__(self, "window_start", _tick(self.window_start))
        object.__setattr__(self, "window_end", _tick(self.window_end))
        if self.window_end < self.window_start:
            _fail("research_report_view_invalid_row")
        if self.coverage_reason is not None:
            object.__setattr__(self, "coverage_reason", _text(self.coverage_reason))


@dataclass(frozen=True, slots=True)
class ResearchReportSection:
    """One evidence-class section with native denominators."""

    section_id: str
    evidence_class: ResearchReportEvidenceClass
    method_id: str
    method_version: str
    unit: str
    window_start: int
    window_end: int
    eligible: int | None
    observed: int | None
    excluded: int | None
    coverage_reason: str | None
    rows: tuple[ResearchReportRow, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "section_id", _stable(self.section_id))
        if not isinstance(self.evidence_class, ResearchReportEvidenceClass):
            _fail("research_report_view_invalid_section")
        for name in ("method_id", "method_version", "unit"):
            object.__setattr__(self, name, _text(getattr(self, name)))
        object.__setattr__(self, "window_start", _tick(self.window_start))
        object.__setattr__(self, "window_end", _tick(self.window_end))
        if self.window_end < self.window_start:
            _fail("research_report_view_invalid_section")
        for name in ("eligible", "observed", "excluded"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _tick(value))
        if self.coverage_reason is not None:
            object.__setattr__(self, "coverage_reason", _text(self.coverage_reason))
        rows = tuple(sorted(self.rows, key=lambda row: row.row_id))
        if len({row.row_id for row in rows}) != len(rows):
            _fail("research_report_view_invalid_section")
        object.__setattr__(self, "rows", rows)


@dataclass(frozen=True, slots=True)
class ResearchReportView:
    """One immutable revision of a detached research report family."""

    schema_version: str
    revision: str
    run_id: str
    family: ResearchReportFamily
    boundary: int
    report_schema: str
    report_digest: str
    dataset_versions: tuple[tuple[str, str], ...]
    dataset_digests: tuple[str, ...]
    audit_report_digest: str | None
    window_start: int
    window_end: int
    coverage_reason: str | None
    sections: tuple[ResearchReportSection, ...]

    def __post_init__(self) -> None:
        if self.schema_version != RESEARCH_REPORT_VIEW_SCHEMA:
            _fail("research_report_view_unsupported_schema")
        object.__setattr__(self, "revision", _digest(self.revision))
        object.__setattr__(self, "run_id", _stable(self.run_id))
        if not isinstance(self.family, ResearchReportFamily):
            _fail("research_report_view_invalid_family")
        object.__setattr__(self, "boundary", _tick(self.boundary))
        object.__setattr__(self, "report_schema", _text(self.report_schema))
        object.__setattr__(self, "report_digest", _digest(self.report_digest))
        if type(self.dataset_versions) is not tuple:
            _fail("research_report_view_invalid_dataset")
        versions: list[tuple[str, str]] = []
        for item in self.dataset_versions:
            if not isinstance(item, tuple) or len(item) != 2:
                _fail("research_report_view_invalid_dataset")
            versions.append((_text(item[0]), _text(item[1])))
        object.__setattr__(self, "dataset_versions", tuple(sorted(versions)))
        if type(self.dataset_digests) is not tuple:
            _fail("research_report_view_invalid_dataset")
        object.__setattr__(
            self,
            "dataset_digests",
            tuple(sorted({_digest(item) for item in self.dataset_digests})),
        )
        if self.audit_report_digest is not None:
            object.__setattr__(
                self, "audit_report_digest", _digest(self.audit_report_digest)
            )
        object.__setattr__(self, "window_start", _tick(self.window_start))
        object.__setattr__(self, "window_end", _tick(self.window_end))
        if self.window_end < self.window_start:
            _fail("research_report_view_invalid_window")
        if self.coverage_reason is not None:
            object.__setattr__(self, "coverage_reason", _text(self.coverage_reason))
        sections = tuple(sorted(self.sections, key=lambda row: row.section_id))
        if len({row.section_id for row in sections}) != len(sections):
            _fail("research_report_view_invalid_section")
        object.__setattr__(self, "sections", sections)


def _to_json(value: object) -> Any:
    if isinstance(value, StrEnum):
        return value.value
    if hasattr(value, "__dataclass_fields__"):
        return {
            field.name: _to_json(getattr(value, field.name))
            for field in fields(value)  # type: ignore[arg-type]
        }
    if isinstance(value, tuple):
        return [_to_json(item) for item in value]
    return value


def _canonical(payload: object) -> bytes:
    return json.dumps(
        _to_json(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")


def _revision_payload(view: ResearchReportView) -> bytes:
    payload = _to_json(view)
    if type(payload) is not dict:
        _fail("research_report_view_invalid")
    payload["revision"] = ""
    return _canonical(payload)


def research_report_view_revision(view: ResearchReportView) -> str:
    """Return the revision bound to the canonical payload excluding itself."""

    return hashlib.sha256(_revision_payload(view)).hexdigest()


def encode_research_report_view(view: ResearchReportView) -> bytes:
    """Encode one report view after verifying its self-bound revision."""

    if type(view) is not ResearchReportView:
        _fail("research_report_view_invalid")
    if research_report_view_revision(view) != view.revision:
        _fail("research_report_view_revision_mismatch")
    payload = _canonical(view)
    if len(payload) > MAX_RESEARCH_REPORT_VIEW_BYTES:
        _fail("research_report_view_limit_exceeded")
    return payload


def decode_research_report_view(payload: bytes) -> ResearchReportView:
    """Decode one strict report-view document."""

    if type(payload) not in {bytes, bytearray}:
        _fail("research_report_view_invalid")
    if len(payload) > MAX_RESEARCH_REPORT_VIEW_BYTES:
        _fail("research_report_view_limit_exceeded")
    try:
        root = json.loads(bytes(payload).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ResearchReportViewError("research_report_view_invalid") from exc
    if type(root) is not dict:
        _fail("research_report_view_invalid")
    expected = {
        "schema_version",
        "revision",
        "run_id",
        "family",
        "boundary",
        "report_schema",
        "report_digest",
        "dataset_versions",
        "dataset_digests",
        "audit_report_digest",
        "window_start",
        "window_end",
        "coverage_reason",
        "sections",
    }
    if set(root) != expected:
        _fail("research_report_view_invalid")
    try:
        sections = tuple(
            ResearchReportSection(
                section_id=row["section_id"],
                evidence_class=ResearchReportEvidenceClass(row["evidence_class"]),
                method_id=row["method_id"],
                method_version=row["method_version"],
                unit=row["unit"],
                window_start=row["window_start"],
                window_end=row["window_end"],
                eligible=row["eligible"],
                observed=row["observed"],
                excluded=row["excluded"],
                coverage_reason=row["coverage_reason"],
                rows=tuple(
                    ResearchReportRow(
                        row_id=item["row_id"],
                        label=item["label"],
                        values=tuple((pair[0], pair[1]) for pair in item["values"]),
                        window_start=item["window_start"],
                        window_end=item["window_end"],
                        coverage_reason=item["coverage_reason"],
                    )
                    for item in row["rows"]
                ),
            )
            for row in root["sections"]
        )
        view = ResearchReportView(
            schema_version=root["schema_version"],
            revision=root["revision"],
            run_id=root["run_id"],
            family=ResearchReportFamily(root["family"]),
            boundary=root["boundary"],
            report_schema=root["report_schema"],
            report_digest=root["report_digest"],
            dataset_versions=tuple(
                (pair[0], pair[1]) for pair in root["dataset_versions"]
            ),
            dataset_digests=tuple(root["dataset_digests"]),
            audit_report_digest=root["audit_report_digest"],
            window_start=root["window_start"],
            window_end=root["window_end"],
            coverage_reason=root["coverage_reason"],
            sections=sections,
        )
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise ResearchReportViewError("research_report_view_invalid") from exc
    if research_report_view_revision(view) != view.revision:
        _fail("research_report_view_revision_mismatch")
    return view
