"""Study lock, immutable cells, resume, and strict-read tests."""

from __future__ import annotations

import fcntl
import json
import multiprocessing
import os
import time
from dataclasses import replace
from multiprocessing.synchronize import Event
from pathlib import Path

import pytest

from experiments.coordinator import ExperimentAssignment
from experiments.statistical_design import (
    EndpointSpec,
    ExecutionProvenance,
    PreparedStudy,
    RosterExclusion,
    RosterRow,
    StatisticalStudySpec,
)
from experiments.statistical_execution import (
    StatisticalExecutionInterrupted,
    StatisticalRunOutcome,
)
from experiments.statistical_ledger import LedgerState
from experiments.statistical_presets import prepare_statistical_study
from research_runner.statistical_experiment_composition import (
    StudyInterrupted,
    read_ledger,
    resume_study,
    run_study,
)
from research_runner.statistical_experiment_store import (
    StatisticalStudyStore,
    StudyBusyError,
    StudyIntegrityError,
    StudyStateError,
)
from simulation.runner_serialization import runner_config_fingerprint


def _hold_lock(root: str, ready: Event) -> None:
    fd = os.open(Path(root) / ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ready.set()
        time.sleep(5)
    finally:
        os.close(fd)


def _provenance() -> ExecutionProvenance:
    return ExecutionProvenance(
        package_version="0.1.0",
        code_revision="abcdef0",
        python_version="3.12.14",
        numpy_version="2.0.0",
        scipy_version="1.11.0",
    )


def _spec(
    *,
    seeds: tuple[int, ...] = (23, 47),
    exclusions: tuple[RosterExclusion, ...] = (),
) -> StatisticalStudySpec:
    return StatisticalStudySpec(
        schema="statistical-study-spec-v1",
        preset_id="commons-stock@1",
        seeds=seeds,
        levels=("on",),
        confidence=0.95,
        exclusions=exclusions,
    )


def _prepared(spec: StatisticalStudySpec | None = None) -> PreparedStudy:
    return prepare_statistical_study(spec or _spec(), _provenance())


def _included(
    assignment: ExperimentAssignment,
    endpoint: EndpointSpec,
    *,
    initial: str = "1" * 64,
) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=assignment.run_id.value,
        config_fingerprint=runner_config_fingerprint(
            assignment.runner_config
        ),
        endpoint_id=endpoint.endpoint_id,
        stop_code="max_ticks",
        ticks_committed=64,
        initial_projection_hash=initial,
        scalar=0.5,
        coverage_count=64,
        exclusion_code=None,
    )


def _excluded(
    assignment: ExperimentAssignment, endpoint: EndpointSpec
) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=assignment.run_id.value,
        config_fingerprint=runner_config_fingerprint(
            assignment.runner_config
        ),
        endpoint_id=endpoint.endpoint_id,
        stop_code="authority_failure",
        ticks_committed=0,
        initial_projection_hash="1" * 64,
        scalar=None,
        coverage_count=0,
        exclusion_code="runner_non_success",
    )


def test_independent_process_lock_contention(tmp_path: Path) -> None:
    store = StatisticalStudyStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    context = multiprocessing.get_context("fork")
    ready = context.Event()
    process = context.Process(target=_hold_lock, args=(str(tmp_path), ready))
    process.start()
    try:
        assert ready.wait(5)
        with pytest.raises(StudyBusyError):
            with store.locked(initialize=True):
                pass
    finally:
        process.terminate()
        process.join(timeout=5)


def test_initialize_and_overwrite_are_fail_closed(tmp_path: Path) -> None:
    prepared = _prepared()
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
        with pytest.raises(StudyStateError):
            store.initialize_unlocked(prepared)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        row = manifest.roster[0]
        store.write_running_unlocked(row, 1)
        cell = store.write_terminal_unlocked(
            row,
            StatisticalRunOutcome(
                run_id=row.run_id,
                config_fingerprint=row.config_fingerprint,
                endpoint_id="mean_end_stock_over_baseline",
                stop_code="max_ticks",
                ticks_committed=64,
                initial_projection_hash="1" * 64,
                scalar=0.5,
                coverage_count=64,
                exclusion_code=None,
            ),
            attempt_count=1,
        )
        assert cell.state.value == "included"
        with pytest.raises(StudyStateError):
            store.write_running_unlocked(row, 2)
        with pytest.raises(StudyStateError):
            store.write_terminal_unlocked(
                row,
                StatisticalRunOutcome(
                    run_id=row.run_id,
                    config_fingerprint=row.config_fingerprint,
                    endpoint_id="mean_end_stock_over_baseline",
                    stop_code="max_ticks",
                    ticks_committed=64,
                    initial_projection_hash="1" * 64,
                    scalar=0.5,
                    coverage_count=64,
                    exclusion_code=None,
                ),
                attempt_count=2,
            )


def test_terminal_outcome_identity_is_fail_closed(tmp_path: Path) -> None:
    prepared = _prepared()
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        row = manifest.roster[0]
        outcome = _included_for_row(row)
        tampered_outcomes = (
            replace(outcome, run_id="stat-not-this-run"),
            replace(outcome, config_fingerprint="0" * 64),
            replace(outcome, endpoint_id="resolved_trial_count"),
        )
        for tampered in tampered_outcomes:
            with pytest.raises(StudyIntegrityError):
                store.write_terminal_unlocked(
                    row,
                    tampered,
                    attempt_count=1,
                )


