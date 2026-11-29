"""Network-free integration: record then exact replay via RecordingLLMProvider."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.fakes.llm import FakeClock, FakeLLMProvider, ScriptedSuccess

from llm.errors import LLMError, LLMErrorCode
from llm.models import (
    FinishReason,
    LLMMessage,
    LLMRequest,
    LLMRequestContext,
    LLMResultMetadata,
    MessageRole,
    StructuredOutput,
    StructuredOutputMode,
)
from llm.recording.provider import RecordingLLMProvider, RecordingMode
from llm.recording.store import FilesystemRecordingStore, LookupMode

pytestmark = pytest.mark.integration


class _Decision(StructuredOutput):
    kind: str
    confidence: float


def _request(
    *,
    llm_request_id: str = "req-1",
    component: str | None = "reconstructive_memory",
    content: str = "recall-evidence",
) -> LLMRequest[_Decision]:
    return LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content=content),),
        response_model=_Decision,
        context=LLMRequestContext(
            run_id="run-integration-1",
            agent_id="agent-1",
            tick=3,
            llm_request_id=llm_request_id,
            component=component,
        ),
    )


def _success() -> ScriptedSuccess:
    return ScriptedSuccess(
        output=_Decision(kind="wait", confidence=0.75),
        metadata=LLMResultMetadata(
            provider_name="fake",
            model_name="scripted",
            finish_reason=FinishReason.STOP,
        ),
    )


def _provider(
    tmp_path: Path,
    *,
    mode: RecordingMode,
    clock: FakeClock,
    inner: FakeLLMProvider,
    lookup_mode: LookupMode = LookupMode.BY_CORRELATION,
) -> RecordingLLMProvider:
    return RecordingLLMProvider(
        inner=inner,
        mode=mode,
        store=FilesystemRecordingStore(tmp_path),
        cache_namespace="run-integration-1",
        lookup_mode=lookup_mode,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        provider_name="fake",
        model_name="scripted",
        monotonic=clock.monotonic,
    )


@pytest.mark.asyncio
async def test_record_then_replay_identical_structured_output(tmp_path: Path) -> None:
    clock = FakeClock(start=1.0)
    record_inner = FakeLLMProvider(clock=clock)
    record_inner.enqueue("req-1", _success())
    recorded = await _provider(
        tmp_path, mode=RecordingMode.RECORD, clock=clock, inner=record_inner
    ).generate(_request())
    assert recorded.output == _Decision(kind="wait", confidence=0.75)
    assert len(record_inner.calls()) == 1

    replay_inner = FakeLLMProvider(clock=clock)
    replayed = await _provider(
        tmp_path, mode=RecordingMode.REPLAY, clock=clock, inner=replay_inner
    ).generate(_request())
    assert replayed.output == recorded.output
    assert len(replay_inner.calls()) == 0


@pytest.mark.asyncio
async def test_replay_miss_fails_closed(tmp_path: Path) -> None:
    clock = FakeClock()
    with pytest.raises(LLMError) as exc_info:
        await _provider(
            tmp_path,
            mode=RecordingMode.REPLAY,
            clock=clock,
            inner=FakeLLMProvider(clock=clock),
        ).generate(_request(llm_request_id="missing"))
    assert exc_info.value.code is LLMErrorCode.CONFIGURATION


@pytest.mark.asyncio
async def test_replay_component_mismatch_fails_closed(tmp_path: Path) -> None:
    clock = FakeClock()
    inner = FakeLLMProvider(clock=clock)
    inner.enqueue("req-1", _success())
    await _provider(
        tmp_path, mode=RecordingMode.RECORD, clock=clock, inner=inner
    ).generate(_request(component="reconstructive_memory"))

    with pytest.raises(LLMError) as exc_info:
        await _provider(
            tmp_path,
            mode=RecordingMode.REPLAY,
            clock=clock,
            inner=FakeLLMProvider(clock=clock),
        ).generate(_request(component="reflection"))
    assert exc_info.value.code is LLMErrorCode.CONFIGURATION


@pytest.mark.asyncio
async def test_replay_schema_digest_mismatch_fails_closed(tmp_path: Path) -> None:
    class _Drifted(StructuredOutput):
        kind: str
        confidence: float
        tag: str = "x"

    clock = FakeClock()
    inner = FakeLLMProvider(clock=clock)
    inner.enqueue("req-1", _success())
    await _provider(
        tmp_path, mode=RecordingMode.RECORD, clock=clock, inner=inner
    ).generate(_request())

    drifted = LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content="recall-evidence"),),
        response_model=_Drifted,
        context=LLMRequestContext(
            run_id="run-integration-1",
            agent_id="agent-1",
            tick=3,
            llm_request_id="req-1",
            component="reconstructive_memory",
        ),
    )
    with pytest.raises(LLMError) as exc_info:
        await _provider(
            tmp_path,
            mode=RecordingMode.REPLAY,
            clock=clock,
            inner=FakeLLMProvider(clock=clock),
        ).generate(drifted)
    assert exc_info.value.code is LLMErrorCode.CONFIGURATION



@pytest.mark.asyncio
async def test_routed_record_and_replay_agree_without_transport(
    tmp_path: Path,
) -> None:
    from llm.models import LLMResult
    from llm.routing import CognitiveModelTask, ModelRouter, ModelRoutingSpec

    router = ModelRouter(
        base_model="base-model",
        spec=ModelRoutingSpec(
            models=(
                (CognitiveModelTask.PLANNING, "plan-model"),
                (CognitiveModelTask.REFLECTION, "reflect-model"),
            )
        ),
    )

    class _Provider:
        def __init__(self) -> None:
            self.calls = 0

        async def generate(self, request):  # type: ignore[no-untyped-def]
            self.calls += 1
            model = router.resolve(request.context.component).model_name
            return LLMResult(
                output=_Decision(kind="wait", confidence=0.5),
                metadata=LLMResultMetadata(
                    provider_name="routed_fake",
                    model_name=model,
                    finish_reason=FinishReason.STOP,
                ),
            )

    store = FilesystemRecordingStore(tmp_path)
    record = RecordingLLMProvider(
        inner=_Provider(),
        mode=RecordingMode.RECORD,
        store=store,
        cache_namespace="routed-run",
        lookup_mode=LookupMode.BY_CACHE_KEY,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        provider_name="routed_fake",
        model_name="base-model",
        monotonic=FakeClock(start=1.0).monotonic,
        model_router=router,
    )
    planning = _request(llm_request_id="req-plan", component="prospective")
    reflection = _request(llm_request_id="req-reflect", component="reflection")
    first = await record.generate(planning)
    second_model = await record.generate(reflection)
    assert first.metadata.model_name == "plan-model"
    assert second_model.metadata.model_name == "reflect-model"

    class _NoTransport:
        calls = 0

        async def generate(self, request):  # type: ignore[no-untyped-def]
            type(self).calls += 1
            raise AssertionError("replay must not call transport")

    replay = RecordingLLMProvider(
        inner=_NoTransport(),
        mode=RecordingMode.REPLAY,
        store=FilesystemRecordingStore(tmp_path),
        cache_namespace="routed-run",
        lookup_mode=LookupMode.BY_CACHE_KEY,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        provider_name="routed_fake",
        model_name="base-model",
        monotonic=FakeClock(start=1.0).monotonic,
        model_router=router,
        require_exact_replay=True,
    )
    replay_first = await replay.generate(planning)
    replay_second = await replay.generate(reflection)
    assert replay_first.output == first.output
    assert replay_first.metadata.model_name == "plan-model"
    assert replay_second.output == second_model.output
    assert replay_second.metadata.model_name == "reflect-model"
    assert _NoTransport.calls == 0
