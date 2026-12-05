"""Bounded atomic filesystem store for observer institution publications."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from simulation.observer_institutions import (
    InstitutionBoundary,
    InstitutionsPublication,
)
from simulation.observer_institutions_codec import (
    MAX_INSTITUTIONS_PUBLICATION_BYTES,
    decode_institutions_publication,
    encode_institutions_publication,
)

__all__ = [
    "INSTITUTIONS_MAX_BOUNDARIES",
    "INSTITUTIONS_MAX_PHYSICAL_BYTES",
    "FilesystemInstitutionReader",
    "FilesystemInstitutionWriter",
    "create_institution_reader",
    "create_institution_writer",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.observer_institutions_filesystem"
)

INSTITUTIONS_MAX_BOUNDARIES: Final[int] = 32
INSTITUTIONS_MAX_PHYSICAL_BYTES: Final[int] = 64 * 1024 * 1024
_NAMESPACE: Final[str] = "observer-institutions-v1"
_INDEX_SCHEMA: Final[str] = "observer-institutions-index-v1"
_INTENT_SCHEMA: Final[str] = "observer-institutions-intent-v1"
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True, slots=True)
class _IndexEntry:
    boundary: int
    digest: str
    revision: str
    size: int


def _run_dir(root: Path, run_id: str) -> Path:
    if type(run_id) is not str or _RUN_RE.fullmatch(run_id) is None:
        raise ValueError("observer_institutions_run_id")
    return Path(root) / _NAMESPACE / run_id


def _entry_payload(entry: _IndexEntry) -> dict[str, object]:
    return {
        "boundary": entry.boundary,
        "digest": entry.digest,
        "revision": entry.revision,
        "size": entry.size,
    }


def _read_index(run_dir: Path, run_id: str) -> tuple[_IndexEntry, ...]:
    path = run_dir / "state.json"
    if not path.is_file():
        return ()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer_institutions_index_corrupt") from exc
    if type(data) is not dict or data.get("schema_version") != _INDEX_SCHEMA:
        raise ValueError("observer_institutions_index_corrupt")
    if data.get("run_id") != run_id:
        raise ValueError("observer_institutions_index_corrupt")
    raw = data.get("boundaries")
    if type(raw) is not list:
        raise ValueError("observer_institutions_index_corrupt")
    entries: list[_IndexEntry] = []
    for item in raw:
        if type(item) is not dict:
            raise ValueError("observer_institutions_index_corrupt")
        boundary = item.get("boundary")
        digest = item.get("digest")
        revision = item.get("revision")
        size = item.get("size")
        if (
            isinstance(boundary, bool)
            or type(boundary) is not int
            or boundary < 0
            or type(digest) is not str
            or _DIGEST_RE.fullmatch(digest) is None
            or type(revision) is not str
            or _DIGEST_RE.fullmatch(revision) is None
            or isinstance(size, bool)
            or type(size) is not int
            or size < 0
            or size > MAX_INSTITUTIONS_PUBLICATION_BYTES
        ):
            raise ValueError("observer_institutions_index_corrupt")
        entries.append(_IndexEntry(boundary, digest, revision, size))
    if len(entries) > INSTITUTIONS_MAX_BOUNDARIES:
        raise ValueError("observer_institutions_index_corrupt")
    boundaries = [entry.boundary for entry in entries]
    if len(set(boundaries)) != len(boundaries):
        raise ValueError("observer_institutions_index_corrupt")
    if boundaries != sorted(boundaries):
        raise ValueError("observer_institutions_index_corrupt")
    if sum(entry.size for entry in entries) > INSTITUTIONS_MAX_PHYSICAL_BYTES:
        raise ValueError("observer_institutions_index_corrupt")
    return tuple(entries)


def _atomic_write(path: Path, payload: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
        _fsync_dir(path.parent)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _fsync_dir(directory: Path) -> None:
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _read_intent(run_dir: Path) -> tuple[int, str, int] | None:
    path = run_dir / "intent.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("observer_institutions_intent_corrupt") from exc
    if type(data) is not dict or data.get("schema_version") != _INTENT_SCHEMA:
        raise ValueError("observer_institutions_intent_corrupt")
    boundary = data.get("boundary")
    digest = data.get("digest")
    size = data.get("size")
    if (
        isinstance(boundary, bool)
        or type(boundary) is not int
        or boundary < 0
        or type(digest) is not str
        or _DIGEST_RE.fullmatch(digest) is None
        or isinstance(size, bool)
        or type(size) is not int
        or size < 0
    ):
        raise ValueError("observer_institutions_intent_corrupt")
    return boundary, digest, size


def _write_index(
    run_dir: Path, run_id: str, entries: tuple[_IndexEntry, ...]
) -> None:
    payload = json.dumps(
        {
            "schema_version": _INDEX_SCHEMA,
            "run_id": run_id,
            "boundaries": [_entry_payload(item) for item in entries],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    _atomic_write(run_dir / "state.json", payload)


def _recover_intent(
    run_dir: Path, run_id: str, entries: tuple[_IndexEntry, ...]
) -> tuple[_IndexEntry, ...]:
    intent = _read_intent(run_dir)
    if intent is None:
        return entries
    boundary, digest, _size = intent
    indexed = {entry.digest for entry in entries}
    # The intent proves that this digest was staged for one boundary.  If the
    # index already names it, the body is the committed publication and must
    # survive recovery.  Otherwise it is only the recovery slot's orphan.
    if digest not in indexed:
        body = run_dir / f"{digest}.json"
        if body.exists():
            _safe_unlink(body)
    _safe_unlink(run_dir / "intent.json")
    for item in run_dir.glob(".staging-*.tmp"):
        _safe_unlink(item)
    _LOG.warning(
        "observer_institutions_intent_recovered run_id=%s boundary=%s",
        run_id,
        boundary,
    )
    return entries


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


class FilesystemInstitutionWriter:
    """Publish one immutable publication per exact boundary."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_institutions_root")
        self._root = Path(root)

    def publish(self, publication: InstitutionsPublication) -> None:
        if type(publication) is not InstitutionsPublication:
            raise TypeError("publication must be InstitutionsPublication")
        body = encode_institutions_publication(publication)
        digest = hashlib.sha256(body).hexdigest()
        run_dir = _run_dir(self._root, publication.run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        with (run_dir / "publish.lock").open("a+b") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                entries = _recover_intent(
                    run_dir,
                    publication.run_id,
                    _read_index(run_dir, publication.run_id),
                )
                existing = next(
                    (
                        item
                        for item in entries
                        if item.boundary == publication.boundary
                    ),
                    None,
                )
                if existing is not None:
                    if existing.digest != digest:
                        raise ValueError(
                            "observer_institutions_publication_conflict"
                        )
                    if not (run_dir / f"{digest}.json").is_file():
                        raise ValueError(
                            "observer_institutions_index_corrupt"
                        )
                    return
                if len(entries) >= INSTITUTIONS_MAX_BOUNDARIES:
                    raise ValueError("observer_institutions_revision_cap")
                total = sum(item.size for item in entries) + len(body)
                if total > INSTITUTIONS_MAX_PHYSICAL_BYTES:
                    raise ValueError("observer_institutions_quota")
                _atomic_write(
                    run_dir / "intent.json",
                    json.dumps(
                        {
                            "schema_version": _INTENT_SCHEMA,
                            "boundary": publication.boundary,
                            "digest": digest,
                            "size": len(body),
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8"),
                )
                staging = run_dir / f".staging-{digest}.tmp"
                with staging.open("wb") as handle:
                    handle.write(body)
                    handle.flush()
                    os.fsync(handle.fileno())
                if staging.stat().st_size != len(body):
                    raise ValueError("observer_institutions_write_failed")
                os.chmod(staging, 0o644)
                os.replace(staging, run_dir / f"{digest}.json")
                _fsync_dir(run_dir)
                updated = tuple(
                    sorted(
                        [
                            *entries,
                            _IndexEntry(
                                boundary=publication.boundary,
                                digest=digest,
                                revision=publication.client_revision,
                                size=len(body),
                            ),
                        ],
                        key=lambda item: item.boundary,
                    )
                )
                _write_index(run_dir, publication.run_id, updated)
                _safe_unlink(run_dir / "intent.json")
                _fsync_dir(run_dir)
                _LOG.info(
                    "observer_institutions_published run_id=%s boundary=%s "
                    "digest=%s rows=%s",
                    publication.run_id,
                    publication.boundary,
                    digest,
                    len(publication.rows),
                )
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


class FilesystemInstitutionReader:
    """Read the validated index and exact indexed bodies only."""

    def __init__(self, root: Path | str) -> None:
        if not str(root):
            raise ValueError("observer_institutions_root")
        self._root = Path(root)

    def list_boundaries(self, run_id: str) -> tuple[InstitutionBoundary, ...]:
        run_dir = _run_dir(self._root, run_id)
        if not run_dir.is_dir():
            return ()
        entries = _read_index(run_dir, run_id)
        return tuple(
            InstitutionBoundary(
                run_id=run_id,
                boundary=item.boundary,
                publication_revision=item.revision,
            )
            for item in reversed(entries)
        )

    def read(
        self, run_id: str, boundary: int
    ) -> InstitutionsPublication | None:
        if isinstance(boundary, bool) or type(boundary) is not int:
            raise ValueError("observer_institutions_boundary")
        if boundary < 0:
            raise ValueError("observer_institutions_boundary")
        run_dir = _run_dir(self._root, run_id)
        if not run_dir.is_dir():
            return None
        entries = _read_index(run_dir, run_id)
        entry = next(
            (item for item in entries if item.boundary == boundary), None
        )
        if entry is None:
            return None
        path = run_dir / f"{entry.digest}.json"
        if not path.is_file() or path.is_symlink():
            raise ValueError("observer_institutions_index_corrupt")
        payload = path.read_bytes()
        if len(payload) != entry.size:
            raise ValueError("observer_institutions_index_corrupt")
        if hashlib.sha256(payload).hexdigest() != entry.digest:
            raise ValueError("observer_institutions_index_corrupt")
        publication = decode_institutions_publication(payload)
        if (
            publication.run_id != run_id
            or publication.boundary != boundary
            or publication.client_revision != entry.revision
            or encode_institutions_publication(publication) != payload
        ):
            raise ValueError("observer_institutions_index_corrupt")
        return publication


def create_institution_writer(root: Path | str) -> FilesystemInstitutionWriter:
    return FilesystemInstitutionWriter(root)


def create_institution_reader(root: Path | str) -> FilesystemInstitutionReader:
    return FilesystemInstitutionReader(root)
