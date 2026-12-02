"""Bounded immutable filesystem store for diplomacy/conflict evidence."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Final, cast

from simulation.observer_diplomacy_conflict_evidence import (
    OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA,
    OBSERVER_DIPLOMACY_CONFLICT_MAX_BYTES,
    ObserverDiplomacyConflictDelivery,
    ObserverDiplomacyConflictEvidence,
    ObserverDiplomacyConflictLink,
    ObserverDiplomacyConflictOccurrence,
    ObserverDiplomacyConflictSourceAnchor,
)

__all__ = [
    "OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS",
    "FilesystemObserverDiplomacyConflictEvidenceReader",
    "FilesystemObserverDiplomacyConflictEvidenceWriter",
    "create_observer_diplomacy_conflict_reader",
    "create_observer_diplomacy_conflict_writer",
]

OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS: Final[int] = 16
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _run_dir(root: Path, run_id: str) -> Path:
    if _TOKEN_RE.fullmatch(run_id) is None:
        raise ValueError("observer_diplomacy_conflict_run_id")
    return Path(root) / run_id


def _revision_path(root: Path, evidence: ObserverDiplomacyConflictEvidence) -> Path:
    return (
        _run_dir(root, evidence.run_id)
        / f"{evidence.boundary_tick:010d}-{evidence.digest()}.json"
    )


def _decode(payload: bytes) -> ObserverDiplomacyConflictEvidence:
    if len(payload) > OBSERVER_DIPLOMACY_CONFLICT_MAX_BYTES:
        raise ValueError("observer_diplomacy_conflict_evidence_oversize")
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer_diplomacy_conflict_evidence_corrupt") from exc
    if type(data) is not dict or set(data) != {
        "schema_version",
        "run_id",
        "boundary_tick",
        "predecessor_commit_hash",
        "sources",
        "links",
        "deliveries",
        "complete",
        "omitted_link_count",
    }:
        raise ValueError("observer_diplomacy_conflict_evidence_corrupt")
    try:
        sources = tuple(
            ObserverDiplomacyConflictSourceAnchor(
                source_family=str(item["source_family"]),
                publication_id=str(item["publication_id"]),
                digest=str(item["digest"]),
            )
            for item in cast(list[dict[str, object]], data["sources"])
        )
        links = tuple(
            ObserverDiplomacyConflictLink(
                row_id=str(item["row_id"]),
                link_kind=str(item["link_kind"]),
                from_version_id=(
                    None
                    if item["from_version_id"] is None
                    else str(item["from_version_id"])
                ),
                to_version_id=(
                    None
                    if item["to_version_id"] is None
                    else str(item["to_version_id"])
                ),
                episode_id=(
                    None if item.get("episode_id") is None else str(item["episode_id"])
                ),
                occurrence=(
                    None
                    if item["occurrence"] is None
                    else ObserverDiplomacyConflictOccurrence(
                        event_id=str(
                            cast(dict[str, object], item["occurrence"])["event_id"]
                        ),
                        tick=cast(
                            int, cast(dict[str, object], item["occurrence"])["tick"]
                        ),
                        sequence=cast(
                            int,
                            cast(dict[str, object], item["occurrence"])["sequence"],
                        ),
                    )
                ),
            )
            for item in cast(list[dict[str, object]], data["links"])
        )
        deliveries = tuple(
            ObserverDiplomacyConflictDelivery(
                row_id=str(item["row_id"]),
                event_id=str(item["event_id"]),
                tick=int(cast(int, item["tick"])),
                sequence=int(cast(int, item["sequence"])),
                sender_token=str(item["sender_token"]),
                recipient_token=str(item["recipient_token"]),
                act=str(item["act"]),
                frame_kind=str(item["frame_kind"]),
                location_token=(
                    None
                    if item["location_token"] is None
                    else str(item["location_token"])
                ),
                complete=bool(item["complete"]),
                scanned_from_tick=int(cast(int, item["scanned_from_tick"])),
                scanned_through_tick=int(cast(int, item["scanned_through_tick"])),
            )
            for item in cast(list[dict[str, object]], data["deliveries"])
        )
        evidence = ObserverDiplomacyConflictEvidence(
            schema_version=str(data["schema_version"]),
            run_id=str(data["run_id"]),
            boundary_tick=int(cast(int, data["boundary_tick"])),
            predecessor_commit_hash=str(data["predecessor_commit_hash"]),
            sources=sources,
            links=links,
            deliveries=deliveries,
            complete=bool(data["complete"]),
            omitted_link_count=int(cast(int, data["omitted_link_count"])),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("observer_diplomacy_conflict_evidence_corrupt") from exc
    if evidence.schema_version != OBSERVER_DIPLOMACY_CONFLICT_EVIDENCE_SCHEMA:
        raise ValueError("observer_diplomacy_conflict_evidence_corrupt")
    return evidence


class FilesystemObserverDiplomacyConflictEvidenceWriter:
    """Publish one evidence revision without clobbering an existing one."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_diplomacy_conflict_root")
        self._root = Path(root)

    def publish(self, evidence: ObserverDiplomacyConflictEvidence) -> None:
        if type(evidence) is not ObserverDiplomacyConflictEvidence:
            raise TypeError("evidence must be ObserverDiplomacyConflictEvidence")
        bounded = evidence.with_publication_cap()
        path = _revision_path(self._root, bounded)
        if path.exists():
            if path.read_bytes() != bounded.canonical_bytes():
                raise ValueError("observer_diplomacy_conflict_evidence_conflict")
            return
        run_dir = path.parent
        run_dir.mkdir(parents=True, exist_ok=True)
        revisions = sum(1 for item in run_dir.glob("*.json") if not item.is_symlink())
        if revisions >= OBSERVER_DIPLOMACY_CONFLICT_MAX_REVISIONS:
            raise ValueError("observer_diplomacy_conflict_revision_cap")
        content = bounded.canonical_bytes()
        if len(content) > OBSERVER_DIPLOMACY_CONFLICT_MAX_BYTES:
            raise ValueError("observer_diplomacy_conflict_evidence_oversize")
        descriptor, temporary = tempfile.mkstemp(dir=run_dir, suffix=".tmp")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o644)
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.read_bytes() != content:
                    raise ValueError(
                        "observer_diplomacy_conflict_evidence_conflict"
                    ) from None
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


