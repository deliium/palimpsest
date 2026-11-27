# mypy: ignore-errors
"""Opt-in ideology-like systems capture lifecycle and scientific parity."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from agents.models import AgentId
from experiments.catalog import base_runner_config_from_scenario
from experiments.ideology_like_systems_capture import (
    _run_and_collect,
    run_with_ideology_like_systems_capture,
)
from memory.belief_formation import DEFAULT_BELIEF_FORMATION_POLICY
from memory.beliefs import (
    BeliefEvidenceBundle,
    BeliefEvidenceContribution,
    BeliefRevisionRequest,
    BeliefValueKind,
    ClaimSubject,
    ClaimSubjectKind,
    ClaimValue,
    EvidenceStance,
    SemanticClaim,
)
from memory.models import MemoryId
from simulation.ideology_belief_evidence import (
    BeliefThemeCodebook,
    BeliefThemeSelector,
    IdeologyBeliefEvidenceError,
)
from simulation.models import RunId
from simulation.runner import SimulationRunner
from simulation.runner_models import (
    RUNNER_SCHEMA_VERSION_V56,
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    RunnerAttemptReceipt,
    RunnerAttemptStatus,
    RunnerStopPolicy,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    V4CapabilityFlags,
    WorldScenarioSpec,
)
from tests.simulation_helpers import alive_body, make_location, make_weather
from world.identifiers import WorldId, WorldRevision
from world.models import default_physical_rules

pytestmark = pytest.mark.unit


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


def _config(*, max_ticks: int = 32) -> SimulationRunnerConfig:
    body = alive_body("body-1")
    agent_id = AgentId("agent-1")
    return replace(
        base_runner_config_from_scenario(
            seed=11,
            stochastic_identity="cmp-v4-ideology-capture",
            scenario=WorldScenarioSpec(
                world_id=WorldId("world-v4-ideology-capture"),
                revision=WorldRevision(0),
                physical_rules=default_physical_rules(),
                locations=(make_location(),),
                bodies=(body,),
                weather=(make_weather(),),
            ),
            agents=(
                AgentRunnerSpec(
                    agent_id=agent_id,
                    entity_id=body.entity_id,
                    cognition=AgentCognitionSpec(agent_id=agent_id),
                ),
            ),
            max_ticks=max_ticks,
        ),
        schema_version=RUNNER_SCHEMA_VERSION_V56,
        mortality_mode=MortalityMode.DISABLED,
        stop_policy=RunnerStopPolicy(
            max_ticks=max_ticks, stop_on_all_agents_terminal=False
        ),
        v4_capability_flags=V4CapabilityFlags(),
    )


async def _seed_belief(runner: SimulationRunner) -> None:
    claim = SemanticClaim(
        subject=ClaimSubject(
            kind=ClaimSubjectKind.CONCEPT, concept="capture-seed"
        ),
        predicate="value",
        value=ClaimValue(kind=BeliefValueKind.TEXT, text_value="present"),
    )
    for bundle in runner._agents:
        await bundle.bundle.belief.revise(
            BeliefRevisionRequest(
                owner_id=bundle.runtime.agent_id,
                operation_id=f"capture-seed-{bundle.runtime.agent_id.value}",
                logical_tick=0,
                claim=claim,
                evidence=BeliefEvidenceBundle(
                    supporting=(
                        BeliefEvidenceContribution(
                            memory_id=MemoryId("m-capture-a"),
                            stance=EvidenceStance.SUPPORTING,
                            contribution=0.25,
                            ordinal=0,
                            lineage_root_id=MemoryId("m-capture-a"),
                        ),
                        BeliefEvidenceContribution(
                            memory_id=MemoryId("m-capture-b"),
                            stance=EvidenceStance.SUPPORTING,
                            contribution=0.25,
                            ordinal=1,
                            lineage_root_id=MemoryId("m-capture-b"),
                        ),
                    ),
                    contradicting=(),
                ),
                policy=DEFAULT_BELIEF_FORMATION_POLICY.as_ref(),
            )
        )


async def _belief_inventory(runner: SimulationRunner):
    inventory = []
    for bundle in sorted(
        runner._agents, key=lambda item: item.runtime.agent_id.value
    ):
        snapshot = await bundle.bundle.belief.snapshot()
        inventory.append(
            (
                bundle.runtime.agent_id.value,
                tuple(
                    (
                        head.belief_id.value,
                        head.current_revision_id.value,
                        head.activation_state.value,
                    )
                    for head in sorted(snapshot, key=lambda item: item.belief_id.value)
                ),
            )
        )
    return tuple(inventory)


@pytest.mark.asyncio
async def test_capture_false_delegates_without_inspection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2), run_id=RunId("run-ideology-disabled")
    )
    called = False

    async def _fail(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("inspection must not run")

    monkeypatch.setattr(
        SimulationRunner, "export_ideology_belief_boundary", _fail
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(runner)
        assert result.status == "disabled"
        assert result.reason_code == "capture_disabled"
        assert result.report is None
        assert runner.ticks_committed == 2
    assert called is False


@pytest.mark.asyncio
async def test_capture_requires_exact_bool_and_codebook() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=2), run_id=RunId("run-ideology-args")
    )
    async with runner:
        with pytest.raises(TypeError):
            await run_with_ideology_like_systems_capture(
                runner, capture=1, codebook=_codebook()  # type: ignore[arg-type]
            )
        with pytest.raises(ValueError):
            await run_with_ideology_like_systems_capture(
                runner, capture=True, codebook=None
            )


@pytest.mark.asyncio
async def test_unsupported_horizon_delegates_to_ordinary_run() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=16), run_id=RunId("run-ideology-horizon")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "unsupported"
        assert result.reason_code == "horizon_unsupported"
        assert runner.ticks_committed == 16


@pytest.mark.asyncio
async def test_supported_capture_returns_available_known_empty_report() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-available")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "available"
        assert result.report is not None
        report = result.report
        assert len(report.windows) == 1  # type: ignore[attr-defined]
        assert report.windows[0].clusters == ()  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_capture_off_and_on_produce_identical_scientific_result() -> None:
    off_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-parity")
    )
    on_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-parity")
    )
    async with off_runner:
        off = await run_with_ideology_like_systems_capture(off_runner)
    async with on_runner:
        on = await run_with_ideology_like_systems_capture(
            on_runner, capture=True, codebook=_codebook()
        )
    assert off.result == on.result


@pytest.mark.asyncio
async def test_prefix_seals_after_exporter_error_and_science_continues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = SimulationRunner.export_ideology_belief_boundary

    async def _flaky(
        self: SimulationRunner, *, codebook: BeliefThemeCodebook
    ) -> object:
        if self.ticks_committed >= 40:
            raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")
        return await real(self, codebook=codebook)

    monkeypatch.setattr(
        SimulationRunner, "export_ideology_belief_boundary", _flaky
    )
    runner = await SimulationRunner.from_config(
        _config(max_ticks=48), run_id=RunId("run-ideology-seal")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "partial"
        assert result.reason_code == "ideology_belief_evidence_quota"
        assert runner.ticks_committed == 48
        assert result.report is not None
        assert len(result.report.windows) == 1  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_cap_after_one_usable_window_is_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.ideology_like_systems_capture as capture

    monkeypatch.setattr(capture, "MAX_IDEOLOGY_LIKE_ATOMIC_ROWS", 70)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=64), run_id=RunId("run-ideology-cap")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "partial"
        assert result.reason_code == "capture_cap"
        assert runner.ticks_committed == 64
        assert result.report is not None
        assert len(result.report.windows) == 1  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_baseline_export_failure_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _fail(*args: object, **kwargs: object) -> object:
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")

    monkeypatch.setattr(
        SimulationRunner, "export_ideology_belief_boundary", _fail
    )
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-baseline-fail")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "unavailable"
        assert result.reason_code == "ideology_belief_evidence_quota"
        assert result.report is None


@pytest.mark.asyncio
async def test_cap_before_first_window_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import experiments.ideology_like_systems_capture as capture

    monkeypatch.setattr(capture, "MAX_IDEOLOGY_LIKE_ATOMIC_ROWS", 4)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-cap-zero")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "unavailable"
        assert result.report is None


@pytest.mark.asyncio
async def test_native_cancellation_returns_original_result_without_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _cancelled(self: SimulationRunner) -> RunnerAttemptReceipt:
        return RunnerAttemptReceipt(
            tick=0,
            status=RunnerAttemptStatus.FINALIZED,
            submission_count=0,
            finalized_count=0,
            stop_reason=RunnerStopReasonCode.CANCELLED,
        )

    monkeypatch.setattr(SimulationRunner, "run_tick", _cancelled)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-cancel")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "unavailable"
        assert result.reason_code == "run_cancelled"
        assert result.report is None
        assert result.result.stop_reason is RunnerStopReasonCode.CANCELLED


@pytest.mark.asyncio
async def test_raised_cancellation_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _cancel(*args: object, **kwargs: object) -> object:
        raise asyncio.CancelledError

    monkeypatch.setattr(
        SimulationRunner, "export_ideology_belief_boundary", _cancel
    )
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-raise-cancel")
    )
    async with runner:
        with pytest.raises(asyncio.CancelledError):
            await _run_and_collect(
                runner, capture=True, codebook=_codebook()
            )


@pytest.mark.asyncio
async def test_builder_failure_is_report_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from analysis import ideology_like_systems as systems

    def _fail(inputs: object) -> object:
        raise systems.IdeologyLikeSystemsError("boom")

    monkeypatch.setattr(
        systems, "build_ideology_like_systems_report", _fail
    )
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-report-error")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "report_error"
        assert result.reason_code == "boom"
        assert result.report is None


@pytest.mark.asyncio
async def test_successful_capture_does_not_change_native_stop_reason() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-stop")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.result.stop_reason is RunnerStopReasonCode.MAX_TICKS


@pytest.mark.asyncio
async def test_aborted_attempt_returns_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _aborted(self: SimulationRunner) -> RunnerAttemptReceipt:
        return RunnerAttemptReceipt(
            tick=0,
            status=RunnerAttemptStatus.ABORTED,
            submission_count=0,
            finalized_count=0,
            stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE,
        )

    monkeypatch.setattr(SimulationRunner, "run_tick", _aborted)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-abort")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "unavailable"
        assert result.reason_code == "scientific_abort"
        assert result.report is None
        assert (
            result.result.stop_reason
            is RunnerStopReasonCode.AUTHORITY_FAILURE
        )


@pytest.mark.asyncio
async def test_injected_capture_failure_preserves_science_and_beliefs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    off_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-failure-parity")
    )
    failed_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-failure-parity")
    )
    await _seed_belief(off_runner)
    await _seed_belief(failed_runner)

    async def _fail(*args: object, **kwargs: object) -> object:
        raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")

    monkeypatch.setattr(
        SimulationRunner, "export_ideology_belief_boundary", _fail
    )
    async with off_runner:
        off = await run_with_ideology_like_systems_capture(off_runner)
        off_inventory = await _belief_inventory(off_runner)
    async with failed_runner:
        failed = await run_with_ideology_like_systems_capture(
            failed_runner, capture=True, codebook=_codebook()
        )
        failed_inventory = await _belief_inventory(failed_runner)

    assert failed.status == "unavailable"
    assert failed.reason_code == "ideology_belief_evidence_quota"
    assert off.result == failed.result
    assert off_inventory == failed_inventory


@pytest.mark.asyncio
async def test_capture_does_not_export_runtime_checkpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("capture must not export runtime checkpoints")

    monkeypatch.setattr(SimulationRunner, "export_runtime_checkpoint", _fail)
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-no-checkpoint")
    )
    async with runner:
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "available"


class _BaselineSink:
    def __init__(self) -> None:
        self.frames: list[int] = []

    def capture(self, frame: object) -> None:
        self.frames.append(frame.boundary_tick)  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_capture_preserves_baseline_sink_publication_count() -> None:
    off_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-baseline-sink")
    )
    on_runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-baseline-sink")
    )
    off_sink = _BaselineSink()
    on_sink = _BaselineSink()
    off_runner.set_cultural_boundary_sink(off_sink)
    on_runner.set_cultural_boundary_sink(on_sink)
    async with off_runner:
        await off_runner.initialize_finalized_boundary()
        off = await run_with_ideology_like_systems_capture(off_runner)
    async with on_runner:
        await on_runner.initialize_finalized_boundary()
        on = await run_with_ideology_like_systems_capture(
            on_runner, capture=True, codebook=_codebook()
        )
    assert on.status == "available"
    assert off.result == on.result
    assert off_sink.frames == on_sink.frames


@pytest.mark.asyncio
async def test_capture_tolerates_preexisting_finalized_boundary() -> None:
    runner = await SimulationRunner.from_config(
        _config(max_ticks=32), run_id=RunId("run-ideology-preinitialized")
    )
    async with runner:
        await runner.initialize_finalized_boundary()
        result = await run_with_ideology_like_systems_capture(
            runner, capture=True, codebook=_codebook()
        )
        assert result.status == "available"
        assert result.result.ticks_committed == 32
