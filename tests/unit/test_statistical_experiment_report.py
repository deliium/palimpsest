"""Verified ledger-to-report reconciliation and publication tests."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from experiments.statistical_design import (
    FrozenStudy,
    RosterExclusion,
    RosterRow,
    StatisticalStudySpec,
)
from experiments.statistical_execution import StatisticalRunOutcome
from experiments.statistical_ledger import (
    LedgerState,
    StatisticalCell,
    StatisticalLedgerSnapshot,
)
from experiments.statistical_presets import prepare_statistical_study
from experiments.statistical_report import build_statistical_report
from research_runner.statistical_experiment_composition import (
    publish_study_report,
    resolve_statistical_provenance,
)
from research_runner.statistical_experiment_store import (
    StatisticalStudyStore,
    StudyIntegrityError,
)


def _spec() -> StatisticalStudySpec:
    return StatisticalStudySpec(
        schema="statistical-study-spec-v1",
        preset_id="ecology-withdrawal-allowance@1",
        seeds=(23, 47),
        levels=("10", "20"),
        confidence=0.95,
        exclusions=(
            RosterExclusion(
                arm_id="treatment-20",
                seed=47,
                reason_code="protocol_exclusion",
                reason_detail="Predeclared fixture omission.",
            ),
        ),
    )


def _row(manifest: FrozenStudy, arm_id: str, seed: int) -> RosterRow:
    return next(
        row
        for row in manifest.roster
        if row.arm_id == arm_id and row.seed == seed
    )


def _included(row: RosterRow, scalar: float, *, initial: str) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=row.run_id,
        config_fingerprint=row.config_fingerprint,
        endpoint_id="mean_end_stock_over_baseline",
        stop_code="max_ticks",
        ticks_committed=64,
        initial_projection_hash=initial,
        scalar=scalar,
        coverage_count=64,
        exclusion_code=None,
    )


def _excluded(row: RosterRow) -> StatisticalRunOutcome:
    return StatisticalRunOutcome(
        run_id=row.run_id,
        config_fingerprint=row.config_fingerprint,
        endpoint_id="mean_end_stock_over_baseline",
        stop_code="max_ticks",
        ticks_committed=64,
        initial_projection_hash="1" * 64,
        scalar=None,
        coverage_count=0,
        exclusion_code="missing_endpoint_evidence",
    )


def _store_with_cells(tmp_path: Path) -> tuple[StatisticalStudyStore, FrozenStudy]:
    prepared = prepare_statistical_study(
        _spec(), resolve_statistical_provenance(code_revision="abcdef0")
    )
    manifest = prepared.manifest
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
        store.write_terminal_unlocked(
            _row(manifest, "control", 23),
            _included(_row(manifest, "control", 23), 0.0, initial="1" * 64),
            attempt_count=1,
        )
        store.write_terminal_unlocked(
            _row(manifest, "control", 47),
            _included(_row(manifest, "control", 47), 1.0, initial="2" * 64),
            attempt_count=1,
        )
        store.write_terminal_unlocked(
            _row(manifest, "treatment-10", 23),
            _included(
                _row(manifest, "treatment-10", 23), 2.0, initial="1" * 64
            ),
            attempt_count=1,
        )
        store.write_terminal_unlocked(
            _row(manifest, "treatment-10", 47),
            _included(
                _row(manifest, "treatment-10", 47), 4.0, initial="2" * 64
            ),
            attempt_count=1,
        )
    return store, manifest


def _snapshot(
    store: StatisticalStudyStore, manifest: FrozenStudy
) -> tuple[StatisticalLedgerSnapshot, dict[str, StatisticalCell]]:
    with store.locked():
        snapshot, cells = store.ledger_unlocked(manifest)
    return snapshot, cells


def test_provisional_report_preserves_denominators_and_suppresses_inference(
    tmp_path: Path,
) -> None:
    store, manifest = _store_with_cells(tmp_path)
    snapshot, _cells = _snapshot(store, manifest)
    report = build_statistical_report(manifest, snapshot)
    assert report.provisional is True
    document = report.document
    assert document["status"] == "provisional"
    assert document["coverage"] == {
        "planned_pairs": 4,
        "retained_pairs": 2,
        "dropped_pairs": 2,
    }
    contrasts = cast("list[dict[str, Any]]", document["contrasts"])
    level_10, level_20 = contrasts
    assert level_10["level_id"] == "10"
    assert level_10["retained_seeds"] == 2
    assert level_10["usable_seed_ids"] == [23, 47]
    assert level_10["control_values"] == [0.0, 1.0]
    assert level_10["status"] == "study_provisional"
    assert level_10["interval_low"] is None
    assert level_10["interval_high"] is None
    assert level_10["standardized_effect_status"] == "study_provisional"
    assert level_20["level_id"] == "20"
    assert level_20["retained_seeds"] == 0
    assert level_20["status"] == "no_matched_seeds"
    dropped = {
        row["seed"]: row
        for row in cast("list[dict[str, Any]]", level_20["dropped"])
    }
    assert dropped[23]["treatment"]["state"] == LedgerState.PENDING.value
    assert dropped[47]["treatment"]["state"] == (
        LedgerState.PROTOCOL_EXCLUDED.value
    )
    assert dropped[47]["treatment"]["reason_code"] == "protocol_exclusion"
    assert len(cast("list[object]", document["dispositions"])) == 6


def test_final_report_after_terminal_exclusions_retains_interval(
    tmp_path: Path,
) -> None:
    store, manifest = _store_with_cells(tmp_path)
    with store.locked():
        store.write_terminal_unlocked(
            _row(manifest, "treatment-20", 23),
            _excluded(_row(manifest, "treatment-20", 23)),
            attempt_count=1,
        )
    snapshot, _cells = _snapshot(store, manifest)
    report = build_statistical_report(manifest, snapshot)
    assert report.provisional is False
    contrasts = cast("list[dict[str, Any]]", report.document["contrasts"])
    level_10, level_20 = contrasts
    assert level_10["status"] == "final"
    assert level_10["interval_status"] == "present"
    assert level_10["interval_low"] is not None
    assert level_10["interval_high"] is not None
    assert level_20["retained_seeds"] == 0
    dropped = {
        row["seed"]: row
        for row in cast("list[dict[str, Any]]", level_20["dropped"])
    }
    assert dropped[23]["treatment"]["state"] == LedgerState.EXCLUDED.value
    assert dropped[23]["treatment"]["reason_code"] == "missing_endpoint_evidence"
    assert dropped[47]["treatment"]["state"] == (
        LedgerState.PROTOCOL_EXCLUDED.value
    )


def test_report_rejects_tampered_ledger(tmp_path: Path) -> None:
    store, manifest = _store_with_cells(tmp_path)
    snapshot, _cells = _snapshot(store, manifest)
    with pytest.raises(ValueError):
        build_statistical_report(
            manifest, replace(snapshot, ledger_digest="0" * 64)
        )
    with pytest.raises(ValueError):
        build_statistical_report(
            manifest,
            replace(snapshot, entries=snapshot.entries[:-1]),
        )


def test_report_publication_is_idempotent_immutable_and_single_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, manifest = _store_with_cells(tmp_path)
    first_path, first = publish_study_report(tmp_path, code_revision="abcdef0")
    first_bytes = first_path.read_bytes()
    assert first.provisional is True

    same_path, _same_report = publish_study_report(tmp_path, code_revision="abcdef0")
    assert same_path == first_path
    assert same_path.read_bytes() == first_bytes

    with store.locked():
        store.write_terminal_unlocked(
            _row(manifest, "treatment-20", 23),
            _excluded(_row(manifest, "treatment-20", 23)),
            attempt_count=1,
        )
    second_path, second = publish_study_report(tmp_path, code_revision="abcdef0")
    assert second.provisional is False
    assert second_path != first_path
    assert first_path.read_bytes() == first_bytes
    assert second_path.read_bytes() != first_bytes

    from research_runner.statistical_experiment_composition import (
        publish_study_report as publish,
    )

    counters = {"locks": 0}
    original = StatisticalStudyStore.locked

    @contextmanager
    def counting(
        self: StatisticalStudyStore, *, initialize: bool = False
    ) -> Iterator[None]:
        counters["locks"] += 1
        with original(self, initialize=initialize):
            yield

    monkeypatch.setattr(StatisticalStudyStore, "locked", counting)
    publish(tmp_path, code_revision="abcdef0")
    assert counters["locks"] == 1

    cell = (
        tmp_path
        / "cells"
        / f"{_row(manifest, 'control', 23).run_id}.json"
    )
    cell.write_text("{}\n", encoding="utf-8")
    with pytest.raises(StudyIntegrityError):
        publish(tmp_path, code_revision="abcdef0")
