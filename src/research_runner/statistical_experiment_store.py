"""Local immutable manifests, cells, and reports for statistical studies.

The store is framework-free and uses one non-blocking POSIX ``flock`` for each
public root operation. A single ``.lock`` descriptor is held through
verification and publication; locks are never unlinked or reset.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from experiments.statistical_design import (
    FrozenStudy,
    PreparedStudy,
    RosterRow,
    canonical_json_bytes,
    load_frozen_study,
)
from experiments.statistical_execution import StatisticalRunOutcome
from experiments.statistical_ledger import (
    StatisticalCell,
    StatisticalCellState,
    StatisticalLedgerSnapshot,
    build_ledger_snapshot,
    cell_body_digest,
    decode_statistical_cell,
    validate_statistical_cell,
)

__all__ = [
    "MAX_CELL_BYTES",
    "MAX_REPORT_BYTES",
    "StatisticalStudyStore",
    "StudyBusyError",
    "StudyError",
    "StudyIntegrityError",
    "StudyStateError",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.statistical_experiment_store"
)

MAX_CELL_BYTES: Final[int] = 16 * 1024
MAX_REPORT_BYTES: Final[int] = 2 * 1024 * 1024
_SCRATCH_PREFIX: Final[str] = ".pending-"
_REPORT_SCRATCH: Final[re.Pattern[str]] = re.compile(
    r"^\.pending-[0-9a-f]{64}\.json$"
)


def _cell_scratch_name(run_id: str) -> str:
    return f"{_SCRATCH_PREFIX}{run_id}.json"


def _is_allowed_cell_scratch(name: str, expected_run_ids: set[str]) -> bool:
    if not name.endswith(".json"):
        return False
    run_id = name[len(_SCRATCH_PREFIX) : -len(".json")]
    return run_id in expected_run_ids and name == _cell_scratch_name(run_id)


class StudyError(RuntimeError):
    """Base filesystem/study failure with a closed safe code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class StudyBusyError(StudyError):
    """Another process currently holds the study lock."""


class StudyIntegrityError(StudyError):
    """Retained bytes, digests, or roster identity disagree."""


class StudyStateError(StudyError):
    """Requested transition is not legal for the current state."""


@dataclass(frozen=True, slots=True)
class StudyPaths:
    root: Path
    manifest: Path
    cells: Path
    reports: Path
    lock: Path


def _paths(root: Path | str) -> StudyPaths:
    base = Path(root)
    return StudyPaths(
        root=base,
        manifest=base / "manifest.json",
        cells=base / "cells",
        reports=base / "reports",
        lock=base / ".lock",
    )


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _loads(payload: bytes) -> object:
    return json.loads(
        payload.decode("utf-8"), object_pairs_hook=_reject_duplicate_pairs
    )


def _is_safe_regular_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


