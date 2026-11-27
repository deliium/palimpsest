"""Detached finalized-boundary belief evidence for ideology-like analysis.

Inspect-only contracts. Simulation projects allowlisted native ``Belief`` and
``SemanticBelief`` records, committed addressed deliveries, and exact
revision/support witnesses. Analysis consumes these DTOs and never imports
owner services, world events, or replay authority.

The module defines no ideology type, registry, label taxonomy, or behavior
controller. A theme codebook is an explicit researcher interpretation over
exact native claim identities.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from memory import (
    Belief,
    BeliefActivationState,
    SemanticBelief,
    SemanticClaim,
    canonical_claim_identity,
)
from memory.models import MemoryTrace, RelationEndpointKind
from simulation.lifecycle import TickResult
from simulation.registrations import AgentRegistration
from world.communications import CommunicationRelation
from world.events import Talked, Told, WorldEvent
from world.identifiers import (
    require_bounded_text,
    require_exact_nonneg_int,
    require_stable_id,
)

__all__ = [
    "BELIEF_CODEBOOK_VERSION",
    "CODEBOOK_THEMES",
    "LEGACY_CONFIDENCE_THRESHOLD",
    "MAX_BOUNDARY_ACTIVATIONS",
    "MAX_BOUNDARY_DELIVERIES",
    "MAX_BOUNDARY_HISTORY_CALLS",
    "MAX_BOUNDARY_MEMORY_LOOKUPS",
    "MAX_BOUNDARY_NATIVE_HEADS",
    "MAX_BOUNDARY_OWNERS",
    "MAX_BOUNDARY_REVISIONS",
    "MAX_CODEBOOK_ENTRIES",
    "MAX_SERIES_BOUNDARIES",
    "ActivationSupport",
    "ActivationWitness",
    "BeliefAtom",
    "BeliefThemeCodebook",
    "BeliefThemeSelector",
    "CodedBeliefRow",
    "CompleteBeliefWindow",
    "DeliveryProjection",
    "DeliveryRow",
    "IdeologyBeliefBoundary",
    "IdeologyBeliefCoverage",
    "IdeologyBeliefEvidenceError",
    "IdeologyBeliefSeries",
    "OwnerBeliefPortfolio",
    "PortfolioCounts",
    "project_addressed_deliveries",
    "project_owner_beliefs",
    "trace_supports_semantic_claim",
]

BELIEF_CODEBOOK_VERSION: Final[str] = "belief-theme-codebook-v1"
LEGACY_CONFIDENCE_THRESHOLD: Final[float] = 0.60
MAX_CODEBOOK_ENTRIES: Final[int] = 128

MAX_BOUNDARY_OWNERS: Final[int] = 256
MAX_BOUNDARY_NATIVE_HEADS: Final[int] = 4_096
MAX_BOUNDARY_DELIVERIES: Final[int] = 1_024

MAX_BOUNDARY_HISTORY_CALLS: Final[int] = 512
MAX_BOUNDARY_MEMORY_LOOKUPS: Final[int] = 4_096
MAX_BOUNDARY_REVISIONS: Final[int] = 32_768
MAX_BOUNDARY_ACTIVATIONS: Final[int] = 4_096
MAX_SERIES_BOUNDARIES: Final[int] = 4_096


CODEBOOK_THEMES: Final[tuple[str, ...]] = (
    "legitimate_authority",
    "resource_distribution",
    "group_identity",
    "acceptable_behavior",
    "social_organization",
)
_THEME_SET: Final[frozenset[str]] = frozenset(CODEBOOK_THEMES)

_FORBIDDEN_PREDICATES: Final[frozenset[str]] = frozenset(
    {
        "observed",
        "experienced_concept",
        "counterfactual_alternative",
        "cultural_narrative",
    }
)
_OPAQUE_PREFIXES: Final[tuple[str, ...]] = ("claim:", "v1|")
_SEMANTIC_OPAQUE_PREFIX: Final[str] = "claim:"


class IdeologyBeliefEvidenceError(ValueError):
    """Fail-closed projection error with a stable, content-free reason code."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "ideology_belief_evidence_invalid_input"
        return str(self.args[0])


def _require_theme(name: str, value: object) -> str:
    if not isinstance(value, str) or value not in _THEME_SET:
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_invalid_theme")
    return value


def _require_bool(name: str, value: object) -> bool:
    if type(value) is not bool:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_input"
        )
    return value


