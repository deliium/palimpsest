"""Provenance, resume loop, and exclusion policy for statistical studies."""

from __future__ import annotations

import hashlib
import logging
import platform
from collections import Counter
from pathlib import Path
from typing import Final, cast

import numpy
import scipy

from experiments.coordinator import ExperimentAssignment
from experiments.statistical_design import (
    ExecutionProvenance,
    FrozenStudy,
    PreparedStudy,
    RosterRow,
    StatisticalStudySpec,
    canonical_json_bytes,
)
from experiments.statistical_execution import (
    StatisticalExecutionError,
    StatisticalExecutionIntegrityError,
    StatisticalExecutionInterrupted,
    StatisticalRunOutcome,
    execute_statistical_assignment,
)
from experiments.statistical_ledger import (
    LedgerState,
    StatisticalCell,
    StatisticalCellState,
    StatisticalLedgerSnapshot,
)
from experiments.statistical_presets import prepare_statistical_study
from experiments.statistical_report import (
    StatisticalStudyReport,
    build_statistical_report,
)
from research_runner.composition import (
    resolve_code_revision,
    resolve_package_version,
)
from research_runner.statistical_experiment_store import (
    StatisticalStudyStore,
    StudyError,
    StudyIntegrityError,
    StudyStateError,
)
from simulation.research_audit import ResearchAuditFinality, ResearchAuditOutcome

__all__ = [
    "StudyExecutionError",
    "StudyInterrupted",
    "publish_study_report",
    "read_ledger",
    "resolve_statistical_provenance",
    "resume_study",
    "run_study",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.statistical_experiment_composition"
)


class StudyExecutionError(StudyError):
    """Unexpected operational execution failure; work remains resumable."""


class StudyInterrupted(StudyError):
    """Operator cancellation; the running attempt remains resumable."""


def resolve_statistical_provenance(
    *, code_revision: str | None = None
) -> ExecutionProvenance:
    """Resolve package, declared revision, interpreter, NumPy and SciPy."""

    revision = resolve_code_revision(injected=code_revision)
    try:
        return ExecutionProvenance(
            package_version=resolve_package_version(),
            code_revision=revision,
            python_version=platform.python_version(),
            numpy_version=str(numpy.__version__),
            scipy_version=str(scipy.__version__),
        )
    except ValueError as exc:
        raise StudyStateError("code_revision_invalid") from exc


def _witness_groups(
    manifest: FrozenStudy, cells: dict[str, StatisticalCell]
) -> dict[int, set[str]]:
    groups: dict[int, set[str]] = {}
    rows = {row.run_id: row for row in manifest.roster}
    for run_id, cell in cells.items():
        row = rows.get(run_id)
        if row is None or cell.initial_projection_hash is None:
            continue
        groups.setdefault(row.seed, set()).add(cell.initial_projection_hash)
    return groups


def _verify_retained_witnesses(
    manifest: FrozenStudy, cells: dict[str, StatisticalCell]
) -> None:
    groups = _witness_groups(manifest, cells)
    if any(len(values) > 1 for values in groups.values()):
        raise StudyIntegrityError("matching_witness_disagreement")


def _verify_new_witness(
    manifest: FrozenStudy,
    cells: dict[str, StatisticalCell],
    row: RosterRow,
    outcome: StatisticalRunOutcome,
) -> None:
    if outcome.initial_projection_hash is None:
        return
    current = _witness_groups(manifest, cells)
    existing = current.get(row.seed, set())
    if existing and outcome.initial_projection_hash not in existing:
        raise StudyIntegrityError("matching_witness_disagreement")


def _assignment_map(
    prepared: PreparedStudy,
) -> dict[tuple[str, int], ExperimentAssignment]:
    return {
        (assignment.condition_id, assignment.seed): assignment
        for assignment in prepared.assignments
    }


async def _execute_locked(
    store: StatisticalStudyStore,
    prepared: PreparedStudy,
    manifest: FrozenStudy,
    *,
    audit_writer: object | None = None,
) -> StatisticalLedgerSnapshot:
    snapshot, cells = store.ledger_unlocked(manifest)
    _verify_retained_witnesses(manifest, cells)
    assignments = _assignment_map(prepared)
    dispatched = 0
    skipped = 0
    for row in manifest.roster:
        assignment = assignments.get((row.arm_id, row.seed))
        if assignment is None:
            raise StudyIntegrityError("assignment_missing")
        if row.exclusion is not None:
            if audit_writer is not None:
                audit_writer.begin_excluded(assignment)  # type: ignore[attr-defined]
            skipped += 1
            continue
        existing = cells.get(row.run_id)
        if existing is not None and existing.state is not StatisticalCellState.RUNNING:
            skipped += 1
            continue
        attempt = 1 if existing is None else existing.attempt_count + 1
        store.write_running_unlocked(row, attempt)
        audit_start = (
            None if audit_writer is None else audit_writer.begin(assignment)  # type: ignore[attr-defined]
        )
        try:
            outcome = await execute_statistical_assignment(
                assignment,
                manifest.descriptor.endpoint,
                row.config_fingerprint,
            )
        except StatisticalExecutionIntegrityError as exc:
            raise StudyIntegrityError("matching_integrity") from exc
        except StatisticalExecutionInterrupted as exc:
            raise StudyInterrupted("interrupted") from exc
        except StatisticalExecutionError as exc:
            raise StudyExecutionError("execution_error") from exc
        if audit_start is not None:
            audit_writer.finish(  # type: ignore[attr-defined]
                audit_start,
                outcome=ResearchAuditOutcome.COMPLETED,
                finality=ResearchAuditFinality.NATIVE_TERMINAL,
                coverage=f"observations:{outcome.coverage_count}",
                attempt_ordinal=attempt,
            )
        _verify_new_witness(manifest, cells, row, outcome)
        cell = store.write_terminal_unlocked(row, outcome, attempt_count=attempt)
        cells[row.run_id] = cell
        dispatched += 1
    result = snapshot
    if dispatched or skipped:
        result, cells = store.ledger_unlocked(manifest)
    _LOG.info(
        "statistical_study_execution_complete study_digest_prefix=%s "
        "dispatched=%s skipped=%s terminals=%s",
        manifest.study_digest[:12],
        dispatched,
        skipped,
        sum(
            1
            for entry in result.entries
            if entry.state
            in {
                LedgerState.INCLUDED,
                LedgerState.EXCLUDED,
                LedgerState.PROTOCOL_EXCLUDED,
            }
        ),
    )
    return result


