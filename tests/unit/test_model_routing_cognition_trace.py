"""Bounded model-selection capture and cognition-trace-v2 coverage."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from agents.models import AgentId
from llm.models import (
    FinishReason,
    LLMMessage,
    LLMRequest,
    LLMRequestContext,
    LLMResult,
    LLMResultMetadata,
    MessageRole,
    StructuredOutput,
)
from llm.routing import (
    MAX_MODEL_SELECTIONS,
    CognitiveModelTask,
    ModelRouter,
    ModelRoutingSpec,
    ModelSelectionOutcome,
    ModelSelectionPhase,
    RoutedSelectionProvider,
    capture_scope,
)
from simulation.cognition_trace import (
    COGNITION_TRACE_SCHEMA_VERSION,
    COGNITION_TRACE_SCHEMA_VERSION_V2,
    CognitionTraceInvocation,
    InMemoryCognitionTraceRepository,
    export_cognition_trace_invocations,
    maybe_append_cognition_trace,
)
from simulation.cognition_trace_serialization import (
    decode_cognition_trace_invocation,
    encode_cognition_trace_invocation,
)
from simulation.models import RunId
from simulation.runner_models import CognitionTraceSpec


class _Out(StructuredOutput):
    kind: str


class _Inner:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, request: Any) -> LLMResult[Any]:
        self.calls += 1
        return LLMResult(
            output=_Out(kind="ok"),
            metadata=LLMResultMetadata(
                provider_name="fake",
                model_name="plan-model",
                finish_reason=FinishReason.STOP,
            ),
        )


class _Failing:
    async def generate(self, request: Any) -> LLMResult[Any]:
        del request
        raise RuntimeError("provider down")


def _request(component: str | None, index: int) -> LLMRequest[_Out]:
    return LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content="x"),),
        response_model=_Out,
        context=LLMRequestContext(
            run_id="run-1",
            agent_id="agent-1",
            tick=0,
            llm_request_id=f"req-{index}",
            component=component,
        ),
    )


def _router() -> ModelRouter:
    return ModelRouter(
        base_model="base-model",
        spec=ModelRoutingSpec(
            models=((CognitiveModelTask.PLANNING, "plan-model"),)
        ),
    )


@pytest.mark.asyncio
async def test_capture_records_ordinals_outcomes_and_cap() -> None:
    with capture_scope(ModelSelectionPhase.PREPARE) as capture:
        provider = RoutedSelectionProvider(_Inner(), _router())
        await provider.generate(_request("prospective", 0))
        await provider.generate(_request("reflection", 1))
        await provider.generate(_request(None, 2))
        failing = RoutedSelectionProvider(_Failing(), _router())
        with pytest.raises(RuntimeError):
            await failing.generate(_request("prospective", 3))
    rows = capture.snapshot()
    assert [row.ordinal for row in rows] == [0, 1, 2, 3]
    assert [row.phase for row in rows] == [ModelSelectionPhase.PREPARE] * 4
    assert rows[0].task is CognitiveModelTask.PLANNING
    assert rows[0].model_name == "plan-model"
    assert rows[0].explicit_override is True
    assert rows[1].component == "reflection"
    assert rows[1].explicit_override is False
    assert rows[2].component == "other"
    assert rows[3].outcome is ModelSelectionOutcome.PROVIDER_ERROR
    assert capture.truncated is False

    with capture_scope(ModelSelectionPhase.COMPLETE) as capped:
        provider = RoutedSelectionProvider(_Inner(), _router())
        for index in range(MAX_MODEL_SELECTIONS + 1):
            await provider.generate(_request("prospective", index))
    assert len(capped.snapshot()) == MAX_MODEL_SELECTIONS
    assert capped.truncated is True


def _invocation() -> CognitionTraceInvocation:
    from llm.routing import ModelSelectionReceipt

    row = ModelSelectionReceipt(
        ordinal=0,
        phase=ModelSelectionPhase.PREPARE,
        component="prospective",
        task=CognitiveModelTask.PLANNING,
        model_name="plan-model",
        explicit_override=True,
        outcome=ModelSelectionOutcome.STRUCTURED_RESULT,
    )
    return CognitionTraceInvocation(
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=0,
        invocation_id="inv-1",
        stages=(),
        command_kind=None,
        final_confidence=None,
        content_hash="0" * 64,
        model_selections=(row,),
        schema_version=COGNITION_TRACE_SCHEMA_VERSION_V2,
    )


@pytest.mark.asyncio
async def test_capture_reserves_ordinals_before_completion() -> None:
    first_finished = asyncio.Event()
    second_finished = asyncio.Event()

    class _Reordered:
        async def generate(self, request: Any) -> LLMResult[Any]:
            index = int(str(request.context.llm_request_id).rsplit("-", 1)[-1])
            if index == 0:
                await second_finished.wait()
            else:
                second_finished.set()
            first_finished.set()
            return LLMResult(
                output=_Out(kind="ok"),
                metadata=LLMResultMetadata(
                    provider_name="fake",
                    model_name="plan-model",
                    finish_reason=FinishReason.STOP,
                ),
            )

    with capture_scope(ModelSelectionPhase.PREPARE) as capture:
        provider = RoutedSelectionProvider(_Reordered(), _router())
        await asyncio.gather(
            provider.generate(_request("prospective", 0)),
            provider.generate(_request("prospective", 1)),
        )
    rows = capture.snapshot()
    assert [row.ordinal for row in rows] == [0, 1]
    assert all(row.outcome is ModelSelectionOutcome.STRUCTURED_RESULT for row in rows)
    assert first_finished.is_set()


@pytest.mark.asyncio
async def test_closed_capture_ignores_late_completion() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    class _Late:
        async def generate(self, request: Any) -> LLMResult[Any]:
            started.set()
            await release.wait()
            return LLMResult(
                output=_Out(kind="late"),
                metadata=LLMResultMetadata(
                    provider_name="fake",
                    model_name="plan-model",
                    finish_reason=FinishReason.STOP,
                ),
            )

    with capture_scope(ModelSelectionPhase.PREPARE) as capture:
        provider = RoutedSelectionProvider(_Late(), _router())
        task = asyncio.create_task(provider.generate(_request("prospective", 0)))
        await started.wait()
    release.set()
    await task

    rows = capture.snapshot()
    assert len(rows) == 1
    assert rows[0].outcome is ModelSelectionOutcome.PROVIDER_ERROR


@pytest.mark.asyncio
async def test_routed_trace_byte_cap_drops_selection_tail() -> None:
    from llm.routing import ModelSelectionReceipt

    rows = tuple(
        ModelSelectionReceipt(
            ordinal=index,
            phase=ModelSelectionPhase.COMPLETE,
            component="reflection",
            task=CognitiveModelTask.REFLECTION,
            model_name="reflect-model-v1",
            explicit_override=True,
            outcome=ModelSelectionOutcome.STRUCTURED_RESULT,
        )
        for index in range(MAX_MODEL_SELECTIONS)
    )
    repo = InMemoryCognitionTraceRepository()
    stored = await maybe_append_cognition_trace(
        repository=repo,
        spec=CognitionTraceSpec(enabled=True, max_bytes_per_invocation=6000),
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=0,
        invocation_id="inv-routed-cap",
        command_kind="wait",
        model_selections=rows,
        routed=True,
    )
    assert stored is True
    loaded = await repo.get_invocation(
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=0,
        invocation_id="inv-routed-cap",
    )
    assert loaded is not None
    assert loaded.schema_version == COGNITION_TRACE_SCHEMA_VERSION_V2
    assert loaded.model_selections_truncated is True
    assert len(loaded.model_selections) < len(rows)


@pytest.mark.asyncio
async def test_mixed_version_export_preserves_v1_and_v2() -> None:
    repo = InMemoryCognitionTraceRepository()
    legacy = CognitionTraceInvocation(
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=0,
        invocation_id="inv-legacy",
        stages=(),
        command_kind="wait",
        final_confidence=None,
        content_hash="1" * 64,
        schema_version=COGNITION_TRACE_SCHEMA_VERSION,
    )
    await repo.append_invocation(legacy)
    row = _invocation().model_selections[0]
    await maybe_append_cognition_trace(
        repository=repo,
        spec=CognitionTraceSpec(enabled=True),
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=1,
        invocation_id="inv-v2",
        command_kind="wait",
        model_selections=(row,),
        routed=True,
    )
    exported = await export_cognition_trace_invocations(
        repo, run_id=RunId("run-1"), limit=10
    )
    by_version = {item.schema_version: item for item in exported}
    assert set(by_version) == {
        COGNITION_TRACE_SCHEMA_VERSION,
        COGNITION_TRACE_SCHEMA_VERSION_V2,
    }
    assert by_version[COGNITION_TRACE_SCHEMA_VERSION_V2].model_selections == (row,)


def test_v2_round_trip_and_v1_parity() -> None:
    invocation = _invocation()
    payload = encode_cognition_trace_invocation(invocation)
    decoded = decode_cognition_trace_invocation(payload)
    assert decoded.schema_version == COGNITION_TRACE_SCHEMA_VERSION_V2
    assert decoded.model_selections == invocation.model_selections
    assert decoded.model_selections_truncated is False
    assert b"plan-model" in payload
    assert b"candidate" not in payload
    assert b"prompt" not in payload
    assert b"endpoint" not in payload

    legacy = CognitionTraceInvocation(
        run_id=RunId("run-1"),
        agent_id=AgentId("agent-1"),
        tick=0,
        invocation_id="inv-legacy",
        stages=(),
        command_kind=None,
        final_confidence=None,
        content_hash="1" * 64,
        schema_version=COGNITION_TRACE_SCHEMA_VERSION,
    )
    legacy_payload = encode_cognition_trace_invocation(legacy)
    assert b"model_selections" not in legacy_payload
    assert (
        decode_cognition_trace_invocation(legacy_payload).schema_version
        == COGNITION_TRACE_SCHEMA_VERSION
    )