def _require_ordered[T](
    name: str,
    values: Sequence[T],
    model_type: type[T],
    *,
    max_items: int,
) -> tuple[T, ...]:
    if isinstance(values, (str, bytes, bytearray)) or not isinstance(
        values, Sequence
    ):
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_invalid_input")
    if isinstance(values, (set, frozenset, Mapping)):
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_invalid_input")
    items = tuple(values)
    if len(items) > max_items:
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")
    for item in items:
        if type(item) is not model_type:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
    return items


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _semantic_claim_is_opaque(claim: SemanticClaim) -> bool:
    """Return whether a semantic claim carries an opaque reference shape."""
    concept = claim.subject.concept
    text_value = claim.value.text_value
    return (
        concept is not None and concept.startswith(_SEMANTIC_OPAQUE_PREFIX)
    ) or (
        text_value is not None
        and text_value.startswith(_SEMANTIC_OPAQUE_PREFIX)
    )


@dataclass(frozen=True, slots=True)
class BeliefThemeSelector:
    """One exact native selector mapped to an analyst theme atom."""

    theme: str
    issue_id: str
    value_id: str
    semantic_claim: SemanticClaim | None = None
    legacy_proposition: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "theme", _require_theme("theme", self.theme))
        object.__setattr__(
            self, "issue_id", require_stable_id("issue_id", self.issue_id)
        )
        object.__setattr__(
            self, "value_id", require_stable_id("value_id", self.value_id)
        )
        if self.semantic_claim is None and self.legacy_proposition is None:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_missing_selector"
            )
        if self.semantic_claim is not None:
            if type(self.semantic_claim) is not SemanticClaim:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_invalid_selector"
                )
            claim = self.semantic_claim
            if claim.predicate in _FORBIDDEN_PREDICATES:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_forbidden_predicate"
                )
            if claim.subject.concept is not None and claim.subject.concept.startswith(
                "claim:"
            ):
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_opaque_selector"
                )
            if (
                claim.value.text_value is not None
                and claim.value.text_value.startswith("claim:")
            ):
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_opaque_selector"
                )
        if self.legacy_proposition is not None:
            text = require_bounded_text(
                "legacy_proposition", self.legacy_proposition, max_length=512
            )
            if text.startswith(_OPAQUE_PREFIXES):
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_opaque_selector"
                )
            object.__setattr__(self, "legacy_proposition", text)

    @property
    def atom(self) -> BeliefAtom:
        return BeliefAtom(
            theme=self.theme, issue_id=self.issue_id, value_id=self.value_id
        )

    def canonical_payload(self) -> dict[str, object]:
        return {
            "theme": self.theme,
            "issue_id": self.issue_id,
            "value_id": self.value_id,
            "semantic": (
                None
                if self.semantic_claim is None
                else canonical_claim_identity(self.semantic_claim)
            ),
            "legacy": self.legacy_proposition,
        }

    def __repr__(self) -> str:
        return (
            f"BeliefThemeSelector(theme={self.theme!r}, "
            f"has_semantic={self.semantic_claim is not None}, "
            f"has_legacy={self.legacy_proposition is not None})"
        )


