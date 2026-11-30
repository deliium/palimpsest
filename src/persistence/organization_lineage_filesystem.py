"""Atomic hard-link filesystem store for organization-lineage snapshots.

Sibling of the legacy organization store. One immutable publication per run
under ``organization-lineage-v1/<sha256(run_id)>/snapshot.json``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Final, NoReturn

from simulation.organization_lineage_codec import (
    OrganizationLineageCodecError,
    decode_organization_lineage_snapshot,
    encode_organization_lineage_snapshot,
    organization_lineage_snapshot_digest,
)
from simulation.organization_lineage_models import (
    MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES,
    OrganizationLineageSnapshot,
)
from simulation.organization_lineage_ports import (
    OrganizationLineagePublicationError,
    OrganizationLineagePublicationPort,
    OrganizationLineageReadPort,
    OrganizationLineageReadResult,
)

__all__ = [
    "ORGANIZATION_LINEAGE_STORE_NAMESPACE",
    "ORGANIZATION_LINEAGE_STORE_SCHEMA",
    "FilesystemOrganizationLineagePublisher",
    "FilesystemOrganizationLineageReader",
    "create_organization_lineage_publisher",
    "create_organization_lineage_reader",
    "organization_lineage_run_dirname",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.organization_lineage_filesystem"
)

ORGANIZATION_LINEAGE_STORE_SCHEMA: Final[str] = "organization-lineage-store-v1"
ORGANIZATION_LINEAGE_STORE_NAMESPACE: Final[str] = "organization-lineage-v1"
_ENVELOPE_ALLOWANCE: Final[int] = 4 * 1024
_MAX_READ_BYTES: Final[int] = (
    MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES + _ENVELOPE_ALLOWANCE
)
_SNAPSHOT_NAME: Final[str] = "snapshot.json"
_ENVELOPE_KEYS: Final[frozenset[str]] = frozenset(
    {"schema_version", "snapshot_digest", "snapshot"}
)


def _fail(code: str) -> NoReturn:
    raise OrganizationLineagePublicationError(code)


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
        _fail("organization_lineage_publication_invalid")
    return run_id


def organization_lineage_run_dirname(run_id: str) -> str:
    """Return the lowercase path-safe digest directory for one run ID."""

    return hashlib.sha256(_require_run_id(run_id).encode("utf-8")).hexdigest()


def _resolved_trusted_root(root: Path) -> Path:
    resolved = Path(root).resolve(strict=False)
    if resolved.exists() and resolved.is_symlink():
        _fail("organization_lineage_store_symlink")
    return resolved


def _reject_symlink(path: Path, *, root: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            _fail("organization_lineage_store_symlink")
        if current == root or current.parent == current:
            break
        current = current.parent


def _fsync_path(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_parents(path: Path, *, root: Path) -> None:
    current = path
    while True:
        _fsync_path(current)
        if current == root:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent


def _mkdir_private(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _encode_envelope(
    snapshot: OrganizationLineageSnapshot, digest: str
) -> bytes:
    encoded_snapshot = encode_organization_lineage_snapshot(snapshot)
    if hashlib.sha256(encoded_snapshot).hexdigest() != digest:
        _fail("organization_lineage_publication_digest_mismatch")
    envelope = {
        "schema_version": ORGANIZATION_LINEAGE_STORE_SCHEMA,
        "snapshot_digest": digest,
        "snapshot": json.loads(encoded_snapshot.decode("utf-8")),
    }
    return json.dumps(
        envelope, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")


def _decode_envelope(
    payload: bytes, *, expected_run_id: str
) -> OrganizationLineageReadResult:
    if len(payload) > _MAX_READ_BYTES:
        _fail("organization_lineage_store_oversize")
    try:
        root = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OrganizationLineagePublicationError(
            "organization_lineage_store_corrupt"
        ) from exc
    if type(root) is not dict:
        _fail("organization_lineage_store_corrupt")
    if set(root) != _ENVELOPE_KEYS:
        _fail("organization_lineage_store_corrupt")
    if root.get("schema_version") != ORGANIZATION_LINEAGE_STORE_SCHEMA:
        _fail("organization_lineage_store_unsupported_schema")
    digest = root.get("snapshot_digest")
    snapshot_payload = root.get("snapshot")
    if type(digest) is not str or type(snapshot_payload) is not dict:
        _fail("organization_lineage_store_corrupt")
    try:
        snapshot = decode_organization_lineage_snapshot(
            json.dumps(
                snapshot_payload,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        )
    except OrganizationLineageCodecError as exc:
        raise OrganizationLineagePublicationError(exc.reason_code) from exc
    if snapshot.run_id != expected_run_id:
        _fail("organization_lineage_store_run_mismatch")
    actual = organization_lineage_snapshot_digest(snapshot)
    if actual != digest:
        _fail("organization_lineage_publication_digest_mismatch")
    return OrganizationLineageReadResult(
        snapshot=snapshot, snapshot_digest=actual
    )


class FilesystemOrganizationLineagePublisher(OrganizationLineagePublicationPort):
    """Publish one immutable lineage snapshot per run via hard-link no-clobber."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_trusted_root(root)
        _mkdir_private(self._root)
        _reject_symlink(self._root, root=self._root)

    def _run_dir(self, run_id: str) -> Path:
        namespace = self._root / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        return namespace / organization_lineage_run_dirname(run_id)

    def publish(self, snapshot: OrganizationLineageSnapshot) -> str:
        if type(snapshot) is not OrganizationLineageSnapshot:
            _fail("organization_lineage_publication_invalid")
        digest = organization_lineage_snapshot_digest(snapshot)
        payload = _encode_envelope(snapshot, digest)
        if len(payload) > _MAX_READ_BYTES:
            _fail("organization_lineage_store_oversize")

        run_dir = self._run_dir(snapshot.run_id)
        namespace = self._root / ORGANIZATION_LINEAGE_STORE_NAMESPACE
        _mkdir_private(namespace)
        _mkdir_private(run_dir)
        _reject_symlink(run_dir, root=self._root)

        target = run_dir / _SNAPSHOT_NAME
        if target.exists():
            _reject_symlink(target, root=self._root)
            existing = target.read_bytes()
            loaded = _decode_envelope(existing, expected_run_id=snapshot.run_id)
            if loaded.snapshot_digest != digest:
                _fail("organization_lineage_publication_conflict")
            try:
                _fsync_path(target)
                _fsync_parents(run_dir, root=self._root)
            except OSError as exc:
                raise OrganizationLineagePublicationError(
                    "organization_lineage_store_durability"
                ) from exc
            _LOG.debug(
                "organization_lineage_publish_retry run_id=%s bytes=%s",
                snapshot.run_id,
                len(payload),
            )
            return digest

        temporary = run_dir / f".{_SNAPSHOT_NAME}.{uuid.uuid4().hex}.tmp"
        linked = False
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            nofollow = getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(temporary, flags | nofollow, 0o600)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception:
                temporary.unlink(missing_ok=True)
                raise
            try:
                os.link(temporary, target)
                linked = True
            except FileExistsError:
                existing = target.read_bytes()
                loaded = _decode_envelope(
                    existing, expected_run_id=snapshot.run_id
                )
                if loaded.snapshot_digest != digest:
                    _fail("organization_lineage_publication_conflict")
                try:
                    _fsync_path(target)
                    _fsync_parents(run_dir, root=self._root)
                except OSError as exc:
                    raise OrganizationLineagePublicationError(
                        "organization_lineage_store_durability"
                    ) from exc
                return digest
            try:
                _fsync_path(target)
                _fsync_parents(run_dir, root=self._root)
            except OSError as exc:
                # Leave the visible immutable snapshot; retry is safe.
                raise OrganizationLineagePublicationError(
                    "organization_lineage_store_durability"
                ) from exc
        finally:
            temporary.unlink(missing_ok=True)

        _LOG.info(
            "organization_lineage_published run_id=%s bytes=%s linked=%s",
            snapshot.run_id,
            len(payload),
            linked,
        )
        return digest


