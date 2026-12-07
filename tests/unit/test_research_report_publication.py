# mypy: ignore-errors
"""Research-report view contract and immutable store tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from experiments.research_report_publication import (
    ResearchReportPublicationError,
    capture_research_report_views,
)
from memory.beliefs import (
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    SemanticClaim,
)
from persistence.research_report_filesystem import (
    FilesystemResearchReportPublisher,
    FilesystemResearchReportReader,
)
from research_runner.research_report_composition import (
    publish_research_report_views,
)
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
)
from simulation.models import RunId
from simulation.religion_like_evidence import (
    ReligionLikeProfile,
    ReligionLikeSelector,
    ReligionLikeStudy,
)
from simulation.research_report_views import (
    RESEARCH_REPORT_VIEW_SCHEMA,
    ResearchReportEvidenceClass,
    ResearchReportFamily,
    ResearchReportRow,
    ResearchReportSection,
    ResearchReportView,
    decode_research_report_view,
    encode_research_report_view,
    research_report_view_revision,
)
from simulation.runner import SimulationRunner
from simulation.runner_models import RunnerStopReasonCode

pytestmark = pytest.mark.unit


def _digest(n: int) -> str:
    return f"{n:064x}"


def _view(
    *,
    run_id: str = "run-1",
    family: ResearchReportFamily = ResearchReportFamily.RESILIENCE,
) -> ResearchReportView:
    section = ResearchReportSection(
        section_id="response",
        evidence_class=ResearchReportEvidenceClass.ANALYTICAL,
        method_id="resilience",
        method_version="1",
        unit="count",
        window_start=0,
        window_end=32,
        eligible=8,
        observed=6,
        excluded=2,
        coverage_reason="partial",
        rows=(
            ResearchReportRow(
                row_id="row-1",
                label="food",
                values=(("retained", "0.75"), ("unit", "ratio")),
                window_start=0,
                window_end=32,
            ),
        ),
    )
    draft = ResearchReportView(
        schema_version=RESEARCH_REPORT_VIEW_SCHEMA,
        revision="0" * 64,
        run_id=run_id,
        family=family,
        boundary=32,
        report_schema="societal-resilience-report-v1",
        report_digest=_digest(1),
        dataset_versions=(("resilience", "1"),),
        dataset_digests=(_digest(2),),
        audit_report_digest=_digest(3),
        window_start=0,
        window_end=32,
        coverage_reason=None,
        sections=(section,),
    )
    return replace(draft, revision=research_report_view_revision(draft))


def test_view_round_trip_is_canonical() -> None:
    view = _view()
    encoded = encode_research_report_view(view)
    assert decode_research_report_view(encoded) == view
    assert research_report_view_revision(view) == view.revision
    with pytest.raises(ValueError):
        encode_research_report_view(replace(view, revision=_digest(9)))


def test_store_keeps_exact_revisions_and_latest_pointer(tmp_path: Path) -> None:
    publisher = FilesystemResearchReportPublisher(tmp_path)
    first = _view()
    publisher.publish(first)
    reader = FilesystemResearchReportReader(tmp_path)
    assert (
        reader.latest_revision("run-1", ResearchReportFamily.RESILIENCE)
        == first.revision
    )
    assert reader.read("run-1", ResearchReportFamily.RESILIENCE) == first

    second = _view(family=ResearchReportFamily.COLLAPSE_RECOVERY)
    publisher.publish(second)
    assert reader.read("run-1", ResearchReportFamily.COLLAPSE_RECOVERY) == second
    assert reader.read("run-1", ResearchReportFamily.RESILIENCE) == first
    assert (
        reader.read(
            "run-1",
            ResearchReportFamily.RESILIENCE,
            revision=first.revision,
        )
        == first
    )


def test_store_rejects_cross_family_read(tmp_path: Path) -> None:
    publisher = FilesystemResearchReportPublisher(tmp_path)
    view = _view()
    publisher.publish(view)
    reader = FilesystemResearchReportReader(tmp_path)
    with pytest.raises(ValueError):
        reader.read(
            "run-1",
            ResearchReportFamily.IDEOLOGY_LIKE,
            revision=view.revision,
        )


def _codebook() -> BeliefThemeCodebook:
    return BeliefThemeCodebook(
        entries=(
            BeliefThemeSelector(
                theme="group_identity",
                issue_id="identity",
                value_id="insider",
                semantic_claim=SemanticClaim(
                    subject=ClaimSubject(
                        kind=ClaimSubjectKind.CONCEPT, concept="identity"
                    ),
                    predicate="value",
                    value=ClaimValue(
                        kind=BeliefValueKind.TEXT, text_value="insider"
                    ),
                ),
            ),
        )
    )


def _religion_study() -> ReligionLikeStudy:
    return ReligionLikeStudy(
        selectors=(
            ReligionLikeSelector("myth", "myths", ("a" * 64,)),
            ReligionLikeSelector(
                "rite",
                "rituals",
                ("timed_gathering", "wait", None, "day", "none", None),
            ),
            ReligionLikeSelector(
                "norm", "norms", ("return_transfer", "give_back", None, None)
            ),
            ReligionLikeSelector(
                "symbol",
                "symbols",
                ("attributive", "red", "stone", "location"),
            ),
        ),
        profiles=(
            ReligionLikeProfile(
                "p",
                ("myth", "rite", "norm", "symbol"),
                ("myths", "rituals", "norms", "symbols"),
                4,
                1,
                2,
                ("myths", "symbols"),
            ),
        ),
    )


def _config(*, max_ticks: int = 4, organizations: bool = False):
    from tests.unit.test_resilience_capture import _v63_config

    config = _v63_config(max_ticks=max_ticks)
    if organizations:
        config = replace(
            config,
            v4_capability_flags=replace(
                config.v4_capability_flags, organizations=True
            ),
        )
    return config


async def _runner(*, max_ticks: int = 4, run_id: str = "run-report"):
    return await SimulationRunner.from_config(
        _config(max_ticks=max_ticks), run_id=RunId(run_id)
    )


@pytest.mark.asyncio
async def test_two_compatible_families_share_one_finalized_run() -> None:
    runner = await _runner(max_ticks=4, run_id="run-report-two")
    async with runner:
        captured = await capture_research_report_views(
            runner,
            families=(
                ResearchReportFamily.RESILIENCE,
                ResearchReportFamily.COLLAPSE_RECOVERY,
            ),
        )
    assert captured.result.ticks_committed == 4
    assert captured.result.stop_reason is RunnerStopReasonCode.MAX_TICKS
    assert {outcome.family for outcome in captured.outcomes} == {
        ResearchReportFamily.RESILIENCE,
        ResearchReportFamily.COLLAPSE_RECOVERY,
    }
    assert len(captured.views) == 2
    for view in captured.views:
        assert view.run_id == "run-report-two"
        assert view.boundary == 4
        assert view.window_end <= view.boundary
        assert view.report_digest
        assert view.dataset_digests
        assert view.sections
        assert decode_research_report_view(
            encode_research_report_view(view)
        ) == view
    assert all(
        outcome.report.run_id == "run-report-two"  # type: ignore[attr-defined]
        for outcome in captured.outcomes
        if outcome.report is not None
    )


@pytest.mark.asyncio
async def test_selection_deduplicates_and_rejects_unsupported() -> None:
    runner = await _runner(max_ticks=16, run_id="run-report-preflight")
    async with runner:
        with pytest.raises(ResearchReportPublicationError) as excinfo:
            await capture_research_report_views(
                runner,
                families=(ResearchReportFamily.RELIGION_LIKE,),
                religion_study=_religion_study(),
            )
        assert excinfo.value.reason_code == "horizon_unsupported"
        assert runner.ticks_committed == 0

    reference = await SimulationRunner.from_config(
        _config(max_ticks=4), run_id=RunId("run-report-dedup")
    )
    async with reference:
        captured = await capture_research_report_views(
            reference,
            families=(
                ResearchReportFamily.COLLAPSE_RECOVERY,
                ResearchReportFamily.COLLAPSE_RECOVERY,
            ),
        )
    assert len(captured.outcomes) == 1


@pytest.mark.asyncio
async def test_collector_failure_seals_only_its_family(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[bool] = []

    async def _boom(*args: object, **kwargs: object) -> object:
        calls.append(True)
        raise RuntimeError("private detail must not leak")

    monkeypatch.setattr(
        "experiments.resilience_capture._sample_boundary", _boom
    )
    runner = await _runner(max_ticks=4, run_id="run-report-isolation")
    async with runner:
        captured = await capture_research_report_views(
            runner,
            families=(
                ResearchReportFamily.RESILIENCE,
                ResearchReportFamily.COLLAPSE_RECOVERY,
            ),
        )
    resilience = captured.outcome(ResearchReportFamily.RESILIENCE)
    collapse = captured.outcome(ResearchReportFamily.COLLAPSE_RECOVERY)
    assert resilience is not None and resilience.view is None
    assert resilience.status == "unavailable"
    assert resilience.reason_code in {"capture_failed", "no_retained_anchor"}
    assert collapse is not None and collapse.view is not None
    assert calls == [True]
    assert captured.result.ticks_committed == 4


@pytest.mark.asyncio
async def test_capture_matches_plain_native_stop_and_count() -> None:
    plain_runner = await _runner(max_ticks=4, run_id="run-report-parity")
    async with plain_runner:
        plain = await plain_runner.run()
    capture_runner = await _runner(max_ticks=4, run_id="run-report-parity")
    async with capture_runner:
        captured = await capture_research_report_views(
            capture_runner,
            families=(
                ResearchReportFamily.RESILIENCE,
                ResearchReportFamily.COLLAPSE_RECOVERY,
            ),
        )
    assert captured.result.ticks_committed == plain.ticks_committed
    assert captured.result.stop_reason is plain.stop_reason
    assert (
        captured.result.final_objective_projection
        == plain.final_objective_projection
    )
    assert len(captured.result.attempt_receipts) == len(plain.attempt_receipts)


@pytest.mark.asyncio
async def test_wrong_sample_anchor_does_not_publish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from simulation.resilience_evidence import ResilienceBoundaryFacts

    real = SimulationRunner.export_resilience_boundary

    async def _wrong_terminal(self: SimulationRunner) -> object:
        facts = await real(self)
        assert type(facts) is ResilienceBoundaryFacts
        if facts.boundary_tick == self.config.stop_policy.max_ticks:
            return replace(facts, boundary_tick=facts.boundary_tick + 1)
        return facts

    monkeypatch.setattr(
        SimulationRunner, "export_resilience_boundary", _wrong_terminal
    )
    runner = await _runner(max_ticks=4, run_id="run-report-wrong-anchor")
    async with runner:
        captured = await capture_research_report_views(
            runner, families=(ResearchReportFamily.RESILIENCE,)
        )
    outcome = captured.outcome(ResearchReportFamily.RESILIENCE)
    assert outcome is not None
    assert outcome.view is None
    assert outcome.status == "unavailable"
    assert outcome.reason_code == "capture_gap"
    assert captured.result.ticks_committed == 4


@pytest.mark.asyncio
async def test_all_five_adapters_capture_from_one_run(tmp_path: Path) -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=64, organizations=True),
        run_id=RunId("run-report-all-five"),
    )
    async with runner:
        captured = await capture_research_report_views(
            runner,
            families=tuple(ResearchReportFamily),
            codebook=_codebook(),
            religion_study=_religion_study(),
        )
    assert captured.result.ticks_committed == 64
    assert {outcome.family for outcome in captured.outcomes} == set(
        ResearchReportFamily
    )
    assert {view.family for view in captured.views} == set(
        ResearchReportFamily
    )
    revisions = publish_research_report_views(tmp_path, captured.views)
    assert revisions == tuple(view.revision for view in captured.views)
    reader = FilesystemResearchReportReader(tmp_path)
    for view in captured.views:
        assert (
            reader.read("run-report-all-five", view.family) == view
        )