@dataclass(frozen=True, slots=True)
class BeliefThemeCodebook:
    """Versioned researcher codebook over exact native claim identities."""

    entries: tuple[BeliefThemeSelector, ...]
    version: str = BELIEF_CODEBOOK_VERSION
    digest: str = field(init=False)
    _semantic_index: Mapping[str, BeliefAtom] = field(
        init=False, repr=False, compare=False
    )
    _legacy_index: Mapping[str, BeliefAtom] = field(
        init=False, repr=False, compare=False
    )
    _issue_theme: Mapping[str, str] = field(
        init=False, repr=False, compare=False
    )
    _atom_claim: Mapping[tuple[str, str], SemanticClaim] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.version != BELIEF_CODEBOOK_VERSION:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_codebook"
            )
        entries = _require_ordered(
            "entries",
            self.entries,
            BeliefThemeSelector,
            max_items=MAX_CODEBOOK_ENTRIES,
        )
        if not entries:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_empty_codebook"
            )
        ordered = tuple(
            sorted(
                entries,
                key=lambda item: (item.theme, item.issue_id, item.value_id),
            )
        )
        atoms: set[tuple[str, str]] = set()
        semantic_index: dict[str, BeliefAtom] = {}
        legacy_index: dict[str, BeliefAtom] = {}
        issue_theme: dict[str, str] = {}
        atom_claim: dict[tuple[str, str], SemanticClaim] = {}
        for entry in ordered:
            atom_key = (entry.issue_id, entry.value_id)
            if atom_key in atoms:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_duplicate_atom"
                )
            atoms.add(atom_key)
            previous_theme = issue_theme.get(entry.issue_id)
            if previous_theme is not None and previous_theme != entry.theme:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_issue_theme_conflict"
                )
            issue_theme[entry.issue_id] = entry.theme
            if entry.semantic_claim is not None:
                identity = canonical_claim_identity(entry.semantic_claim)
                if identity in semantic_index:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_duplicate_selector"
                    )
                semantic_index[identity] = entry.atom
                atom_claim[atom_key] = entry.semantic_claim
            if entry.legacy_proposition is not None:
                if entry.legacy_proposition in legacy_index:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_duplicate_selector"
                    )
                legacy_index[entry.legacy_proposition] = entry.atom
        payload = {
            "version": BELIEF_CODEBOOK_VERSION,
            "entries": [entry.canonical_payload() for entry in ordered],
        }
        digest = hashlib.sha256(
            _canonical_json(payload).encode("utf-8")
        ).hexdigest()
        object.__setattr__(self, "entries", ordered)
        object.__setattr__(self, "digest", digest)
        object.__setattr__(
            self, "_semantic_index", MappingProxyType(semantic_index)
        )
        object.__setattr__(self, "_legacy_index", MappingProxyType(legacy_index))
        object.__setattr__(self, "_issue_theme", MappingProxyType(issue_theme))
        object.__setattr__(self, "_atom_claim", MappingProxyType(atom_claim))

    def match_semantic(self, claim: SemanticClaim) -> BeliefAtom | None:
        """Return the atom for one exact semantic claim, if coded."""
        if type(claim) is not SemanticClaim:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_claim"
            )
        return self._semantic_index.get(canonical_claim_identity(claim))

    def match_legacy(self, proposition: str) -> BeliefAtom | None:
        """Return the atom for one literal legacy proposition, if coded."""
        if not isinstance(proposition, str):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_claim"
            )
        return self._legacy_index.get(proposition)

    def theme_for_issue(self, issue_id: str) -> str | None:
        return self._issue_theme.get(issue_id)

    def semantic_claim_for_atom(self, atom: BeliefAtom) -> SemanticClaim | None:
        """Return the exact semantic selector for one atom, if it has one."""
        if type(atom) is not BeliefAtom:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        return self._atom_claim.get((atom.issue_id, atom.value_id))

    def __repr__(self) -> str:
        return (
            f"BeliefThemeCodebook(version={self.version!r}, "
            f"entry_count={len(self.entries)}, digest={self.digest[:12]!r})"
        )


@dataclass(frozen=True, slots=True)
class BeliefAtom:
    """One exact codebook atom ``(theme, issue, value)``."""

    theme: str
    issue_id: str
    value_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "theme", _require_theme("theme", self.theme))
        object.__setattr__(
            self, "issue_id", require_stable_id("issue_id", self.issue_id)
        )
        object.__setattr__(
            self, "value_id", require_stable_id("value_id", self.value_id)
        )

    def sort_key(self) -> tuple[str, str, str]:
        return (self.theme, self.issue_id, self.value_id)

    def canonical_payload(self) -> list[str]:
        return [self.theme, self.issue_id, self.value_id]

    def __repr__(self) -> str:
        return (
            f"BeliefAtom(theme={self.theme!r}, issue={self.issue_id!r}, "
            f"value={self.value_id!r})"
        )


@dataclass(frozen=True, slots=True)
class CodedBeliefRow:
    """One native belief source projected onto one codebook atom."""

    owner_id: str
    atom: BeliefAtom
    source_kind: str
    belief_id: str
    revision_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", require_stable_id("owner_id", self.owner_id)
        )
        if type(self.atom) is not BeliefAtom:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if self.source_kind not in {"semantic", "legacy"}:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_source"
            )
        object.__setattr__(
            self, "belief_id", require_stable_id("belief_id", self.belief_id)
        )
        if self.revision_id is not None:
            object.__setattr__(
                self,
                "revision_id",
                require_stable_id("revision_id", self.revision_id),
            )
        if self.source_kind == "semantic" and self.revision_id is None:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_source"
            )
        if self.source_kind == "legacy" and self.revision_id is not None:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_source"
            )

    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.atom.theme,
            self.atom.issue_id,
            self.atom.value_id,
            self.source_kind,
            self.belief_id,
        )


@dataclass(frozen=True, slots=True)
class PortfolioCounts:
    """Closed source counts for one owner projection."""

    native_heads: int
    coded_rows: int
    inactive_heads: int
    opaque_rows: int
    unmatched_rows: int
    duplicate_projections: int
    below_threshold: int

    def __post_init__(self) -> None:
        for name in (
            "native_heads",
            "coded_rows",
            "inactive_heads",
            "opaque_rows",
            "unmatched_rows",
            "duplicate_projections",
            "below_threshold",
        ):
            object.__setattr__(
                self, name, require_exact_nonneg_int(name, getattr(self, name))
            )


