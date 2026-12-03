"""Verified evidence anchors for retained V4 publications.

An anchor binds one immutable publication to the finalized run boundary that
proved its inputs. Legacy publications without an anchor remain readable
through their existing endpoints but cannot certify a V4 historical position.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

__all__ = [
    "OBSERVER_EVIDENCE_ANCHOR_SCHEMA",
    "OBSERVER_RESEARCH_ANCHOR_DIR",
    "ObserverEvidenceAnchor",
    "find_observer_evidence_anchor",
    "read_observer_evidence_anchor",
    "read_observer_research_anchor",
    "write_observer_evidence_anchor",
    "write_observer_research_anchor",
]

OBSERVER_EVIDENCE_ANCHOR_SCHEMA: Final[str] = "observer-evidence-anchor-v1"
OBSERVER_RESEARCH_ANCHOR_DIR: Final[str] = "observer-research-mode-anchors"
_ANCHOR_DIR: Final[str] = OBSERVER_EVIDENCE_ANCHOR_SCHEMA
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True, slots=True)
class ObserverEvidenceAnchor:
    run_id: str
    publication_id: str
    publication_digest: str
    boundary_tick: int
    predecessor_commit_hash: str | None
    schema_version: str = OBSERVER_EVIDENCE_ANCHOR_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != OBSERVER_EVIDENCE_ANCHOR_SCHEMA:
            raise ValueError("observer_evidence_anchor_schema")
        if _TOKEN_RE.fullmatch(self.run_id) is None:
            raise ValueError("observer_evidence_anchor_run")
        if _TOKEN_RE.fullmatch(self.publication_id) is None:
            raise ValueError("observer_evidence_anchor_publication")
        if _DIGEST_RE.fullmatch(self.publication_digest) is None:
            raise ValueError("observer_evidence_anchor_digest")
        if (
            isinstance(self.boundary_tick, bool)
            or type(self.boundary_tick) is not int
            or self.boundary_tick < 0
        ):
            raise ValueError("observer_evidence_anchor_boundary")
        if self.predecessor_commit_hash is not None and (
            _DIGEST_RE.fullmatch(self.predecessor_commit_hash) is None
        ):
            raise ValueError("observer_evidence_anchor_predecessor")

    def payload(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "publication_id": self.publication_id,
            "publication_digest": self.publication_digest,
            "boundary_tick": self.boundary_tick,
            "predecessor_commit_hash": self.predecessor_commit_hash,
        }

    def canonical_bytes(self) -> bytes:
        return json.dumps(
            self.payload(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("utf-8")


def _anchor_dir(root: Path, run_id: str) -> Path:
    if _TOKEN_RE.fullmatch(run_id) is None:
        raise ValueError("observer_evidence_anchor_run")
    return Path(root) / run_id / _ANCHOR_DIR


def _anchor_path(root: Path, anchor: ObserverEvidenceAnchor) -> Path:
    return _anchor_dir(root, anchor.run_id) / f"{anchor.publication_digest}.json"


def write_observer_evidence_anchor(
    root: Path | str, anchor: ObserverEvidenceAnchor
) -> None:
    """Write one immutable anchor; byte-identical retries are accepted."""

    if type(anchor) is not ObserverEvidenceAnchor:
        raise TypeError("anchor must be ObserverEvidenceAnchor")
    path = _anchor_path(Path(root), anchor)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = anchor.canonical_bytes()
    try:
        descriptor = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644
        )
    except FileExistsError:
        if path.read_bytes() != content:
            raise ValueError("observer_evidence_anchor_conflict") from None
        return
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        if path.exists():
            path.unlink()
        raise


def _decode(payload: bytes) -> ObserverEvidenceAnchor:
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer_evidence_anchor_corrupt") from exc
    if type(data) is not dict:
        raise ValueError("observer_evidence_anchor_corrupt")
    expected = {
        "schema_version",
        "run_id",
        "publication_id",
        "publication_digest",
        "boundary_tick",
        "predecessor_commit_hash",
    }
    if set(data) != expected:
        raise ValueError("observer_evidence_anchor_corrupt")
    try:
        return ObserverEvidenceAnchor(
            schema_version=str(data["schema_version"]),
            run_id=str(data["run_id"]),
            publication_id=str(data["publication_id"]),
            publication_digest=str(data["publication_digest"]),
            boundary_tick=int(cast(int, data["boundary_tick"])),
            predecessor_commit_hash=(
                None
                if data["predecessor_commit_hash"] is None
                else str(data["predecessor_commit_hash"])
            ),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("observer_evidence_anchor_corrupt") from exc


def read_observer_evidence_anchor(
    root: Path | str, run_id: str, publication_digest: str
) -> ObserverEvidenceAnchor | None:
    if _DIGEST_RE.fullmatch(publication_digest) is None:
        raise ValueError("observer_evidence_anchor_digest")
    path = _anchor_dir(Path(root), run_id) / f"{publication_digest}.json"
    if not path.is_file() or path.is_symlink():
        return None
    anchor = _decode(path.read_bytes())
    if (
        anchor.run_id != run_id
        or anchor.publication_digest != publication_digest
    ):
        raise ValueError("observer_evidence_anchor_corrupt")
    return anchor


def find_observer_evidence_anchor(
    root: Path | str, run_id: str, publication_id: str
) -> ObserverEvidenceAnchor | None:
    directory = _anchor_dir(Path(root), run_id)
    if not directory.is_dir():
        return None
    for path in sorted(directory.glob("*.json")):
        if path.is_symlink():
            continue
        anchor = _decode(path.read_bytes())
        if anchor.run_id == run_id and anchor.publication_id == publication_id:
            return anchor
    return None


def _research_family(value: object) -> str:
    from simulation.observer_research_modes import ObserverResearchFamily

    try:
        return ObserverResearchFamily(value).value  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError("observer_research_anchor_family") from None


def _research_path(
    root: Path, run_id: str, family: str, boundary_tick: int
) -> Path:
    if _TOKEN_RE.fullmatch(run_id) is None:
        raise ValueError("observer_evidence_anchor_run")
    if (
        isinstance(boundary_tick, bool)
        or type(boundary_tick) is not int
        or boundary_tick < 0
    ):
        raise ValueError("observer_evidence_anchor_boundary")
    return (
        Path(root)
        / run_id
        / OBSERVER_RESEARCH_ANCHOR_DIR
        / family
        / f"{boundary_tick:010d}.json"
    )


def write_observer_research_anchor(
    root: Path | str,
    family: object,
    anchor: ObserverEvidenceAnchor,
) -> None:
    """Write one boundary-indexed research anchor atomically.

    The same bytes are accepted on retry; conflicting contents fail closed.
    """

    if type(anchor) is not ObserverEvidenceAnchor:
        raise TypeError("anchor must be ObserverEvidenceAnchor")
    name = _research_family(family)
    path = _research_path(Path(root), anchor.run_id, name, anchor.boundary_tick)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = anchor.canonical_bytes()
    try:
        descriptor = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644
        )
    except FileExistsError:
        if path.read_bytes() != content:
            raise ValueError("observer_evidence_anchor_conflict") from None
        return
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        if path.exists():
            path.unlink()
        raise


def read_observer_research_anchor(
    root: Path | str,
    run_id: str,
    family: object,
    boundary_tick: int,
) -> ObserverEvidenceAnchor | None:
    """Read one exact boundary anchor without searching for another boundary."""

    name = _research_family(family)
    path = _research_path(Path(root), run_id, name, boundary_tick)
    if not path.is_file() or path.is_symlink():
        return None
    anchor = _decode(path.read_bytes())
    if (
        anchor.run_id != run_id
        or anchor.boundary_tick != boundary_tick
    ):
        raise ValueError("observer_evidence_anchor_corrupt")
    return anchor
