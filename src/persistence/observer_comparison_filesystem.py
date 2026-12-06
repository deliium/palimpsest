"""Bounded immutable filesystem store for comparison projections.

Layout: ``observer-comparison-store-v1/<sha256(run_id)>/<view>/<revision>.json``
plus a view-specific ``latest.json`` pointer written only after a completed
revision commit. Reads never create, repair, or rewrite storage.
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

from simulation.observer_comparison import (
    COMPARISON_STORE_VERSION,
    MAX_COMPARISON_BYTES,
    ComparisonArtifactError,
    ComparisonPublication,
    ComparisonSnapshot,
    ComparisonSnapshotRef,
    ComparisonView,
    decode_comparison_snapshot,
    encode_comparison_snapshot,
)

__all__ = [
    "COMPARISON_LATEST_VERSION",
    "COMPARISON_MAX_REVISIONS",
    "COMPARISON_STORE_NAMESPACE",
    "FilesystemComparisonPublisher",
    "FilesystemComparisonReader",
    "comparison_run_dirname",
    "create_comparison_publisher",
    "create_comparison_reader",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.observer_comparison_filesystem"
)

COMPARISON_STORE_NAMESPACE: Final[str] = COMPARISON_STORE_VERSION
COMPARISON_MAX_REVISIONS: Final[int] = 16
COMPARISON_LATEST_VERSION: Final[str] = "observer-comparison-latest-v1"
_MAX_SCAN_ENTRIES: Final[int] = 128
_ENVELOPE_ALLOWANCE: Final[int] = 8 * 1024
_MAX_READ_BYTES: Final[int] = MAX_COMPARISON_BYTES + _ENVELOPE_ALLOWANCE
_ENVELOPE_KEYS: Final[frozenset[str]] = frozenset(
    {"schema_version", "snapshot_digest", "snapshot"}
)
_LATEST_KEYS: Final[frozenset[str]] = frozenset({"schema_version", "revision"})


def _fail(code: str) -> NoReturn:
    raise ComparisonArtifactError(code)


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
        _fail("observer_comparison_store_invalid_run")
    return run_id


def comparison_run_dirname(run_id: str) -> str:
    return hashlib.sha256(_require_run_id(run_id).encode("utf-8")).hexdigest()


def _resolved_root(root: Path) -> Path:
    resolved = Path(root).resolve(strict=False)
    if resolved.exists() and resolved.is_symlink():
        _fail("observer_comparison_store_symlink")
    return resolved


def _reject_symlink(path: Path, *, root: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            _fail("observer_comparison_store_symlink")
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


def _encode_envelope(snapshot: ComparisonSnapshot) -> bytes:
    encoded = encode_comparison_snapshot(snapshot)
    envelope = {
        "schema_version": COMPARISON_STORE_NAMESPACE,
        "snapshot_digest": snapshot.revision,
        "snapshot": json.loads(encoded.decode("utf-8")),
    }
    payload = json.dumps(
        envelope, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    if len(payload) > _MAX_READ_BYTES:
        _fail("observer_comparison_store_oversize")
    return payload


def _decode_envelope(
    payload: bytes,
    *,
    expected_run_id: str,
    expected_view: ComparisonView,
    expected_revision: str,
) -> ComparisonSnapshot:
    if len(payload) > _MAX_READ_BYTES:
        _fail("observer_comparison_store_oversize")
    try:
        root = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ComparisonArtifactError("observer_comparison_store_corrupt") from exc
    if type(root) is not dict or set(root) != _ENVELOPE_KEYS:
        _fail("observer_comparison_store_corrupt")
    if root.get("schema_version") != COMPARISON_STORE_NAMESPACE:
        _fail("observer_comparison_store_unsupported_schema")
    digest = root.get("snapshot_digest")
    snapshot_payload = root.get("snapshot")
    if type(digest) is not str or type(snapshot_payload) is not dict:
        _fail("observer_comparison_store_corrupt")
    if digest != expected_revision:
        _fail("observer_comparison_store_digest_mismatch")
    try:
        snapshot = decode_comparison_snapshot(
            (
                json.dumps(
                    snapshot_payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n"
            ).encode("utf-8")
        )
    except ComparisonArtifactError as exc:
        raise ComparisonArtifactError(exc.reason_code) from exc
    if snapshot.run_id != expected_run_id:
        _fail("observer_comparison_store_run_mismatch")
    if snapshot.view is not expected_view:
        _fail("observer_comparison_store_view_mismatch")
    if snapshot.revision != expected_revision:
        _fail("observer_comparison_store_digest_mismatch")
    return snapshot


class _RunLock:
    __slots__ = ("_fd",)

    def __init__(self, run_dir: Path) -> None:
        self._fd: int | None = None
        lock_path = run_dir / ".lock"
        flags = os.O_RDWR | os.O_CREAT
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(lock_path, flags | nofollow, 0o600)
        try:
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


class FilesystemComparisonPublisher:
    """Publish immutable per-view revisions with a per-run quota."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_root(root)
        _mkdir_private(self._root)
        _reject_symlink(self._root, root=self._root)

    def _run_dir(self, run_id: str) -> Path:
        return self._root / COMPARISON_STORE_NAMESPACE / comparison_run_dirname(run_id)

    def _view_dir(self, run_id: str, view: ComparisonView) -> Path:
        return self._run_dir(run_id) / view.value

    def _existing_revisions(self, view_dir: Path) -> int:
        count = 0
        examined = 0
        with os.scandir(view_dir) as entries:
            for entry in entries:
                examined += 1
                if examined > _MAX_SCAN_ENTRIES:
                    _fail("observer_comparison_store_scan_budget")
                name = entry.name
                if name in {".lock", "latest.json"}:
                    continue
                if entry.is_symlink():
                    _fail("observer_comparison_store_symlink")
                if not entry.is_file(follow_symlinks=False):
                    _fail("observer_comparison_store_conflict")
                if (
                    len(name) == 69
                    and name.endswith(".json")
                    and all(ch in "0123456789abcdef" for ch in name[:64])
                ):
                    count += 1
        return count

    def publish(self, publication: ComparisonPublication) -> ComparisonSnapshotRef:
        if type(publication) is not ComparisonPublication:
            _fail("observer_comparison_store_invalid_publication")
        snapshot = publication.snapshot
        run_id = _require_run_id(snapshot.run_id)
        revision = snapshot.revision
        payload = _encode_envelope(snapshot)
        run_dir = self._run_dir(run_id)
        view_dir = self._view_dir(run_id, snapshot.view)
        _mkdir_private(self._root / COMPARISON_STORE_NAMESPACE)
        _mkdir_private(run_dir)
        _mkdir_private(view_dir)
        _reject_symlink(view_dir, root=self._root)

        lock = _RunLock(run_dir)
        try:
            target = view_dir / f"{revision}.json"
            if target.exists() or target.is_symlink():
                _reject_symlink(target, root=self._root)
                if not target.is_file():
                    _fail("observer_comparison_store_conflict")
                _decode_envelope(
                    target.read_bytes(),
                    expected_run_id=run_id,
                    expected_view=snapshot.view,
                    expected_revision=revision,
                )
                self._write_latest(view_dir, revision)
                _LOG.debug(
                    "observer_comparison_publish_retry run_id=%s view=%s revision=%s",
                    run_id,
                    snapshot.view.value,
                    revision,
                )
                return ComparisonSnapshotRef(
                    run_id=run_id,
                    view=snapshot.view,
                    revision=revision,
                    head_boundary=snapshot.head_boundary,
                )

            if self._existing_revisions(view_dir) >= COMPARISON_MAX_REVISIONS:
                _fail("observer_comparison_store_quota")

            temporary = view_dir / f".{revision}.{uuid.uuid4().hex}.tmp"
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
                    _decode_envelope(
                        target.read_bytes(),
                        expected_run_id=run_id,
                        expected_view=snapshot.view,
                        expected_revision=revision,
                    )
                else:
                    _fsync_path(target)
                _fsync_path(view_dir)
            except OSError as exc:
                raise ComparisonArtifactError(
                    "observer_comparison_store_durability"
                ) from exc
            finally:
                temporary.unlink(missing_ok=True)
            self._write_latest(view_dir, revision)
        finally:
            lock.release()
        _LOG.info(
            "observer_comparison_published run_id=%s view=%s revision=%s bytes=%s",
            run_id,
            snapshot.view.value,
            revision,
            len(payload),
        )
        return ComparisonSnapshotRef(
            run_id=run_id,
            view=snapshot.view,
            revision=revision,
            head_boundary=snapshot.head_boundary,
        )

    def _write_latest(self, view_dir: Path, revision: str) -> None:
        payload = json.dumps(
            {
                "schema_version": COMPARISON_LATEST_VERSION,
                "revision": revision,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        temporary = view_dir / f".latest.{uuid.uuid4().hex}.tmp"
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            nofollow = getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(temporary, flags | nofollow, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, view_dir / "latest.json")
            _fsync_path(view_dir)
        except OSError as exc:
            raise ComparisonArtifactError(
                "observer_comparison_store_durability"
            ) from exc
        finally:
            temporary.unlink(missing_ok=True)


class FilesystemComparisonReader:
    """Read immutable projections without repairing or creating storage."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_root(root)

    def _view_dir(self, run_id: str, view: ComparisonView) -> Path:
        return (
            self._root
            / COMPARISON_STORE_NAMESPACE
            / comparison_run_dirname(run_id)
            / view.value
        )

    def _read_revision(
        self, run_id: str, view: ComparisonView, revision: str
    ) -> ComparisonSnapshot:
        target = self._view_dir(run_id, view) / f"{revision}.json"
        if not target.exists():
            _fail("observer_comparison_store_not_found")
        _reject_symlink(target, root=self._root)
        if not target.is_file():
            _fail("observer_comparison_store_conflict")
        try:
            size = target.stat().st_size
        except OSError as exc:
            raise ComparisonArtifactError(
                "observer_comparison_store_unreadable"
            ) from exc
        if size > _MAX_READ_BYTES:
            _fail("observer_comparison_store_oversize")
        try:
            payload = target.read_bytes()
        except OSError as exc:
            raise ComparisonArtifactError(
                "observer_comparison_store_unreadable"
            ) from exc
        return _decode_envelope(
            payload,
            expected_run_id=run_id,
            expected_view=view,
            expected_revision=revision,
        )

    def latest(self, run_id: str, view: ComparisonView) -> ComparisonSnapshot | None:
        run = _require_run_id(run_id)
        if not isinstance(view, ComparisonView):
            _fail("observer_comparison_store_invalid_view")
        pointer = self._view_dir(run, view) / "latest.json"
        if not pointer.exists():
            return None
        _reject_symlink(pointer, root=self._root)
        try:
            root = json.loads(pointer.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ComparisonArtifactError("observer_comparison_store_corrupt") from exc
        if type(root) is not dict or set(root) != _LATEST_KEYS:
            _fail("observer_comparison_store_corrupt")
        if root.get("schema_version") != COMPARISON_LATEST_VERSION:
            _fail("observer_comparison_store_unsupported_schema")
        revision = root.get("revision")
        if type(revision) is not str:
            _fail("observer_comparison_store_corrupt")
        return self._read_revision(run, view, revision)

    def read(
        self, run_id: str, view: ComparisonView, revision: str
    ) -> ComparisonSnapshot:
        run = _require_run_id(run_id)
        if not isinstance(view, ComparisonView):
            _fail("observer_comparison_store_invalid_view")
        if type(revision) is not str or len(revision) != 64:
            _fail("observer_comparison_store_invalid_revision")
        return self._read_revision(run, view, revision)

    def revisions(
        self, run_id: str, view: ComparisonView
    ) -> tuple[ComparisonSnapshotRef, ...]:
        run = _require_run_id(run_id)
        if not isinstance(view, ComparisonView):
            _fail("observer_comparison_store_invalid_view")
        view_dir = self._view_dir(run, view)
        if not view_dir.exists():
            return ()
        refs: list[ComparisonSnapshotRef] = []
        with os.scandir(view_dir) as entries:
            for entry in entries:
                if entry.name in {".lock", "latest.json"}:
                    continue
                if entry.is_symlink():
                    _fail("observer_comparison_store_symlink")
                if not entry.is_file(follow_symlinks=False):
                    continue
                name = entry.name
                if not (
                    len(name) == 69
                    and name.endswith(".json")
                    and all(ch in "0123456789abcdef" for ch in name[:64])
                ):
                    continue
                revision = name[:64]
                snapshot = self._read_revision(run, view, revision)
                refs.append(
                    ComparisonSnapshotRef(
                        run_id=run,
                        view=view,
                        revision=revision,
                        head_boundary=snapshot.head_boundary,
                    )
                )
        return tuple(sorted(refs, key=lambda item: (item.head_boundary, item.revision)))


def create_comparison_publisher(
    root: Path | None,
) -> FilesystemComparisonPublisher | None:
    if root is None:
        return None
    return FilesystemComparisonPublisher(Path(root))


def create_comparison_reader(
    root: Path | None,
) -> FilesystemComparisonReader | None:
    if root is None:
        return None
    return FilesystemComparisonReader(Path(root))