@dataclass(frozen=True, slots=True)
class OwnerBeliefPortfolio:
    """Observed coded atoms for one owner at one finalized boundary."""

    owner_id: str
    observed: bool
    rows: tuple[CodedBeliefRow, ...]
    counts: PortfolioCounts

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", require_stable_id("owner_id", self.owner_id)
        )
        _require_bool("observed", self.observed)
        rows = _require_ordered(
            "rows", self.rows, CodedBeliefRow, max_items=MAX_CODEBOOK_ENTRIES
        )
        for row in rows:
            if row.owner_id != self.owner_id:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_ownership"
                )
        if type(self.counts) is not PortfolioCounts:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if len(rows) != self.counts.coded_rows:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if len({row.sort_key() for row in rows}) != len(rows):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        object.__setattr__(
            self, "rows", tuple(sorted(rows, key=lambda row: row.sort_key()))
        )

    def atoms(self) -> frozenset[BeliefAtom]:
        return frozenset(row.atom for row in self.rows)

    def contested_issues(self) -> frozenset[str]:
        values: dict[str, set[str]] = {}
        for row in self.rows:
            values.setdefault(row.atom.issue_id, set()).add(row.atom.value_id)
        return frozenset(
            issue for issue, seen in values.items() if len(seen) > 1
        )

    def unambiguous_atoms(self) -> frozenset[BeliefAtom]:
        contested = self.contested_issues()
        return frozenset(
            row.atom for row in self.rows if row.atom.issue_id not in contested
        )

    def __repr__(self) -> str:
        return (
            f"OwnerBeliefPortfolio(owner_id={self.owner_id!r}, "
            f"observed={self.observed}, row_count={len(self.rows)}, "
            f"native_heads={self.counts.native_heads})"
        )


@dataclass(frozen=True, slots=True)
class ActivationSupport:
    """One exact positive support link resolved to a communicated trace."""

    event_id: str
    speaker_id: str
    communication_id: str
    transmission_root_id: str
    declared_root: str
    source_tick: int
    memory_id: str

    def __post_init__(self) -> None:
        for name in (
            "event_id",
            "speaker_id",
            "communication_id",
            "transmission_root_id",
            "declared_root",
            "memory_id",
        ):
            object.__setattr__(
                self, name, require_stable_id(name, getattr(self, name))
            )
        object.__setattr__(
            self,
            "source_tick",
            require_exact_nonneg_int("source_tick", self.source_tick),
        )

    def sort_key(self) -> tuple[str, str, str, str]:
        return (
            self.event_id,
            self.communication_id,
            self.memory_id,
            self.transmission_root_id,
        )


@dataclass(frozen=True, slots=True)
class ActivationWitness:
    """One newly affirming revision and its exact support links at a boundary."""

    owner_id: str
    belief_id: str
    revision_id: str
    atom: BeliefAtom
    logical_tick: int
    supports: tuple[ActivationSupport, ...]
    unresolved_support_count: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "owner_id", require_stable_id("owner_id", self.owner_id)
        )
        object.__setattr__(
            self, "belief_id", require_stable_id("belief_id", self.belief_id)
        )
        object.__setattr__(
            self, "revision_id", require_stable_id("revision_id", self.revision_id)
        )
        if type(self.atom) is not BeliefAtom:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        object.__setattr__(
            self,
            "logical_tick",
            require_exact_nonneg_int("logical_tick", self.logical_tick),
        )
        supports = _require_ordered(
            "supports",
            self.supports,
            ActivationSupport,
            max_items=MAX_BOUNDARY_NATIVE_HEADS,
        )
        if len({support.sort_key() for support in supports}) != len(supports):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        object.__setattr__(
            self,
            "supports",
            tuple(sorted(supports, key=lambda row: row.sort_key())),
        )
        object.__setattr__(
            self,
            "unresolved_support_count",
            require_exact_nonneg_int(
                "unresolved_support_count", self.unresolved_support_count
            ),
        )

    def sort_key(self) -> tuple[str, str, str, str, str]:
        return (
            self.atom.theme,
            self.atom.issue_id,
            self.atom.value_id,
            self.owner_id,
            self.revision_id,
        )


@dataclass(frozen=True, slots=True)
class DeliveryRow:
    """One committed addressed delivery with exact matched codebook atoms."""

    event_id: str
    tick: int
    sequence: int
    sender_id: str
    recipient_id: str
    communication_id: str
    declared_root: str
    hop_count: int
    atoms: tuple[BeliefAtom, ...]

    def __post_init__(self) -> None:
        for name in (
            "event_id",
            "sender_id",
            "recipient_id",
            "communication_id",
            "declared_root",
        ):
            object.__setattr__(
                self, name, require_stable_id(name, getattr(self, name))
            )
        for name in ("tick", "sequence", "hop_count"):
            object.__setattr__(
                self, name, require_exact_nonneg_int(name, getattr(self, name))
            )
        if self.sender_id == self.recipient_id:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_self_delivery"
            )
        atoms = _require_ordered(
            "atoms", self.atoms, BeliefAtom, max_items=MAX_CODEBOOK_ENTRIES
        )
        if len({atom.sort_key() for atom in atoms}) != len(atoms):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        object.__setattr__(
            self, "atoms", tuple(sorted(atoms, key=lambda atom: atom.sort_key()))
        )

    def sort_key(self) -> tuple[int, int, str]:
        return (self.tick, self.sequence, self.event_id)

    def __repr__(self) -> str:
        return (
            f"DeliveryRow(event_id={self.event_id!r}, tick={self.tick}, "
            f"hop_count={self.hop_count}, atom_count={len(self.atoms)})"
        )


