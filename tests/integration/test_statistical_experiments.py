"""Production CLI qualification over native V4 statistical presets."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest
from scipy.stats import wasserstein_distance

from experiments.commons_governance_capture import (
    run_with_commons_governance_capture,
)
from experiments.commons_governance_scenario import (
    SHARED_POOL_STOCK_ID,
)
from experiments.coordinator import ExperimentAssignment
from experiments.statistical_design import (
    EndpointSpec,
    PreparedStudy,
    ResolvedArm,
    load_frozen_study,
)
from experiments.statistical_execution import (
    StatisticalRunOutcome,
    execute_statistical_assignment,
)
from experiments.statistical_ledger import LedgerState
from experiments.statistical_presets import (
    get_statistical_preset,
    prepare_statistical_study,
)
from research_runner.cli import main
from research_runner.statistical_experiment_composition import (
    resolve_statistical_provenance,
)
from simulation.commons_governance_evidence import CommonsGovernanceCaptureStatus
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerStopReasonCode
from world.events import ExchangeCompleted, ExperimentResolved

pytestmark = pytest.mark.integration


def _write_spec(
    path: Path,
    *,
    preset_id: str,
    seeds: list[int],
    levels: list[str],
    exclusions: list[dict[str, object]] | None = None,
) -> Path:
    path.write_text(
        json.dumps(
            {
                "schema": "statistical-study-spec-v1",
                "preset_id": preset_id,
                "seeds": seeds,
                "levels": levels,
                "confidence": 0.95,
                "exclusions": exclusions or [],
            }
        ),
        encoding="utf-8",
    )
    return path


def _run(
    capsys: pytest.CaptureFixture[str], args: list[str]
) -> tuple[int, dict[str, Any] | None]:
    code = main(args)
    output = capsys.readouterr().out.strip()
    document: dict[str, Any] | None = json.loads(output) if output else None
    return code, document


def _report(capsys: pytest.CaptureFixture[str], root: Path) -> dict[str, Any]:
    code, document = _run(
        capsys,
        ["statistical", "report", "--root", str(root), "--code-revision", "abcdef0"],
    )
    assert code == 0
    assert document is not None
    report: dict[str, Any] = json.loads(
        Path(str(document["report_path"])).read_text(encoding="utf-8")
    )
    return report


def _disposition(
    report: dict[str, Any], arm_id: str, seed: int
) -> dict[str, Any]:
    dispositions = cast(list[dict[str, Any]], report["dispositions"])
    for entry in dispositions:
        if entry["arm_id"] == arm_id and entry["seed"] == seed:
            return entry
    raise AssertionError("disposition not found")


def _scalar(report: dict[str, Any], arm_id: str, seed: int) -> float | int:
    return cast(float | int, _disposition(report, arm_id, seed)["scalar"])


def _assignment(
    prepared: PreparedStudy, arm_id: str, seed: int
) -> ExperimentAssignment:
    return next(
        assignment
        for assignment in prepared.assignments
        if assignment.condition_id == arm_id and assignment.seed == seed
    )


def _run_cli_study(
    capsys: pytest.CaptureFixture[str], spec: Path, root: Path
) -> dict[str, Any]:
    code, document = _run(
        capsys,
        [
            "statistical",
            "run",
            "--spec",
            str(spec),
            "--root",
            str(root),
            "--code-revision",
            "abcdef0",
        ],
    )
    assert code == 0
    assert document is not None
    assert document["status"] == "ok"
    return document


def test_ecological_sweep_and_resume(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _write_spec(
        tmp_path / "ecology.json",
        preset_id="ecology-withdrawal-allowance@1",
        seeds=[23, 47, 89],
        levels=["10", "20"],
    )
    root = tmp_path / "ecology"
    run_document = _run_cli_study(capsys, spec, root)
    assert run_document["dispositions"]["included"] == 9
    assert run_document["provisional"] is False

    report = _report(capsys, root)
    assert report["status"] == "final"
    assert report["coverage"] == {
        "planned_pairs": 6,
        "retained_pairs": 6,
        "dropped_pairs": 0,
    }
    control = [23, 47, 89]
    for contrast in report["contrasts"]:
        assert contrast["usable_seed_ids"] == control
        assert contrast["retained_seeds"] == 3
        treatments = [
            float(_scalar(report, contrast["arm_id"], seed)) for seed in control
        ]
        controls = [float(_scalar(report, "control", seed)) for seed in control]
        differences = [
            treatment - baseline
            for baseline, treatment in zip(controls, treatments, strict=True)
        ]
        assert contrast["difference_mean"] == pytest.approx(
            sum(differences) / 3.0
        )
        assert contrast["wasserstein_distance"] == pytest.approx(
            float(wasserstein_distance(controls, treatments))
        )
        assert contrast["control_ecdf"]["denominator"] == 3
        assert contrast["treatment_ecdf"]["denominator"] == 3
        assert contrast["interval_status"] == "present"

    manifest = load_frozen_study(root / "manifest.json")
    prepared = prepare_statistical_study(
        manifest.spec, resolve_statistical_provenance(code_revision="abcdef0")
    )
    assert prepared.manifest.study_digest == manifest.study_digest
    async def _capture_rows() -> dict[str, Any]:
        captured: dict[str, Any] = {}
        for arm_id in ("control", "treatment-10", "treatment-20"):
            assignment = _assignment(prepared, arm_id, 23)
            async with await SimulationRunner.from_config(
                assignment.runner_config, run_id=assignment.run_id
            ) as runner:
                capture = await run_with_commons_governance_capture(
                    runner, stock_ids=(SHARED_POOL_STOCK_ID,)
                )
            assert capture.status is CommonsGovernanceCaptureStatus.COMPLETE
            assert capture.report is not None
            row = next(
                item
                for item in capture.report.sustainability
                if item.stock_id == SHARED_POOL_STOCK_ID
            )
            assert row.covered_stock_ticks == 64
            captured[arm_id] = row
            assert row.mean_end_stock_over_baseline == pytest.approx(
                float(_scalar(report, arm_id, 23))
            )
        return captured

    captures = asyncio.run(_capture_rows())
    thresholds = {
        row.ticks_withdrawal_above_threshold for row in captures.values()
    }
    assert len(thresholds) > 1

    resolved = get_statistical_preset(
        "ecology-withdrawal-allowance@1"
    ).resolve(("10", "20"))
    assert resolved.control.config.scenario.resources == (
        resolved.treatments[0].config.scenario.resources
    )
    assert resolved.control.config.scenario.resources == (
        resolved.treatments[1].config.scenario.resources
    )

    def _allowance(arm: ResolvedArm) -> int:
        ecological = arm.config.ecological_resources
        assert ecological is not None
        return ecological.nodes[0].withdrawal_allowance_tenths

    assert [
        _allowance(arm) for arm in (resolved.control, *resolved.treatments)
    ] == [0, 10, 20]

    import research_runner.statistical_experiment_composition as composition

    calls = 0
    original = execute_statistical_assignment

    async def counting(
        assignment: ExperimentAssignment,
        endpoint: EndpointSpec,
        expected_config_fingerprint: str,
    ) -> StatisticalRunOutcome:
        nonlocal calls
        calls += 1
        return await original(assignment, endpoint, expected_config_fingerprint)

    monkeypatch.setattr(composition, "execute_statistical_assignment", counting)
    code, document = _run(
        capsys,
        ["statistical", "resume", "--root", str(root), "--code-revision", "abcdef0"],
    )
    assert code == 0
    assert document is not None
    assert calls == 0


def test_science_zero_and_market_zero_with_independent_counts(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    science_spec = _write_spec(
        tmp_path / "science.json",
        preset_id="science-trial-budget@1",
        seeds=[23, 47],
        levels=["4"],
    )
    science_root = tmp_path / "science"
    _run_cli_study(capsys, science_spec, science_root)
    science = _report(capsys, science_root)
    contrast = science["contrasts"][0]
    assert contrast["retained_seeds"] == 2
    assert contrast["difference_mean"] == 0.0
    assert contrast["difference_sample_sd"] == 0.0
    assert contrast["interval_status"] == "zero_sample_variance"
    assert contrast["interval_low"] is None

    manifest = load_frozen_study(science_root / "manifest.json")
    prepared = prepare_statistical_study(
        manifest.spec, resolve_statistical_provenance(code_revision="abcdef0")
    )
    control = _assignment(prepared, "control", 23)
    treatment = _assignment(prepared, "treatment-4", 23)

    async def _inspect_science() -> int:
        async with await SimulationRunner.from_config(
            control.runner_config, run_id=control.run_id
        ) as runner:
            control_facts = runner.engine.detached_objective_facts()
        async with await SimulationRunner.from_config(
            treatment.runner_config, run_id=treatment.run_id
        ) as runner:
            treatment_facts = runner.engine.detached_objective_facts()
        assert control_facts.tick == treatment_facts.tick == 0
        assert control_facts.locations == treatment_facts.locations
        assert control_facts.bodies == treatment_facts.bodies
        assert control_facts.items == treatment_facts.items
        assert control_facts.resources == treatment_facts.resources
        assert control_facts.registrations == treatment_facts.registrations

        async with await SimulationRunner.from_config(
            treatment.runner_config, run_id=treatment.run_id
        ) as runner:
            result = await runner.run()
            export = runner.engine.export_events()
        assert result.stop_reason is RunnerStopReasonCode.MAX_TICKS
        assert sum(
            receipt.event_count for receipt in result.finalized_tick_receipts
        ) == len(export.events)
        return sum(
            1
            for event in export.events
            if isinstance(event.details, ExperimentResolved)
        )

    independent = asyncio.run(_inspect_science())
    assert independent == _scalar(science, "treatment-4", 23)

    market_spec = _write_spec(
        tmp_path / "market.json",
        preset_id="market-exchange@1",
        seeds=[23, 47],
        levels=["on"],
    )
    market_root = tmp_path / "market"
    _run_cli_study(capsys, market_spec, market_root)
    market = _report(capsys, market_root)
    market_contrast = market["contrasts"][0]
    assert market_contrast["difference_mean"] == 0.0
    assert market_contrast["interval_status"] == "zero_sample_variance"

    market_manifest = load_frozen_study(market_root / "manifest.json")
    market_prepared = prepare_statistical_study(
        market_manifest.spec,
        resolve_statistical_provenance(code_revision="abcdef0"),
    )
    market_control = _assignment(market_prepared, "control", 23)
    market_treatment = _assignment(market_prepared, "treatment-on", 23)

    async def _inspect_market() -> int:
        async with await SimulationRunner.from_config(
            market_control.runner_config, run_id=market_control.run_id
        ) as runner:
            control_facts = runner.engine.detached_objective_facts()
        async with await SimulationRunner.from_config(
            market_treatment.runner_config, run_id=market_treatment.run_id
        ) as runner:
            treatment_facts = runner.engine.detached_objective_facts()
            assert control_facts.tick == treatment_facts.tick == 0
            assert control_facts.locations == treatment_facts.locations
            assert control_facts.bodies == treatment_facts.bodies
            assert control_facts.items == treatment_facts.items
            assert control_facts.resources == treatment_facts.resources
            assert control_facts.registrations == treatment_facts.registrations
            market_result = await runner.run()
            market_export = runner.engine.export_events()
        assert sum(
            receipt.event_count
            for receipt in market_result.finalized_tick_receipts
        ) == len(market_export.events)
        return sum(
            1
            for event in market_export.events
            if isinstance(event.details, ExchangeCompleted)
        )

    independent_market = asyncio.run(_inspect_market())
    assert independent_market == _scalar(market, "treatment-on", 23)


def test_protocol_exclusion_with_retained_genuine_zero(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    spec = _write_spec(
        tmp_path / "science-exclusion.json",
        preset_id="science-trial-budget@1",
        seeds=[23, 47],
        levels=["4"],
        exclusions=[
            {
                "arm_id": "treatment-4",
                "seed": 47,
                "reason_code": "protocol_exclusion",
                "reason_detail": "Predeclared science omission.",
            }
        ],
    )
    root = tmp_path / "science-exclusion"
    run_document = _run_cli_study(capsys, spec, root)
    assert run_document["dispositions"]["protocol_excluded"] == 1
    assert run_document["dispositions"]["included"] == 3
    report = _report(capsys, root)
    contrast = report["contrasts"][0]
    assert contrast["retained_seeds"] == 1
    assert contrast["usable_seed_ids"] == [23]
    assert contrast["status"] == "descriptive_only"
    assert contrast["interval_low"] is None
    assert _scalar(report, "treatment-4", 23) == 0
    excluded = _disposition(report, "treatment-4", 47)
    assert excluded["state"] == LedgerState.PROTOCOL_EXCLUDED.value
    assert excluded["exclusion_detail"] == "Predeclared science omission."


def test_commons_stock_coverage_matches_retained_scalar(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    spec = _write_spec(
        tmp_path / "commons-coverage.json",
        preset_id="commons-stock@1",
        seeds=[23, 47],
        levels=["on"],
    )
    root = tmp_path / "commons-coverage"
    _run_cli_study(capsys, spec, root)
    report = _report(capsys, root)
    manifest = load_frozen_study(root / "manifest.json")
    prepared = prepare_statistical_study(
        manifest.spec, resolve_statistical_provenance(code_revision="abcdef0")
    )

    async def _inspect_commons() -> None:
        for arm_id in ("control", "treatment-on"):
            assignment = _assignment(prepared, arm_id, 23)
            async with await SimulationRunner.from_config(
                assignment.runner_config, run_id=assignment.run_id
            ) as runner:
                capture = await run_with_commons_governance_capture(
                    runner, stock_ids=(SHARED_POOL_STOCK_ID,)
                )
            assert capture.status is CommonsGovernanceCaptureStatus.COMPLETE
            assert capture.report is not None
            row = next(
                item
                for item in capture.report.sustainability
                if item.stock_id == SHARED_POOL_STOCK_ID
            )
            assert row.covered_stock_ticks == 64
            assert row.mean_end_stock_over_baseline == pytest.approx(
                float(_scalar(report, arm_id, 23))
            )

    asyncio.run(_inspect_commons())


def test_protocol_exclusion_single_seed_and_deterministic_twin(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    spec = _write_spec(
        tmp_path / "exclusion.json",
        preset_id="commons-stock@1",
        seeds=[23, 47],
        levels=["on"],
        exclusions=[
            {
                "arm_id": "treatment-on",
                "seed": 47,
                "reason_code": "protocol_exclusion",
                "reason_detail": "Predeclared fixture omission.",
            }
        ],
    )
    root = tmp_path / "exclusion"
    run_document = _run_cli_study(capsys, spec, root)
    assert run_document["dispositions"]["protocol_excluded"] == 1
    assert run_document["dispositions"]["included"] == 3
    report = _report(capsys, root)
    contrast = report["contrasts"][0]
    assert contrast["retained_seeds"] == 1
    assert contrast["usable_seed_ids"] == [23]
    assert contrast["dropped_seeds"] == 1
    assert contrast["status"] == "descriptive_only"
    assert contrast["interval_low"] is None
    excluded = _disposition(report, "treatment-on", 47)
    assert excluded["state"] == LedgerState.PROTOCOL_EXCLUDED.value
    assert excluded["exclusion_detail"] == "Predeclared fixture omission."

    single_spec = _write_spec(
        tmp_path / "single.json",
        preset_id="commons-stock@1",
        seeds=[23],
        levels=["on"],
    )
    single_a = tmp_path / "single-a"
    single_b = tmp_path / "single-b"
    _run_cli_study(capsys, single_spec, single_a)
    _run_cli_study(capsys, single_spec, single_b)
    single_report = _report(capsys, single_a)
    _report(capsys, single_b)
    assert single_report["contrasts"][0]["status"] == "descriptive_only"
    assert single_report["contrasts"][0]["interval_low"] is None

    assert (single_a / "manifest.json").read_bytes() == (
        single_b / "manifest.json"
    ).read_bytes()
    cells_a = {
        path.name: path.read_bytes()
        for path in (single_a / "cells").glob("*.json")
    }
    cells_b = {
        path.name: path.read_bytes()
        for path in (single_b / "cells").glob("*.json")
    }
    assert cells_a == cells_b
    report_a = {
        path.name: path.read_bytes()
        for path in (single_a / "reports").glob("*.json")
    }
    report_b = {
        path.name: path.read_bytes()
        for path in (single_b / "reports").glob("*.json")
    }
    assert report_a == report_b
