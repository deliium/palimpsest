"""Immutable local artifacts for V4-65 matched causal intervention studies.

Layout: ``ensemble.json``; ``prefixes/<parent-id>/{objective,prefix}.json``;
``branches/<child-id>/{boundary,objective,completion|failure}.json``; and
``reports/<digest>.json``. One study-root POSIX lock spans mutation.
"""

from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from experiments.causal_intervention_design import (
    CausalInterventionManifest,
    CausalRosterRow,
    decode_causal_manifest,
)
from experiments.causal_intervention_report import (
    CausalAssignmentOutcome,
    CausalEndpointValue,
    decode_terminal_evidence,
)
from experiments.causal_intervention_runner import (
    CausalBranchExecution,
    CausalPrefixExecution,
)
from experiments.causal_intervention_serialization import (
    branch_evidence_digest,
    encode_branch_artifact,
    encode_prefix_artifact,
)
from experiments.statistical_design import canonical_json_bytes
from simulation.causal_interventions import decode_causal_boundary

__all__ = [
    "MAX_ARTIFACT_BYTES",
    "MAX_TOTAL_BYTES",
    "CausalStoreError",
    "CausalStoreIntegrityError",
    "CausalStoreStateError",
    "CausalStudyStore",
]

MAX_ARTIFACT_BYTES: Final[int] = 16 * 1024 * 1024
MAX_TOTAL_BYTES: Final[int] = 256 * 1024 * 1024
_SCRATCH: Final[str] = ".pending-"


class CausalStoreError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class CausalStoreIntegrityError(CausalStoreError):
    pass


class CausalStoreStateError(CausalStoreError):
    pass


@dataclass(frozen=True, slots=True)
class _Paths:
    root: Path
    ensemble: Path
    prefixes: Path
    branches: Path
    reports: Path
    lock: Path


def _paths(root: Path | str) -> _Paths:
    base = Path(root)
    return _Paths(
        root=base,
        ensemble=base / "ensemble.json",
        prefixes=base / "prefixes",
        branches=base / "branches",
        reports=base / "reports",
        lock=base / ".lock",
    )


