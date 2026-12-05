"""Atomic filesystem store for observer culture-and-knowledge publications."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Final

from simulation.observer_culture_knowledge import (
    CultureKnowledgeFamily,
    CultureKnowledgeManifest,
    CultureKnowledgeReadPort,
    CultureKnowledgeScopeRef,
    CultureKnowledgeStoredScope,
    CultureKnowledgeView,
    CultureKnowledgeWritePort,
    decode_culture_projection,
    encode_culture_projection,
)

__all__ = [
    "CULTURE_KNOWLEDGE_STORE_SCHEMA",
    "CultureKnowledgeFilesystemError",
    "CultureKnowledgeFilesystemReader",
    "CultureKnowledgeFilesystemWriter",
    "create_culture_knowledge_reader",
    "create_culture_knowledge_writer",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "persistence.observer_culture_knowledge_filesystem"
)
CULTURE_KNOWLEDGE_STORE_SCHEMA: Final[str] = "observer-culture-store-v1"
_MAX_STATE_BYTES: Final[int] = 1024 * 1024
_MAX_BLOB_BYTES: Final[int] = 8 * 1024 * 1024
_MAX_TOTAL_BYTES: Final[int] = 64 * 1024 * 1024


class CultureKnowledgeFilesystemError(ValueError):
    def __init__(self, code: str = "culture_knowledge_store_invalid") -> None:
        self.code = code
        _LOG.debug("culture_knowledge_store_rejected reason=%s", code)
        super().__init__(code)


def _canonical(payload: object) -> bytes:
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def _digest(value: object) -> str:
    if type(value) is not str or len(value) != 64:
        raise CultureKnowledgeFilesystemError()
    if any(char not in "0123456789abcdef" for char in value):
        raise CultureKnowledgeFilesystemError()
    return value


def _text(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str or not value:
        raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
    return value


def _safe_relative(relative: str) -> Path:
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise CultureKnowledgeFilesystemError("culture_knowledge_path_escape")
    return path


def _root(path: Path) -> Path:
    if not isinstance(path, Path):
        raise CultureKnowledgeFilesystemError()
    resolved = path.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    if resolved.is_symlink() or not resolved.is_dir():
        raise CultureKnowledgeFilesystemError("culture_knowledge_path_escape")
    return resolved


class _Lock:
    def __init__(self, root: Path, *, exclusive: bool) -> None:
        self._path = root / ".lock"
        self._fd = os.open(self._path, os.O_RDONLY | os.O_CREAT, 0o600)
        fcntl.flock(self._fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)

    def __enter__(self) -> None:
        return None

    def __exit__(self, *args: object) -> None:
        fcntl.flock(self._fd, fcntl.LOCK_UN)
        os.close(self._fd)


def _state_path(root: Path) -> Path:
    return root / "state.json"


def _read_state(root: Path) -> dict[str, object] | None:
    path = _state_path(root)
    if not path.exists():
        return None
    if path.is_symlink():
        raise CultureKnowledgeFilesystemError("culture_knowledge_path_escape")
    raw = path.read_bytes()
    if len(raw) > _MAX_STATE_BYTES:
        raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise CultureKnowledgeFilesystemError(
            "culture_knowledge_store_corrupt"
        ) from None
    if type(document) is not dict:
        raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
    return document


def _write_atomic(path: Path, payload: bytes) -> None:
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with open(temporary, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _blob_relative(digest: str) -> str:
    return f"scopes/{digest}.json"


def _state_payload(manifest: CultureKnowledgeManifest) -> dict[str, object]:
    scopes = []
    for projection in manifest.projections:
        raw = encode_culture_projection(projection)
        digest = hashlib.sha256(raw).hexdigest()
        scopes.append(
            {
                "family": projection.family.value,
                "view": projection.view.value,
                "owner_id": projection.owner_id,
                "revision": _revision_from_projection(manifest, projection),
                "digest": digest,
                "blob": _blob_relative(digest),
            }
        )
    return {
        "schema_version": CULTURE_KNOWLEDGE_STORE_SCHEMA,
        "run_id": manifest.run_id,
        "terminal": {
            "boundary": manifest.terminal.boundary,
            "predecessor_commit_hash": manifest.terminal.predecessor_commit_hash,
            "state_revision": manifest.terminal.state_revision,
            "event_count": manifest.terminal.event_count,
        },
        "internal_digest": manifest.internal_digest,
        "scopes": scopes,
    }


def _revision_from_projection(
    manifest: CultureKnowledgeManifest, projection: object
) -> str:
    from simulation.observer_culture_knowledge import culture_scope_revision

    return culture_scope_revision(manifest.run_id, projection)  # type: ignore[arg-type]


class CultureKnowledgeFilesystemWriter(CultureKnowledgeWritePort):
    def __init__(self, root: Path) -> None:
        self._root = _root(root)

    def publish(self, manifest: CultureKnowledgeManifest) -> None:
        if type(manifest) is not CultureKnowledgeManifest:
            raise CultureKnowledgeFilesystemError()
        payload = _state_payload(manifest)
        encoded_state = _canonical(payload)
        if len(encoded_state) > _MAX_STATE_BYTES:
            raise CultureKnowledgeFilesystemError("culture_knowledge_cap")
        (self._root / "scopes").mkdir(exist_ok=True)
        with _Lock(self._root, exclusive=True):
            existing = _read_state(self._root)
            if existing is not None:
                if existing.get("run_id") != manifest.run_id:
                    raise CultureKnowledgeFilesystemError(
                        "culture_knowledge_run_mismatch"
                    )
                existing_terminal = existing.get("terminal", {})
                if type(existing_terminal) is dict:
                    old_boundary = existing_terminal.get("boundary")
                    if type(old_boundary) is int:
                        if old_boundary > manifest.terminal.boundary:
                            raise CultureKnowledgeFilesystemError(
                                "culture_knowledge_older_boundary"
                            )
                        if (
                            old_boundary == manifest.terminal.boundary
                            and existing.get("internal_digest")
                            != manifest.internal_digest
                        ):
                            raise CultureKnowledgeFilesystemError(
                                "culture_knowledge_boundary_conflict"
                            )
                if existing.get("internal_digest") == manifest.internal_digest:
                    _LOG.debug(
                        "culture_knowledge_publish_idempotent run_id=%s boundary=%s",
                        manifest.run_id,
                        manifest.terminal.boundary,
                    )
                    return
            scopes = payload.get("scopes")
            if type(scopes) is not list:
                raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
            existing_total = sum(
                path.stat().st_size
                for path in (self._root / "scopes").iterdir()
                if path.is_file() and not path.is_symlink()
            )
            pending: list[tuple[Path, bytes, str]] = []
            for scope in scopes:
                if type(scope) is not dict:
                    raise CultureKnowledgeFilesystemError(
                        "culture_knowledge_store_corrupt"
                    )
                blob = _safe_relative(_text(scope, "blob"))
                target = self._root / blob
                if target.is_symlink():
                    raise CultureKnowledgeFilesystemError(
                        "culture_knowledge_path_escape"
                    )
            for projection in manifest.projections:
                raw = encode_culture_projection(projection)
                if len(raw) > _MAX_BLOB_BYTES:
                    raise CultureKnowledgeFilesystemError("culture_knowledge_cap")
                digest = hashlib.sha256(raw).hexdigest()
                target = self._root / _safe_relative(_blob_relative(digest))
                if target.exists():
                    if target.is_symlink():
                        raise CultureKnowledgeFilesystemError(
                            "culture_knowledge_path_escape"
                        )
                    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                        raise CultureKnowledgeFilesystemError(
                            "culture_knowledge_store_corrupt"
                        )
                    continue
                pending.append((target, raw, digest))
            projected_total = (
                existing_total
                + len(encoded_state)
                + sum(len(raw) for _, raw, _ in pending)
            )
            if projected_total > _MAX_TOTAL_BYTES:
                raise CultureKnowledgeFilesystemError("culture_knowledge_cap")
            for target, raw, _ in pending:
                _write_atomic(target, raw)
            _write_atomic(_state_path(self._root), encoded_state)
            referenced = {
                _safe_relative(_text(scope, "blob"))
                for scope in scopes
                if type(scope) is dict
            }
            for path in (self._root / "scopes").iterdir():
                if path.name.startswith(".") or path.is_symlink():
                    continue
                if Path("scopes") / path.name not in referenced:
                    path.unlink(missing_ok=True)
        _LOG.info(
            "culture_knowledge_published run_id=%s boundary=%s scopes=%s",
            manifest.run_id,
            manifest.terminal.boundary,
            len(manifest.projections),
        )


class CultureKnowledgeFilesystemReader(CultureKnowledgeReadPort):
    def __init__(self, root: Path) -> None:
        self._root = _root(root)

    def _state(self) -> dict[str, object] | None:
        with _Lock(self._root, exclusive=False):
            return _read_state(self._root)

    def list_scopes(self, run_id: str) -> tuple[CultureKnowledgeScopeRef, ...]:
        state = self._state()
        if state is None or state.get("run_id") != run_id:
            return ()
        terminal = state.get("terminal")
        if type(terminal) is not dict or type(terminal.get("boundary")) is not int:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        scopes = state.get("scopes")
        if type(scopes) is not list:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        refs = []
        for scope in scopes:
            if type(scope) is not dict:
                raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
            try:
                family = CultureKnowledgeFamily(scope["family"])
                view = CultureKnowledgeView(scope["view"])
            except (KeyError, ValueError):
                raise CultureKnowledgeFilesystemError(
                    "culture_knowledge_store_corrupt"
                ) from None
            refs.append(
                CultureKnowledgeScopeRef(
                    run_id=run_id,
                    family=family,
                    view=view,
                    owner_id=scope.get("owner_id"),
                    terminal_boundary=terminal["boundary"],
                    revision=_digest(scope.get("revision")),
                )
            )
        refs.sort(
            key=lambda item: (
                item.family.value,
                item.view.value,
                item.owner_id or "",
            )
        )
        return tuple(refs)

    def read(
        self,
        run_id: str,
        family: CultureKnowledgeFamily,
        view: CultureKnowledgeView,
        owner_id: str | None,
        revision: str,
    ) -> CultureKnowledgeStoredScope | None:
        state = self._state()
        if state is None or state.get("run_id") != run_id:
            return None
        terminal = state.get("terminal")
        if type(terminal) is not dict or type(terminal.get("boundary")) is not int:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        scopes = state.get("scopes")
        if type(scopes) is not list:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        selected = None
        for scope in scopes:
            if type(scope) is not dict:
                raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
            if (
                scope.get("family") == family.value
                and scope.get("view") == view.value
                and scope.get("owner_id") == owner_id
            ):
                selected = scope
                break
        if selected is None:
            return None
        if _digest(selected.get("revision")) != revision:
            raise CultureKnowledgeFilesystemError("culture_knowledge_revision_changed")
        blob = _safe_relative(_text(selected, "blob"))
        path = self._root / blob
        if path.is_symlink() or not path.is_file():
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        raw = path.read_bytes()
        if len(raw) > _MAX_BLOB_BYTES:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        digest = _digest(selected.get("digest"))
        if hashlib.sha256(raw).hexdigest() != digest:
            raise CultureKnowledgeFilesystemError("culture_knowledge_store_corrupt")
        projection = decode_culture_projection(raw)
        if (
            projection.family is not family
            or projection.view is not view
            or projection.owner_id != owner_id
        ):
            raise CultureKnowledgeFilesystemError("culture_knowledge_scope_mismatch")
        ref = CultureKnowledgeScopeRef(
            run_id=run_id,
            family=family,
            view=view,
            owner_id=owner_id,
            terminal_boundary=terminal["boundary"],
            revision=revision,
        )
        return CultureKnowledgeStoredScope(
            ref=ref,
            projection=projection,
            manifest_digest=_digest(state.get("internal_digest")),
        )


def create_culture_knowledge_writer(root: Path) -> CultureKnowledgeFilesystemWriter:
    return CultureKnowledgeFilesystemWriter(root)


def create_culture_knowledge_reader(root: Path) -> CultureKnowledgeFilesystemReader:
    return CultureKnowledgeFilesystemReader(root)