def run_study(
    spec: StatisticalStudySpec,
    root: Path | str,
    *,
    code_revision: str | None = None,
    audit_writer: object | None = None,
) -> StatisticalLedgerSnapshot:
    """Freeze and execute a new study; never replace an existing manifest."""

    provenance = resolve_statistical_provenance(code_revision=code_revision)
    prepared = prepare_statistical_study(spec, provenance)
    store = StatisticalStudyStore(root)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
        return _run_locked(store, prepared, audit_writer=audit_writer)


def _run_locked(
    store: StatisticalStudyStore,
    prepared: PreparedStudy,
    *,
    audit_writer: object | None = None,
) -> StatisticalLedgerSnapshot:
    import asyncio

    return asyncio.run(
        _execute_locked(store, prepared, prepared.manifest, audit_writer=audit_writer)
    )


def resume_study(
    root: Path | str,
    *,
    code_revision: str | None = None,
    audit_writer: object | None = None,
) -> StatisticalLedgerSnapshot:
    """Re-freeze against live provenance and continue pending work."""

    provenance = resolve_statistical_provenance(code_revision=code_revision)
    store = StatisticalStudyStore(root)
    with store.locked():
        retained = store.load_manifest_unlocked()
        live = prepare_statistical_study(retained.spec, provenance)
        if canonical_json_bytes(live.manifest.to_document()) != canonical_json_bytes(
            retained.to_document()
        ):
            raise StudyIntegrityError("provenance_mismatch")
        return _run_locked(store, live, audit_writer=audit_writer)


def read_ledger(root: Path | str) -> StatisticalLedgerSnapshot:
    """Read and verify the retained ledger without constructing a world."""

    store = StatisticalStudyStore(root)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        snapshot, _cells = store.ledger_unlocked(manifest)
        return snapshot


def publish_study_report(
    root: Path | str,
    *,
    code_revision: str | None = None,
    audit_writer: object | None = None,
) -> tuple[Path, StatisticalStudyReport]:
    """Build and atomically publish the verified snapshot report under one lock."""

    live_provenance = resolve_statistical_provenance(code_revision=code_revision)
    store = StatisticalStudyStore(root)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        if live_provenance != manifest.provenance:
            raise StudyIntegrityError("provenance_mismatch")
        snapshot, _cells = store.ledger_unlocked(manifest)
        report = build_statistical_report(manifest, snapshot)
        path = store.publish_report_unlocked(snapshot, report.canonical_bytes())
        if audit_writer is not None:
            from simulation.research_audit import ResearchAuditWorkflowKind

            ledger_bytes = canonical_json_bytes(snapshot.to_document())
            ledger_digest = hashlib.sha256(ledger_bytes).hexdigest()
            report_bytes = report.canonical_bytes()
            report_digest = report.report_digest()
            start = audit_writer.begin_detached(  # type: ignore[attr-defined]
                run_id=f"study:{manifest.study_digest}",
                experiment_id="statistical_experiments@1",
                native_execution_id=manifest.study_digest,
                unit_id="report",
                workflow_kind=ResearchAuditWorkflowKind.STATISTICAL,
                fixture_id="statistical-study",
            )
            audit_writer.publish_report(  # type: ignore[attr-defined]
                start,
                native_input_digest=ledger_digest,
                native_terminal_digest=report_digest,
                dataset_schema="statistical-ledger-v1",
                dataset_digest=ledger_digest,
                dataset_payload=ledger_bytes,
                report_digest=report_digest,
                report_payload=report_bytes,
                method_id="statistical-experiments",
                method_version="1",
                coverage="partial" if report.provisional else "complete",
            )
        counts = Counter(entry.state.value for entry in snapshot.entries)
        contrasts = cast(list[dict[str, object]], report.document["contrasts"])
        contrast_counts = ",".join(
            f"{cast(str, contrast['level_id'])}:"
            f"{cast(int, contrast['retained_seeds'])}/"
            f"{cast(int, contrast['planned_seeds'])}"
            for contrast in contrasts
        )
        _LOG.info(
            "statistical_report_verified study_digest_prefix=%s "
            "ledger_digest_prefix=%s report_digest_prefix=%s provisional=%s "
            "included=%s excluded=%s protocol_excluded=%s pending=%s "
            "interrupted=%s contrasts=%s",
            report.study_digest[:12],
            report.ledger_digest[:12],
            report.report_digest()[:12],
            report.provisional,
            counts.get(LedgerState.INCLUDED.value, 0),
            counts.get(LedgerState.EXCLUDED.value, 0),
            counts.get(LedgerState.PROTOCOL_EXCLUDED.value, 0),
            counts.get(LedgerState.PENDING.value, 0),
            counts.get(LedgerState.INTERRUPTED.value, 0),
            contrast_counts,
        )
        return path, report
