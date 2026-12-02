"""Neutral retained provenance for diplomacy/conflict selection.

The evidence sidecar carries only bounded identifiers and exact committed
occurrences. It never carries speech text, owner payloads, coordinates or a
world mutation. Publications bind one finalized boundary to the digests of the
native sources they were built from.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from typing import Final, Protocol, runtime_checkable

__all__ = [
    "OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA",
    "OBSERVER_DIPLOMACY_CONFLICT_MAX_DELIVERIES",
    "OBSERVER_DIPLOMACY_CONFLICT_MAX_LINKS",
    "OBSERVER_DIPLOMACY_CONFLICT_MAX_SOURCES",
    "ObserverDiplomacyConflictDelivery",
    "ObserverDiplomacyConflictEvidence",
    "ObserverDiplomacyConflictEvidenceReadPort",
    "ObserverDiplomacyConflictEvidenceWritePort",
    "ObserverDiplomacyConflictLink",
    "ObserverDiplomacyConflictOccurrence",
    "ObserverDiplomacyConflictSourceAnchor",
]

OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA: Final[str] = (
    "observer-diplomacy-conflict-evidence-v1"
)
OBSERVER_DIPLOMACY_CONFLICT_MAX_SOURCES: Final[int] = 8
OBSERVER_DIPLOMACY_CONFLICT_MAX_LINKS: Final[int] = 100
OBSERVER_DIPLOMACY_CONFLICT_MAX_DELIVERIES: Final[int] = 100
OBSERVER_DIPLOMACY_CONFLICT_MAX_BYTES: Final[int] = 8 * 1024 * 1024

_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_SOURCE_FAMILIES: Final[frozenset[str]] = frozenset(
    {"borders", "diplomacy", "organized_conflict", "migration"}
)
_LINK_KINDS: Final[frozenset[str]] = frozenset(
    {
        "predecessor_version",
        "declared",
        "responded",
        "reported",
        "committed_member",
    }
)


def _token(name: str, value: object) -> str:
    if type(value) is not str or _TOKEN_RE.fullmatch(value) is None:
        raise ValueError(f"{name}_invalid")
    return value


def _optional_token(name: str, value: object) -> str | None:
    if value is None:
        return None
    return _token(name, value)


def _digest(name: str, value: object) -> str:
    if type(value) is not str or _DIGEST_RE.fullmatch(value) is None:
        raise ValueError(f"{name}_invalid")
    return value


def _nonneg(name: str, value: object) -> int:
    if isinstance(value, bool) or type(value) is not int or value < 0:
        raise ValueError(f"{name}_invalid")
    return value


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictSourceAnchor:
    source_family: str
    publication_id: str
    digest: str

    def __post_init__(self) -> None:
        if self.source_family not in _SOURCE_FAMILIES:
            raise ValueError("observer_diplomacy_conflict_source_family")
        _token("source_publication_id", self.publication_id)
        _digest("source_digest", self.digest)

    def payload(self) -> dict[str, object]:
        return {
            "source_family": self.source_family,
            "publication_id": self.publication_id,
            "digest": self.digest,
        }


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictOccurrence:
    event_id: str
    tick: int
    sequence: int

    def __post_init__(self) -> None:
        _token("occurrence_event_id", self.event_id)
        _nonneg("occurrence_tick", self.tick)
        _nonneg("occurrence_sequence", self.sequence)

    def payload(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "tick": self.tick,
            "sequence": self.sequence,
        }


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictLink:
    row_id: str
    link_kind: str
    from_version_id: str | None = None
    to_version_id: str | None = None
    episode_id: str | None = None
    occurrence: ObserverDiplomacyConflictOccurrence | None = None

    def __post_init__(self) -> None:
        _token("link_row_id", self.row_id)
        if self.link_kind not in _LINK_KINDS:
            raise ValueError("observer_diplomacy_conflict_link_kind")
        _optional_token("link_from_version_id", self.from_version_id)
        _optional_token("link_to_version_id", self.to_version_id)
        _optional_token("link_episode_id", self.episode_id)
        if (
            self.occurrence is not None
            and type(self.occurrence) is not ObserverDiplomacyConflictOccurrence
        ):
            raise TypeError("occurrence must be the neutral occurrence")
        if self.link_kind == "predecessor_version" and (
            self.from_version_id is None or self.to_version_id is None
        ):
            raise ValueError("predecessor_link_requires_versions")
        if self.link_kind == "committed_member" and self.episode_id is None:
            raise ValueError("committed_member_requires_episode")

    def sort_key(self) -> tuple[int, str, str, int, int, str]:
        occurrence = self.occurrence
        return (
            0 if self.link_kind == "predecessor_version" else 1,
            self.from_version_id or "",
            self.to_version_id or "",
            -1 if occurrence is None else occurrence.tick,
            -1 if occurrence is None else occurrence.sequence,
            self.link_kind,
        )

    def payload(self) -> dict[str, object]:
        return {
            "row_id": self.row_id,
            "link_kind": self.link_kind,
            "from_version_id": self.from_version_id,
            "to_version_id": self.to_version_id,
            "episode_id": self.episode_id,
            "occurrence": (
                None if self.occurrence is None else self.occurrence.payload()
            ),
        }


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictDelivery:
    row_id: str
    event_id: str
    tick: int
    sequence: int
    sender_token: str
    recipient_token: str
    act: str
    frame_kind: str
    location_token: str | None = None
    complete: bool = True
    scanned_from_tick: int = 0
    scanned_through_tick: int = 0

    def __post_init__(self) -> None:
        _token("delivery_row_id", self.row_id)
        _token("delivery_event_id", self.event_id)
        _nonneg("delivery_tick", self.tick)
        _nonneg("delivery_sequence", self.sequence)
        _token("delivery_sender_token", self.sender_token)
        _token("delivery_recipient_token", self.recipient_token)
        _token("delivery_act", self.act)
        if self.frame_kind not in {"dip_v1", "trt_v1"}:
            raise ValueError("delivery_frame_kind")
        _optional_token("delivery_location_token", self.location_token)
        if type(self.complete) is not bool:
            raise ValueError("delivery_complete")
        _nonneg("delivery_scanned_from_tick", self.scanned_from_tick)
        _nonneg("delivery_scanned_through_tick", self.scanned_through_tick)

    def payload(self) -> dict[str, object]:
        return {
            "row_id": self.row_id,
            "event_id": self.event_id,
            "tick": self.tick,
            "sequence": self.sequence,
            "sender_token": self.sender_token,
            "recipient_token": self.recipient_token,
            "act": self.act,
            "frame_kind": self.frame_kind,
            "location_token": self.location_token,
            "complete": self.complete,
            "scanned_from_tick": self.scanned_from_tick,
            "scanned_through_tick": self.scanned_through_tick,
        }


@dataclass(frozen=True, slots=True)
class ObserverDiplomacyConflictEvidence:
    run_id: str
    boundary_tick: int
    predecessor_commit_hash: str
    sources: tuple[ObserverDiplomacyConflictSourceAnchor, ...] = ()
    links: tuple[ObserverDiplomacyConflictLink, ...] = ()
    deliveries: tuple[ObserverDiplomacyConflictDelivery, ...] = ()
    complete: bool = True
    omitted_link_count: int = 0
    schema_version: str = OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA:
            raise ValueError("observer_diplomacy_conflict_evidence_schema")
        _token("run_id", self.run_id)
        _nonneg("boundary_tick", self.boundary_tick)
        _digest("predecessor_commit_hash", self.predecessor_commit_hash)
        sources = tuple(self.sources)
        if len(sources) > OBSERVER_DIPLOMACY_CONFLICT_MAX_SOURCES:
            raise ValueError("observer_diplomacy_conflict_sources")
        keys = {(item.source_family, item.publication_id) for item in sources}
        if len(keys) != len(sources):
            raise ValueError("observer_diplomacy_conflict_source_duplicate")
        object.__setattr__(
            self,
            "sources",
            tuple(
                sorted(
                    sources, key=lambda item: (item.source_family, item.publication_id)
                )
            ),
        )
        links = tuple(self.links)
        if len(links) > OBSERVER_DIPLOMACY_CONFLICT_MAX_LINKS * 10:
            raise ValueError("observer_diplomacy_conflict_links")
        object.__setattr__(
            self, "links", tuple(sorted(links, key=lambda item: item.sort_key()))
        )
        deliveries = tuple(self.deliveries)
        if len(deliveries) > OBSERVER_DIPLOMACY_CONFLICT_MAX_DELIVERIES:
            raise ValueError("observer_diplomacy_conflict_deliveries")
        delivery_keys = [item.row_id for item in deliveries]
        if len(set(delivery_keys)) != len(delivery_keys):
            raise ValueError("observer_diplomacy_conflict_delivery_duplicate")
        object.__setattr__(
            self,
            "deliveries",
            tuple(
                sorted(
                    deliveries,
                    key=lambda item: (
                        item.tick,
                        item.sequence,
                        item.row_id,
                    ),
                )
            ),
        )
        if type(self.complete) is not bool:
            raise ValueError("observer_diplomacy_conflict_complete")
        _nonneg("omitted_link_count", self.omitted_link_count)

    def source(self, family: str) -> ObserverDiplomacyConflictSourceAnchor | None:
        for item in self.sources:
            if item.source_family == family:
                return item
        return None

    def links_for(self, row_id: str) -> tuple[ObserverDiplomacyConflictLink, ...]:
        return tuple(item for item in self.links if item.row_id == row_id)

    def payload(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "boundary_tick": self.boundary_tick,
            "predecessor_commit_hash": self.predecessor_commit_hash,
            "sources": [item.payload() for item in self.sources],
            "links": [item.payload() for item in self.links],
            "deliveries": [item.payload() for item in self.deliveries],
            "complete": self.complete,
            "omitted_link_count": self.omitted_link_count,
        }

    def canonical_bytes(self) -> bytes:
        return json.dumps(
            self.payload(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")

    def digest(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()

    def with_publication_cap(self) -> ObserverDiplomacyConflictEvidence:
        """Trim deterministically while keeping the earliest occurrences."""

        if len(self.links) <= OBSERVER_DIPLOMACY_CONFLICT_MAX_LINKS:
            return self
        kept = self.links[:OBSERVER_DIPLOMACY_CONFLICT_MAX_LINKS]
        omitted = len(self.links) - len(kept)
        return replace(
            self,
            links=kept,
            complete=False,
            omitted_link_count=self.omitted_link_count + omitted,
        )


@runtime_checkable
class ObserverDiplomacyConflictEvidenceReadPort(Protocol):
    def read(
        self, run_id: str, boundary_tick: int
    ) -> ObserverDiplomacyConflictEvidence | None: ...


@runtime_checkable
class ObserverDiplomacyConflictEvidenceWritePort(Protocol):
    def publish(self, evidence: ObserverDiplomacyConflictEvidence) -> None: ...
