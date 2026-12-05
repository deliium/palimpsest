"""Immutable detached culture-and-knowledge evidence for the observer.

This module owns only neutral, read-only contracts. It never imports agent
ledgers, capture producers, analysis detectors, or persistence adapters, and it
confers no world authority. One publication is produced after an ordinary run
has completed and is always scoped to one ``(view, owner_id)`` projection.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, NoReturn, Protocol, runtime_checkable
from unicodedata import category

__all__ = [
    "CULTURE_KNOWLEDGE_API_PAGE_BYTES",
    "CULTURE_KNOWLEDGE_API_PAGE_ROWS",
    "CULTURE_KNOWLEDGE_GENERATION_BYTES",
    "CULTURE_KNOWLEDGE_GENERATION_ROWS",
    "CULTURE_KNOWLEDGE_MAX_OWNERS",
    "CULTURE_KNOWLEDGE_MAX_SAMPLES",
    "CULTURE_KNOWLEDGE_MAX_TICKS",
    "CULTURE_KNOWLEDGE_PROTOCOL",
    "CULTURE_KNOWLEDGE_SAMPLE_INTERVAL",
    "CULTURE_KNOWLEDGE_SCOPE_REVISION_DOMAIN",
    "OBSERVER_CULTURE_PAGE_SCHEMA",
    "OBSERVER_CULTURE_PUBLICATION_SCHEMA",
    "CultureBoundaryAnchor",
    "CultureBoundaryRow",
    "CultureDescriptor",
    "CultureDistributionRow",
    "CultureKnowledgeAnchorKind",
    "CultureKnowledgeAxis",
    "CultureKnowledgeCoverage",
    "CultureKnowledgeDistributionRelation",
    "CultureKnowledgeError",
    "CultureKnowledgeEvidenceClass",
    "CultureKnowledgeFamily",
    "CultureKnowledgeLineageRelation",
    "CultureKnowledgeManifest",
    "CultureKnowledgeProjection",
    "CultureKnowledgeReadPort",
    "CultureKnowledgeReason",
    "CultureKnowledgeScopeRef",
    "CultureKnowledgeSection",
    "CultureKnowledgeStoredScope",
    "CultureKnowledgeView",
    "CultureKnowledgeWritePort",
    "CultureLineageRow",
    "CultureSourceDigest",
    "CultureTechnologyDescriptor",
    "CultureTerminalProof",
    "CultureTraitRow",
    "CultureVocabularyDescriptor",
    "ScientificModelDescriptor",
    "culture_boundary_id",
    "culture_distribution_id",
    "culture_knowledge_digest",
    "culture_lineage_id",
    "culture_manifest_digest",
    "culture_native_identity_id",
    "culture_scope_revision",
    "culture_trait_id",
    "decode_culture_knowledge_manifest",
    "decode_culture_projection",
    "encode_culture_knowledge_manifest",
    "encode_culture_projection",
    "projection_row_count",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.observer_culture_knowledge")

OBSERVER_CULTURE_PUBLICATION_SCHEMA: Final[str] = "observer-culture-publication-v1"
OBSERVER_CULTURE_PAGE_SCHEMA: Final[str] = "observer-culture-page-v1"
CULTURE_KNOWLEDGE_PROTOCOL: Final[str] = "observer-culture-knowledge-v1"
CULTURE_KNOWLEDGE_SCOPE_REVISION_DOMAIN: Final[str] = (
    "palimpsest.observer_culture_knowledge.scope_revision.v1"
)
CULTURE_KNOWLEDGE_MAX_TICKS: Final[int] = 512
CULTURE_KNOWLEDGE_SAMPLE_INTERVAL: Final[int] = 32
CULTURE_KNOWLEDGE_MAX_OWNERS: Final[int] = 32
CULTURE_KNOWLEDGE_MAX_SAMPLES: Final[int] = 17
CULTURE_KNOWLEDGE_GENERATION_BYTES: Final[int] = 32 * 1024 * 1024
CULTURE_KNOWLEDGE_GENERATION_ROWS: Final[int] = 65_536
CULTURE_KNOWLEDGE_API_PAGE_ROWS: Final[int] = 25
CULTURE_KNOWLEDGE_API_PAGE_BYTES: Final[int] = 256 * 1024

_PARTITION_LIMITS: Final[dict[str, tuple[int, int]]] = {
    "objective": (1024 * 1024, 4096),
    "researcher": (4 * 1024 * 1024, 8192),
    "agent": (768 * 1024, 1536),
}
_MAX_LABEL_BYTES: Final[int] = 96
_MAX_ID_BYTES: Final[int] = 512
_MAX_SOURCE_BYTES: Final[int] = 128
_MAX_SAFE_JSON_INT: Final[int] = 2**53 - 1
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"^(boundary|trait|distribution|lineage):([a-z][a-z0-9_]*):([0-9a-f]{64})$"
)
_SOURCE_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z][a-z0-9_.:-]{0,127}$")
_ERROR_CODES: Final[frozenset[str]] = frozenset(
    {
        "invalid_culture_knowledge_contract",
        "culture_knowledge_row_too_large",
        "culture_knowledge_duplicate_id",
        "culture_knowledge_future_evidence",
        "culture_knowledge_cap",
        "culture_knowledge_scope_mismatch",
        "culture_knowledge_corrupt",
    }
)


class CultureKnowledgeError(ValueError):
    """Fail closed without echoing caller payloads or private identifiers."""

    def __init__(self, code: str = "invalid_culture_knowledge_contract") -> None:
        if code not in _ERROR_CODES:
            code = "invalid_culture_knowledge_contract"
        self.code = code
        _LOG.debug("culture_knowledge_rejected reason_code=%s", code)
        super().__init__(code)


def _fail(code: str = "invalid_culture_knowledge_contract") -> NoReturn:
    raise CultureKnowledgeError(code)


def _token(value: object, name: str = "value") -> str:
    if type(value) is not str or not 1 <= len(value) <= _MAX_ID_BYTES:
        _fail()
    if value != value.strip() or any(category(c) == "Cc" for c in value):
        _fail()
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        _fail()
    _LOG.debug("culture_knowledge_token_validated field=%s length=%s", name, len(value))
    return value


def _label(value: object) -> str:
    if type(value) is not str or not value or value != value.strip():
        _fail()
    if any(category(c) == "Cc" for c in value):
        _fail()
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeError:
        _fail()
    if len(encoded) > _MAX_LABEL_BYTES:
        _fail("culture_knowledge_row_too_large")
    return value


def _digest(value: object) -> str:
    if type(value) is not str or _DIGEST_RE.fullmatch(value) is None:
        _fail()
    return value


def _count(value: object, *, maximum: int = _MAX_SAFE_JSON_INT) -> int:
    if type(value) is not int or not 0 <= value <= maximum:
        _fail()
    return value


def _optional_count(value: object) -> int | None:
    return None if value is None else _count(value)


def _enum(value: object, expected: type[StrEnum]) -> None:
    if type(value) is not expected:
        _fail()


def _family(value: object) -> CultureKnowledgeFamily:
    if type(value) is not CultureKnowledgeFamily:
        _fail()
    return value


def _row_id(value: object, prefix: str) -> str:
    text = _token(value, "row_id")
    match = _ID_RE.fullmatch(text)
    if match is None or match.group(1) != prefix:
        _fail()
    return text


def _row_family(value: str) -> CultureKnowledgeFamily:
    match = _ID_RE.fullmatch(value)
    if match is None:
        _fail()
    try:
        return CultureKnowledgeFamily(match.group(2))
    except ValueError:
        _fail()


class CultureKnowledgeFamily(StrEnum):
    TECHNOLOGY_DIFFUSION = "technology_diffusion"
    SCIENTIFIC_MODELS = "scientific_models"
    CULTURAL_NARRATIVES = "cultural_narratives"
    VOCABULARY = "vocabulary"
    IDEOLOGY_LIKE_CLUSTERS = "ideology_like_clusters"
    RELIGION_LIKE_CLUSTERS = "religion_like_clusters"
    INSTITUTIONAL_NORMS = "institutional_norms"


class CultureKnowledgeView(StrEnum):
    OBJECTIVE = "objective"
    RESEARCHER = "researcher"
    AGENT = "agent"


class CultureKnowledgeEvidenceClass(StrEnum):
    OBJECTIVE = "OBJECTIVE"
    SUBJECTIVE = "SUBJECTIVE"
    ANALYTICAL = "ANALYTICAL"


class CultureKnowledgeCoverage(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class CultureKnowledgeReason(StrEnum):
    CHANNEL_DISABLED = "channel_disabled"
    CAPTURE_MISSING = "capture_missing"
    CAPTURE_GAP = "capture_gap"
    CAPTURE_CAP = "capture_cap"
    SOURCE_UNQUALIFIED = "source_unqualified"
    OWNER_UNAVAILABLE = "owner_unavailable"
    RESEARCHER_ONLY = "researcher_only"
    TRAIT_NOT_YET_OBSERVED = "trait_not_yet_observed"


class CultureKnowledgeSection(StrEnum):
    BOUNDARIES = "boundaries"
    TRAITS = "traits"
    DISTRIBUTION = "distribution"
    LINEAGE = "lineage"


class CultureKnowledgeAxis(StrEnum):
    GEOGRAPHIC = "geographic"
    SOCIAL = "social"


class CultureKnowledgeAnchorKind(StrEnum):
    LOCATION = "location"
    REGION = "region"
    AGENT = "agent"
    CATEGORY = "category"


class CultureKnowledgeDistributionRelation(StrEnum):
    PRESENT = "present"
    OBSERVED_EXECUTION = "observed_execution"
    CARRIER = "carrier"
    AUTHOR = "author"
    SUPPORTER = "supporter"
    WITNESS = "witness"
    RECIPIENT = "recipient"


class CultureKnowledgeLineageRelation(StrEnum):
    ORIGIN = "origin"
    REVISION = "revision"
    TRANSMISSION = "transmission"
    COPY = "copy"
    CONTINUATION = "continuation"
    SPLIT = "split"
    MERGE = "merge"
    WITHDRAWAL = "withdrawal"
    LOSS = "loss"
    REDISCOVERY = "rediscovery"
    UNKNOWN_SOURCE = "unknown_source"


@dataclass(frozen=True, slots=True)
class CultureTechnologyDescriptor:
    process_code: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "process_code", _token(self.process_code, "process_code")
        )


@dataclass(frozen=True, slots=True)
class ScientificModelDescriptor:
    target_kind: str
    lifecycle: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_kind", _token(self.target_kind, "target_kind"))
        object.__setattr__(self, "lifecycle", _token(self.lifecycle, "lifecycle"))


@dataclass(frozen=True, slots=True)
class CultureVocabularyDescriptor:
    lexeme: str

    def __post_init__(self) -> None:
        value = _label(self.lexeme)
        if any(character.isspace() for character in value):
            _fail()
        object.__setattr__(self, "lexeme", value)


type CultureDescriptor = (
    CultureTechnologyDescriptor
    | ScientificModelDescriptor
    | CultureVocabularyDescriptor
)


@dataclass(frozen=True, slots=True)
class CultureBoundaryAnchor:
    """Private, exact journal proof for one retained full sample."""

    boundary: int
    predecessor_commit_hash: str
    state_revision: int

    def __post_init__(self) -> None:
        boundary = _count(self.boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if boundary < 1:
            _fail()
        object.__setattr__(self, "boundary", boundary)
        object.__setattr__(
            self,
            "predecessor_commit_hash",
            _digest(self.predecessor_commit_hash),
        )
        object.__setattr__(self, "state_revision", _count(self.state_revision))


@dataclass(frozen=True, slots=True)
class CultureTerminalProof:
    """Private terminal commit proof; never part of a public revision."""

    boundary: int
    predecessor_commit_hash: str
    state_revision: int
    event_count: int

    def __post_init__(self) -> None:
        boundary = _count(self.boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if boundary < 1:
            _fail()
        object.__setattr__(self, "boundary", boundary)
        object.__setattr__(
            self,
            "predecessor_commit_hash",
            _digest(self.predecessor_commit_hash),
        )
        object.__setattr__(self, "state_revision", _count(self.state_revision))
        object.__setattr__(self, "event_count", _count(self.event_count))

    @property
    def anchor(self) -> CultureBoundaryAnchor:
        return CultureBoundaryAnchor(
            boundary=self.boundary,
            predecessor_commit_hash=self.predecessor_commit_hash,
            state_revision=self.state_revision,
        )


@dataclass(frozen=True, slots=True)
class CultureSourceDigest:
    """Private source digest used only for internal integrity verification."""

    source: str
    digest: str

    def __post_init__(self) -> None:
        if type(self.source) is not str or _SOURCE_RE.fullmatch(self.source) is None:
            _fail()
        object.__setattr__(self, "digest", _digest(self.digest))


@dataclass(frozen=True, slots=True)
class CultureBoundaryRow:
    id: str
    evidence_class: CultureKnowledgeEvidenceClass
    boundary: int
    window_start: int | None
    coverage: CultureKnowledgeCoverage
    reason: CultureKnowledgeReason | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _row_id(self.id, "boundary"))
        _enum(self.evidence_class, CultureKnowledgeEvidenceClass)
        boundary = _count(self.boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if boundary < 1:
            _fail()
        object.__setattr__(self, "boundary", boundary)
        if self.window_start is not None:
            start = _count(self.window_start, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
            if start >= boundary:
                _fail("culture_knowledge_future_evidence")
            object.__setattr__(self, "window_start", start)
        _enum(self.coverage, CultureKnowledgeCoverage)
        if self.coverage is CultureKnowledgeCoverage.COMPLETE:
            if self.reason is not None:
                _fail()
        else:
            if self.reason is None:
                _fail()
            _enum(self.reason, CultureKnowledgeReason)


@dataclass(frozen=True, slots=True)
class CultureTraitRow:
    id: str
    evidence_class: CultureKnowledgeEvidenceClass
    label: str
    first_boundary: int
    descriptor: CultureDescriptor | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _row_id(self.id, "trait"))
        _enum(self.evidence_class, CultureKnowledgeEvidenceClass)
        object.__setattr__(self, "label", _label(self.label))
        first = _count(self.first_boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if first < 1:
            _fail()
        object.__setattr__(self, "first_boundary", first)
        if self.descriptor is not None and type(self.descriptor) not in (
            CultureTechnologyDescriptor,
            ScientificModelDescriptor,
            CultureVocabularyDescriptor,
        ):
            _fail()


@dataclass(frozen=True, slots=True)
class CultureDistributionRow:
    id: str
    evidence_class: CultureKnowledgeEvidenceClass
    trait_id: str
    axis: CultureKnowledgeAxis
    anchor_kind: CultureKnowledgeAnchorKind | None
    anchor_id: str | None
    count: int
    eligible: int | None
    relation: CultureKnowledgeDistributionRelation

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _row_id(self.id, "distribution"))
        _enum(self.evidence_class, CultureKnowledgeEvidenceClass)
        object.__setattr__(self, "trait_id", _token(self.trait_id, "trait_id"))
        _enum(self.axis, CultureKnowledgeAxis)
        count = _count(self.count)
        object.__setattr__(self, "count", count)
        eligible = _optional_count(self.eligible)
        if eligible is not None and count > eligible:
            _fail()
        object.__setattr__(self, "eligible", eligible)
        _enum(self.relation, CultureKnowledgeDistributionRelation)
        if (self.anchor_kind is None) != (self.anchor_id is None):
            _fail()
        if self.anchor_kind is not None:
            _enum(self.anchor_kind, CultureKnowledgeAnchorKind)
            object.__setattr__(self, "anchor_id", _token(self.anchor_id, "anchor_id"))
            if self.axis is CultureKnowledgeAxis.GEOGRAPHIC:
                if self.anchor_kind not in {
                    CultureKnowledgeAnchorKind.LOCATION,
                    CultureKnowledgeAnchorKind.REGION,
                }:
                    _fail()
            elif self.anchor_kind not in {
                CultureKnowledgeAnchorKind.AGENT,
                CultureKnowledgeAnchorKind.CATEGORY,
            }:
                _fail()


@dataclass(frozen=True, slots=True)
class CultureLineageRow:
    id: str
    evidence_class: CultureKnowledgeEvidenceClass
    trait_id: str
    source_id: str | None
    source_label: str | None
    target_id: str
    target_label: str
    relation: CultureKnowledgeLineageRelation
    observed_boundary: int
    window_start: int | None
    native_tick: int | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _row_id(self.id, "lineage"))
        _enum(self.evidence_class, CultureKnowledgeEvidenceClass)
        object.__setattr__(self, "trait_id", _token(self.trait_id, "trait_id"))
        _enum(self.relation, CultureKnowledgeLineageRelation)
        if (self.source_id is None) != (self.source_label is None):
            _fail()
        if self.source_id is not None:
            object.__setattr__(self, "source_id", _token(self.source_id, "source_id"))
            object.__setattr__(self, "source_label", _label(self.source_label))
        object.__setattr__(self, "target_id", _token(self.target_id, "target_id"))
        object.__setattr__(self, "target_label", _label(self.target_label))
        boundary = _count(self.observed_boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if boundary < 1:
            _fail()
        object.__setattr__(self, "observed_boundary", boundary)
        if self.window_start is not None:
            start = _count(self.window_start, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
            if start >= boundary:
                _fail("culture_knowledge_future_evidence")
            object.__setattr__(self, "window_start", start)
        if self.native_tick is not None:
            tick = _count(self.native_tick, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
            if tick >= boundary:
                _fail("culture_knowledge_future_evidence")
            object.__setattr__(self, "native_tick", tick)
        if self.source_id is None and self.relation not in {
            CultureKnowledgeLineageRelation.ORIGIN,
            CultureKnowledgeLineageRelation.UNKNOWN_SOURCE,
            CultureKnowledgeLineageRelation.REDISCOVERY,
        }:
            _fail()


type CultureRow = (
    CultureBoundaryRow | CultureTraitRow | CultureDistributionRow | CultureLineageRow
)


def _identity_payload(
    kind: str,
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    native_kind: str,
    native_id: str,
    native_owner: str | None,
    discriminant: tuple[object, ...],
) -> dict[str, object]:
    _enum(view, CultureKnowledgeView)
    _family(family)
    _token(run_id, "run_id")
    if view is CultureKnowledgeView.AGENT:
        _token(owner_id, "owner_id")
    elif owner_id is not None:
        _fail("culture_knowledge_scope_mismatch")
    if native_owner is not None:
        _token(native_owner, "native_owner")
    return {
        "domain": "palimpsest.observer_culture_knowledge.identity.v1",
        "kind": kind,
        "run_id": run_id,
        "view": view.value,
        "owner_id": owner_id,
        "family": family.value,
        "native_kind": _token(native_kind, "native_kind"),
        "native_owner": native_owner,
        "native_id": _token(native_id, "native_id"),
        "discriminant": list(discriminant),
    }


def _identity_id(
    kind: str,
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    native_kind: str,
    native_id: str,
    native_owner: str | None = None,
    discriminant: tuple[object, ...] = (),
) -> str:
    encoded = _canonical(
        _identity_payload(
            kind,
            run_id=run_id,
            view=view,
            owner_id=owner_id,
            family=family,
            native_kind=native_kind,
            native_id=native_id,
            native_owner=native_owner,
            discriminant=discriminant,
        )
    )
    return f"{kind}:{family.value}:{hashlib.sha256(encoded).hexdigest()}"


def culture_native_identity_id(
    kind: str,
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    native_kind: str,
    native_id: str,
    native_owner: str | None = None,
    discriminant: tuple[object, ...] = (),
) -> str:
    """Return one kind-prefixed stable evidence identifier."""

    if kind not in {"boundary", "trait", "distribution", "lineage"}:
        _fail()
    return _identity_id(
        kind,
        run_id=run_id,
        view=view,
        owner_id=owner_id,
        family=family,
        native_kind=native_kind,
        native_id=native_id,
        native_owner=native_owner,
        discriminant=discriminant,
    )


def culture_boundary_id(
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    boundary: int,
) -> str:
    return culture_native_identity_id(
        "boundary",
        run_id=run_id,
        view=view,
        owner_id=owner_id,
        family=family,
        native_kind="sample_boundary",
        native_id=str(boundary),
    )


def culture_trait_id(
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    native_kind: str,
    native_id: str,
    native_owner: str | None = None,
) -> str:
    return culture_native_identity_id(
        "trait",
        run_id=run_id,
        view=view,
        owner_id=owner_id,
        family=family,
        native_kind=native_kind,
        native_id=native_id,
        native_owner=native_owner,
    )


def culture_distribution_id(
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    trait_id: str,
    axis: CultureKnowledgeAxis,
    anchor_kind: CultureKnowledgeAnchorKind | None,
    anchor_id: str | None,
    relation: CultureKnowledgeDistributionRelation,
    occurrence: str = "",
) -> str:
    return culture_native_identity_id(
        "distribution",
        run_id=run_id,
        view=view,
        owner_id=owner_id,
        family=family,
        native_kind="distribution",
        native_id=trait_id,
        discriminant=(
            axis.value,
            None if anchor_kind is None else anchor_kind.value,
            anchor_id,
            relation.value,
            occurrence,
        ),
    )


def culture_lineage_id(
    *,
    run_id: str,
    view: CultureKnowledgeView,
    owner_id: str | None,
    family: CultureKnowledgeFamily,
    trait_id: str,
    source_id: str | None,
    target_id: str,
    relation: CultureKnowledgeLineageRelation,
    observed_boundary: int,
    occurrence: str = "",
) -> str:
    return culture_native_identity_id(
        "lineage",
        run_id=run_id,
        view=view,
        owner_id=owner_id,
        family=family,
        native_kind="lineage",
        native_id=trait_id,
        discriminant=(
            source_id,
            target_id,
            relation.value,
            observed_boundary,
            occurrence,
        ),
    )


def _descriptor_matches(
    family: CultureKnowledgeFamily, descriptor: CultureDescriptor | None
) -> bool:
    if family is CultureKnowledgeFamily.TECHNOLOGY_DIFFUSION:
        return descriptor is None or type(descriptor) is CultureTechnologyDescriptor
    if family is CultureKnowledgeFamily.SCIENTIFIC_MODELS:
        return descriptor is None or type(descriptor) is ScientificModelDescriptor
    if family is CultureKnowledgeFamily.VOCABULARY:
        return descriptor is None or type(descriptor) is CultureVocabularyDescriptor
    return descriptor is None


def _view_classes(
    view: CultureKnowledgeView,
) -> frozenset[CultureKnowledgeEvidenceClass]:
    if view is CultureKnowledgeView.OBJECTIVE:
        return frozenset({CultureKnowledgeEvidenceClass.OBJECTIVE})
    if view is CultureKnowledgeView.AGENT:
        return frozenset({CultureKnowledgeEvidenceClass.SUBJECTIVE})
    return frozenset(
        {
            CultureKnowledgeEvidenceClass.OBJECTIVE,
            CultureKnowledgeEvidenceClass.SUBJECTIVE,
            CultureKnowledgeEvidenceClass.ANALYTICAL,
        }
    )


def _require_classes(view: CultureKnowledgeView, rows: tuple[CultureRow, ...]) -> None:
    allowed = _view_classes(view)
    for row in rows:
        if row.evidence_class not in allowed:
            _fail("culture_knowledge_scope_mismatch")


def _require_unique(values: Sequence[object]) -> None:
    if len(values) != len(set(values)):
        _fail("culture_knowledge_duplicate_id")


@dataclass(frozen=True, slots=True)
class CultureKnowledgeProjection:
    """One scoped view with all retained samples and normalized rows."""

    family: CultureKnowledgeFamily
    view: CultureKnowledgeView
    owner_id: str | None
    anchors: tuple[CultureBoundaryAnchor, ...]
    boundaries: tuple[CultureBoundaryRow, ...]
    traits: tuple[CultureTraitRow, ...]
    distribution: tuple[CultureDistributionRow, ...]
    lineage: tuple[CultureLineageRow, ...]
    source_digests: tuple[CultureSourceDigest, ...] = ()

    def __post_init__(self) -> None:
        _family(self.family)
        _enum(self.view, CultureKnowledgeView)
        if self.view is CultureKnowledgeView.AGENT:
            _token(self.owner_id, "owner_id")
        elif self.owner_id is not None:
            _fail("culture_knowledge_scope_mismatch")
        object.__setattr__(self, "anchors", tuple(self.anchors))
        object.__setattr__(self, "boundaries", tuple(self.boundaries))
        object.__setattr__(self, "traits", tuple(self.traits))
        object.__setattr__(self, "distribution", tuple(self.distribution))
        object.__setattr__(self, "lineage", tuple(self.lineage))
        object.__setattr__(self, "source_digests", tuple(self.source_digests))
        _require_classes(
            self.view,
            tuple(self.boundaries)
            + tuple(self.traits)
            + tuple(self.distribution)
            + tuple(self.lineage),
        )
        _require_unique([row.id for row in self.boundaries])
        _require_unique([row.id for row in self.traits])
        _require_unique([row.id for row in self.distribution])
        _require_unique([row.id for row in self.lineage])
        _require_unique([anchor.boundary for anchor in self.anchors])
        _require_unique([source.source for source in self.source_digests])
        if [anchor.boundary for anchor in self.anchors] != sorted(
            anchor.boundary for anchor in self.anchors
        ):
            _fail()
        if [(row.boundary, row.id) for row in self.boundaries] != sorted(
            (row.boundary, row.id) for row in self.boundaries
        ):
            _fail()
        if [(row.first_boundary, row.id) for row in self.traits] != sorted(
            (row.first_boundary, row.id) for row in self.traits
        ):
            _fail()
        if [(row.axis.value, row.id) for row in self.distribution] != sorted(
            (row.axis.value, row.id) for row in self.distribution
        ):
            _fail()
        if [(row.observed_boundary, row.id) for row in self.lineage] != sorted(
            (row.observed_boundary, row.id) for row in self.lineage
        ):
            _fail()
        if len(self.boundaries) > CULTURE_KNOWLEDGE_MAX_SAMPLES:
            _fail("culture_knowledge_cap")
        boundary_rows = {row.boundary: row for row in self.boundaries}
        if len(boundary_rows) != len(self.boundaries):
            _fail("culture_knowledge_duplicate_id")
        anchors = {anchor.boundary for anchor in self.anchors}
        if not anchors.issubset(boundary_rows):
            _fail()
        for boundary_row in self.boundaries:
            if (
                boundary_row.coverage is not CultureKnowledgeCoverage.UNAVAILABLE
                and boundary_row.boundary not in anchors
            ):
                _fail()
        trait_ids = {row.id for row in self.traits}
        if len(trait_ids) != len(self.traits):
            _fail("culture_knowledge_duplicate_id")
        for row in (
            tuple(self.boundaries)
            + tuple(self.traits)
            + tuple(self.distribution)
            + tuple(self.lineage)
        ):
            if _row_family(row.id) is not self.family:
                _fail("culture_knowledge_scope_mismatch")
        for trait_row in self.traits:
            if not _descriptor_matches(self.family, trait_row.descriptor):
                _fail()
            boundary = boundary_rows.get(trait_row.first_boundary)
            if (
                boundary is None
                or boundary.coverage is CultureKnowledgeCoverage.UNAVAILABLE
            ):
                _fail("culture_knowledge_future_evidence")
        for distribution_row in self.distribution:
            if distribution_row.trait_id not in trait_ids:
                _fail()
        for lineage_row in self.lineage:
            if lineage_row.trait_id not in trait_ids:
                _fail()
            if lineage_row.target_id not in trait_ids:
                _fail()
            if (
                lineage_row.source_id is not None
                and lineage_row.source_id not in trait_ids
            ):
                _fail()
            if lineage_row.observed_boundary not in boundary_rows:
                _fail("culture_knowledge_future_evidence")
        if [source.source for source in self.source_digests] != sorted(
            source.source for source in self.source_digests
        ):
            _fail()
        _LOG.debug(
            "culture_knowledge_projection_validated view=%s owner_scoped=%s "
            "boundaries=%s traits=%s distribution=%s lineage=%s",
            self.view.value,
            self.owner_id is not None,
            len(self.boundaries),
            len(self.traits),
            len(self.distribution),
            len(self.lineage),
        )


def projection_row_count(projection: CultureKnowledgeProjection) -> int:
    return (
        len(projection.boundaries)
        + len(projection.traits)
        + len(projection.distribution)
        + len(projection.lineage)
    )


def _descriptor_payload(descriptor: CultureDescriptor | None) -> object:
    if descriptor is None:
        return None
    if type(descriptor) is CultureTechnologyDescriptor:
        return {"type": "technology", "process_code": descriptor.process_code}
    if type(descriptor) is ScientificModelDescriptor:
        return {
            "type": "scientific_model",
            "target_kind": descriptor.target_kind,
            "lifecycle": descriptor.lifecycle,
        }
    if type(descriptor) is CultureVocabularyDescriptor:
        return {"type": "vocabulary", "lexeme": descriptor.lexeme}
    _fail()


def _boundary_payload(row: CultureBoundaryRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "boundary": row.boundary,
        "window_start": row.window_start,
        "coverage": row.coverage.value,
        "reason": None if row.reason is None else row.reason.value,
    }


def _trait_payload(row: CultureTraitRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "label": row.label,
        "first_boundary": row.first_boundary,
        "descriptor": _descriptor_payload(row.descriptor),
    }


def _distribution_payload(row: CultureDistributionRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "trait_id": row.trait_id,
        "axis": row.axis.value,
        "anchor_kind": None if row.anchor_kind is None else row.anchor_kind.value,
        "anchor_id": row.anchor_id,
        "count": row.count,
        "eligible": row.eligible,
        "relation": row.relation.value,
    }


def _lineage_payload(row: CultureLineageRow) -> dict[str, object]:
    return {
        "id": row.id,
        "evidence_class": row.evidence_class.value,
        "trait_id": row.trait_id,
        "source_id": row.source_id,
        "source_label": row.source_label,
        "target_id": row.target_id,
        "target_label": row.target_label,
        "relation": row.relation.value,
        "observed_boundary": row.observed_boundary,
        "window_start": row.window_start,
        "native_tick": row.native_tick,
    }


def _projection_payload(projection: CultureKnowledgeProjection) -> dict[str, object]:
    return {
        "family": projection.family.value,
        "view": projection.view.value,
        "owner_id": projection.owner_id,
        "anchors": [
            {
                "boundary": anchor.boundary,
                "predecessor_commit_hash": anchor.predecessor_commit_hash,
                "state_revision": anchor.state_revision,
            }
            for anchor in projection.anchors
        ],
        "source_digests": [
            {"source": source.source, "digest": source.digest}
            for source in projection.source_digests
        ],
        "boundaries": [_boundary_payload(row) for row in projection.boundaries],
        "traits": [_trait_payload(row) for row in projection.traits],
        "distribution": [_distribution_payload(row) for row in projection.distribution],
        "lineage": [_lineage_payload(row) for row in projection.lineage],
    }


def _public_projection_payload(
    run_id: str, projection: CultureKnowledgeProjection
) -> dict[str, object]:
    return {
        "domain": CULTURE_KNOWLEDGE_SCOPE_REVISION_DOMAIN,
        "schema_version": OBSERVER_CULTURE_PUBLICATION_SCHEMA,
        "run_id": run_id,
        "family": projection.family.value,
        "view": projection.view.value,
        "owner_id": projection.owner_id,
        "sample_ticks": [row.boundary for row in projection.boundaries],
        "coverage": [
            {
                "boundary": row.boundary,
                "coverage": row.coverage.value,
                "reason": None if row.reason is None else row.reason.value,
            }
            for row in projection.boundaries
        ],
        "rows": {
            "boundaries": [_boundary_payload(row) for row in projection.boundaries],
            "traits": [_trait_payload(row) for row in projection.traits],
            "distribution": [
                _distribution_payload(row) for row in projection.distribution
            ],
            "lineage": [_lineage_payload(row) for row in projection.lineage],
        },
    }


def culture_scope_revision(run_id: str, projection: CultureKnowledgeProjection) -> str:
    """Hash only the public, scope-local, proof-free view of one projection."""

    _token(run_id, "run_id")
    return hashlib.sha256(
        _canonical(_public_projection_payload(run_id, projection))
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class CultureKnowledgeManifest:
    """Private internal manifest for one run and all retained scopes."""

    run_id: str
    terminal: CultureTerminalProof
    projections: tuple[CultureKnowledgeProjection, ...]
    schema_version: str = OBSERVER_CULTURE_PUBLICATION_SCHEMA
    internal_digest: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _token(self.run_id, "run_id"))
        if type(self.terminal) is not CultureTerminalProof:
            _fail()
        if self.schema_version != OBSERVER_CULTURE_PUBLICATION_SCHEMA:
            _fail()
        object.__setattr__(self, "projections", tuple(self.projections))
        keys = [
            (p.family.value, p.view.value, p.owner_id or "") for p in self.projections
        ]
        if len(keys) != len(set(keys)):
            _fail("culture_knowledge_duplicate_id")
        agent_owners = {
            p.owner_id for p in self.projections if p.view is CultureKnowledgeView.AGENT
        }
        if len(agent_owners) > CULTURE_KNOWLEDGE_MAX_OWNERS:
            _fail("culture_knowledge_cap")
        expected = _expected_samples(self.terminal.boundary)
        for projection in self.projections:
            boundaries = tuple(row.boundary for row in projection.boundaries)
            if boundaries != expected:
                _fail("culture_knowledge_scope_mismatch")
            terminal_anchor = projection.anchors[-1] if projection.anchors else None
            if (
                terminal_anchor is not None
                and terminal_anchor.boundary == self.terminal.boundary
            ):
                if (
                    terminal_anchor.predecessor_commit_hash
                    != self.terminal.predecessor_commit_hash
                    or terminal_anchor.state_revision != self.terminal.state_revision
                ):
                    _fail("culture_knowledge_scope_mismatch")
            _require_partition_budget(projection)
        if sum(projection_row_count(p) for p in self.projections) > (
            CULTURE_KNOWLEDGE_GENERATION_ROWS
        ):
            _fail("culture_knowledge_cap")
        digest = culture_manifest_digest(self)
        if self.internal_digest and self.internal_digest != digest:
            _fail("culture_knowledge_corrupt")
        object.__setattr__(self, "internal_digest", digest)

    def projection(
        self,
        family: CultureKnowledgeFamily,
        view: CultureKnowledgeView,
        owner_id: str | None,
    ) -> CultureKnowledgeProjection | None:
        for projection in self.projections:
            if (
                projection.family is family
                and projection.view is view
                and projection.owner_id == owner_id
            ):
                return projection
        return None


def _expected_samples(terminal: int) -> tuple[int, ...]:
    samples = list(range(32, terminal + 1, 32))
    if not samples or samples[-1] != terminal:
        samples.append(terminal)
    return tuple(samples)


def _require_partition_budget(projection: CultureKnowledgeProjection) -> None:
    limit_bytes, limit_rows = _PARTITION_LIMITS[projection.view.value]
    if projection_row_count(projection) > limit_rows:
        _fail("culture_knowledge_cap")
    size = len(_canonical(_projection_payload(projection)))
    if size > limit_bytes:
        _fail("culture_knowledge_cap")


def _manifest_payload(
    manifest: CultureKnowledgeManifest, *, include_digest: bool
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": manifest.schema_version,
        "run_id": manifest.run_id,
        "terminal": {
            "boundary": manifest.terminal.boundary,
            "predecessor_commit_hash": manifest.terminal.predecessor_commit_hash,
            "state_revision": manifest.terminal.state_revision,
            "event_count": manifest.terminal.event_count,
        },
        "projections": [
            _projection_payload(projection) for projection in manifest.projections
        ],
    }
    if include_digest:
        payload["internal_digest"] = manifest.internal_digest
    return payload


def culture_manifest_digest(manifest: CultureKnowledgeManifest) -> str:
    return hashlib.sha256(
        _canonical(_manifest_payload(manifest, include_digest=False))
    ).hexdigest()


def culture_knowledge_digest(canonical_bytes: bytes) -> str:
    if type(canonical_bytes) is not bytes:
        _fail()
    return hashlib.sha256(canonical_bytes).hexdigest()


def _canonical(payload: object) -> bytes:
    try:
        encoded = (
            json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        _fail("culture_knowledge_corrupt")
    if len(encoded) > CULTURE_KNOWLEDGE_GENERATION_BYTES:
        _fail("culture_knowledge_cap")
    return encoded


def encode_culture_knowledge_manifest(
    manifest: CultureKnowledgeManifest,
) -> bytes:
    if type(manifest) is not CultureKnowledgeManifest:
        _fail()
    encoded = _canonical(_manifest_payload(manifest, include_digest=True))
    if len(encoded) > CULTURE_KNOWLEDGE_GENERATION_BYTES:
        _fail("culture_knowledge_cap")
    _LOG.debug(
        "culture_knowledge_manifest_encoded projections=%s bytes=%s",
        len(manifest.projections),
        len(encoded),
    )
    return encoded


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            _fail("culture_knowledge_corrupt")
        result[key] = value
    return result


def _mapping(value: object) -> dict[str, object]:
    if type(value) is not dict:
        _fail("culture_knowledge_corrupt")
    return value


def _exact(payload: dict[str, object], keys: set[str]) -> None:
    if set(payload) != keys:
        _fail("culture_knowledge_corrupt")


def _payload_int(payload: dict[str, object], key: str) -> int:
    return _count(payload.get(key), maximum=_MAX_SAFE_JSON_INT)


def _payload_optional_int(payload: dict[str, object], key: str) -> int | None:
    value = payload.get(key)
    return None if value is None else _count(value, maximum=_MAX_SAFE_JSON_INT)


def _payload_str(payload: dict[str, object], key: str) -> str:
    return _token(payload.get(key), key)


def _payload_optional_str(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    return None if value is None else _token(value, key)


def _payload_label(payload: dict[str, object], key: str) -> str:
    return _label(payload.get(key))


def _payload_optional_label(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    return None if value is None else _label(value)


def _descriptor_from_payload(value: object) -> CultureDescriptor | None:
    if value is None:
        return None
    payload = _mapping(value)
    kind = payload.get("type")
    if kind == "technology":
        _exact(payload, {"type", "process_code"})
        return CultureTechnologyDescriptor(
            process_code=_payload_str(payload, "process_code")
        )
    if kind == "scientific_model":
        _exact(payload, {"type", "target_kind", "lifecycle"})
        return ScientificModelDescriptor(
            target_kind=_payload_str(payload, "target_kind"),
            lifecycle=_payload_str(payload, "lifecycle"),
        )
    if kind == "vocabulary":
        _exact(payload, {"type", "lexeme"})
        return CultureVocabularyDescriptor(lexeme=_payload_label(payload, "lexeme"))
    _fail("culture_knowledge_corrupt")


def _payload_enum[E: StrEnum](
    payload: dict[str, object], key: str, expected: type[E]
) -> E:
    value = payload.get(key)
    if type(value) is not str:
        _fail("culture_knowledge_corrupt")
    try:
        return expected(value)
    except ValueError:
        _fail("culture_knowledge_corrupt")


def _boundary_from_payload(value: object) -> CultureBoundaryRow:
    payload = _mapping(value)
    _exact(
        payload,
        {"id", "evidence_class", "boundary", "window_start", "coverage", "reason"},
    )
    reason_value = payload.get("reason")
    reason = (
        None
        if reason_value is None
        else _payload_enum(payload, "reason", CultureKnowledgeReason)
    )
    return CultureBoundaryRow(
        id=_payload_str(payload, "id"),
        evidence_class=_payload_enum(
            payload, "evidence_class", CultureKnowledgeEvidenceClass
        ),
        boundary=_payload_int(payload, "boundary"),
        window_start=_payload_optional_int(payload, "window_start"),
        coverage=_payload_enum(payload, "coverage", CultureKnowledgeCoverage),
        reason=reason,
    )


def _trait_from_payload(value: object) -> CultureTraitRow:
    payload = _mapping(value)
    _exact(
        payload,
        {"id", "evidence_class", "label", "first_boundary", "descriptor"},
    )
    try:
        evidence_class = _payload_enum(
            payload, "evidence_class", CultureKnowledgeEvidenceClass
        )
    except CultureKnowledgeError:
        raise
    return CultureTraitRow(
        id=_payload_str(payload, "id"),
        evidence_class=evidence_class,
        label=_payload_label(payload, "label"),
        first_boundary=_payload_int(payload, "first_boundary"),
        descriptor=_descriptor_from_payload(payload.get("descriptor")),
    )


def _distribution_from_payload(value: object) -> CultureDistributionRow:
    payload = _mapping(value)
    _exact(
        payload,
        {
            "id",
            "evidence_class",
            "trait_id",
            "axis",
            "anchor_kind",
            "anchor_id",
            "count",
            "eligible",
            "relation",
        },
    )
    anchor_value = payload.get("anchor_kind")
    anchor_kind = (
        None
        if anchor_value is None
        else _payload_enum(payload, "anchor_kind", CultureKnowledgeAnchorKind)
    )
    return CultureDistributionRow(
        id=_payload_str(payload, "id"),
        evidence_class=_payload_enum(
            payload, "evidence_class", CultureKnowledgeEvidenceClass
        ),
        trait_id=_payload_str(payload, "trait_id"),
        axis=_payload_enum(payload, "axis", CultureKnowledgeAxis),
        anchor_kind=anchor_kind,
        anchor_id=_payload_optional_str(payload, "anchor_id"),
        count=_payload_int(payload, "count"),
        eligible=_payload_optional_int(payload, "eligible"),
        relation=_payload_enum(
            payload, "relation", CultureKnowledgeDistributionRelation
        ),
    )


def _lineage_from_payload(value: object) -> CultureLineageRow:
    payload = _mapping(value)
    _exact(
        payload,
        {
            "id",
            "evidence_class",
            "trait_id",
            "source_id",
            "source_label",
            "target_id",
            "target_label",
            "relation",
            "observed_boundary",
            "window_start",
            "native_tick",
        },
    )
    return CultureLineageRow(
        id=_payload_str(payload, "id"),
        evidence_class=_payload_enum(
            payload, "evidence_class", CultureKnowledgeEvidenceClass
        ),
        trait_id=_payload_str(payload, "trait_id"),
        source_id=_payload_optional_str(payload, "source_id"),
        source_label=_payload_optional_label(payload, "source_label"),
        target_id=_payload_str(payload, "target_id"),
        target_label=_payload_label(payload, "target_label"),
        relation=_payload_enum(payload, "relation", CultureKnowledgeLineageRelation),
        observed_boundary=_payload_int(payload, "observed_boundary"),
        window_start=_payload_optional_int(payload, "window_start"),
        native_tick=_payload_optional_int(payload, "native_tick"),
    )


def _projection_from_payload(value: object) -> CultureKnowledgeProjection:
    payload = _mapping(value)
    _exact(
        payload,
        {
            "family",
            "view",
            "owner_id",
            "anchors",
            "source_digests",
            "boundaries",
            "traits",
            "distribution",
            "lineage",
        },
    )
    family = _payload_enum(payload, "family", CultureKnowledgeFamily)
    view = _payload_enum(payload, "view", CultureKnowledgeView)
    anchors_raw = payload["anchors"]
    sources_raw = payload["source_digests"]
    boundaries_raw = payload["boundaries"]
    traits_raw = payload["traits"]
    distribution_raw = payload["distribution"]
    lineage_raw = payload["lineage"]
    if (
        not isinstance(anchors_raw, list)
        or not isinstance(sources_raw, list)
        or not isinstance(boundaries_raw, list)
        or not isinstance(traits_raw, list)
        or not isinstance(distribution_raw, list)
        or not isinstance(lineage_raw, list)
    ):
        _fail("culture_knowledge_corrupt")
    anchors: list[CultureBoundaryAnchor] = []
    for item in anchors_raw:
        anchor = _mapping(item)
        _exact(anchor, {"boundary", "predecessor_commit_hash", "state_revision"})
        anchors.append(
            CultureBoundaryAnchor(
                boundary=_payload_int(anchor, "boundary"),
                predecessor_commit_hash=_payload_str(anchor, "predecessor_commit_hash"),
                state_revision=_payload_int(anchor, "state_revision"),
            )
        )
    sources: list[CultureSourceDigest] = []
    for item in sources_raw:
        source = _mapping(item)
        _exact(source, {"source", "digest"})
        sources.append(
            CultureSourceDigest(
                source=_payload_str(source, "source"),
                digest=_payload_str(source, "digest"),
            )
        )
    return CultureKnowledgeProjection(
        family=family,
        view=view,
        owner_id=_payload_optional_str(payload, "owner_id"),
        anchors=tuple(anchors),
        boundaries=tuple(_boundary_from_payload(item) for item in boundaries_raw),
        traits=tuple(_trait_from_payload(item) for item in traits_raw),
        distribution=tuple(
            _distribution_from_payload(item) for item in distribution_raw
        ),
        lineage=tuple(_lineage_from_payload(item) for item in lineage_raw),
        source_digests=tuple(sources),
    )


def encode_culture_projection(projection: CultureKnowledgeProjection) -> bytes:
    """Canonical standalone scope blob; proof stays in the private manifest."""

    if type(projection) is not CultureKnowledgeProjection:
        _fail()
    encoded = _canonical(_projection_payload(projection))
    _LOG.debug(
        "culture_projection_encoded view=%s owner_scoped=%s bytes=%s",
        projection.view.value,
        projection.owner_id is not None,
        len(encoded),
    )
    return encoded


def decode_culture_projection(raw: bytes) -> CultureKnowledgeProjection:
    if type(raw) is not bytes or len(raw) > CULTURE_KNOWLEDGE_GENERATION_BYTES:
        _fail("culture_knowledge_corrupt")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        _fail("culture_knowledge_corrupt")
    projection = _projection_from_payload(document)
    if encode_culture_projection(projection) != raw:
        _fail("culture_knowledge_corrupt")
    return projection


def decode_culture_knowledge_manifest(raw: bytes) -> CultureKnowledgeManifest:
    if type(raw) is not bytes or len(raw) > CULTURE_KNOWLEDGE_GENERATION_BYTES:
        _fail("culture_knowledge_corrupt")
    try:
        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_pairs,
        )
    except (UnicodeError, json.JSONDecodeError, ValueError):
        _fail("culture_knowledge_corrupt")
    payload = _mapping(document)
    _exact(
        payload,
        {
            "schema_version",
            "run_id",
            "terminal",
            "projections",
            "internal_digest",
        },
    )
    terminal_payload = _mapping(payload["terminal"])
    _exact(
        terminal_payload,
        {
            "boundary",
            "predecessor_commit_hash",
            "state_revision",
            "event_count",
        },
    )
    projections_raw = payload["projections"]
    if type(projections_raw) is not list:
        _fail("culture_knowledge_corrupt")
    try:
        schema_version = payload["schema_version"]
        if type(schema_version) is not str:
            _fail("culture_knowledge_corrupt")
        manifest = CultureKnowledgeManifest(
            run_id=_payload_str(payload, "run_id"),
            terminal=CultureTerminalProof(
                boundary=_payload_int(terminal_payload, "boundary"),
                predecessor_commit_hash=_payload_str(
                    terminal_payload, "predecessor_commit_hash"
                ),
                state_revision=_payload_int(terminal_payload, "state_revision"),
                event_count=_payload_int(terminal_payload, "event_count"),
            ),
            projections=tuple(
                _projection_from_payload(item) for item in projections_raw
            ),
            schema_version=schema_version,
            internal_digest=_payload_str(payload, "internal_digest"),
        )
    except CultureKnowledgeError:
        raise
    except (KeyError, TypeError, ValueError):
        _fail("culture_knowledge_corrupt")
    if encode_culture_knowledge_manifest(manifest) != raw:
        _fail("culture_knowledge_corrupt")
    return manifest


@dataclass(frozen=True, slots=True)
class CultureKnowledgeScopeRef:
    run_id: str
    family: CultureKnowledgeFamily
    view: CultureKnowledgeView
    owner_id: str | None
    terminal_boundary: int
    revision: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _token(self.run_id, "run_id"))
        _family(self.family)
        _enum(self.view, CultureKnowledgeView)
        if self.view is CultureKnowledgeView.AGENT:
            _token(self.owner_id, "owner_id")
        elif self.owner_id is not None:
            _fail("culture_knowledge_scope_mismatch")
        boundary = _count(self.terminal_boundary, maximum=CULTURE_KNOWLEDGE_MAX_TICKS)
        if boundary < 1:
            _fail()
        object.__setattr__(self, "terminal_boundary", boundary)
        object.__setattr__(self, "revision", _digest(self.revision))


@dataclass(frozen=True, slots=True)
class CultureKnowledgeStoredScope:
    ref: CultureKnowledgeScopeRef
    projection: CultureKnowledgeProjection
    manifest_digest: str

    def __post_init__(self) -> None:
        if type(self.ref) is not CultureKnowledgeScopeRef:
            _fail()
        if type(self.projection) is not CultureKnowledgeProjection:
            _fail()
        if self.ref.family is not self.projection.family:
            _fail("culture_knowledge_scope_mismatch")
        if self.ref.view is not self.projection.view:
            _fail("culture_knowledge_scope_mismatch")
        if self.ref.owner_id != self.projection.owner_id:
            _fail("culture_knowledge_scope_mismatch")
        object.__setattr__(self, "manifest_digest", _digest(self.manifest_digest))
        revision = culture_scope_revision(self.ref.run_id, self.projection)
        if revision != self.ref.revision:
            _fail("culture_knowledge_corrupt")


@runtime_checkable
class CultureKnowledgeReadPort(Protocol):
    def list_scopes(self, run_id: str) -> tuple[CultureKnowledgeScopeRef, ...]: ...

    def read(
        self,
        run_id: str,
        family: CultureKnowledgeFamily,
        view: CultureKnowledgeView,
        owner_id: str | None,
        revision: str,
    ) -> CultureKnowledgeStoredScope | None: ...


@runtime_checkable
class CultureKnowledgeWritePort(Protocol):
    def publish(self, manifest: CultureKnowledgeManifest) -> None: ...
