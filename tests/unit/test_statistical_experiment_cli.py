"""Statistical CLI discovery, dispatch, exit codes, and offline reports."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest

from experiments.statistical_design import StatisticalStudySpec
from experiments.statistical_ledger import LedgerState
from experiments.statistical_presets import prepare_statistical_study
from research_runner.cli import build_parser, main
from research_runner.statistical_experiment_composition import (
    resolve_statistical_provenance,
)
from research_runner.statistical_experiment_store import (
    StatisticalStudyStore,
    StudyBusyError,
)


def _spec() -> StatisticalStudySpec:
    return StatisticalStudySpec(
        schema="statistical-study-spec-v1",
        preset_id="commons-stock@1",
        seeds=(23, 47),
        levels=("on",),
        confidence=0.95,
        exclusions=(),
    )


def _study_root(tmp_path: Path) -> Path:
    prepared = prepare_statistical_study(
        _spec(), resolve_statistical_provenance(code_revision="abcdef0")
    )
    store = StatisticalStudyStore(tmp_path)
    with store.locked(initialize=True):
        store.initialize_unlocked(prepared)
    return tmp_path


def test_presets_is_machine_readable(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["statistical", "presets"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "ok"
    assert [row["preset_id"] for row in output["presets"]] == [
        "science-trial-budget@1",
        "market-exchange@1",
        "commons-stock@1",
        "ecology-withdrawal-allowance@1",
    ]


def test_strict_spec_rejection_and_missing_root(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
            {
                "schema": "statistical-study-spec-v1",
                "preset_id": "commons-stock@1",
                "seeds": [23],
                "levels": ["on"],
                "confidence": 0.95,
                "exclusions": [],
                "extra": True,
            }
        ),
        encoding="utf-8",
    )
    assert main(
        [
            "statistical",
            "run",
            "--spec",
            str(bad),
            "--root",
            str(tmp_path / "study"),
            "--code-revision",
            "abcdef0",
        ]
    ) == 2
    assert "error:" in capsys.readouterr().err

    assert main(["statistical", "status", "--root", str(tmp_path / "missing")]) == 2


def test_status_and_report_never_construct_a_world(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    root = _study_root(tmp_path)
    import experiments.statistical_execution as execution

    class _NoRunner:
        @classmethod
        async def from_config(
            cls, *args: object, **kwargs: object
        ) -> NoReturn:
            raise AssertionError("offline command constructed a runner")

    monkeypatch.setattr(execution, "SimulationRunner", _NoRunner)
    assert main(["statistical", "status", "--root", str(root)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["command"] == "status"
    assert status["provisional"] is True
    assert status["dispositions"][LedgerState.PENDING.value] == 4

    assert (
        main(
            [
                "statistical",
                "report",
                "--root",
                str(root),
                "--code-revision",
                "abcdef0",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "ok"
    assert report["provisional"] is True
    assert Path(report["report_path"]).is_file()


def test_report_rejects_mismatched_provenance(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    root = _study_root(tmp_path)
    assert (
        main(
            [
                "statistical",
                "report",
                "--root",
                str(root),
                "--code-revision",
                "1234567",
            ]
        )
        == 2
    )
    assert "integrity_failure" in capsys.readouterr().err
    assert not list((root / "reports").glob("*.json"))


def test_busy_root_and_invalid_provenance_exit_two(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    root = _study_root(tmp_path)

    def busy(
        self: StatisticalStudyStore, *, initialize: bool = False
    ) -> Iterator[None]:
        raise StudyBusyError("study_busy")

    monkeypatch.setattr(StatisticalStudyStore, "locked", busy)
    assert main(["statistical", "status", "--root", str(root)]) == 2
    assert "study_busy" in capsys.readouterr().err

    monkeypatch.undo()

    def invalid(*args: object, **kwargs: object) -> NoReturn:
        from research_runner.statistical_experiment_store import StudyStateError

        raise StudyStateError("code_revision_invalid")

    import research_runner.statistical_experiment_composition as composition

    monkeypatch.setattr(composition, "resolve_statistical_provenance", invalid)
    assert main(
        [
            "statistical",
            "resume",
            "--root",
            str(root),
            "--code-revision",
            "bad",
        ]
    ) == 2
    assert "code_revision_invalid" in capsys.readouterr().err


def test_interrupt_exit_code(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import research_runner.statistical_experiment_cli as cli
    from research_runner.statistical_experiment_composition import StudyInterrupted

    def interrupted(*args: object, **kwargs: object) -> NoReturn:
        raise StudyInterrupted("interrupted")

    monkeypatch.setattr(cli, "run_study", interrupted)
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "schema": "statistical-study-spec-v1",
                "preset_id": "commons-stock@1",
                "seeds": [23],
                "levels": ["on"],
                "confidence": 0.95,
                "exclusions": [],
            }
        ),
        encoding="utf-8",
    )
    assert main(
        [
            "statistical",
            "run",
            "--spec",
            str(spec),
            "--root",
            str(tmp_path / "study"),
            "--code-revision",
            "abcdef0",
        ]
    ) == 130
    assert "interrupted" in capsys.readouterr().err


def test_existing_matrix_invocations_remain_routable(tmp_path: Path) -> None:
    parser = build_parser()
    status = parser.parse_args(
        ["status", "--manifest-root", str(tmp_path / "matrix")]
    )
    assert status.command == "status"
    aggregate = parser.parse_args(
        [
            "aggregate",
            "--matrix",
            str(tmp_path / "matrix.json"),
            "--manifest-root",
            str(tmp_path / "matrix"),
        ]
    )
    assert aggregate.command == "aggregate"
    statistical = parser.parse_args(["statistical", "presets"])
    assert statistical.command == "statistical"
    assert statistical.statistical_command == "presets"