@dataclass(frozen=True, slots=True)
class DeliveryProjection:
    """Projected deliveries plus closed rejection counts for one tick batch."""

    deliveries: tuple[DeliveryRow, ...]
    missing_actor_count: int = 0

    def __post_init__(self) -> None:
        deliveries = _require_ordered(
            "deliveries",
            self.deliveries,
            DeliveryRow,
            max_items=MAX_BOUNDARY_DELIVERIES,
        )
        if len({row.event_id for row in deliveries}) != len(deliveries):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_event"
            )
        object.__setattr__(
            self,
            "deliveries",
            tuple(sorted(deliveries, key=lambda row: row.sort_key())),
        )
        object.__setattr__(
            self,
            "missing_actor_count",
            require_exact_nonneg_int(
                "missing_actor_count", self.missing_actor_count
            ),
        )


@dataclass(frozen=True, slots=True)
class IdeologyBeliefCoverage:
    """Closed coverage counters carried by one boundary or report input."""

    living_owners: int = 0
    observed_owners: int = 0
    native_heads: int = 0
    coded_rows: int = 0
    inactive_heads: int = 0
    opaque_rows: int = 0
    unmatched_rows: int = 0
    duplicate_projections: int = 0
    below_threshold: int = 0
    missing_owners: int = 0
    missing_histories: int = 0
    missing_supports: int = 0
    ambiguous_activations: int = 0

    def __post_init__(self) -> None:
        for name in (
            "living_owners",
            "observed_owners",
            "native_heads",
            "coded_rows",
            "inactive_heads",
            "opaque_rows",
            "unmatched_rows",
            "duplicate_projections",
            "below_threshold",
            "missing_owners",
            "missing_histories",
            "missing_supports",
            "ambiguous_activations",
        ):
            object.__setattr__(
                self, name, require_exact_nonneg_int(name, getattr(self, name))
            )
        if self.observed_owners > self.living_owners:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )

    def __repr__(self) -> str:
        return (
            f"IdeologyBeliefCoverage(living={self.living_owners}, "
            f"observed={self.observed_owners}, coded={self.coded_rows}, "
            f"missing_owners={self.missing_owners}, "
            f"missing_histories={self.missing_histories})"
        )


