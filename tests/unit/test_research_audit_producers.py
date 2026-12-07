# mypy: ignore-errors
"""Audit binding for direct and post-run V4 producer entry points."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.civilization_benchmark_models import (
    V3BenchmarkCoverage,
    V3BenchmarkEvidenceAvailability,
    V3BenchmarkExecutionStatus,
    V3BenchmarkLane,
    V3BenchmarkPhenomenon,
    V3BenchmarkProfile,
    V3BenchmarkRunResult,
)
from experiments.observer_comparison_capture import (
    ComparisonCaptureEvidence,
    ComparisonCaptureResult,
)
from experiments.observer_culture_knowledge_capture import CultureKnowledgeCapture
from experiments.path_dependence_runner import (
    PathDependenceBatchRunner,
    PathDependenceExecutionContext,
)
from experiments.path_dependence_scenario import historical_contingency_scenario
from research_runner.civilization_benchmark_composition import (
    BenchmarkSelectionItem,
    execute_selection,
)
from research_runner.civilization_composition import (
    CivilizationProducerOptions,
    finalize_civilization_capture,
)
from research_runner.observer_comparison_composition import (
    publish_observer_comparison_capture,
    run_and_publish_observer_comparison,
)
from research_runner.observer_culture_knowledge_composition import (
    publish_observer_culture_knowledge,
    run_and_publish_observer_culture_knowledge,
)
from research_runner.observer_institutions_composition import (
    InstitutionProducerOptions,
    publish_observer_institutions,
)
from simulation.branch_service import rematerialize_snapshot
from simulation.civilization_capture import CivilizationCaptureOptions
from simulation.civilization_models import CivilizationPublicationRef
from simulation.clock import Tick
from simulation.engine import WorldEngine
from simulation.fork_checkpoint import RunnerForkCheckpoint
from simulation.models import RunId
from simulation.observer_culture_knowledge import CultureTerminalProof
from simulation.persistence import SnapshotId
from simulation.research_audit import (
    ResearchAuditFinality,
    ResearchAuditOutcome,
    ResearchAuditWorkflowKind,
)
from simulation.runner import RunnerDependencyFactories
from simulation.runner_models import RunnerStopReasonCode, SimulationRunnerResult

pytestmark = pytest.mark.unit


class _RecordingWriter:
    def __init__(self) -> None:
        self.starts: list[object] = []
        self.detached: list[dict[str, object]] = []
        self.finishes: list[dict[str, object]] = []
        self.reports: list[dict[str, object]] = []

    def begin(self, assignment: object) -> object:
        start = object()
        self.starts.append((start, assignment))
        return start

    def finish(self, start: object, **kwargs: object) -> None:
        self.finishes.append({"start": start, **kwargs})

    def begin_detached(self, **kwargs: object) -> object:
        start = object()
        self.detached.append({"start": start, **kwargs})
        return start

    def publish_report(self, start: object, **kwargs: object) -> None:
        self.reports.append({"start": start, **kwargs})


def _result(run_id: str, *, ticks: int = 0) -> SimulationRunnerResult:
    return SimulationRunnerResult(
        run_id=RunId(run_id),
        ticks_committed=ticks,
        stop_reason=RunnerStopReasonCode.MAX_TICKS,
        attempt_receipts=(),
    )


def _runner(run_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        config=SimpleNamespace(seed=7),
        run_id=RunId(run_id),
    )


@pytest.mark.asyncio
async def test_culture_direct_run_binds_start_and_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_runner import observer_culture_knowledge_composition as module

    captured = SimpleNamespace(
        result=_result("run-culture"),
        status="disabled",
        reason_code="capture_disabled",
        capture=None,
    )

    async def _capture(runner: object, options: object) -> object:
        del runner, options
        return captured

    monkeypatch.setattr(module, "run_with_culture_knowledge_capture", _capture)
    writer = _RecordingWriter()
    outcome = await run_and_publish_observer_culture_knowledge(
        _runner("run-culture"),
        replay=object(),
        root=None,
        options=None,
        audit_writer=writer,
    )
    assert outcome["status"] == "disabled"
    assert len(writer.starts) == 1
    assert writer.finishes[0]["outcome"] is ResearchAuditOutcome.COMPLETED
    assert writer.finishes[0]["finality"] is ResearchAuditFinality.NATIVE_TERMINAL


@pytest.mark.asyncio
async def test_culture_direct_run_default_off_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = SimpleNamespace(
        result=_result("run-culture"),
        status="disabled",
        reason_code="capture_disabled",
        capture=None,
    )

    async def _capture(runner: object, options: object) -> object:
        del runner, options
        return captured

    from research_runner import observer_culture_knowledge_composition as module

    monkeypatch.setattr(module, "run_with_culture_knowledge_capture", _capture)
    outcome = await run_and_publish_observer_culture_knowledge(
        _runner("run-culture"),
        replay=object(),
        root=None,
        options=None,
    )
    assert outcome == {"status": "disabled", "reason": "culture_knowledge_disabled"}


@pytest.mark.asyncio
async def test_culture_direct_run_audits_native_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_runner import observer_culture_knowledge_composition as module

    async def _capture(runner: object, options: object) -> object:
        del runner, options
        raise RuntimeError("boom")

    monkeypatch.setattr(module, "run_with_culture_knowledge_capture", _capture)
    writer = _RecordingWriter()
    with pytest.raises(RuntimeError):
        await run_and_publish_observer_culture_knowledge(
            _runner("run-culture"),
            replay=object(),
            root=None,
            options=None,
            audit_writer=writer,
        )
    assert len(writer.finishes) == 1
    assert writer.finishes[0]["outcome"] is ResearchAuditOutcome.FAILED
    assert writer.finishes[0]["finality"] is ResearchAuditFinality.RETRYABLE


@pytest.mark.asyncio
async def test_culture_publication_binds_snapshot_to_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_runner import observer_culture_knowledge_composition as module

    proof = CultureTerminalProof(
        boundary=1,
        predecessor_commit_hash="0" * 64,
        state_revision=0,
        event_count=0,
    )
    monkeypatch.setattr(module, "_verified_terminal", lambda capture: proof)

    class _Replay:
        async def head(self, run_id: object) -> object:
            del run_id
            return SimpleNamespace(next_tick=Tick(1), last_commit_hash=None)

        async def read_verified_event_prefix(self, *args: object, **kwargs: object):
            del args, kwargs
            return ()

    monkeypatch.setattr(
        module,
        "compile_culture_knowledge",
        lambda *args, **kwargs: SimpleNamespace(projections=()),
    )
    capture = CultureKnowledgeCapture(
        run_id="run-culture",
        terminal_boundary=1,
        result=_result("run-culture", ticks=1),
        samples=(),
        failed_boundaries=(),
        ideology=None,
        religion=None,
        ideology_codebook=None,
        religion_study=None,
        status="disabled",
        reason_code=None,
    )
    publication = SimpleNamespace(publish=lambda manifest: None)
    writer = _RecordingWriter()
    outcome = await publish_observer_culture_knowledge(
        capture,
        _Replay(),
        publication,
        audit_writer=writer,
    )
    assert outcome["status"] == "published"
    assert len(writer.detached) == 1
    assert len(writer.reports) == 1
    assert writer.reports[0]["method_id"] == "observer-culture-knowledge"


@pytest.mark.asyncio
async def test_comparison_direct_run_binds_start_and_finish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_runner import observer_comparison_composition as module

    captured = SimpleNamespace(
        result=_result("run-comparison"),
        status="disabled",
        reason_code="capture_disabled",
        evidence=None,
    )

    async def _capture(runner: object, *, capture: bool) -> object:
        del runner, capture
        return captured

    monkeypatch.setattr(module, "run_with_observer_comparison_capture", _capture)
    writer = _RecordingWriter()
    outcome = await run_and_publish_observer_comparison(
        _runner("run-comparison"),
        replay=object(),
        root=None,
        audit_writer=writer,
    )
    assert outcome["status"] == "disabled"
    assert len(writer.starts) == 1
    assert writer.finishes[0]["outcome"] is ResearchAuditOutcome.COMPLETED


@pytest.mark.asyncio
async def test_comparison_publication_binds_each_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_runner import observer_comparison_composition as module

    monkeypatch.setattr(module, "_terminal_boundary", lambda captured: 0)

    class _Replay:
        async def head(self, run_id: object) -> object:
            del run_id
            return SimpleNamespace(next_tick=Tick(0), last_commit_hash=None)

        async def read_verified_event_prefix(self, *args: object, **kwargs: object):
            del args, kwargs
            return ()

    def _snapshot(view: str) -> SimpleNamespace:
        return SimpleNamespace(
            view=SimpleNamespace(value=view),
            schema_version="observer-comparison-v1",
            revision="a" * 64,
            method_version="1",
            coverage=SimpleNamespace(
                coverage=SimpleNamespace(value="complete"),
                observed=1,
                expected=1,
            ),
        )

    monkeypatch.setattr(
        module,
        "publish_observer_comparison",
        lambda **kwargs: (
            SimpleNamespace(revision="a" * 64),
            SimpleNamespace(revision="b" * 64),
        ),
    )
    monkeypatch.setattr(
        module,
        "build_observer_comparison_snapshots",
        lambda evidence: SimpleNamespace(
            objective=_snapshot("objective"),
            researcher=_snapshot("researcher"),
        ),
    )
    monkeypatch.setattr(
        module,
        "encode_comparison_snapshot",
        lambda snapshot: f"payload-{snapshot.view.value}".encode(),
    )
    evidence = ComparisonCaptureEvidence(
        run_id="run-comparison",
        head_boundary=0,
        predecessor_commit_hash=None,
        frames=(),
        batches=(),
        seal_reason="sealed",
    )
    captured = ComparisonCaptureResult(
        result=_result("run-comparison"),
        status="captured",
        evidence=evidence,
    )
    publisher = SimpleNamespace(publish=lambda publication: None)
    writer = _RecordingWriter()
    outcome = await publish_observer_comparison_capture(
        captured,
        _Replay(),
        publisher,
        audit_writer=writer,
    )
    assert outcome["status"] == "published"
    assert len(writer.detached) == 2
    assert len(writer.reports) == 2
    assert {
        report["method_id"] for report in writer.reports
    } == {
        "observer-comparison-objective",
        "observer-comparison-researcher",
    }


@pytest.mark.asyncio
async def test_institutions_post_run_binds_report_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from research_runner import observer_institutions_composition as module

    async def _verify_terminal(*args: object, **kwargs: object):
        del args, kwargs
        return ("run-institutions", 2, "c" * 64)

    async def _bounded_events(*args: object, **kwargs: object):
        del args, kwargs
        return ()

    publication = SimpleNamespace(
        rows=(),
        client_revision="revision-1",
        schema_version="observer-institutions-v1",
    )
    monkeypatch.setattr(module, "_verify_terminal", _verify_terminal)
    monkeypatch.setattr(module, "_bounded_events", _bounded_events)
    monkeypatch.setattr(
        module,
        "build_completed_run_organization_harvest",
        lambda *args, **kwargs: SimpleNamespace(
            owner_rows=(), window_ticks=(), assignment=object()
        ),
    )
    monkeypatch.setattr(
        module,
        "build_organization_harvest_result",
        lambda harvest: SimpleNamespace(snapshot=object(), snapshot_digest="d" * 64),
    )
    monkeypatch.setattr(
        module,
        "build_observer_institutions_publication",
        lambda **kwargs: publication,
    )
    monkeypatch.setattr(
        module,
        "create_institution_writer",
        lambda root: SimpleNamespace(publish=lambda value: None),
    )
    monkeypatch.setattr(
        module, "encode_institutions_publication", lambda value: b"payload"
    )
    monkeypatch.setattr(
        module, "institutions_publication_digest", lambda value: "e" * 64
    )
    writer = _RecordingWriter()
    outcome = await publish_observer_institutions(
        _result("run-institutions", ticks=2),
        SimpleNamespace(),
        InstitutionProducerOptions(root=tmp_path / "store"),
        audit_writer=writer,
    )
    assert outcome["status"] == "published"
    assert len(writer.detached) == 1
    assert len(writer.reports) == 1
    assert writer.detached[0]["workflow_kind"] is ResearchAuditWorkflowKind.GROUPED
    assert len(writer.reports[0]["native_input_digest"]) == 64


@pytest.mark.asyncio
async def test_civilization_post_run_binds_report_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from research_runner import civilization_composition as module

    class _Publisher:
        async def publish_boundary(self, publication_id: str, boundary: object) -> None:
            del publication_id, boundary

        async def seal_catalogue(
            self, run_id: str, publication_id: str
        ) -> CivilizationPublicationRef:
            del run_id, publication_id
            return CivilizationPublicationRef("publication-1", "a" * 64, "1")

    class _Reader:
        async def catalogue(self, *args: object, **kwargs: object) -> object:
            del args, kwargs
            return object()

    monkeypatch.setattr(
        module, "create_civilization_publisher", lambda root: _Publisher()
    )
    monkeypatch.setattr(module, "create_civilization_reader", lambda root: _Reader())
    monkeypatch.setattr(
        module,
        "compose_civilization_boundary_from_source",
        lambda source, tick: object(),
    )
    source = SimpleNamespace(
        run_id="run-civilization",
        world_id="world-1",
        boundary_ticks=lambda: (1,),
        status=SimpleNamespace(
            record_count=1,
            byte_count=10,
            first_boundary=1,
            last_boundary=1,
        ),
    )
    recorder = SimpleNamespace(source=lambda: source)
    arm = SimpleNamespace(runner_result=_result("run-civilization", ticks=1))
    writer = _RecordingWriter()
    receipt = await finalize_civilization_capture(
        arm,
        recorder,
        CivilizationProducerOptions(
            root=tmp_path / "overlays",
            capture=CivilizationCaptureOptions(enabled=True),
        ),
        audit_writer=writer,
    )
    assert receipt.failure_code is None
    assert len(writer.detached) == 1
    assert len(writer.reports) == 1
    assert writer.reports[0]["method_id"] == "civilization-capture"


async def _materialize(
    checkpoint: RunnerForkCheckpoint, child_run: RunId
) -> WorldEngine:
    snapshot = rematerialize_snapshot(
        checkpoint.snapshot,
        child_run_id=child_run,
        snapshot_id=SnapshotId(f"child-{child_run.value}"),
        predecessor_commit_hash=None,
        next_tick=Tick(checkpoint.boundary_tick.value),
    )
    config = checkpoint.config
    return WorldEngine.restore_from_snapshot(
        snapshot,
        population_lifecycle=config.population_lifecycle,
        new_agent_initialization=config.new_agent_initialization,
        kinship_spec=config.kinship,
        environmental_dynamics=config.environmental_dynamics,
        artifacts_enabled=config.artifacts_enabled,
    )


@pytest.mark.asyncio
async def test_path_dependence_grouped_run_binds_batch_attempt() -> None:
    spec = historical_contingency_scenario(profile="smoke")
    writer = _RecordingWriter()
    summary = await PathDependenceBatchRunner().run(
        spec,
        PathDependenceExecutionContext(
            factories=RunnerDependencyFactories(),
            materialize_engine=_materialize,
            source_identity="audit-producer-test",
        ),
        audit_writer=writer,
    )
    assert summary.completed_count == 2
    assert len(writer.starts) == 1
    assert writer.finishes[0]["outcome"] is ResearchAuditOutcome.COMPLETED
    assert writer.finishes[0]["finality"] is ResearchAuditFinality.NATIVE_TERMINAL


@pytest.mark.asyncio
async def test_benchmark_selection_binds_each_attempt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from research_runner import civilization_benchmark_composition as module

    monkeypatch.setattr(
        module, "_independent_case_config", lambda item: SimpleNamespace()
    )
    monkeypatch.setattr(
        module, "runner_config_fingerprint", lambda config: "f" * 64
    )

    async def _execute(recipe: object, context: object) -> V3BenchmarkRunResult:
        del context
        return V3BenchmarkRunResult(
            scenario_id="v3-bench-01-blank-slate",
            lane=V3BenchmarkLane.RESEARCH,
            execution_status=V3BenchmarkExecutionStatus.COMPLETED,
            declared_horizon=1,
            ticks_committed=1,
            coverage=V3BenchmarkCoverage.EXERCISED,
            evidence=V3BenchmarkEvidenceAvailability.COMPLETE,
            phenomenon=V3BenchmarkPhenomenon.UNKNOWN,
            checks=(),
        )

    monkeypatch.setattr(module, "execute_civilization_benchmark", _execute)
    item = BenchmarkSelectionItem(
        scenario_id="v3-bench-01-blank-slate",
        lane=V3BenchmarkLane.RESEARCH,
        profile=V3BenchmarkProfile.SMOKE,
        seed=1,
        arm_id="observation",
    )
    writer = _RecordingWriter()
    documents = await execute_selection(
        [item],
        output_root=tmp_path / "benchmark",
        source_identity={"code_revision": "rev"},
        timeout_seconds=5,
        audit_writer=writer,
    )
    assert len(documents) == 1
    assert len(writer.starts) == 1
    assert len(writer.reports) == 1
    assert writer.finishes[0]["outcome"] is ResearchAuditOutcome.COMPLETED
    assert writer.finishes[0]["finality"] is ResearchAuditFinality.NATIVE_TERMINAL


@pytest.mark.asyncio
async def test_benchmark_selection_default_off_is_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from research_runner import civilization_benchmark_composition as module

    monkeypatch.setattr(
        module, "_independent_case_config", lambda item: SimpleNamespace()
    )
    monkeypatch.setattr(
        module, "runner_config_fingerprint", lambda config: "f" * 64
    )

    async def _execute(recipe: object, context: object) -> V3BenchmarkRunResult:
        del context
        return V3BenchmarkRunResult(
            scenario_id="v3-bench-01-blank-slate",
            lane=V3BenchmarkLane.RESEARCH,
            execution_status=V3BenchmarkExecutionStatus.COMPLETED,
            declared_horizon=1,
            ticks_committed=1,
            coverage=V3BenchmarkCoverage.EXERCISED,
            evidence=V3BenchmarkEvidenceAvailability.COMPLETE,
            phenomenon=V3BenchmarkPhenomenon.UNKNOWN,
            checks=(),
        )

    monkeypatch.setattr(module, "execute_civilization_benchmark", _execute)
    item = BenchmarkSelectionItem(
        scenario_id="v3-bench-01-blank-slate",
        lane=V3BenchmarkLane.RESEARCH,
        profile=V3BenchmarkProfile.SMOKE,
        seed=1,
        arm_id="observation",
    )
    documents = await execute_selection(
        [item],
        output_root=tmp_path / "benchmark-default",
        source_identity={"code_revision": "rev"},
        timeout_seconds=5,
    )
    assert len(documents) == 1
