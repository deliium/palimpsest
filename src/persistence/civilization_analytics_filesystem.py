"""Bounded immutable filesystem store for civilization-analytics revisions.

Layout: ``civilization-analytics-store-v1/<sha256(run_id)>/<digest>.json``.
Publication is explicit, atomic, no-clobber, and serialized per run with a POSIX
advisory lock. Readers never create, repair, or rewrite storage.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Final, NoReturn

from simulation.civilization_analytics_codec import (
    CivilizationAnalyticsCodecError,
    civilization_analytics_snapshot_digest,
    decode_civilization_analytics_snapshot,
    encode_civilization_analytics_snapshot,
)
from simulation.civilization_analytics_models import (
    MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES,
    CivilizationAnalyticsSnapshot,
    CivilizationAnalyticsSnapshotRef,
)
from simulation.civilization_analytics_ports import (
    CivilizationAnalyticsPublicationError,
    CivilizationAnalyticsPublisher,
    CivilizationAnalyticsReader,
)

__all__ = [
    "CIVILIZATION_ANALYTICS_MAX_REVISIONS",
    "CIVILIZATION_ANALYTICS_STORE_NAMESPACE",
    "CIVILIZATION_ANALYTICS_STORE_SCHEMA",
    "FilesystemCivilizationAnalyticsPublisher",
    "FilesystemCivilizationAnalyticsReader",
    "civilization_analytics_run_dirname",
    "create_civilization_analytics_publisher",
    "create_civilization_analytics_reader",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.civilization_analytics_filesystem"
)

CIVILIZATION_ANALYTICS_STORE_SCHEMA: Final[str] = "civilization-analytics-store-v1"
CIVILIZATION_ANALYTICS_STORE_NAMESPACE: Final[str] = "civilization-analytics-store-v1"
CIVILIZATION_ANALYTICS_MAX_REVISIONS: Final[int] = 16
_MAX_SCAN_ENTRIES: Final[int] = 128
_ENVELOPE_ALLOWANCE: Final[int] = 4 * 1024
_MAX_READ_BYTES: Final[int] = (
    MAX_CIVILIZATION_ANALYTICS_SNAPSHOT_BYTES + _ENVELOPE_ALLOWANCE
)
_ENVELOPE_KEYS: Final[frozenset[str]] = frozenset(
    {"schema_version", "snapshot_digest", "snapshot"}
)


def _fail(code: str) -> NoReturn:
    raise CivilizationAnalyticsPublicationError(code)


def _require_run_id(run_id: object) -> str:
    if (
        type(run_id) is not str
        or not run_id
        or len(run_id) > 128
        or run_id != run_id.strip()
        or "/" in run_id
        or "\\" in run_id
        or ".." in run_id
        or "\x00" in run_id
    ):
        _fail("civilization_analytics_invalid_snapshot")
    return run_id


def civilization_analytics_run_dirname(run_id: str) -> str:
    """Return the path-safe digest directory for one run ID."""

    return hashlib.sha256(_require_run_id(run_id).encode("utf-8")).hexdigest()


def _resolved_root(root: Path) -> Path:
    resolved = Path(root).resolve(strict=False)
    if resolved.exists() and resolved.is_symlink():
        _fail("civilization_analytics_store_symlink")
    return resolved


def _reject_symlink(path: Path, *, root: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            _fail("civilization_analytics_store_symlink")
        if current == root or current.parent == current:
            break
        current = current.parent


def _mkdir_private(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _fsync_path(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _encode_envelope(snapshot: CivilizationAnalyticsSnapshot, digest: str) -> bytes:
    encoded = encode_civilization_analytics_snapshot(snapshot)
    if hashlib.sha256(encoded).hexdigest() != digest:
        _fail("civilization_analytics_store_digest_mismatch")
    envelope = {
        "schema_version": CIVILIZATION_ANALYTICS_STORE_SCHEMA,
        "snapshot_digest": digest,
        "snapshot": json.loads(encoded.decode("utf-8")),
    }
    payload = json.dumps(
        envelope, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    if len(payload) > _MAX_READ_BYTES:
        _fail("civilization_analytics_limit_exceeded")
    return payload


def _decode_envelope(
    payload: bytes, *, expected_run_id: str, expected_digest: str
) -> CivilizationAnalyticsSnapshot:
    if len(payload) > _MAX_READ_BYTES:
        _fail("civilization_analytics_store_oversize")
    try:
        root = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CivilizationAnalyticsPublicationError(
            "civilization_analytics_store_corrupt"
        ) from exc
    if type(root) is not dict or set(root) != _ENVELOPE_KEYS:
        _fail("civilization_analytics_store_corrupt")
    if root.get("schema_version") != CIVILIZATION_ANALYTICS_STORE_SCHEMA:
        _fail("civilization_analytics_store_unsupported_schema")
    digest = root.get("snapshot_digest")
    snapshot_payload = root.get("snapshot")
    if type(digest) is not str or type(snapshot_payload) is not dict:
        _fail("civilization_analytics_store_corrupt")
    if digest != expected_digest:
        _fail("civilization_analytics_store_digest_mismatch")
    try:
        snapshot = decode_civilization_analytics_snapshot(
            json.dumps(
                snapshot_payload,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        )
    except CivilizationAnalyticsCodecError as exc:
        raise CivilizationAnalyticsPublicationError(exc.reason_code) from exc
    if snapshot.run_id != expected_run_id:
        _fail("civilization_analytics_store_run_mismatch")
    actual = civilization_analytics_snapshot_digest(snapshot)
    if actual != expected_digest:
        _fail("civilization_analytics_store_digest_mismatch")
    return snapshot


class _RunLock:
    """Stable per-run POSIX advisory lock held by one open descriptor."""

    __slots__ = ("_fd",)

    def __init__(self, run_dir: Path) -> None:
        self._fd: int | None = None
        lock_path = run_dir / ".lock"
        flags = os.O_RDWR | os.O_CREAT
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(lock_path, flags | nofollow, 0o600)
        try:
            stat = os.fstat(fd)
            if not os.path.isfile(lock_path) or stat.st_size < 0:
                raise CivilizationAnalyticsPublicationError(
                    "civilization_analytics_store_conflict"
                )
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._fd = fd
        except Exception:
            os.close(fd)
            raise

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None


class FilesystemCivilizationAnalyticsPublisher(CivilizationAnalyticsPublisher):
    """Publish immutable revisions with a per-run quota and no-clobber commit."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_root(root)
        _mkdir_private(self._root)
        _reject_symlink(self._root, root=self._root)

    def _namespace(self) -> Path:
        return self._root / CIVILIZATION_ANALYTICS_STORE_NAMESPACE

    def _run_dir(self, run_id: str) -> Path:
        return self._namespace() / civilization_analytics_run_dirname(run_id)

    def _existing_digests(self, run_dir: Path) -> int:
        count = 0
        examined = 0
        with os.scandir(run_dir) as entries:
            for entry in entries:
                examined += 1
                if examined > _MAX_SCAN_ENTRIES:
                    _fail("civilization_analytics_store_scan_budget")
                name = entry.name
                if name == ".lock":
                    continue
                if entry.is_symlink():
                    _fail("civilization_analytics_store_symlink")
                if not entry.is_file(follow_symlinks=False):
                    _fail("civilization_analytics_store_conflict")
                if (
                    len(name) == 69
                    and name.endswith(".json")
                    and all(
                        ch in "0123456789abcdef" for ch in name[:64]
                    )
                ):
                    count += 1
                    if count > CIVILIZATION_ANALYTICS_MAX_REVISIONS:
                        break
        return count

    def publish(
        self, snapshot: CivilizationAnalyticsSnapshot
    ) -> CivilizationAnalyticsSnapshotRef:
        if type(snapshot) is not CivilizationAnalyticsSnapshot:
            _fail("civilization_analytics_invalid_snapshot")
        digest = civilization_analytics_snapshot_digest(snapshot)
        payload = _encode_envelope(snapshot, digest)
        run_id = _require_run_id(snapshot.run_id)

        namespace = self._namespace()
        run_dir = self._run_dir(run_id)
        _mkdir_private(namespace)
        _mkdir_private(run_dir)
        _reject_symlink(run_dir, root=self._root)

        lock = _RunLock(run_dir)
        try:
            target = run_dir / f"{digest}.json"
            if target.exists() or target.is_symlink():
                _reject_symlink(target, root=self._root)
                if not target.is_file():
                    _fail("civilization_analytics_store_conflict")
                existing = target.read_bytes()
                _decode_envelope(
                    existing, expected_run_id=run_id, expected_digest=digest
                )
                try:
                    _fsync_path(run_dir)
                except OSError as exc:
                    raise CivilizationAnalyticsPublicationError(
                        "civilization_analytics_store_durability"
                    ) from exc
                _LOG.debug(
                    "civilization_analytics_publish_retry run_id=%s digest=%s",
                    run_id,
                    digest,
                )
                return CivilizationAnalyticsSnapshotRef(run_id=run_id, digest=digest)

            if self._existing_digests(run_dir) >= CIVILIZATION_ANALYTICS_MAX_REVISIONS:
                _fail("civilization_analytics_store_quota")

            temporary = run_dir / f".{digest}.{uuid.uuid4().hex}.tmp"
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                nofollow = getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(temporary, flags | nofollow, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                try:
                    os.link(temporary, target)
                except FileExistsError:
                    existing = target.read_bytes()
                    _decode_envelope(
                        existing, expected_run_id=run_id, expected_digest=digest
                    )
                else:
                    _fsync_path(target)
                _fsync_path(run_dir)
            except OSError as exc:
                raise CivilizationAnalyticsPublicationError(
                    "civilization_analytics_store_durability"
                ) from exc
            finally:
                temporary.unlink(missing_ok=True)
        finally:
            lock.release()

        _LOG.info(
            "civilization_analytics_published run_id=%s digest=%s bytes=%s",
            run_id,
            digest,
            len(payload),
        )
        return CivilizationAnalyticsSnapshotRef(run_id=run_id, digest=digest)


class FilesystemCivilizationAnalyticsReader(CivilizationAnalyticsReader):
    """Read one explicitly selected revision without repairing storage."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_root(root)

    def _run_dir(self, run_id: str) -> Path:
        return (
            self._root
            / CIVILIZATION_ANALYTICS_STORE_NAMESPACE
            / civilization_analytics_run_dirname(run_id)
        )

    def load(
        self, ref: CivilizationAnalyticsSnapshotRef
    ) -> CivilizationAnalyticsSnapshot | None:
        if type(ref) is not CivilizationAnalyticsSnapshotRef:
            _fail("civilization_analytics_invalid_snapshot")
        run_id = _require_run_id(ref.run_id)
        target = self._run_dir(run_id) / f"{ref.digest}.json"
        if not target.exists():
            return None
        _reject_symlink(target, root=self._root)
        if not target.is_file():
            _fail("civilization_analytics_store_conflict")
        try:
            size = target.stat().st_size
        except OSError as exc:
            raise CivilizationAnalyticsPublicationError(
                "civilization_analytics_store_unreadable"
            ) from exc
        if size > _MAX_READ_BYTES:
            _fail("civilization_analytics_store_oversize")
        try:
            payload = target.read_bytes()
        except OSError as exc:
            raise CivilizationAnalyticsPublicationError(
                "civilization_analytics_store_unreadable"
            ) from exc
        return _decode_envelope(
            payload, expected_run_id=run_id, expected_digest=ref.digest
        )


def create_civilization_analytics_publisher(
    root: Path | None,
) -> FilesystemCivilizationAnalyticsPublisher | None:
    if root is None:
        return None
    return FilesystemCivilizationAnalyticsPublisher(Path(root))


def create_civilization_analytics_reader(
    root: Path | None,
) -> FilesystemCivilizationAnalyticsReader | None:
    if root is None:
        return None
    return FilesystemCivilizationAnalyticsReader(Path(root))