@dataclass(frozen=True, slots=True)
class IdeologyBeliefBoundary:
    """Detached finalized-boundary belief evidence for one run prefix tick."""

    run_id: str
    boundary_tick: int
    revision: int
    codebook_digest: str
    living_owners: tuple[str, ...]
    portfolios: tuple[OwnerBeliefPortfolio, ...]
    activation_witnesses: tuple[ActivationWitness, ...]
    deliveries: tuple[DeliveryRow, ...]
    coverage: IdeologyBeliefCoverage
    coverage_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        for name in ("boundary_tick", "revision"):
            object.__setattr__(
                self, name, require_exact_nonneg_int(name, getattr(self, name))
            )
        object.__setattr__(
            self,
            "codebook_digest",
            require_stable_id("codebook_digest", self.codebook_digest),
        )
        living = tuple(
            require_stable_id("living_owner", owner)
            for owner in self.living_owners
        )
        if len(set(living)) != len(living):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        if len(living) > MAX_BOUNDARY_OWNERS:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_quota"
            )
        portfolios = _require_ordered(
            "portfolios",
            self.portfolios,
            OwnerBeliefPortfolio,
            max_items=MAX_BOUNDARY_OWNERS,
        )
        living_set = set(living)
        portfolio_owners: list[str] = []
        native_heads = 0
        coded_rows = 0
        inactive = 0
        opaque = 0
        unmatched = 0
        duplicate = 0
        below = 0
        for portfolio in portfolios:
            if not portfolio.observed:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_invalid_input"
                )
            if portfolio.owner_id not in living_set:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_ownership"
                )
            portfolio_owners.append(portfolio.owner_id)
            native_heads += portfolio.counts.native_heads
            coded_rows += portfolio.counts.coded_rows
            inactive += portfolio.counts.inactive_heads
            opaque += portfolio.counts.opaque_rows
            unmatched += portfolio.counts.unmatched_rows
            duplicate += portfolio.counts.duplicate_projections
            below += portfolio.counts.below_threshold
        if len(set(portfolio_owners)) != len(portfolio_owners):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        if native_heads > MAX_BOUNDARY_NATIVE_HEADS:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_quota"
            )
        witnesses = _require_ordered(
            "activation_witnesses",
            self.activation_witnesses,
            ActivationWitness,
            max_items=MAX_BOUNDARY_ACTIVATIONS,
        )
        witness_keys = [witness.sort_key() for witness in witnesses]
        if len(set(witness_keys)) != len(witness_keys):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        for witness in witnesses:
            if witness.owner_id not in living_set:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_ownership"
                )
            if witness.logical_tick + 1 != self.boundary_tick:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_tick_mismatch"
                )
        deliveries = _require_ordered(
            "deliveries",
            self.deliveries,
            DeliveryRow,
            max_items=MAX_BOUNDARY_DELIVERIES,
        )
        if self.boundary_tick == 0 and deliveries:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        for row in deliveries:
            if row.tick + 1 != self.boundary_tick:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_tick_mismatch"
                )
        if len({row.event_id for row in deliveries}) != len(deliveries):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_event"
            )
        if type(self.coverage) is not IdeologyBeliefCoverage:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if self.coverage.native_heads != native_heads:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if self.coverage.coded_rows != coded_rows:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if self.coverage.living_owners != len(living):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        if self.coverage.observed_owners != len(portfolios):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        codes = tuple(
            require_stable_id("coverage_reason_code", code)
            for code in self.coverage_codes
        )
        if len(set(codes)) != len(codes):
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_key"
            )
        object.__setattr__(self, "living_owners", tuple(sorted(living)))
        object.__setattr__(
            self,
            "portfolios",
            tuple(sorted(portfolios, key=lambda row: row.owner_id)),
        )
        object.__setattr__(
            self,
            "activation_witnesses",
            tuple(sorted(witnesses, key=lambda row: row.sort_key())),
        )
        object.__setattr__(
            self,
            "deliveries",
            tuple(sorted(deliveries, key=lambda row: row.sort_key())),
        )
        object.__setattr__(self, "coverage_codes", tuple(sorted(codes)))

    @property
    def observed_owners(self) -> tuple[str, ...]:
        return tuple(portfolio.owner_id for portfolio in self.portfolios)

    @property
    def delivery_batch_tick(self) -> int | None:
        return None if self.boundary_tick == 0 else self.boundary_tick - 1

    def portfolio(self, owner_id: str) -> OwnerBeliefPortfolio | None:
        for portfolio in self.portfolios:
            if portfolio.owner_id == owner_id:
                return portfolio
        return None

    def __repr__(self) -> str:
        return (
            f"IdeologyBeliefBoundary(run_id={self.run_id!r}, "
            f"boundary_tick={self.boundary_tick}, "
            f"living={len(self.living_owners)}, "
            f"observed={len(self.portfolios)}, "
            f"witnesses={len(self.activation_witnesses)}, "
            f"deliveries={len(self.deliveries)})"
        )


@dataclass(frozen=True, slots=True)
class IdeologyBeliefSeries:
    """Contiguous captured prefix of finalized belief boundaries."""

    run_id: str
    codebook_digest: str
    boundaries: tuple[IdeologyBeliefBoundary, ...]
    seal_reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "codebook_digest",
            require_stable_id("codebook_digest", self.codebook_digest),
        )
        boundaries = _require_ordered(
            "boundaries",
            self.boundaries,
            IdeologyBeliefBoundary,
            max_items=MAX_SERIES_BOUNDARIES,
        )
        if not boundaries:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_empty_series"
            )
        previous_tick = -1
        for boundary in boundaries:
            if boundary.run_id != self.run_id:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_run_mismatch"
                )
            if boundary.codebook_digest != self.codebook_digest:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_codebook_mismatch"
                )
            if boundary.boundary_tick != previous_tick + 1:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_sequence"
                )
            previous_tick = boundary.boundary_tick
        if boundaries[0].boundary_tick != 0:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_sequence"
            )
        if self.seal_reason is not None:
            object.__setattr__(
                self,
                "seal_reason",
                require_stable_id("seal_reason", self.seal_reason),
            )

    @property
    def end_tick(self) -> int:
        return self.boundaries[-1].boundary_tick

    def boundary(self, tick: int) -> IdeologyBeliefBoundary | None:
        if type(tick) is not int or tick < 0 or tick > self.end_tick:
            return None
        return self.boundaries[tick]

    def __repr__(self) -> str:
        return (
            f"IdeologyBeliefSeries(run_id={self.run_id!r}, "
            f"end_tick={self.end_tick}, boundaries={len(self.boundaries)}, "
            f"sealed={self.seal_reason is not None})"
        )