class FilesystemObserverDiplomacyConflictEvidenceReader:
    """Read one exact-boundary revision or the newest retained revision."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_diplomacy_conflict_root")
        self._root = Path(root)

    def read(
        self, run_id: str, boundary_tick: int
    ) -> ObserverDiplomacyConflictEvidence | None:
        if isinstance(boundary_tick, bool) or type(boundary_tick) is not int:
            raise ValueError("observer_diplomacy_conflict_boundary")
        if boundary_tick < 0:
            raise ValueError("observer_diplomacy_conflict_boundary")
        directory = _run_dir(self._root, run_id)
        if not directory.is_dir():
            return None
        prefix = f"{boundary_tick:010d}-"
        candidates = sorted(
            item
            for item in directory.glob(f"{prefix}*.json")
            if item.is_file() and not item.is_symlink()
        )
        if not candidates:
            return None
        evidence = _decode(candidates[-1].read_bytes())
        if evidence.run_id != run_id or evidence.boundary_tick != boundary_tick:
            raise ValueError("observer_diplomacy_conflict_evidence_corrupt")
        if evidence.canonical_bytes() != candidates[-1].read_bytes():
            raise ValueError("observer_diplomacy_conflict_evidence_corrupt")
        return evidence

    def read_latest(self, run_id: str) -> ObserverDiplomacyConflictEvidence | None:
        directory = _run_dir(self._root, run_id)
        if not directory.is_dir():
            return None
        candidates = sorted(
            item
            for item in directory.glob("*.json")
            if item.is_file() and not item.is_symlink()
        )
        if not candidates:
            return None
        return _decode(candidates[-1].read_bytes())


def create_observer_diplomacy_conflict_writer(
    root: Path | str,
) -> FilesystemObserverDiplomacyConflictEvidenceWriter:
    return FilesystemObserverDiplomacyConflictEvidenceWriter(root)


def create_observer_diplomacy_conflict_reader(
    root: Path | str,
) -> FilesystemObserverDiplomacyConflictEvidenceReader:
    return FilesystemObserverDiplomacyConflictEvidenceReader(root)