def _digest(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _safe_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _loads(payload: bytes) -> object:
    return json.loads(payload.decode("utf-8"))


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f"{_SCRATCH}{path.name}")
    if scratch.exists() or scratch.is_symlink():
        raise CausalStoreIntegrityError("partial_publication")
    try:
        with open(scratch, "xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists() or path.is_symlink():
            if (
                path.is_file()
                and not path.is_symlink()
                and path.read_bytes() == payload
            ):
                return
            raise CausalStoreStateError("artifact_exists")
        os.replace(scratch, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if scratch.exists():
            try:
                scratch.unlink()
            except OSError:
                pass


class CausalStudyStore:
    __slots__ = ("_paths",)

    def __init__(self, root: Path | str) -> None:
        self._paths = _paths(root)

    @property
    def root(self) -> Path:
        return self._paths.root

    @contextmanager
    def locked(self, *, initialize: bool = False) -> Iterator[None]:
        if initialize:
            self._paths.root.mkdir(parents=True, exist_ok=True)
        elif not self._paths.root.is_dir() or self._paths.root.is_symlink():
            raise CausalStoreStateError("study_missing")
        fd = os.open(self._paths.lock, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise CausalStoreStateError("study_busy") from exc
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def initialize_unlocked(self, manifest: CausalInterventionManifest) -> None:
        if type(manifest) is not CausalInterventionManifest:
            raise TypeError("manifest must be CausalInterventionManifest")
        for directory in (
            self._paths.prefixes,
            self._paths.branches,
            self._paths.reports,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            self._paths.ensemble,
            canonical_json_bytes(manifest.to_document()),
        )

    def load_manifest_unlocked(self) -> CausalInterventionManifest:
        if not _safe_file(self._paths.ensemble):
            raise CausalStoreStateError("manifest_missing")
        payload = self._paths.ensemble.read_bytes()
        if len(payload) > MAX_ARTIFACT_BYTES:
            raise CausalStoreIntegrityError("manifest_too_large")
        try:
            return decode_causal_manifest(payload)
        except Exception as exc:
            raise CausalStoreIntegrityError("manifest_invalid") from exc

    def _prefix_dir(self, parent_run_id: str) -> Path:
        return self._paths.prefixes / parent_run_id

    def _branch_dir(self, child_run_id: str) -> Path:
        return self._paths.branches / child_run_id

    def write_prefix_unlocked(self, prefix: CausalPrefixExecution) -> None:
        document = encode_prefix_artifact(prefix)
        objective = {
            "seed": document["seed"],
            "parent_run_id": document["parent_run_id"],
            "fork_tick": document["fork_tick"],
            "horizon": document["horizon"],
            "targets": document["targets"],
            "parent_unchanged": document["parent_unchanged"],
            "snapshot": document["snapshot"],
            "bootstrap": document["bootstrap"],
        }
        objective_digest = _digest(objective)
        seal = {
            "schema": "causal-prefix-seal-v1",
            "seed": prefix.seed,
            "parent_run_id": prefix.parent_run_id,
            "fork_tick": prefix.fork_tick,
            "horizon": prefix.horizon,
            "prefix_objective_digest": prefix.prefix_objective_digest,
            "checkpoint_digest": prefix.checkpoint_digest,
            "objective_digest": objective_digest,
        }
        directory = self._prefix_dir(prefix.parent_run_id)
        _atomic_write(
            directory / "objective.json", canonical_json_bytes(objective)
        )
        _atomic_write(directory / "prefix.json", canonical_json_bytes(seal))

    def read_prefix_unlocked(
        self, manifest: CausalInterventionManifest, row: CausalRosterRow
    ) -> CausalPrefixExecution | None:
        directory = self._prefix_dir(row.parent_run_id)
        objective_path = directory / "objective.json"
        seal_path = directory / "prefix.json"
        if not objective_path.exists() or not seal_path.exists():
            return None
        if not _safe_file(objective_path) or not _safe_file(seal_path):
            raise CausalStoreIntegrityError("prefix_artifact_invalid")
        objective_payload = objective_path.read_bytes()
        if len(objective_payload) > MAX_ARTIFACT_BYTES:
            raise CausalStoreIntegrityError("prefix_too_large")
        objective = _loads(objective_payload)
        seal = _loads(seal_path.read_bytes())
        if type(objective) is not dict or type(seal) is not dict:
            raise CausalStoreIntegrityError("prefix_artifact_invalid")
        if _digest(objective) != seal.get("objective_digest"):
            raise CausalStoreIntegrityError("prefix_digest_mismatch")
        branches: list[CausalBranchExecution] = []
        for child in manifest.roster:
            if child.seed != row.seed:
                continue
            branch = self._read_branch_unlocked(child)
            if branch is not None:
                branches.append(branch)
        return CausalPrefixExecution(
            seed=int(objective["seed"]),
            parent_run_id=str(objective["parent_run_id"]),
            fork_tick=int(objective["fork_tick"]),
            horizon=int(objective["horizon"]),
            prefix_objective_digest=str(seal["prefix_objective_digest"]),
            checkpoint_digest=str(seal["checkpoint_digest"]),
            targets={
                str(key): str(value)
                for key, value in objective["targets"].items()
            },
            parent_unchanged=bool(objective["parent_unchanged"]),
            branches=tuple(branches),
            snapshot_bytes=base64.b64decode(str(objective["snapshot"])),
            bootstrap_bytes=base64.b64decode(str(objective["bootstrap"])),
        )

    def _read_branch_unlocked(
        self, row: CausalRosterRow
    ) -> CausalBranchExecution | None:
        directory = self._branch_dir(row.child_run_id)
        objective_path = directory / "objective.json"
        terminal_path = directory / "completion.json"
        failure_path = directory / "failure.json"
        if not objective_path.exists():
            return None
        if not _safe_file(objective_path):
            raise CausalStoreIntegrityError("branch_artifact_invalid")
        objective = _loads(objective_path.read_bytes())
        if type(objective) is not dict:
            raise CausalStoreIntegrityError("branch_artifact_invalid")
        if objective.get("row", {}).get("child_run_id") != row.child_run_id:
            raise CausalStoreIntegrityError("branch_identity_mismatch")
        status = "failed_partial"
        reason_code: str | None = "missing_terminal"
        endpoint_document = None
        if terminal_path.exists() and failure_path.exists():
            raise CausalStoreIntegrityError("dual_terminal_files")
        if terminal_path.exists():
            terminal = _loads(terminal_path.read_bytes())
            if type(terminal) is not dict:
                raise CausalStoreIntegrityError("terminal_invalid")
            status = str(terminal["status"])
            reason_code = (
                None
                if terminal["reason_code"] is None
                else str(terminal["reason_code"])
            )
            endpoint_document = terminal["endpoint"]
        elif failure_path.exists():
            failure = _loads(failure_path.read_bytes())
            if type(failure) is not dict:
                raise CausalStoreIntegrityError("failure_invalid")
            status = str(failure["status"])
            reason_code = (
                None
                if failure["reason_code"] is None
                else str(failure["reason_code"])
            )
        boundary_obj = None
        boundary_path = directory / "boundary.json"
        if boundary_path.exists():
            raw_boundary = _loads(boundary_path.read_bytes())
            if type(raw_boundary) is not dict:
                raise CausalStoreIntegrityError("boundary_invalid")
            boundary_obj = decode_causal_boundary(raw_boundary)
        endpoint = None
        if endpoint_document is not None:
            endpoint = CausalEndpointValue(
                endpoint_id=str(endpoint_document["endpoint_id"]),
                method=str(endpoint_document["method"]),
                value=(
                    None
                    if endpoint_document["value"] is None
                    else float(endpoint_document["value"])
                ),
                coverage=str(endpoint_document["coverage"]),
                reason_code=(
                    None
                    if endpoint_document["reason_code"] is None
                    else str(endpoint_document["reason_code"])
                ),
            )
        terminal_evidence = objective.get("terminal")
        events_value = objective.get("events")
        from simulation.persistence import WorldEvent

        events: list[WorldEvent] = []
        if type(events_value) is list:
            from simulation.journal import decode_persistence
            from simulation.persistence import WorldEvent

            for raw in events_value:
                if type(raw) is not dict or type(raw.get("payload")) is not str:
                    raise CausalStoreIntegrityError("branch_event_invalid")
                payload = base64.b64decode(str(raw["payload"]))
                event = cast(WorldEvent, decode_persistence(payload, WorldEvent))
                events.append(event)
        return CausalBranchExecution(
            row=row,
            status=status,
            reason_code=reason_code,
            boundary=boundary_obj,
            endpoint=endpoint,
            events=tuple(events),
            terminal=(
                None
                if terminal_evidence is None
                else decode_terminal_evidence(
                    cast(Mapping[str, object], terminal_evidence)
                )
            ),
            base_snapshot_bytes=base64.b64decode(
                str(objective.get("base_snapshot", ""))
            ),
        )

    def write_branch_unlocked(self, branch: CausalBranchExecution) -> None:
        document = encode_branch_artifact(branch)
        directory = self._branch_dir(branch.row.child_run_id)
        if branch.boundary is not None:
            _atomic_write(
                directory / "boundary.json",
                canonical_json_bytes(branch.boundary.to_document()),
            )
        objective = {
            "row": document["row"],
            "terminal": document["terminal"],
            "events": document["events"],
            "base_snapshot": document["base_snapshot"],
            "events_digest": document["events_digest"],
        }
        _atomic_write(
            directory / "objective.json", canonical_json_bytes(objective)
        )
        terminal: Mapping[str, object] = {
            "status": branch.status,
            "reason_code": branch.reason_code,
            "endpoint": (
                None if branch.endpoint is None else branch.endpoint.to_document()
            ),
            "evidence_digest": branch_evidence_digest(branch),
        }
        filename = (
            "completion.json"
            if branch.status == "completed"
            else "failure.json"
        )
        _atomic_write(directory / filename, canonical_json_bytes(terminal))

    def write_report_unlocked(self, report: Mapping[str, object]) -> str:
        payload = canonical_json_bytes(report)
        digest = hashlib.sha256(payload).hexdigest()
        _atomic_write(self._paths.reports / f"{digest}.json", payload)
        return digest

    def read_outcomes_unlocked(
        self, manifest: CausalInterventionManifest
    ) -> list[CausalAssignmentOutcome]:
        outcomes: list[CausalAssignmentOutcome] = []
        for row in manifest.roster:
            branch = self._read_branch_unlocked(row)
            if branch is None:
                continue
            outcomes.append(branch.to_outcome())
        return outcomes

    def read_branches_unlocked(
        self, manifest: CausalInterventionManifest
    ) -> dict[str, CausalBranchExecution]:
        branches: dict[str, CausalBranchExecution] = {}
        for row in manifest.roster:
            branch = self._read_branch_unlocked(row)
            if branch is not None:
                branches[row.assignment_id] = branch
        return branches

    def total_bytes_unlocked(self) -> int:
        total = 0
        for path in self._paths.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        return total
