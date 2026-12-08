"""Local immutable storage for V4-67 benchmark manifests, cells and attempts."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from experiments.open_ended_benchmark_models import (
    OPEN_ENDED_CELL_SCHEMA_ID,
    OPEN_ENDED_MANIFEST_SCHEMA_ID,
    OPEN_ENDED_REPORT_SCHEMA_ID,
    decode_document,
    encode_document,
)

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.open_ended_benchmark_store"
)

_ASSIGNMENT_ID = re.compile(r"^[0-9a-f]{64}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class OpenEndedStoreError(RuntimeError):
    """Base store failure with a stable code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class OpenEndedStoreBusy(OpenEndedStoreError):
    """Another process holds the root lock."""


class OpenEndedStoreIntegrity(OpenEndedStoreError):
    """Retained bytes, identities, or digests disagree."""


class OpenEndedStoreState(OpenEndedStoreError):
    """The requested transition is not legal for the current root."""


@dataclass(frozen=True, slots=True)
class OpenEndedStorePaths:
    root: Path
    manifest: Path
    cells: Path
    attempts: Path
    reports: Path
    lock: Path


def _paths(root: Path | str) -> OpenEndedStorePaths:
    base = Path(root)
    return OpenEndedStorePaths(
        root=base,
        manifest=base / "manifest.json",
        cells=base / "cells",
        attempts=base / "attempts",
        reports=base / "reports",
        lock=base / ".lock",
    )


def _atomic_write(path: Path, payload: bytes) -> None:
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _safe_child(root: Path, relative: str) -> Path:
    if relative.startswith("/") or ".." in Path(relative).parts:
        raise OpenEndedStoreIntegrity("path_escape")
    candidate = root / relative
    resolved = candidate.resolve()
    if root != resolved and root not in resolved.parents:
        raise OpenEndedStoreIntegrity("path_escape")
    if candidate.is_symlink():
        raise OpenEndedStoreIntegrity("path_escape")
    return candidate


