"""Detached study-cell, disposition, and verified-ledger contracts.

These contracts are shared by the filesystem store and the pure report builder.
They contain no runner, filesystem, or CLI dependency.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

from experiments.statistical_design import (
    FrozenStudy,
    RosterRow,
    canonical_json_bytes,
)

__all__ = [
    "CELL_SCHEMA",
    "FATAL_STOP_CODES",
    "LEDGER_SCHEMA",
    "LedgerState",
    "StatisticalCell",
    "StatisticalCellState",
    "StatisticalLedgerEntry",
    "StatisticalLedgerSnapshot",
    "build_ledger_snapshot",
    "cell_body_digest",
    "ledger_digest",
    "validate_statistical_cell",
]

CELL_SCHEMA: Final[str] = "statistical-study-cell-v1"
LEDGER_SCHEMA: Final[str] = "statistical-ledger-snapshot-v1"

FATAL_STOP_CODES: Final[frozenset[str]] = frozenset(
    {
        "authority_failure",
        "cognition_failure",
        "finalization_recovery_required",
        "experiment_criterion_failure",
        "historical_artifact_failure",
    }
)

_EXCLUSION_CODES: Final[frozenset[str]] = frozenset(
    {
        "runner_non_success",
        "incomplete_horizon",
        "missing_endpoint_evidence",
        "invalid_endpoint_evidence",
    }
)
_COUNT_ENDPOINTS: Final[frozenset[str]] = frozenset(
    {"resolved_trial_count", "completed_exchange_count"}
)


class StatisticalCellState(StrEnum):
    """Persisted disposition states; pending and interrupted are derived."""

    RUNNING = "running"
    INCLUDED = "included"
    EXCLUDED = "excluded"


class LedgerState(StrEnum):
    """Effective disposition reported for one roster row."""

    PENDING = "pending"
    INTERRUPTED = "interrupted"
    INCLUDED = "included"
    EXCLUDED = "excluded"
    PROTOCOL_EXCLUDED = "protocol_excluded"


def _sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def cell_body_digest(
    *,
    study_digest: str,
    run_id: str,
    config_fingerprint: str,
    endpoint_revision: str,
    body: object,
) -> str:
    """Bind one disposition body to its manifest, run key, config, endpoint."""

    return _sha256_hex(
        canonical_json_bytes(
            {
                "study_digest": study_digest,
                "run_id": run_id,
                "config_fingerprint": config_fingerprint,
                "endpoint_revision": endpoint_revision,
                "body": body,
            }
        )
    )


@dataclass(frozen=True, slots=True)
class StatisticalCell:
    """One persisted assignment disposition with an integrity envelope."""

    schema: str
    study_digest: str
    run_id: str
    config_fingerprint: str
    endpoint_revision: str
    body_digest: str
    attempt_count: int
    state: StatisticalCellState
    stop_code: str | None = None
    ticks_committed: int | None = None
    initial_projection_hash: str | None = None
    scalar: int | float | None = None
    coverage_count: int = 0
    exclusion_code: str | None = None

    def __post_init__(self) -> None:
        if self.schema != CELL_SCHEMA:
            raise ValueError("unsupported statistical cell schema")
        if type(self.state) is not StatisticalCellState:
            raise TypeError("state must be StatisticalCellState")
        if type(self.attempt_count) is not int or self.attempt_count < 1:
            raise ValueError("attempt_count must be positive")
        if self.exclusion_code is not None and (
            self.exclusion_code not in _EXCLUSION_CODES
        ):
            raise ValueError("unsupported exclusion_code")
        if self.scalar is not None:
            if isinstance(self.scalar, bool) or not isinstance(
                self.scalar, (int, float)
            ):
                raise TypeError("scalar must be int or float")
            if isinstance(self.scalar, float) and not math.isfinite(self.scalar):
                raise ValueError("scalar must be finite")
        if (
            isinstance(self.coverage_count, bool)
            or type(self.coverage_count) is not int
            or self.coverage_count < 0
        ):
            raise ValueError("coverage_count must be a non-negative int")

    def body_document(self) -> dict[str, object]:
        return {
            "attempt_count": self.attempt_count,
            "state": self.state.value,
            "stop_code": self.stop_code,
            "ticks_committed": self.ticks_committed,
            "initial_projection_hash": self.initial_projection_hash,
            "scalar": self.scalar,
            "coverage_count": self.coverage_count,
            "exclusion_code": self.exclusion_code,
        }

    def to_document(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "study_digest": self.study_digest,
            "run_id": self.run_id,
            "config_fingerprint": self.config_fingerprint,
            "endpoint_revision": self.endpoint_revision,
            "body": self.body_document(),
            "body_digest": self.body_digest,
        }


def _recompute_body_digest(cell: StatisticalCell) -> str:
    return cell_body_digest(
        study_digest=cell.study_digest,
        run_id=cell.run_id,
        config_fingerprint=cell.config_fingerprint,
        endpoint_revision=cell.endpoint_revision,
        body=cell.body_document(),
    )


def _require_sha256(value: object, path: str) -> str:
    if type(value) is not str or len(value) != 64:
        raise ValueError(f"{path} must be sha256 hex")
    return value


def _validate_scalar_type(endpoint_id: str, scalar: object) -> None:
    if endpoint_id in _COUNT_ENDPOINTS:
        if isinstance(scalar, bool) or type(scalar) is not int or scalar < 0:
            raise ValueError("count endpoint scalar must be a non-negative int")
        return
    if isinstance(scalar, bool) or type(scalar) not in {int, float}:
        raise ValueError("ratio endpoint scalar must be numeric")
    value = float(cast(float | int, scalar))
    if not math.isfinite(value) or value < 0.0:
        raise ValueError("ratio endpoint scalar must be finite and non-negative")


def validate_statistical_cell(
    cell: StatisticalCell, manifest: FrozenStudy
) -> RosterRow:
    """Validate state-specific fields and bind the cell to one roster row."""

    if type(cell) is not StatisticalCell:
        raise TypeError("cell must be StatisticalCell")
    if type(manifest) is not FrozenStudy:
        raise TypeError("manifest must be FrozenStudy")
    row = next(
        (item for item in manifest.roster if item.run_id == cell.run_id), None
    )
    if row is None:
        raise ValueError("cell is not in the frozen roster")
    endpoint = manifest.descriptor.endpoint
    if cell.study_digest != manifest.study_digest:
        raise ValueError("cell study digest mismatch")
    if cell.config_fingerprint != row.config_fingerprint:
        raise ValueError("cell config fingerprint mismatch")
    if cell.endpoint_revision != endpoint.revision:
        raise ValueError("cell endpoint revision mismatch")
    if cell.body_digest != _recompute_body_digest(cell):
        raise ValueError("cell body digest mismatch")
    horizon = manifest.descriptor.horizon

    if cell.state is StatisticalCellState.RUNNING:
        if cell.scalar is not None:
            raise ValueError("running cell must not carry a scalar")
        if cell.stop_code is not None or cell.ticks_committed is not None:
            raise ValueError("running cell must not carry terminal fields")
        if cell.initial_projection_hash is not None:
            raise ValueError("running cell must not carry a witness")
        if cell.coverage_count != 0 or cell.exclusion_code is not None:
            raise ValueError("running cell must not carry coverage or reason")
        return row

    if cell.state is StatisticalCellState.INCLUDED:
        if cell.scalar is None or cell.exclusion_code is not None:
            raise ValueError("included cell requires a scalar only")
        if cell.stop_code != "max_ticks":
            raise ValueError("included cell requires max_ticks")
        if cell.ticks_committed != horizon or cell.coverage_count != horizon:
            raise ValueError("included cell requires complete horizon coverage")
        if cell.initial_projection_hash is None:
            raise ValueError("included cell requires a bootstrap witness")
        _require_sha256(
            cell.initial_projection_hash, "initial_projection_hash"
        )
        _validate_scalar_type(endpoint.endpoint_id, cell.scalar)
        return row

    if cell.scalar is not None:
        raise ValueError("excluded cell cannot carry a scalar")
    if cell.exclusion_code not in _EXCLUSION_CODES:
        raise ValueError("excluded cell requires a supported reason")
    if cell.exclusion_code == "runner_non_success":
        if cell.stop_code not in FATAL_STOP_CODES:
            raise ValueError("runner_non_success requires a fatal stop code")
    elif cell.exclusion_code == "incomplete_horizon":
        if cell.stop_code == "max_ticks" and cell.ticks_committed == horizon:
            raise ValueError("incomplete_horizon requires a short or wrong stop")
    elif cell.exclusion_code == "missing_endpoint_evidence":
        if cell.coverage_count >= horizon:
            raise ValueError("missing_endpoint_evidence requires short coverage")
    else:
        if cell.stop_code is None:
            raise ValueError("invalid_endpoint_evidence requires a stop code")
    return row


def _decode_text(value: object, field: str) -> str:
    if type(value) is not str:
        raise ValueError(f"{field} must be text")
    return value


def _decode_optional_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    return _decode_text(value, field)


def _decode_int(value: object, field: str) -> int:
    if isinstance(value, bool) or type(value) is not int:
        raise ValueError(f"{field} must be an integer")
    return value


def _decode_optional_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    return _decode_int(value, field)


def _decode_scalar(value: object) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or type(value) not in {int, float}:
        raise ValueError("scalar must be numeric")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("scalar must be finite")
    return cast(int | float, value)


def decode_statistical_cell(
    document: object, manifest: FrozenStudy
) -> StatisticalCell:
    """Strictly decode and validate one retained cell."""

    if type(document) is not dict:
        raise ValueError("cell document must be an object")
    expected = {
        "schema",
        "study_digest",
        "run_id",
        "config_fingerprint",
        "endpoint_revision",
        "body",
        "body_digest",
    }
    if frozenset(document) != frozenset(expected):
        raise ValueError("cell document keys mismatch")
    body = document["body"]
    if type(body) is not dict:
        raise ValueError("cell body must be an object")
    expected_body = {
        "attempt_count",
        "state",
        "stop_code",
        "ticks_committed",
        "initial_projection_hash",
        "scalar",
        "coverage_count",
        "exclusion_code",
    }
    if frozenset(body) != frozenset(expected_body):
        raise ValueError("cell body keys mismatch")
    try:
        cell = StatisticalCell(
            schema=_decode_text(document["schema"], "schema"),
            study_digest=_decode_text(
                document["study_digest"], "study_digest"
            ),
            run_id=_decode_text(document["run_id"], "run_id"),
            config_fingerprint=_decode_text(
                document["config_fingerprint"], "config_fingerprint"
            ),
            endpoint_revision=_decode_text(
                document["endpoint_revision"], "endpoint_revision"
            ),
            body_digest=_decode_text(document["body_digest"], "body_digest"),
            attempt_count=_decode_int(body["attempt_count"], "attempt_count"),
            state=StatisticalCellState(_decode_text(body["state"], "state")),
            stop_code=_decode_optional_text(body["stop_code"], "stop_code"),
            ticks_committed=_decode_optional_int(
                body["ticks_committed"], "ticks_committed"
            ),
            initial_projection_hash=_decode_optional_text(
                body["initial_projection_hash"], "initial_projection_hash"
            ),
            scalar=_decode_scalar(body["scalar"]),
            coverage_count=_decode_int(
                body["coverage_count"], "coverage_count"
            ),
            exclusion_code=_decode_optional_text(
                body["exclusion_code"], "exclusion_code"
            ),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid statistical cell") from exc
    validate_statistical_cell(cell, manifest)
    return cell


@dataclass(frozen=True, slots=True)
class StatisticalLedgerEntry:
    """One effective roster disposition in a verified snapshot."""

    arm_id: str
    role: str
    level_id: str | None
    seed: int
    run_id: str
    config_fingerprint: str
    state: LedgerState
    attempt_count: int
    stop_code: str | None
    ticks_committed: int | None
    initial_projection_hash: str | None
    scalar: int | float | None
    coverage_count: int
    exclusion_code: str | None
    exclusion_detail: str | None
    retained_cell_digest: str | None

    def to_document(self) -> dict[str, object]:
        return {
            "arm_id": self.arm_id,
            "role": self.role,
            "level_id": self.level_id,
            "seed": self.seed,
            "run_id": self.run_id,
            "config_fingerprint": self.config_fingerprint,
            "state": self.state.value,
            "attempt_count": self.attempt_count,
            "stop_code": self.stop_code,
            "ticks_committed": self.ticks_committed,
            "initial_projection_hash": self.initial_projection_hash,
            "scalar": self.scalar,
            "coverage_count": self.coverage_count,
            "exclusion_code": self.exclusion_code,
            "exclusion_detail": self.exclusion_detail,
            "retained_cell_digest": self.retained_cell_digest,
        }


@dataclass(frozen=True, slots=True)
class StatisticalLedgerSnapshot:
    """Immutable verified snapshot consumed by the report builder."""

    schema: str
    study_digest: str
    ledger_digest: str
    entries: tuple[StatisticalLedgerEntry, ...]

    def to_document(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "study_digest": self.study_digest,
            "ledger_digest": self.ledger_digest,
            "entries": [entry.to_document() for entry in self.entries],
        }


def ledger_digest(
    study_digest: str, entries: tuple[StatisticalLedgerEntry, ...]
) -> str:
    """Hash the study digest plus ordered effective dispositions."""

    return _sha256_hex(
        canonical_json_bytes(
            {
                "study_digest": study_digest,
                "rows": [
                    {
                        "run_id": entry.run_id,
                        "state": entry.state.value,
                        "retained_cell_digest": entry.retained_cell_digest,
                    }
                    for entry in entries
                ],
            }
        )
    )


def build_ledger_snapshot(
    manifest: FrozenStudy, cells: dict[str, StatisticalCell]
) -> StatisticalLedgerSnapshot:
    """Derive exactly one disposition per frozen roster row."""

    if type(manifest) is not FrozenStudy:
        raise TypeError("manifest must be FrozenStudy")
    if not isinstance(cells, dict):
        raise TypeError("cells must be a mapping")
    roster_ids = {row.run_id for row in manifest.roster}
    extra = set(cells) - roster_ids
    if extra:
        raise ValueError("cell is not in the frozen roster")
    entries: list[StatisticalLedgerEntry] = []
    for row in manifest.roster:
        cell = cells.get(row.run_id)
        if row.exclusion is not None:
            if cell is not None:
                raise ValueError("protocol exclusion has a persisted cell")
            entries.append(
                StatisticalLedgerEntry(
                    arm_id=row.arm_id,
                    role=row.role,
                    level_id=row.level_id,
                    seed=row.seed,
                    run_id=row.run_id,
                    config_fingerprint=row.config_fingerprint,
                    state=LedgerState.PROTOCOL_EXCLUDED,
                    attempt_count=0,
                    stop_code=None,
                    ticks_committed=None,
                    initial_projection_hash=None,
                    scalar=None,
                    coverage_count=0,
                    exclusion_code="protocol_exclusion",
                    exclusion_detail=row.exclusion.reason_detail,
                    retained_cell_digest=None,
                )
            )
            continue
        if cell is None:
            entries.append(
                StatisticalLedgerEntry(
                    arm_id=row.arm_id,
                    role=row.role,
                    level_id=row.level_id,
                    seed=row.seed,
                    run_id=row.run_id,
                    config_fingerprint=row.config_fingerprint,
                    state=LedgerState.PENDING,
                    attempt_count=0,
                    stop_code=None,
                    ticks_committed=None,
                    initial_projection_hash=None,
                    scalar=None,
                    coverage_count=0,
                    exclusion_code=None,
                    exclusion_detail=None,
                    retained_cell_digest=None,
                )
            )
            continue
        validate_statistical_cell(cell, manifest)
        if cell.state is StatisticalCellState.RUNNING:
            state = LedgerState.INTERRUPTED
        elif cell.state is StatisticalCellState.INCLUDED:
            state = LedgerState.INCLUDED
        else:
            state = LedgerState.EXCLUDED
        entries.append(
            StatisticalLedgerEntry(
                arm_id=row.arm_id,
                role=row.role,
                level_id=row.level_id,
                seed=row.seed,
                run_id=row.run_id,
                config_fingerprint=row.config_fingerprint,
                state=state,
                attempt_count=cell.attempt_count,
                stop_code=cell.stop_code,
                ticks_committed=cell.ticks_committed,
                initial_projection_hash=cell.initial_projection_hash,
                scalar=cell.scalar,
                coverage_count=cell.coverage_count,
                exclusion_code=cell.exclusion_code,
                exclusion_detail=None,
                retained_cell_digest=cell.body_digest,
            )
        )
    witnesses_by_seed: dict[int, str] = {}
    for entry in entries:
        if entry.initial_projection_hash is None:
            continue
        existing = witnesses_by_seed.get(entry.seed)
        if existing is not None and existing != entry.initial_projection_hash:
            raise ValueError("matching_witness_disagreement")
        witnesses_by_seed[entry.seed] = entry.initial_projection_hash
    ordered = tuple(entries)
    return StatisticalLedgerSnapshot(
        schema=LEDGER_SCHEMA,
        study_digest=manifest.study_digest,
        ledger_digest=ledger_digest(manifest.study_digest, ordered),
        entries=ordered,
    )