@dataclass(frozen=True, slots=True)
class CompleteBeliefWindow:
    """Exactly 33 consecutive finalized boundaries for one 32-tick window."""

    boundaries: tuple[IdeologyBeliefBoundary, ...]

    def __post_init__(self) -> None:
        boundaries = _require_ordered(
            "boundaries",
            self.boundaries,
            IdeologyBeliefBoundary,
            max_items=33,
        )
        if len(boundaries) != 33:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_incomplete_window"
            )
        start = boundaries[0].boundary_tick
        if start % 32 != 0:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_incomplete_window"
            )
        for offset, boundary in enumerate(boundaries):
            if boundary.boundary_tick != start + offset:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_incomplete_window"
                )
            if boundary.run_id != boundaries[0].run_id:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_run_mismatch"
                )
            if boundary.codebook_digest != boundaries[0].codebook_digest:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_codebook_mismatch"
                )
        object.__setattr__(self, "boundaries", boundaries)

    @property
    def start_tick(self) -> int:
        return self.boundaries[0].boundary_tick

    @property
    def end_tick(self) -> int:
        return self.boundaries[-1].boundary_tick

    def __repr__(self) -> str:
        return (
            f"CompleteBeliefWindow(start={self.start_tick}, "
            f"end={self.end_tick})"
        )


def project_owner_beliefs(
    owner_id: str,
    legacy_beliefs: Sequence[Belief],
    semantic_heads: Sequence[SemanticBelief],
    codebook: BeliefThemeCodebook,
) -> OwnerBeliefPortfolio:
    """Project one owner's native belief source records into coded rows.

    Pure and silent. Counts distinguish inactive, opaque, unmatched, duplicate,
    and below-threshold evidence; an unmapped but successful read is a known
    empty coded portfolio.
    """

    if type(codebook) is not BeliefThemeCodebook:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_codebook"
        )
    stable_owner = require_stable_id("owner_id", owner_id)
    semantic = _require_ordered(
        "semantic_heads",
        semantic_heads,
        SemanticBelief,
        max_items=MAX_BOUNDARY_NATIVE_HEADS,
    )
    legacy = _require_ordered(
        "legacy_beliefs",
        legacy_beliefs,
        Belief,
        max_items=MAX_BOUNDARY_NATIVE_HEADS,
    )
    native_heads = len(semantic) + len(legacy)
    if native_heads > MAX_BOUNDARY_NATIVE_HEADS:
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")
    for head in semantic:
        if head.owner_id.value != stable_owner:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_ownership"
            )
    for belief in legacy:
        if belief.owner_id.value != stable_owner:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_ownership"
            )

    semantic_ids = {head.belief_id.value for head in semantic}
    rows: list[CodedBeliefRow] = []
    inactive = 0
    opaque = 0
    unmatched = 0
    duplicate = 0
    below = 0
    for head in semantic:
        if head.activation_state is not BeliefActivationState.ACTIVE:
            inactive += 1
            continue
        if _semantic_claim_is_opaque(head.claim):
            opaque += 1
            continue
        atom = codebook.match_semantic(head.claim)
        if atom is None:
            unmatched += 1
            continue
        rows.append(
            CodedBeliefRow(
                owner_id=stable_owner,
                atom=atom,
                source_kind="semantic",
                belief_id=head.belief_id.value,
                revision_id=head.current_revision_id.value,
            )
        )
    for belief in legacy:
        if belief.belief_id.value in semantic_ids:
            duplicate += 1
            continue
        if belief.confidence < LEGACY_CONFIDENCE_THRESHOLD:
            below += 1
            continue
        if belief.proposition.startswith(_OPAQUE_PREFIXES):
            opaque += 1
            continue
        atom = codebook.match_legacy(belief.proposition)
        if atom is None:
            unmatched += 1
            continue
        rows.append(
            CodedBeliefRow(
                owner_id=stable_owner,
                atom=atom,
                source_kind="legacy",
                belief_id=belief.belief_id.value,
            )
        )
    return OwnerBeliefPortfolio(
        owner_id=stable_owner,
        observed=True,
        rows=tuple(rows),
        counts=PortfolioCounts(
            native_heads=native_heads,
            coded_rows=len(rows),
            inactive_heads=inactive,
            opaque_rows=opaque,
            unmatched_rows=unmatched,
            duplicate_projections=duplicate,
            below_threshold=below,
        ),
    )