class OpenEndedBenchmarkStore:
    """root/manifest.json + cells/<assignment>.json + attempts/<assignment>/."""

    __slots__ = ("_paths",)

    def __init__(self, root: Path | str) -> None:
        path = Path(root)
        if path.is_symlink():
            raise OpenEndedStoreIntegrity("path_escape")
        self._paths = _paths(path)

    @property
    def root(self) -> Path:
        return self._paths.root

    @contextmanager
    def locked(self, *, initialize: bool = False) -> Iterator[None]:
        if initialize:
            self._paths.root.mkdir(parents=True, exist_ok=True)
        elif not self._paths.root.is_dir():
            raise OpenEndedStoreState("root_missing")
        try:
            fd = os.open(self._paths.lock, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as exc:
            raise OpenEndedStoreState("lock_unavailable") from exc
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OpenEndedStoreBusy("benchmark_busy") from exc
            _LOG.debug("open_ended_store_lock_acquired root=%s", self._paths.root)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def initialize(self, manifest: Mapping[str, object]) -> None:
        """Publish the frozen manifest exactly once under the held lock."""
        decoded = decode_document(
            encode_document(manifest, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID),
            schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID,
        )
        if self._paths.manifest.exists() or self._paths.manifest.is_symlink():
            raise OpenEndedStoreState("manifest_exists")
        for directory in (self._paths.cells, self._paths.attempts, self._paths.reports):
            directory.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            self._paths.manifest,
            encode_document(decoded, schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID),
        )
        assignments = decoded.get("assignments")
        _LOG.info(
            "open_ended_manifest_published root=%s assignments=%s",
            self._paths.root,
            len(assignments) if isinstance(assignments, list) else 0,
        )

    def load_manifest(self) -> dict[str, object]:
        if not self._paths.manifest.is_file() or self._paths.manifest.is_symlink():
            raise OpenEndedStoreState("manifest_missing")
        return decode_document(
            self._paths.manifest.read_bytes(),
            schema_id=OPEN_ENDED_MANIFEST_SCHEMA_ID,
        )

    def _cell_path(self, assignment_id: str) -> Path:
        if not _ASSIGNMENT_ID.match(assignment_id):
            raise OpenEndedStoreIntegrity("invalid_assignment_id")
        return _safe_child(self._paths.cells, f"{assignment_id}.json")

    def read_cell(self, assignment_id: str) -> dict[str, object] | None:
        path = self._cell_path(assignment_id)
        if not path.exists():
            return None
        if path.is_symlink():
            raise OpenEndedStoreIntegrity("path_escape")
        return decode_document(path.read_bytes(), schema_id=OPEN_ENDED_CELL_SCHEMA_ID)

    def publish_cell(self, cell: Mapping[str, object]) -> Path:
        """Publish one canonical cell atomically with no overwrite."""
        payload = encode_document(cell, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
        decoded = decode_document(payload, schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
        assignment = decoded.get("assignment")
        if not isinstance(assignment, Mapping):
            raise OpenEndedStoreIntegrity("invalid_cell_assignment")
        assignment_id = assignment.get("assignment_id")
        if not isinstance(assignment_id, str):
            raise OpenEndedStoreIntegrity("invalid_cell_assignment")
        path = self._cell_path(assignment_id)
        if path.exists():
            if path.read_bytes() != payload:
                raise OpenEndedStoreIntegrity("identity_collision")
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, payload)
        _LOG.info(
            "open_ended_cell_published assignment_id=%s status=%s evidence=%s",
            assignment_id[:16],
            decoded.get("execution_status"),
            decoded.get("evidence"),
        )
        return path

    def publish_attempt(
        self, assignment_id: str, ordinal: int, attempt: Mapping[str, object]
    ) -> Path:
        if ordinal < 0:
            raise OpenEndedStoreIntegrity("invalid_attempt_ordinal")
        directory = _safe_child(self._paths.attempts, assignment_id)
        directory.mkdir(parents=True, exist_ok=True)
        path = _safe_child(directory, f"{ordinal:04d}.json")
        payload = json.dumps(
            dict(attempt),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if path.exists():
            if path.read_bytes() != payload:
                raise OpenEndedStoreIntegrity("attempt_collision")
            return path
        _atomic_write(path, payload)
        return path

    def attempts_for(self, assignment_id: str) -> tuple[dict[str, object], ...]:
        directory = _safe_child(self._paths.attempts, assignment_id)
        if not directory.is_dir():
            return ()
        attempts: list[dict[str, object]] = []
        for path in sorted(directory.glob("*.json")):
            if path.is_symlink():
                raise OpenEndedStoreIntegrity("path_escape")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise OpenEndedStoreIntegrity("invalid_attempt")
            attempts.append(data)
        return tuple(attempts)

    def list_cells(self) -> tuple[dict[str, object], ...]:
        if not self._paths.cells.is_dir():
            return ()
        cells: list[dict[str, object]] = []
        for path in sorted(self._paths.cells.glob("*.json")):
            if path.is_symlink():
                raise OpenEndedStoreIntegrity("path_escape")
            cells.append(
                decode_document(path.read_bytes(), schema_id=OPEN_ENDED_CELL_SCHEMA_ID)
            )
        return tuple(cells)

    def inspect(self) -> dict[str, object]:
        manifest = self.load_manifest()
        cells = self.list_cells()
        statuses: dict[str, int] = {}
        evidence: dict[str, int] = {}
        for cell in cells:
            status = str(cell.get("execution_status"))
            statuses[status] = statuses.get(status, 0) + 1
            level = str(cell.get("evidence"))
            evidence[level] = evidence.get(level, 0) + 1
        assignments = manifest.get("assignments")
        total = len(assignments) if isinstance(assignments, list) else 0
        return {
            "root": str(self._paths.root),
            "assignments": total,
            "cells": len(cells),
            "execution_status": dict(sorted(statuses.items())),
            "evidence": dict(sorted(evidence.items())),
        }

    def verify(self, *, require_complete: bool = False) -> dict[str, object]:
        """Reread and refold every retained cell against the frozen manifest."""
        manifest = self.load_manifest()
        assignments = manifest.get("assignments")
        if not isinstance(assignments, list):
            raise OpenEndedStoreIntegrity("invalid_manifest_assignments")
        retained: dict[str, dict[str, object]] = {}
        for cell in self.list_cells():
            assignment = cell.get("assignment")
            if not isinstance(assignment, Mapping):
                raise OpenEndedStoreIntegrity("invalid_cell_assignment")
            assignment_id = assignment.get("assignment_id")
            if not isinstance(assignment_id, str):
                raise OpenEndedStoreIntegrity("invalid_cell_assignment")
            if assignment_id in retained:
                raise OpenEndedStoreIntegrity("duplicate_cell")
            retained[assignment_id] = cell
        missing: list[str] = []
        incomplete: list[str] = []
        for row in assignments:
            if not isinstance(row, Mapping):
                raise OpenEndedStoreIntegrity("invalid_manifest_assignment")
            assignment_id = row.get("assignment_id")
            if not isinstance(assignment_id, str):
                raise OpenEndedStoreIntegrity("invalid_manifest_assignment")
            retained_cell = retained.get(assignment_id)
            if retained_cell is None:
                missing.append(assignment_id)
                continue
            if retained_cell.get("execution_status") != "completed":
                incomplete.append(assignment_id)
            elif retained_cell.get("evidence") != "complete":
                incomplete.append(assignment_id)
        if require_complete and (missing or incomplete):
            raise OpenEndedStoreIntegrity("incomplete_selection")
        return {
            "manifest": manifest,
            "cells": retained,
            "missing": tuple(sorted(missing)),
            "incomplete": tuple(sorted(incomplete)),
            "complete": not missing and not incomplete,
        }

    def publish_report(self, report: Mapping[str, object]) -> Path:
        payload = encode_document(report, schema_id=OPEN_ENDED_REPORT_SCHEMA_ID)
        digest = str(report.get("artifact_hash"))
        if not _SHA256.match(digest):
            raise OpenEndedStoreIntegrity("invalid_report_hash")
        path = _safe_child(self._paths.reports, f"compare-{digest}.json")
        if path.exists():
            if path.read_bytes() != payload:
                raise OpenEndedStoreIntegrity("report_collision")
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, payload)
        return path


__all__ = [
    "OpenEndedBenchmarkStore",
    "OpenEndedStoreBusy",
    "OpenEndedStoreError",
    "OpenEndedStoreIntegrity",
    "OpenEndedStorePaths",
    "OpenEndedStoreState",
]