def test_strict_cell_types_are_not_coerced(tmp_path: Path) -> None:
    prepared = _prepared()
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        row = manifest.roster[0]
        store.write_running_unlocked(row, 1)
        store.write_terminal_unlocked(
            row, _included_for_row(row), attempt_count=1
        )
    cell_path = tmp_path / "cells" / f"{row.run_id}.json"
    document = json.loads(cell_path.read_text(encoding="utf-8"))
    document["body"]["attempt_count"] = True
    cell_path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)


def test_strict_reads_reject_tampering_extra_and_symlinks(tmp_path: Path) -> None:
    prepared = _prepared()
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)

    with store.locked():
        manifest = store.load_manifest_unlocked()
        row = manifest.roster[0]
        store.write_running_unlocked(row, 1)
        store.write_terminal_unlocked(
            row, _included_for_row(row), attempt_count=1
        )
        cell_path = tmp_path / "cells" / f"{row.run_id}.json"

    cell_path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)
    cell_path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)

    cell_path.unlink()
    cell_path.symlink_to(tmp_path / "manifest.json")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)
    cell_path.unlink()

    cells = tmp_path / "cells"
    (cells / ".pending-not-a-run-id").write_text("malformed", encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)
    (cells / ".pending-not-a-run-id").unlink()
    (cells / f".pending-{row.run_id}.json").symlink_to(tmp_path / "manifest.json")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)
    (cells / f".pending-{row.run_id}.json").unlink()

    (cells / "stat-unknown.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        read_ledger(tmp_path)


def _included_for_row(row: RosterRow) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=row.run_id,
        config_fingerprint=row.config_fingerprint,
        endpoint_id="mean_end_stock_over_baseline",
        stop_code="max_ticks",
        ticks_committed=64,
        initial_projection_hash="1" * 64,
        scalar=0.5,
        coverage_count=64,
        exclusion_code=None,
    )


def test_resume_retries_interrupted_and_skips_terminals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import research_runner.statistical_experiment_composition as composition

    calls: list[str] = []

    async def interrupted(
        assignment: ExperimentAssignment,
        endpoint: EndpointSpec,
        fingerprint: str,
    ) -> StatisticalRunOutcome:
        calls.append(assignment.run_id.value)
        raise StatisticalExecutionInterrupted("cancelled")

    monkeypatch.setattr(composition, "execute_statistical_assignment", interrupted)
    with pytest.raises(StudyInterrupted):
        run_study(_spec(), tmp_path, code_revision="abcdef0")
    # The first running row is resumable and reports interrupted.
    snapshot = read_ledger(tmp_path)
    assert any(entry.state is LedgerState.INTERRUPTED for entry in snapshot.entries)

    async def included(
        assignment: ExperimentAssignment,
        endpoint: EndpointSpec,
        fingerprint: str,
    ) -> StatisticalRunOutcome:
        calls.append(assignment.run_id.value)
        return _included(assignment, endpoint)

    monkeypatch.setattr(composition, "execute_statistical_assignment", included)
    completed = resume_study(tmp_path, code_revision="abcdef0")
    assert all(
        entry.state in {LedgerState.INCLUDED, LedgerState.EXCLUDED}
        for entry in completed.entries
    )
    before = len(calls)
    resume_study(tmp_path, code_revision="abcdef0")
    assert len(calls) == before


def test_protocol_exclusion_and_terminal_exclusion_continue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import research_runner.statistical_experiment_composition as composition

    spec = _spec(
        exclusions=(
            RosterExclusion(
                arm_id="control",
                seed=23,
                reason_code="protocol_exclusion",
                reason_detail="Predeclared fixture omission.",
            ),
        )
    )
    calls: list[str] = []

    async def one_excluded(
        assignment: ExperimentAssignment,
        endpoint: EndpointSpec,
        fingerprint: str,
    ) -> StatisticalRunOutcome:
        calls.append(assignment.run_id.value)
        if not calls or len(calls) == 1:
            return _excluded(assignment, endpoint)
        return _included(assignment, endpoint)

    monkeypatch.setattr(
        composition, "execute_statistical_assignment", one_excluded
    )
    snapshot = run_study(spec, tmp_path, code_revision="abcdef0")
    assert len(calls) == 3
    states = {entry.run_id: entry.state for entry in snapshot.entries}
    assert LedgerState.PROTOCOL_EXCLUDED in states.values()
    assert LedgerState.EXCLUDED in states.values()
    assert LedgerState.INCLUDED in states.values()


def test_provenance_mismatch_fails_before_dispatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import research_runner.statistical_experiment_composition as composition

    calls = 0

    async def included(
        assignment: ExperimentAssignment,
        endpoint: EndpointSpec,
        fingerprint: str,
    ) -> StatisticalRunOutcome:
        nonlocal calls
        calls += 1
        return _included(assignment, endpoint)

    monkeypatch.setattr(composition, "execute_statistical_assignment", included)
    run_study(_spec(), tmp_path, code_revision="abcdef0")
    calls = 0
    with pytest.raises(StudyIntegrityError):
        resume_study(tmp_path, code_revision="1234567")
    assert calls == 0


def test_stale_scratch_is_ignored_and_cleared(tmp_path: Path) -> None:
    prepared = _prepared()
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
    with store.locked():
        manifest = store.load_manifest_unlocked()
        row = manifest.roster[0]
    scratch = tmp_path / "cells" / f".pending-{row.run_id}.json"
    scratch.write_text("stale", encoding="utf-8")
    snapshot = read_ledger(tmp_path)
    assert all(entry.state is LedgerState.PENDING for entry in snapshot.entries)
    with store.locked():
        store.write_running_unlocked(row, 1)
    assert not scratch.exists()