class FilesystemOrganizationLineageReader(OrganizationLineageReadPort):
    """Read one committed lineage publication without repairing storage."""

    def __init__(self, root: Path) -> None:
        self._root = _resolved_trusted_root(root)
        self._cache: OrderedDict[
            tuple[str, str], OrganizationLineageReadResult
        ] = OrderedDict()
        self._cache_bytes = 0

    def _cached(
        self, run_id: str, digest: str
    ) -> OrganizationLineageReadResult | None:
        hit = self._cache.get((run_id, digest))
        if hit is not None:
            self._cache.move_to_end((run_id, digest))
            _LOG.debug(
                "organization_lineage_cache_hit run_id=%s entries=%s "
                "source_bytes=%s",
                run_id,
                len(self._cache),
                self._cache_bytes,
            )
        return hit

    def _remember(
        self,
        run_id: str,
        digest: str,
        payload_bytes: int,
        result: OrganizationLineageReadResult,
    ) -> None:
        key = (run_id, digest)
        if key in self._cache:
            return
        self._cache[key] = result
        self._cache_bytes += payload_bytes
        while len(self._cache) > 2 or (
            self._cache_bytes > 2 * _MAX_READ_BYTES and len(self._cache) > 1
        ):
            _, evicted = self._cache.popitem(last=False)
            self._cache_bytes -= len(
                encode_organization_lineage_snapshot(evicted.snapshot)
            )
        _LOG.debug(
            "organization_lineage_cache_store run_id=%s entries=%s "
            "source_bytes=%s",
            run_id,
            len(self._cache),
            self._cache_bytes,
        )

    def _run_dir(self, run_id: str) -> Path:
        return (
            self._root
            / ORGANIZATION_LINEAGE_STORE_NAMESPACE
            / organization_lineage_run_dirname(run_id)
        )

    def load(self, run_id: str) -> OrganizationLineageReadResult | None:
        _require_run_id(run_id)
        target = self._run_dir(run_id) / _SNAPSHOT_NAME
        if not target.exists():
            return None
        try:
            _reject_symlink(target, root=self._root)
        except OrganizationLineagePublicationError:
            _fail("organization_lineage_store_symlink")
        try:
            size = target.stat().st_size
        except OSError as exc:
            raise OrganizationLineagePublicationError(
                "organization_lineage_store_unreadable"
            ) from exc
        if size > _MAX_READ_BYTES:
            _fail("organization_lineage_store_oversize")
        try:
            payload = target.read_bytes()
        except OSError as exc:
            raise OrganizationLineagePublicationError(
                "organization_lineage_store_unreadable"
            ) from exc
        digest = hashlib.sha256(payload).hexdigest()
        cached = self._cached(run_id, digest)
        if cached is not None:
            return cached
        result = _decode_envelope(payload, expected_run_id=run_id)
        self._remember(run_id, digest, len(payload), result)
        return result


def create_organization_lineage_publisher(
    root: Path | None,
) -> FilesystemOrganizationLineagePublisher | None:
    if root is None:
        return None
    return FilesystemOrganizationLineagePublisher(Path(root))


def create_organization_lineage_reader(
    root: Path | None,
) -> FilesystemOrganizationLineageReader | None:
    if root is None:
        return None
    return FilesystemOrganizationLineageReader(Path(root))