class StatisticalStudyStore:
    """root/manifest.json + cells/<run-id>.json + reports/<digest>.json."""

    __slots__ = ("_paths",)

    def __init__(self, root: Path | str) -> None:
        self._paths = _paths(root)

    @property
    def root(self) -> Path:
        return self._paths.root

    @contextmanager
    def locked(self, *, initialize: bool = False) -> Iterator[None]:
        """Acquire one non-blocking POSIX lock for a root operation."""

        if initialize:
            self._paths.root.mkdir(parents=True, exist_ok=True)
        elif not self._paths.root.is_dir():
            raise StudyStateError("study_missing")
        try:
            fd = os.open(self._paths.lock, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as exc:
            raise StudyStateError("lock_unavailable") from exc
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise StudyBusyError("study_busy") from exc
            _LOG.debug("statistical_study_lock_acquired root=%s", self._paths.root)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
                _LOG.debug(
                    "statistical_study_lock_released root=%s", self._paths.root
                )

    def initialize_unlocked(self, prepared: PreparedStudy) -> None:
        """Publish the frozen manifest exactly once under the held lock."""

        if type(prepared) is not PreparedStudy:
            raise TypeError("prepared must be PreparedStudy")
        if self._paths.manifest.exists() or self._paths.manifest.is_symlink():
            raise StudyStateError("study_exists")
        expected_run_ids = {row.run_id for row in prepared.manifest.roster}
        for directory in (self._paths.cells, self._paths.reports):
            if not directory.is_dir():
                continue
            for entry in directory.iterdir():
                if entry.name.startswith(_SCRATCH_PREFIX):
                    allowed = (
                        _is_allowed_cell_scratch(entry.name, expected_run_ids)
                        if directory == self._paths.cells
                        else _REPORT_SCRATCH.fullmatch(entry.name) is not None
                    )
                    if not allowed or entry.is_symlink() or not entry.is_file():
                        raise StudyIntegrityError("partial_publication")
                    continue
                raise StudyIntegrityError("partial_publication")
        self._paths.cells.mkdir(parents=True, exist_ok=True)
        self._paths.reports.mkdir(parents=True, exist_ok=True)
        self._publish_no_clobber(
            self._paths.manifest,
            canonical_json_bytes(prepared.manifest.to_document()),
        )
        _LOG.info(
            "statistical_study_initialized study_digest_prefix=%s rosters=%s",
            prepared.manifest.study_digest[:12],
            len(prepared.manifest.roster),
        )

    def load_manifest_unlocked(self) -> FrozenStudy:
        if not _is_safe_regular_file(self._paths.manifest):
            raise StudyStateError("manifest_missing")
        try:
            manifest = load_frozen_study(self._paths.manifest)
        except Exception as exc:
            raise StudyIntegrityError("manifest_invalid") from exc
        _LOG.debug(
            "statistical_study_manifest_loaded study_digest_prefix=%s",
            manifest.study_digest[:12],
        )
        return manifest

    def _cell_path(self, run_id: str) -> Path:
        return self._paths.cells / f"{run_id}.json"

    def read_cells_unlocked(
        self, manifest: FrozenStudy
    ) -> dict[str, StatisticalCell]:
        """Read exactly the roster's cells; extra published files fail closed."""

        expected = {row.run_id for row in manifest.roster}
        cells: dict[str, StatisticalCell] = {}
        if self._paths.cells.exists():
            if not self._paths.cells.is_dir() or self._paths.cells.is_symlink():
                raise StudyIntegrityError("cells_directory_invalid")
            entries = sorted(
                self._paths.cells.iterdir(), key=lambda item: item.name
            )
            for entry in entries:
                if entry.name.startswith(_SCRATCH_PREFIX):
                    if not _is_allowed_cell_scratch(entry.name, expected):
                        raise StudyIntegrityError("unexpected_cell_artifact")
                    if entry.is_symlink() or not entry.is_file():
                        raise StudyIntegrityError("unexpected_cell_artifact")
                    continue
                if entry.is_symlink() or not entry.is_file():
                    raise StudyIntegrityError("unexpected_cell_artifact")
                if not entry.name.endswith(".json"):
                    raise StudyIntegrityError("unexpected_cell_artifact")
                run_id = entry.name[: -len(".json")]
                if run_id not in expected:
                    raise StudyIntegrityError("unexpected_cell_file")
                try:
                    payload = entry.read_bytes()
                except OSError as exc:
                    raise StudyIntegrityError("cell_unreadable") from exc
                if len(payload) > MAX_CELL_BYTES:
                    raise StudyIntegrityError("cell_too_large")
                try:
                    document = _loads(payload)
                    cells[run_id] = decode_statistical_cell(document, manifest)
                except Exception as exc:
                    raise StudyIntegrityError("cell_invalid") from exc
        return cells

    def ledger_unlocked(
        self, manifest: FrozenStudy
    ) -> tuple[StatisticalLedgerSnapshot, dict[str, StatisticalCell]]:
        cells = self.read_cells_unlocked(manifest)
        try:
            snapshot = build_ledger_snapshot(manifest, cells)
        except Exception as exc:
            raise StudyIntegrityError("ledger_invalid") from exc
        return snapshot, cells

    def write_running_unlocked(
        self, row: RosterRow, attempt_count: int
    ) -> StatisticalCell:
        if row.exclusion is not None:
            raise StudyStateError("protocol_exclusion_not_dispatchable")
        if type(attempt_count) is not int or attempt_count < 1:
            raise ValueError("attempt_count must be positive")
        existing = self._read_optional_cell_unlocked(row)
        if existing is not None and existing.state is not StatisticalCellState.RUNNING:
            raise StudyStateError("terminal_row_immutable")
        cell = self._build_cell(
            row=row,
            attempt_count=attempt_count,
            state=StatisticalCellState.RUNNING,
        )
        self._publish_replace(self._cell_path(row.run_id), cell.to_document())
        _LOG.info(
            "statistical_cell_running run_id=%s attempt=%s",
            row.run_id,
            attempt_count,
        )
        return cell

    def write_terminal_unlocked(
        self, row: RosterRow, outcome: StatisticalRunOutcome, *, attempt_count: int
    ) -> StatisticalCell:
        if row.exclusion is not None:
            raise StudyStateError("protocol_exclusion_not_dispatchable")
        if type(attempt_count) is not int or attempt_count < 1:
            raise ValueError("attempt_count must be positive")
        manifest = self.load_manifest_unlocked()
        if outcome.run_id != row.run_id:
            raise StudyIntegrityError("outcome_run_id_mismatch")
        if outcome.config_fingerprint != row.config_fingerprint:
            raise StudyIntegrityError("outcome_config_fingerprint_mismatch")
        if outcome.endpoint_id != manifest.descriptor.endpoint.endpoint_id:
            raise StudyIntegrityError("outcome_endpoint_mismatch")
        existing = self._read_optional_cell_unlocked(row)
        if existing is not None and existing.state is not StatisticalCellState.RUNNING:
            raise StudyStateError("terminal_row_immutable")
        state = (
            StatisticalCellState.INCLUDED
            if outcome.exclusion_code is None
            else StatisticalCellState.EXCLUDED
        )
        cell = self._build_cell(
            row=row,
            manifest=manifest,
            attempt_count=attempt_count,
            state=state,
            stop_code=outcome.stop_code,
            ticks_committed=outcome.ticks_committed,
            initial_projection_hash=outcome.initial_projection_hash,
            scalar=outcome.scalar,
            coverage_count=outcome.coverage_count,
            exclusion_code=outcome.exclusion_code,
        )
        self._publish_replace(self._cell_path(row.run_id), cell.to_document())
        _LOG.info(
            "statistical_cell_terminal run_id=%s state=%s attempt=%s",
            row.run_id,
            state.value,
            attempt_count,
        )
        return cell

    def _read_optional_cell_unlocked(self, row: RosterRow) -> StatisticalCell | None:
        path = self._cell_path(row.run_id)
        if not path.exists():
            return None
        if not _is_safe_regular_file(path):
            raise StudyIntegrityError("cell_not_regular_file")
        payload = path.read_bytes()
        if len(payload) > MAX_CELL_BYTES:
            raise StudyIntegrityError("cell_too_large")
        try:
            manifest = self.load_manifest_unlocked()
            cell = decode_statistical_cell(_loads(payload), manifest)
        except Exception as exc:
            raise StudyIntegrityError("cell_invalid") from exc
        return cell

    def _build_cell(
        self,
        *,
        row: RosterRow,
        attempt_count: int,
        state: StatisticalCellState,
        stop_code: str | None = None,
        ticks_committed: int | None = None,
        initial_projection_hash: str | None = None,
        scalar: int | float | None = None,
        coverage_count: int = 0,
        exclusion_code: str | None = None,
        manifest: FrozenStudy | None = None,
    ) -> StatisticalCell:
        if manifest is None:
            manifest = self.load_manifest_unlocked()
        endpoint_revision = manifest.descriptor.endpoint.revision
        body = {
            "attempt_count": attempt_count,
            "state": state.value,
            "stop_code": stop_code,
            "ticks_committed": ticks_committed,
            "initial_projection_hash": initial_projection_hash,
            "scalar": scalar,
            "coverage_count": coverage_count,
            "exclusion_code": exclusion_code,
        }
        digest = cell_body_digest(
            study_digest=manifest.study_digest,
            run_id=row.run_id,
            config_fingerprint=row.config_fingerprint,
            endpoint_revision=endpoint_revision,
            body=body,
        )
        cell = StatisticalCell(
            schema="statistical-study-cell-v1",
            study_digest=manifest.study_digest,
            run_id=row.run_id,
            config_fingerprint=row.config_fingerprint,
            endpoint_revision=endpoint_revision,
            body_digest=digest,
            attempt_count=attempt_count,
            state=state,
            stop_code=stop_code,
            ticks_committed=ticks_committed,
            initial_projection_hash=initial_projection_hash,
            scalar=scalar,
            coverage_count=coverage_count,
            exclusion_code=exclusion_code,
        )
        validate_statistical_cell(cell, manifest)
        return cell

    def report_path(self, ledger_digest: str) -> Path:
        return self._paths.reports / f"{ledger_digest}.json"

    def publish_report_unlocked(
        self, snapshot: StatisticalLedgerSnapshot, payload: bytes
    ) -> Path:
        if type(snapshot) is not StatisticalLedgerSnapshot:
            raise TypeError("snapshot must be StatisticalLedgerSnapshot")
        if len(payload) > MAX_REPORT_BYTES:
            raise StudyIntegrityError("report_too_large")
        path = self.report_path(snapshot.ledger_digest)
        if path.exists() or path.is_symlink():
            if not _is_safe_regular_file(path):
                raise StudyIntegrityError("report_not_regular_file")
            existing = path.read_bytes()
            if existing != payload:
                raise StudyIntegrityError("report_conflict")
            return path
        self._paths.reports.mkdir(parents=True, exist_ok=True)
        self._publish_no_clobber(path, payload)
        _LOG.info(
            "statistical_report_published ledger_digest_prefix=%s",
            snapshot.ledger_digest[:12],
        )
        return path

    def read_report_unlocked(
        self, snapshot: StatisticalLedgerSnapshot
    ) -> bytes | None:
        path = self.report_path(snapshot.ledger_digest)
        if not path.exists():
            return None
        if not _is_safe_regular_file(path):
            raise StudyIntegrityError("report_not_regular_file")
        payload = path.read_bytes()
        if len(payload) > MAX_REPORT_BYTES:
            raise StudyIntegrityError("report_too_large")
        return payload

    def _scratch_path(self, path: Path) -> Path:
        return path.parent / f"{_SCRATCH_PREFIX}{path.name}"

    def _clear_stale_scratch(self, scratch: Path) -> None:
        if not scratch.exists() and not scratch.is_symlink():
            return
        if scratch.is_symlink() or not scratch.is_file():
            raise StudyIntegrityError("scratch_artifact_invalid")
        try:
            scratch.unlink()
        except OSError as exc:
            raise StudyIntegrityError("scratch_cleanup_failed") from exc

    def _publish_no_clobber(self, path: Path, payload: bytes) -> None:
        if path.exists() or path.is_symlink():
            raise StudyStateError("target_exists")
        self._publish(path, payload)

    def _publish_replace(self, path: Path, document: object) -> None:
        self._publish(path, canonical_json_bytes(document))

    def _publish(self, path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = self._scratch_path(path)
        self._clear_stale_scratch(scratch)
        try:
            fd = os.open(
                scratch,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
        except OSError as exc:
            raise StudyStateError("scratch_create_failed") from exc
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(scratch, path)
        except OSError as exc:
            raise StudyStateError("publication_failed") from exc
        finally:
            if scratch.exists() and not scratch.is_symlink():
                try:
                    scratch.unlink()
                except OSError:
                    pass
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
        except OSError as exc:
            raise StudyStateError("directory_sync_failed") from exc
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        _LOG.debug("statistical_artifact_published path=%s", path.name)
