"""Immutable filesystem store for detached research-report views."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Final, NoReturn

from simulation.research_report_views import (
    MAX_RESEARCH_REPORT_VIEW_BYTES,
    ResearchReportFamily,
    ResearchReportView,
    ResearchReportViewError,
    decode_research_report_view,
    encode_research_report_view,
)

__all__ = [
    "RESEARCH_REPORT_STORE_NAMESPACE",
    "FilesystemResearchReportPublisher",
    "FilesystemResearchReportReader",
    "create_research_report_publisher",
    "create_research_report_reader",
    "research_report_run_dirname",
]

RESEARCH_REPORT_STORE_NAMESPACE: Final[str] = "research-report-view-v1"
_LATEST_SCHEMA: Final[str] = "research-report-latest-v1"
_MAX_READ_BYTES: Final[int] = MAX_RESEARCH_REPORT_VIEW_BYTES + 8192

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.research_report_filesystem"
)


class ResearchReportStoreError(ResearchReportViewError):
    """Fail-closed report store error."""


def _fail(code: str) -> NoReturn:
    raise ResearchReportStoreError(code)


def _run_id(value: object) -> str:
    if (
        type(value) is not str
        or not value
        or len(value) > 128
        or value != value.strip()
        or "/" in value
        or "\\" in value
        or ".." in value
        or "\x00" in value
    ):
        _fail("research_report_store_invalid_run")
    return value


def research_report_run_dirname(run_id: str) -> str:
    return hashlib.sha256(_run_id(run_id).encode("utf-8")).hexdigest()


def _resolved_root(root: Path | str) -> Path:
    resolved = Path(root).resolve(strict=False)
    if resolved.exists() and resolved.is_symlink():
        _fail("research_report_store_symlink")
    return resolved


def _reject_symlink(path: Path, *, root: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            _fail("research_report_store_symlink")
        if current == root or current.parent == current:
            break
        current = current.parent


def _mkdir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_no_clobber(path: Path, payload: bytes, *, root: Path) -> None:
    _mkdir(path.parent)
    _reject_symlink(path.parent, root=root)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            _fail("research_report_store_conflict")
        if path.read_bytes() != payload:
            _fail("research_report_store_conflict")
        return
    scratch = path.parent / f".tmp-{uuid.uuid4().hex}"
    fd = os.open(scratch, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(scratch, path)
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                _fail("research_report_store_conflict")
            if path.read_bytes() != payload:
                _fail("research_report_store_conflict")
        _fsync_dir(path.parent)
    finally:
        if scratch.exists():
            scratch.unlink()


def _atomic_replace(path: Path, payload: bytes, *, root: Path) -> None:
    _mkdir(path.parent)
    _reject_symlink(path.parent, root=root)
    scratch = path.parent / f".tmp-{uuid.uuid4().hex}"
    fd = os.open(scratch, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(scratch, path)
        _fsync_dir(path.parent)
    finally:
        if scratch.exists():
            scratch.unlink()


class _Lock:
    def __init__(self, path: Path) -> None:
        self._fd: int | None = None
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | nofollow, 0o600)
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


class FilesystemResearchReportPublisher:
    """Publish immutable report revisions with a latest pointer per family."""

    def __init__(self, root: Path | str) -> None:
        self._root = _resolved_root(root)
        _mkdir(self._root)
        _reject_symlink(self._root, root=self._root)

    def _family_dir(self, run_id: str, family: ResearchReportFamily) -> Path:
        return (
            self._root
            / RESEARCH_REPORT_STORE_NAMESPACE
            / research_report_run_dirname(run_id)
            / family.value
        )

    def publish(self, view: ResearchReportView) -> str:
        if type(view) is not ResearchReportView:
            _fail("research_report_store_invalid_view")
        payload = encode_research_report_view(view)
        family_dir = self._family_dir(view.run_id, view.family)
        _mkdir(family_dir)
        _reject_symlink(family_dir, root=self._root)
        lock = _Lock(family_dir / ".lock")
        try:
            target = family_dir / f"{view.revision}.json"
            _write_no_clobber(target, payload, root=self._root)
            pointer = {
                "schema_version": _LATEST_SCHEMA,
                "revision": view.revision,
            }
            _atomic_replace(
                family_dir / "latest.json",
                json.dumps(
                    pointer,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("utf-8"),
                root=self._root,
            )
        finally:
            lock.release()
        _LOG.debug(
            "research_report_published run_id=%s family=%s revision_prefix=%s",
            view.run_id,
            view.family.value,
            view.revision[:12],
        )
        return view.revision


class FilesystemResearchReportReader:
    """Read one exact report revision or the current family pointer."""

    def __init__(self, root: Path | str) -> None:
        self._root = _resolved_root(root)
        _mkdir(self._root)
        _reject_symlink(self._root, root=self._root)

    def _family_dir(self, run_id: str, family: ResearchReportFamily) -> Path:
        return (
            self._root
            / RESEARCH_REPORT_STORE_NAMESPACE
            / research_report_run_dirname(run_id)
            / family.value
        )

    def latest_revision(self, run_id: str, family: ResearchReportFamily) -> str | None:
        family_dir = self._family_dir(run_id, family)
        path = family_dir / "latest.json"
        if path.is_symlink() or not path.is_file():
            return None
        try:
            payload = json.loads(path.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ResearchReportStoreError("research_report_store_corrupt") from exc
        if type(payload) is not dict or payload.get("schema_version") != _LATEST_SCHEMA:
            _fail("research_report_store_corrupt")
        revision = payload.get("revision")
        if type(revision) is not str:
            _fail("research_report_store_corrupt")
        return revision

    def read(
        self,
        run_id: str,
        family: ResearchReportFamily,
        *,
        revision: str | None = None,
    ) -> ResearchReportView | None:
        run_id = _run_id(run_id)
        selected = revision or self.latest_revision(run_id, family)
        if selected is None:
            return None
        family_dir = self._family_dir(run_id, family)
        path = family_dir / f"{selected}.json"
        if path.is_symlink() or not path.is_file():
            _fail("research_report_store_missing")
        raw = path.read_bytes()
        if len(raw) > _MAX_READ_BYTES:
            _fail("research_report_store_oversize")
        view = decode_research_report_view(raw)
        if (
            view.run_id != run_id
            or view.family is not family
            or view.revision != selected
        ):
            _fail("research_report_store_identity_mismatch")
        return view


def create_research_report_publisher(
    root: Path | str,
) -> FilesystemResearchReportPublisher:
    return FilesystemResearchReportPublisher(root)


def create_research_report_reader(
    root: Path | str,
) -> FilesystemResearchReportReader:
    return FilesystemResearchReportReader(root)
