"""Immutable filesystem store for redacted research-audit records.

Layout::

    <root>/research-audit-store-v1/generation.json
    <root>/research-audit-store-v1/records/<aa>/<sha256>.json
    <root>/research-audit-store-v1/receipts/<unit>/<page>-<sha256>.json
    <root>/research-audit-store-v1/runs/<run>/<revision>.json
    <root>/research-audit-store-v1/experiments/<exp>/<revision>.json

Records and index revisions are immutable and no-clobber. One generation pointer
is replaced atomically after both index views are staged. Readers never create,
repair, or rewrite storage and never crawl directories for discovery.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, NoReturn

from simulation.research_audit import (
    MAX_RESEARCH_AUDIT_RECORD_BYTES,
    ResearchAuditDisposition,
    ResearchAuditError,
    ResearchAuditPublisher,
    ResearchAuditReader,
    ResearchAuditReport,
    ResearchAuditStart,
    ResearchAuditSummary,
    canonical_research_audit_json,
    decode_research_audit_disposition,
    decode_research_audit_report,
    decode_research_audit_start,
    decode_research_audit_summary,
    encode_research_audit_disposition,
    encode_research_audit_report,
    encode_research_audit_start,
    encode_research_audit_summary,
    research_audit_disposition_digest,
    research_audit_report_digest,
    research_audit_start_digest,
    research_audit_summary_for,
)

__all__ = [
    "FILESYSTEM_RESEARCH_AUDIT_STORE",
    "MAX_RESEARCH_AUDIT_INDEX_PAGE",
    "MAX_RESEARCH_AUDIT_RECEIPT_PAGE_BYTES",
    "FilesystemResearchAuditPublisher",
    "FilesystemResearchAuditReader",
    "FilesystemResearchAuditStore",
    "create_research_audit_publisher",
    "create_research_audit_reader",
    "create_research_audit_store",
    "research_audit_unit_dirname",
]

_LOG: Final[logging.Logger] = logging.getLogger("persistence.research_audit_filesystem")

FILESYSTEM_RESEARCH_AUDIT_STORE: Final[str] = "research-audit-store-v1"
MAX_RESEARCH_AUDIT_INDEX_PAGE: Final[int] = 50
MAX_RESEARCH_AUDIT_RECEIPT_PAGE_BYTES: Final[int] = 4 * 1024 * 1024
_MAX_INDEX_ROWS: Final[int] = 4_096
_GENERATION_SCHEMA: Final[str] = "research-audit-generation-v1"
_INDEX_SCHEMA: Final[str] = "research-audit-index-v1"
_MAX_READ_BYTES: Final[int] = MAX_RESEARCH_AUDIT_RECORD_BYTES
_MAX_RECEIPT_BYTES: Final[int] = MAX_RESEARCH_AUDIT_RECEIPT_PAGE_BYTES


class ResearchAuditStoreError(ResearchAuditError):
    """Fail-closed audit store or publication error."""


def _fail(code: str) -> NoReturn:
    raise ResearchAuditStoreError(code)


def _require_id(name: str, value: object) -> str:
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
        _fail(f"research_audit_store_invalid_{name}")
    return value


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _digest_text(value: object) -> str:
    if (
        type(value) is not str
        or len(value) != 64
        or any(char not in "0123456789abcdef" for char in value)
    ):
        _fail("research_audit_store_invalid_digest")
    return value


def research_audit_unit_dirname(unit_key: Sequence[str]) -> str:
    """Return the path-safe unit directory name for a qualified unit key."""

    if len(unit_key) != 4 or any(
        type(item) is not str or not item for item in unit_key
    ):
        _fail("research_audit_store_invalid_unit")
    return _hash_text("\x1f".join(unit_key))


def _resolved_root(root: Path) -> Path:
    resolved = Path(root).resolve(strict=False)
    if resolved.exists() and resolved.is_symlink():
        _fail("research_audit_store_symlink")
    return resolved


def _reject_symlink(path: Path, *, root: Path) -> None:
    current = path
    while True:
        if current.is_symlink():
            _fail("research_audit_store_symlink")
        if current == root or current.parent == current:
            break
        current = current.parent


def _mkdir_private(path: Path) -> None:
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
    _mkdir_private(path.parent)
    _reject_symlink(path.parent, root=root)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file():
            _fail("research_audit_store_conflict")
        existing = path.read_bytes()
        if existing != payload:
            _fail("research_audit_store_conflict")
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
                _fail("research_audit_store_conflict")
            if path.read_bytes() != payload:
                _fail("research_audit_store_conflict")
        _fsync_dir(path.parent)
    finally:
        if scratch.exists():
            scratch.unlink()


def _atomic_replace(path: Path, payload: bytes, *, root: Path) -> None:
    _mkdir_private(path.parent)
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


class _RootLock:
    __slots__ = ("_fd",)

    def __init__(self, lock_path: Path) -> None:
        self._fd: int | None = None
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


def _load_json(payload: bytes, *, maximum: int) -> Mapping[str, Any]:
    if len(payload) > maximum:
        _fail("research_audit_store_oversize")
    try:
        value = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ResearchAuditStoreError("research_audit_store_corrupt") from exc
    if type(value) is not dict:
        _fail("research_audit_store_corrupt")
    return value


def _canonical_bytes(payload: Mapping[str, Any]) -> bytes:
    return canonical_research_audit_json(payload).encode("utf-8")


def _summary_payload(summary: ResearchAuditSummary) -> dict[str, Any]:
    encoded = encode_research_audit_summary(summary)
    root = _load_json(encoded, maximum=_MAX_READ_BYTES)
    row = root.get("summary")
    if type(row) is not dict:
        _fail("research_audit_store_corrupt")
    return row


def _decode_summary_row(row: object) -> ResearchAuditSummary:
    if type(row) is not dict:
        _fail("research_audit_store_corrupt")
    return decode_research_audit_summary(_canonical_bytes({"summary": row}))


def _decode_any_record(
    payload: bytes,
) -> ResearchAuditStart | ResearchAuditDisposition | ResearchAuditReport:
    root = _load_json(payload, maximum=_MAX_READ_BYTES)
    if set(root) != {"record"} or type(root["record"]) is not dict:
        _fail("research_audit_store_corrupt")
    schema = root["record"].get("schema_version")
    if schema == "research-audit-start-v1":
        return decode_research_audit_start(payload)
    if schema == "research-audit-disposition-v1":
        return decode_research_audit_disposition(payload)
    if schema == "research-audit-report-v1":
        return decode_research_audit_report(payload)
    _fail("research_audit_store_unsupported_schema")


def _index_document(
    *, index_kind: str, index_id: str, rows: Sequence[ResearchAuditSummary]
) -> tuple[str, bytes]:
    payload: dict[str, Any] = {
        "schema_version": _INDEX_SCHEMA,
        "index_kind": index_kind,
        "index_id": index_id,
        "rows": [_summary_payload(row) for row in rows],
    }
    revision = hashlib.sha256(_canonical_bytes(payload)).hexdigest()
    payload["revision"] = revision
    return revision, _canonical_bytes(payload)


def _decode_index(
    payload: bytes,
    *,
    expected_kind: str,
    expected_id: str,
    expected_revision: str | None = None,
) -> tuple[str, tuple[ResearchAuditSummary, ...]]:
    root = _load_json(payload, maximum=_MAX_READ_BYTES)
    expected_keys = frozenset(
        {"schema_version", "index_kind", "index_id", "rows", "revision"}
    )
    if set(root) != expected_keys:
        _fail("research_audit_store_corrupt")
    if root.get("schema_version") != _INDEX_SCHEMA:
        _fail("research_audit_store_unsupported_schema")
    if root.get("index_kind") != expected_kind or root.get("index_id") != expected_id:
        _fail("research_audit_store_index_mismatch")
    revision = root.get("revision")
    if type(revision) is not str:
        _fail("research_audit_store_corrupt")
    unhashed = {key: value for key, value in root.items() if key != "revision"}
    if hashlib.sha256(_canonical_bytes(unhashed)).hexdigest() != revision:
        _fail("research_audit_store_digest_mismatch")
    if expected_revision is not None and revision != expected_revision:
        _fail("research_audit_store_digest_mismatch")
    rows = root.get("rows")
    if type(rows) is not list or len(rows) > _MAX_INDEX_ROWS:
        _fail("research_audit_store_limit_exceeded")
    decoded = tuple(_decode_summary_row(row) for row in rows)
    keys = [row.unit_key for row in decoded]
    if keys != sorted(set(keys)):
        _fail("research_audit_store_corrupt")
    return revision, decoded


def _generation_document(
    *,
    run_ids: Mapping[str, str],
    experiment_ids: Mapping[str, str],
    run_indexes: Mapping[str, str],
    experiment_indexes: Mapping[str, str],
    unit_records: Mapping[str, Mapping[str, Any]],
) -> tuple[str, bytes]:
    payload: dict[str, Any] = {
        "schema_version": _GENERATION_SCHEMA,
        "run_ids": dict(sorted(run_ids.items())),
        "experiment_ids": dict(sorted(experiment_ids.items())),
        "run_indexes": dict(sorted(run_indexes.items())),
        "experiment_indexes": dict(sorted(experiment_indexes.items())),
        "unit_records": {
            key: dict(sorted(value.items()))
            for key, value in sorted(unit_records.items())
        },
    }
    revision = hashlib.sha256(_canonical_bytes(payload)).hexdigest()
    payload["revision"] = revision
    return revision, _canonical_bytes(payload)


def _decode_generation(payload: bytes) -> Mapping[str, Any]:
    root = _load_json(payload, maximum=_MAX_READ_BYTES)
    expected = frozenset(
        {
            "schema_version",
            "run_ids",
            "experiment_ids",
            "run_indexes",
            "experiment_indexes",
            "unit_records",
            "revision",
        }
    )
    if set(root) != expected:
        _fail("research_audit_store_corrupt")
    if root.get("schema_version") != _GENERATION_SCHEMA:
        _fail("research_audit_store_unsupported_schema")
    revision = root.get("revision")
    if type(revision) is not str:
        _fail("research_audit_store_corrupt")
    unhashed = {key: value for key, value in root.items() if key != "revision"}
    if hashlib.sha256(_canonical_bytes(unhashed)).hexdigest() != revision:
        _fail("research_audit_store_digest_mismatch")
    for name in (
        "run_ids",
        "experiment_ids",
        "run_indexes",
        "experiment_indexes",
        "unit_records",
    ):
        if type(root.get(name)) is not dict:
            _fail("research_audit_store_corrupt")
    return root


class FilesystemResearchAuditStore(ResearchAuditPublisher, ResearchAuditReader):
    """Atomic immutable store implementing both audit ports."""

    def __init__(self, root: Path | str) -> None:
        self._root = _resolved_root(Path(root))
        self._namespace = self._root / FILESYSTEM_RESEARCH_AUDIT_STORE
        _mkdir_private(self._namespace)
        _reject_symlink(self._namespace, root=self._root)

    @property
    def root(self) -> Path:
        return self._root

    def _generation_path(self) -> Path:
        return self._namespace / "generation.json"

    def _record_path(self, digest: str) -> Path:
        return self._namespace / "records" / digest[:2] / f"{digest}.json"

    def _receipt_path(self, unit_hash: str, page: int, digest: str) -> Path:
        return self._namespace / "receipts" / unit_hash / f"{page:06d}-{digest}.json"

    def _artifact_path(self, digest: str) -> Path:
        return self._namespace / "artifacts" / digest[:2] / f"{digest}.json"

    def _index_path(self, kind: str, id_hash: str, revision: str) -> Path:
        return self._namespace / kind / id_hash / f"{revision}.json"

    def _empty_generation(self) -> dict[str, Any]:
        return {
            "schema_version": _GENERATION_SCHEMA,
            "run_ids": {},
            "experiment_ids": {},
            "run_indexes": {},
            "experiment_indexes": {},
            "unit_records": {},
            "revision": "",
        }

    def _read_generation(self) -> dict[str, Any]:
        path = self._generation_path()
        if not path.exists():
            return self._empty_generation()
        if path.is_symlink() or not path.is_file():
            _fail("research_audit_store_conflict")
        return dict(_decode_generation(path.read_bytes()))

    def _write_record(self, payload: bytes, digest: str) -> None:
        _write_no_clobber(self._record_path(digest), payload, root=self._root)

    def _read_record(self, digest: str) -> bytes:
        path = self._record_path(digest)
        if path.is_symlink() or not path.is_file():
            _fail("research_audit_store_missing")
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != digest:
            _fail("research_audit_store_digest_mismatch")
        return payload

    def _unit_records(
        self, generation: Mapping[str, Any], unit_hash: str
    ) -> Mapping[str, Any]:
        value = generation["unit_records"].get(unit_hash)
        if value is None:
            return {}
        if type(value) is not dict:
            _fail("research_audit_store_corrupt")
        return value

    def _read_index(
        self, kind: str, id_hash: str, revision: str, *, expected_id: str
    ) -> tuple[ResearchAuditSummary, ...]:
        path = self._index_path(kind, id_hash, revision)
        if path.is_symlink() or not path.is_file():
            _fail("research_audit_store_missing")
        _, rows = _decode_index(
            path.read_bytes(),
            expected_kind=kind,
            expected_id=expected_id,
            expected_revision=revision,
        )
        return rows

    def _merge_rows(
        self, existing: Sequence[ResearchAuditSummary], summary: ResearchAuditSummary
    ) -> tuple[ResearchAuditSummary, ...]:
        rows = {row.unit_key: row for row in existing}
        rows[summary.unit_key] = summary
        return tuple(rows[key] for key in sorted(rows))

    def _publish(
        self,
        *,
        record: ResearchAuditStart | ResearchAuditDisposition | ResearchAuditReport,
        payload: bytes,
        digest: str,
        kind: str,
    ) -> str:
        self._write_record(payload, digest)
        lock = _RootLock(self._namespace / ".lock")
        try:
            generation = self._read_generation()
            unit_key = record.unit_key
            unit_hash = research_audit_unit_dirname(unit_key)
            run_hash = _hash_text(record.run_id)
            experiment_hash = _hash_text(record.experiment_id)
            records = dict(self._unit_records(generation, unit_hash))
            dispositions = [str(item) for item in records.get("dispositions", [])]
            start_digest = records.get("start")
            report_digest = records.get("report")

            if kind == "start":
                if type(start_digest) is str and start_digest != digest:
                    _fail("research_audit_store_start_conflict")
                start_digest = digest
            elif kind == "disposition":
                if not isinstance(record, ResearchAuditDisposition):
                    _fail("research_audit_store_invalid_record")
                if type(start_digest) is not str:
                    _fail("research_audit_store_start_missing")
                ordinal = record.native_attempt_ordinal
                for existing_digest in dispositions:
                    existing = decode_research_audit_disposition(
                        self._read_record(existing_digest)
                    )
                    if existing.native_attempt_ordinal == ordinal:
                        if existing_digest != digest:
                            _fail("research_audit_store_attempt_conflict")
                        break
                else:
                    dispositions.append(digest)
            else:
                if type(start_digest) is not str:
                    _fail("research_audit_store_start_missing")
                if type(report_digest) is str and report_digest != digest:
                    _fail("research_audit_store_report_conflict")
                report_digest = digest

            start = decode_research_audit_start(self._read_record(start_digest))
            if start.unit_key != unit_key:
                _fail("research_audit_store_unit_mismatch")
            decoded_dispositions = tuple(
                sorted(
                    (
                        decode_research_audit_disposition(self._read_record(item))
                        for item in dispositions
                    ),
                    key=lambda row: row.native_attempt_ordinal,
                )
            )
            report = (
                None
                if type(report_digest) is not str
                else decode_research_audit_report(self._read_record(report_digest))
            )
            try:
                summary = research_audit_summary_for(
                    start, decoded_dispositions, report
                )
            except ResearchAuditError as exc:
                _fail(exc.reason_code)

            run_rows = (
                self._read_index(
                    "runs",
                    run_hash,
                    generation["run_indexes"].get(run_hash, ""),
                    expected_id=record.run_id,
                )
                if run_hash in generation["run_indexes"]
                else ()
            )
            exp_rows = (
                self._read_index(
                    "experiments",
                    experiment_hash,
                    generation["experiment_indexes"].get(experiment_hash, ""),
                    expected_id=record.experiment_id,
                )
                if experiment_hash in generation["experiment_indexes"]
                else ()
            )

            run_revision, run_bytes = _index_document(
                index_kind="runs",
                index_id=record.run_id,
                rows=self._merge_rows(run_rows, summary),
            )
            exp_revision, exp_bytes = _index_document(
                index_kind="experiments",
                index_id=record.experiment_id,
                rows=self._merge_rows(exp_rows, summary),
            )
            _write_no_clobber(
                self._index_path("runs", run_hash, run_revision),
                run_bytes,
                root=self._root,
            )
            _write_no_clobber(
                self._index_path("experiments", experiment_hash, exp_revision),
                exp_bytes,
                root=self._root,
            )

            records["start"] = start_digest
            records["dispositions"] = sorted(dispositions)
            records["report"] = report_digest
            generation["unit_records"][unit_hash] = records
            generation["run_ids"][run_hash] = record.run_id
            generation["experiment_ids"][experiment_hash] = record.experiment_id
            generation["run_indexes"][run_hash] = run_revision
            generation["experiment_indexes"][experiment_hash] = exp_revision
            _, generation_bytes = _generation_document(
                run_ids=generation["run_ids"],
                experiment_ids=generation["experiment_ids"],
                run_indexes=generation["run_indexes"],
                experiment_indexes=generation["experiment_indexes"],
                unit_records=generation["unit_records"],
            )
            _atomic_replace(self._generation_path(), generation_bytes, root=self._root)
        finally:
            lock.release()
        _LOG.debug(
            "research_audit_published kind=%s run_id=%s experiment_id=%s unit=%s",
            kind,
            record.run_id,
            record.experiment_id,
            unit_hash,
        )
        return digest

    def publish_start(self, start: ResearchAuditStart) -> str:
        if type(start) is not ResearchAuditStart:
            _fail("research_audit_store_invalid_start")
        return self._publish(
            record=start,
            payload=encode_research_audit_start(start),
            digest=research_audit_start_digest(start),
            kind="start",
        )

    def publish_disposition(self, disposition: ResearchAuditDisposition) -> str:
        if type(disposition) is not ResearchAuditDisposition:
            _fail("research_audit_store_invalid_disposition")
        return self._publish(
            record=disposition,
            payload=encode_research_audit_disposition(disposition),
            digest=research_audit_disposition_digest(disposition),
            kind="disposition",
        )

    def publish_report(self, report: ResearchAuditReport) -> str:
        if type(report) is not ResearchAuditReport:
            _fail("research_audit_store_invalid_report")
        return self._publish(
            record=report,
            payload=encode_research_audit_report(report),
            digest=research_audit_report_digest(report),
            kind="report",
        )

    def publish_receipt_page(
        self,
        *,
        run_id: str,
        unit_key: Sequence[str],
        page_index: int,
        payload: bytes,
    ) -> str:
        run_id = _require_id("run_id", run_id)
        if (
            isinstance(page_index, bool)
            or type(page_index) is not int
            or page_index < 0
        ):
            _fail("research_audit_store_invalid_page")
        if type(payload) not in {bytes, bytearray}:
            _fail("research_audit_store_invalid_page")
        raw = bytes(payload)
        if not raw or len(raw) > _MAX_RECEIPT_BYTES:
            _fail("research_audit_store_oversize")
        digest = hashlib.sha256(raw).hexdigest()
        generation = self._read_generation()
        unit_hash = research_audit_unit_dirname(unit_key)
        if unit_hash not in generation["unit_records"]:
            _fail("research_audit_store_start_missing")
        run_hash = _hash_text(run_id)
        if generation["run_ids"].get(run_hash) != run_id:
            _fail("research_audit_store_run_mismatch")
        _write_no_clobber(
            self._receipt_path(unit_hash, page_index, digest),
            raw,
            root=self._root,
        )
        _LOG.debug(
            "research_audit_receipt_page_published run_id=%s page=%s bytes=%s",
            run_id,
            page_index,
            len(raw),
        )
        return digest

    def publish_native_artifact(
        self,
        *,
        digest: str,
        payload: bytes,
        maximum: int = _MAX_RECEIPT_BYTES,
    ) -> str:
        """Store one restricted native artifact by content digest."""

        digest = _digest_text(digest)
        if type(payload) not in {bytes, bytearray}:
            _fail("research_audit_store_invalid_artifact")
        raw = bytes(payload)
        if not raw or len(raw) > maximum:
            _fail("research_audit_store_oversize")
        if hashlib.sha256(raw).hexdigest() != digest:
            _fail("research_audit_store_digest_mismatch")
        _write_no_clobber(self._artifact_path(digest), raw, root=self._root)
        _LOG.debug(
            "research_audit_native_artifact_published digest_prefix=%s bytes=%s",
            digest[:12],
            len(raw),
        )
        return digest

    def read_native_artifact(
        self, digest: str, *, maximum: int = _MAX_RECEIPT_BYTES
    ) -> bytes:
        """Read one verified restricted native artifact by digest."""

        digest = _digest_text(digest)
        path = self._artifact_path(digest)
        if path.is_symlink() or not path.is_file():
            _fail("research_audit_store_missing")
        payload = path.read_bytes()
        if len(payload) > maximum:
            _fail("research_audit_store_oversize")
        if hashlib.sha256(payload).hexdigest() != digest:
            _fail("research_audit_store_digest_mismatch")
        return payload

    def _current_index_revision(
        self, generation: Mapping[str, Any], kind: str, id_hash: str
    ) -> str | None:
        indexes = generation[f"{kind[:-1]}_indexes"]
        value = indexes.get(id_hash)
        return value if type(value) is str else None

    def list_for_run(
        self, run_id: str, *, revision: str | None = None
    ) -> tuple[ResearchAuditSummary, ...]:
        run_id = _require_id("run_id", run_id)
        generation = self._read_generation()
        run_hash = _hash_text(run_id)
        if generation["run_ids"].get(run_hash) != run_id:
            return ()
        current = self._current_index_revision(generation, "runs", run_hash)
        selected = revision or current
        if selected is None:
            return ()
        return self._read_index("runs", run_hash, selected, expected_id=run_id)[
            :MAX_RESEARCH_AUDIT_INDEX_PAGE
        ]

    def read_for_run(
        self,
        run_id: str,
        unit_key: tuple[str, str, str, str],
        *,
        revision: str | None = None,
    ) -> ResearchAuditSummary | None:
        run_id = _require_id("run_id", run_id)
        generation = self._read_generation()
        run_hash = _hash_text(run_id)
        if generation["run_ids"].get(run_hash) != run_id:
            return None
        current = self._current_index_revision(generation, "runs", run_hash)
        selected = revision or current
        if selected is None:
            return None
        rows = self._read_index("runs", run_hash, selected, expected_id=run_id)
        for row in rows:
            if row.unit_key == unit_key:
                return row
        return None

    def list_experiments(self) -> tuple[str, ...]:
        generation = self._read_generation()
        values = {
            value
            for value in generation["experiment_ids"].values()
            if type(value) is str
        }
        return tuple(sorted(values))[:MAX_RESEARCH_AUDIT_INDEX_PAGE]

    def read_experiment(
        self, experiment_id: str, *, revision: str | None = None
    ) -> tuple[ResearchAuditSummary, ...]:
        experiment_id = _require_id("experiment_id", experiment_id)
        generation = self._read_generation()
        experiment_hash = _hash_text(experiment_id)
        if generation["experiment_ids"].get(experiment_hash) != experiment_id:
            return ()
        current = self._current_index_revision(
            generation, "experiments", experiment_hash
        )
        selected = revision or current
        if selected is None:
            return ()
        return self._read_index(
            "experiments",
            experiment_hash,
            selected,
            expected_id=experiment_id,
        )[:MAX_RESEARCH_AUDIT_INDEX_PAGE]

    def read_start(
        self, run_id: str, unit_key: tuple[str, str, str, str]
    ) -> ResearchAuditStart | None:
        summary = self.read_for_run(run_id, unit_key)
        if summary is None:
            return None
        record = decode_research_audit_start(self._read_record(summary.start_digest))
        if record.run_id != run_id or record.unit_key != unit_key:
            _fail("research_audit_store_unit_mismatch")
        return record

    def read_dispositions(
        self, run_id: str, unit_key: tuple[str, str, str, str]
    ) -> tuple[ResearchAuditDisposition, ...]:
        generation = self._read_generation()
        unit_hash = research_audit_unit_dirname(unit_key)
        records = self._unit_records(generation, unit_hash)
        digests = records.get("dispositions", [])
        if type(digests) is not list:
            _fail("research_audit_store_corrupt")
        return tuple(
            decode_research_audit_disposition(self._read_record(digest))
            for digest in digests
        )

    def read_report(
        self, run_id: str, unit_key: tuple[str, str, str, str]
    ) -> ResearchAuditReport | None:
        generation = self._read_generation()
        unit_hash = research_audit_unit_dirname(unit_key)
        records = self._unit_records(generation, unit_hash)
        digest = records.get("report")
        if type(digest) is not str:
            return None
        report = decode_research_audit_report(self._read_record(digest))
        if report.run_id != run_id or report.unit_key != unit_key:
            _fail("research_audit_store_unit_mismatch")
        return report

    def rebuild_index(self) -> str:
        """Rebuild generation and index views from verified immutable records."""

        lock = _RootLock(self._namespace / ".lock")
        try:
            units: dict[str, dict[str, Any]] = {}
            records_root = self._namespace / "records"
            if records_root.exists():
                for shard in sorted(
                    os.scandir(records_root), key=lambda entry: entry.name
                ):
                    if shard.is_symlink() or not shard.is_dir(follow_symlinks=False):
                        _fail("research_audit_store_conflict")
                    for entry in sorted(
                        os.scandir(shard.path), key=lambda item: item.name
                    ):
                        if entry.is_symlink() or not entry.is_file(
                            follow_symlinks=False
                        ):
                            _fail("research_audit_store_conflict")
                        name = entry.name
                        if (
                            len(name) != 69
                            or not name.endswith(".json")
                            or any(ch not in "0123456789abcdef" for ch in name[:64])
                        ):
                            _fail("research_audit_store_conflict")
                        digest = name[:64]
                        payload = Path(entry.path).read_bytes()
                        if hashlib.sha256(payload).hexdigest() != digest:
                            _fail("research_audit_store_digest_mismatch")
                        record = _decode_any_record(payload)
                        unit_hash = research_audit_unit_dirname(record.unit_key)
                        group = units.setdefault(
                            unit_hash,
                            {"start": None, "dispositions": {}, "report": None},
                        )
                        if type(record) is ResearchAuditStart:
                            if group["start"] is not None:
                                _fail("research_audit_store_start_conflict")
                            group["start"] = record
                        elif type(record) is ResearchAuditDisposition:
                            ordinal = record.native_attempt_ordinal
                            existing = group["dispositions"].get(ordinal)
                            if existing is not None and existing != record:
                                _fail("research_audit_store_attempt_conflict")
                            group["dispositions"][ordinal] = record
                        else:
                            if group["report"] is not None:
                                _fail("research_audit_store_report_conflict")
                            group["report"] = record

            summaries_by_run: dict[str, list[ResearchAuditSummary]] = {}
            summaries_by_experiment: dict[str, list[ResearchAuditSummary]] = {}
            unit_records: dict[str, dict[str, Any]] = {}
            run_ids: dict[str, str] = {}
            experiment_ids: dict[str, str] = {}
            for unit_hash, group in sorted(units.items()):
                start = group["start"]
                if type(start) is not ResearchAuditStart:
                    _fail("research_audit_store_start_missing")
                dispositions = tuple(
                    group["dispositions"][ordinal]
                    for ordinal in sorted(group["dispositions"])
                )
                report = group["report"]
                summary = research_audit_summary_for(start, dispositions, report)
                summaries_by_run.setdefault(start.run_id, []).append(summary)
                summaries_by_experiment.setdefault(start.experiment_id, []).append(
                    summary
                )
                unit_records[unit_hash] = {
                    "start": research_audit_start_digest(start),
                    "dispositions": sorted(
                        research_audit_disposition_digest(row) for row in dispositions
                    ),
                    "report": (
                        None if report is None else research_audit_report_digest(report)
                    ),
                }
                run_ids[_hash_text(start.run_id)] = start.run_id
                experiment_ids[_hash_text(start.experiment_id)] = start.experiment_id

            run_indexes: dict[str, str] = {}
            experiment_indexes: dict[str, str] = {}
            for run_id, rows in sorted(summaries_by_run.items()):
                revision, payload = _index_document(
                    index_kind="runs",
                    index_id=run_id,
                    rows=tuple(sorted(rows, key=lambda row: row.unit_key)),
                )
                run_hash = _hash_text(run_id)
                _write_no_clobber(
                    self._index_path("runs", run_hash, revision),
                    payload,
                    root=self._root,
                )
                run_indexes[run_hash] = revision
            for experiment_id, rows in sorted(summaries_by_experiment.items()):
                revision, payload = _index_document(
                    index_kind="experiments",
                    index_id=experiment_id,
                    rows=tuple(sorted(rows, key=lambda row: row.unit_key)),
                )
                experiment_hash = _hash_text(experiment_id)
                _write_no_clobber(
                    self._index_path("experiments", experiment_hash, revision),
                    payload,
                    root=self._root,
                )
                experiment_indexes[experiment_hash] = revision

            revision, payload = _generation_document(
                run_ids=run_ids,
                experiment_ids=experiment_ids,
                run_indexes=run_indexes,
                experiment_indexes=experiment_indexes,
                unit_records=unit_records,
            )
            _atomic_replace(self._generation_path(), payload, root=self._root)
        finally:
            lock.release()
        _LOG.warning(
            "research_audit_index_rebuilt revision=%s units=%s",
            revision,
            len(unit_records),
        )
        return revision


FilesystemResearchAuditPublisher = FilesystemResearchAuditStore
FilesystemResearchAuditReader = FilesystemResearchAuditStore


def create_research_audit_store(
    root: Path | str,
) -> FilesystemResearchAuditStore:
    return FilesystemResearchAuditStore(root)


def create_research_audit_publisher(
    root: Path | str,
) -> FilesystemResearchAuditPublisher:
    return FilesystemResearchAuditPublisher(root)


def create_research_audit_reader(
    root: Path | str,
) -> FilesystemResearchAuditReader:
    return FilesystemResearchAuditReader(root)