def _semantic_claim_from_relation(
    relation: CommunicationRelation,
) -> SemanticClaim:
    from memory import BeliefValueKind, ClaimSubject, ClaimSubjectKind, ClaimValue

    return SemanticClaim(
        subject=ClaimSubject(
            kind=ClaimSubjectKind.CONCEPT, concept=relation.subject
        ),
        predicate=relation.predicate,
        value=ClaimValue(
            kind=BeliefValueKind.TEXT, text_value=relation.object
        ),
    )


def trace_supports_semantic_claim(
    trace: MemoryTrace, claim: SemanticClaim
) -> bool:
    """Return whether a communicated trace carries the exact typed relation.

    Only concept-subject/text-value relations (the shape produced from an
    addressed structured relation) are compared. Translated relations carry
    different literal endpoints and therefore do not match.
    """

    from memory import BeliefValueKind, ClaimSubject, ClaimSubjectKind, ClaimValue

    if type(trace) is not MemoryTrace:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_input"
        )
    if type(claim) is not SemanticClaim:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_claim"
        )
    target = canonical_claim_identity(claim)
    concept_by_id = {mention.mention_id: mention.concept for mention in trace.concepts}
    for relation in trace.relations:
        if (
            relation.subject.kind is not RelationEndpointKind.CONCEPT
            or relation.object.kind is not RelationEndpointKind.CONCEPT
        ):
            continue
        subject = concept_by_id.get(relation.subject.mention_id)
        value = concept_by_id.get(relation.object.mention_id)
        if subject is None or value is None:
            continue
        candidate = SemanticClaim(
            subject=ClaimSubject(
                kind=ClaimSubjectKind.CONCEPT, concept=subject
            ),
            predicate=relation.predicate,
            value=ClaimValue(
                kind=BeliefValueKind.TEXT, text_value=value
            ),
        )
        if canonical_claim_identity(candidate) == target:
            return True
    return False


def project_addressed_deliveries(
    tick_result: TickResult,
    registrations: Sequence[AgentRegistration],
    *,
    run_id: str,
    codebook: BeliefThemeCodebook,
) -> DeliveryProjection:
    """Project committed addressed ``Talked``/``Told`` rows with coded atoms.

    Unrelated events are ignored. Inconsistent actors on an addressed delivery
    reject the batch instead of producing an apparently empty contact lane.
    """

    if type(tick_result) is not TickResult:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_input"
        )
    if type(codebook) is not BeliefThemeCodebook:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_invalid_codebook"
        )
    stable_run = require_stable_id("run_id", run_id)
    if tick_result.events and tick_result.events[0].event.run_id != stable_run:
        raise IdeologyBeliefEvidenceError(
            "ideology_belief_evidence_run_mismatch"
        )
    entity_to_agent: dict[str, str] = {}
    for registration in registrations:
        if type(registration) is not AgentRegistration:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_input"
            )
        entity_to_agent[registration.entity_id.value] = registration.agent_id.value
    tick = tick_result.tick.value
    revision = tick_result.resulting_revision.value
    deliveries: list[DeliveryRow] = []
    missing_actor = 0
    seen_event_ids: set[str] = set()
    for record in tick_result.events:
        event = record.event
        if type(event) is not WorldEvent:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_corrupt_batch"
            )
        if event.run_id != stable_run:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_run_mismatch"
            )
        if event.tick != tick:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_tick_mismatch"
            )
        if event.resulting_revision.value != revision:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_revision_mismatch"
            )
        event_id = event.event_id.value
        if event_id in seen_event_ids:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_duplicate_event"
            )
        seen_event_ids.add(event_id)
        details = event.details
        if not isinstance(details, (Talked, Told)):
            continue
        if event.actor_id is None:
            missing_actor += 1
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_corrupt_batch"
            )
        sender = entity_to_agent.get(event.actor_id.value)
        recipient = entity_to_agent.get(details.recipient_id.value)
        if sender is None or recipient is None:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_corrupt_batch"
            )
        if sender == recipient:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_self_delivery"
            )
        declared = details.utterance.declared
        atoms: list[BeliefAtom] = []
        for relation in details.utterance.content.relations:
            if type(relation) is not CommunicationRelation:
                continue
            try:
                claim = _semantic_claim_from_relation(relation)
                atom = codebook.match_semantic(claim)
            except (TypeError, ValueError):
                continue
            if atom is not None:
                atoms.append(atom)
        deliveries.append(
            DeliveryRow(
                event_id=event_id,
                tick=tick,
                sequence=event.sequence,
                sender_id=sender,
                recipient_id=recipient,
                communication_id=declared.communication_id.value,
                declared_root=declared.root_communication_id.value,
                hop_count=declared.hop_count,
                atoms=tuple(atoms),
            )
        )
    return DeliveryProjection(
        deliveries=tuple(deliveries), missing_actor_count=missing_actor
    )
