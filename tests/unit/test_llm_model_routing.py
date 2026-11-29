"""Routed transport and recording agreement tests (V4-53 Task 2)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from llm.errors import LLMError, LLMErrorCode, RoutedReplayIntegrityError
from llm.models import (
    EffectiveOptions,
    FinishReason,
    LLMMessage,
    LLMRequest,
    LLMRequestContext,
    LLMRequestOptions,
    LLMResult,
    LLMResultMetadata,
    MessageRole,
    ProviderDefaults,
    RetryPolicy,
    StructuredOutput,
    StructuredOutputMode,
    resolve_effective_options,
)
from llm.providers.openai_compatible import OpenAICompatibleProvider
from llm.recording.cache_key import (
    derive_cache_key,
    digest_request_messages,
    schema_identity_for,
)
from llm.recording.codec import (
    decode_exchange_record_bytes,
    encode_exchange_record_bytes,
)
from llm.recording.models import (
    ExchangeCorrelation,
    ExchangeEffectiveOptions,
    ExchangeValidation,
    ExchangeValidationStatus,
    LLMExchangeRecord,
    ReplayConsumption,
)
from llm.recording.provider import RecordingLLMProvider, RecordingMode
from llm.recording.store import FilesystemRecordingStore, LookupMode
from llm.replay_guard import ReplayIntegrityGuard
from llm.routing import CognitiveModelTask, ModelRouter, ModelRoutingSpec
from tests.fakes.llm import FakeClock


class _Out(StructuredOutput):
    kind: str


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _router(*, base: str = "base-model", planning: str = "plan-model") -> ModelRouter:
    return ModelRouter(
        base_model=base,
        spec=ModelRoutingSpec(
            models=(
                (CognitiveModelTask.ROUTINE_SOCIAL, "social-model"),
                (CognitiveModelTask.PLANNING, planning),
            )
        ),
    )


def _request(
    *,
    component: str = "prospective",
    model_component: str | None = None,
    llm_request_id: str = "req-1",
    tick: int = 0,
    content: str = "decide",
    options: LLMRequestOptions | None = None,
) -> LLMRequest[_Out]:
    return LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content=content),),
        response_model=_Out,
        context=LLMRequestContext(
            run_id="run-1",
            agent_id="agent-1",
            tick=tick,
            llm_request_id=llm_request_id,
            component=model_component if model_component is not None else component,
        ),
        options=options,
    )


class _EchoProvider:
    def __init__(
        self,
        *,
        model_name: str,
        provider_name: str = "openai_compatible",
        output: _Out | None = None,
    ) -> None:
        self.model_name = model_name
        self.provider_name = provider_name
        self.output = output or _Out(kind="ok")
        self.calls = 0

    async def generate(self, request: LLMRequest[_Out]) -> LLMResult[_Out]:
        self.calls += 1
        return LLMResult(
            output=self.output,
            metadata=LLMResultMetadata(
                provider_name=self.provider_name,
                model_name=self.model_name,
                finish_reason=FinishReason.STOP,
            ),
        )


def _recorder(
    tmp_path: Path,
    *,
    mode: RecordingMode,
    inner: object,
    router: ModelRouter | None,
    lookup_mode: LookupMode = LookupMode.BY_CACHE_KEY,
    exact: bool = False,
    defaults: ProviderDefaults | None = None,
    on_replay: Any = None,
    guard: ReplayIntegrityGuard | None = None,
) -> RecordingLLMProvider:
    return RecordingLLMProvider(
        inner=inner,
        mode=mode,
        store=FilesystemRecordingStore(tmp_path),
        cache_namespace="run-1",
        lookup_mode=lookup_mode,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        provider_name="openai_compatible",
        model_name="base-model",
        monotonic=FakeClock(start=1.0).monotonic,
        defaults=defaults,
        model_router=router,
        require_exact_replay=exact,
        integrity_guard=guard,
        on_replay_consumed=on_replay,
    )


def _expected_key(
    request: LLMRequest[_Out],
    *,
    model_name: str,
    defaults: ProviderDefaults | None = None,
) -> str:
    effective = resolve_effective_options(
        defaults or ProviderDefaults(), request.options
    )
    return derive_cache_key(
        cache_namespace="run-1",
        provider_name="openai_compatible",
        model_name=model_name,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        schema_identity=schema_identity_for(request.response_model),
        prompt=request.prompt,
        request_digest=digest_request_messages(request.messages),
        effective_options=effective,
        agent_id="agent-1",
        component=request.context.component or "",
    )


def _record(
    request: LLMRequest[_Out],
    *,
    model_name: str = "base-model",
    provider_name: str = "openai_compatible",
    options: EffectiveOptions | None = None,
) -> LLMExchangeRecord:
    effective = options or EffectiveOptions()
    return LLMExchangeRecord(
        provider=provider_name,
        model=model_name,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        schema_identity=schema_identity_for(request.response_model),
        prompt=None,
        request_digest=digest_request_messages(request.messages),
        effective_options=ExchangeEffectiveOptions(
            temperature=effective.temperature,
            max_output_tokens=effective.max_output_tokens,
            top_p=effective.top_p,
            seed=effective.seed,
            stop=effective.stop,
        ),
        validation=ExchangeValidation(
            status=ExchangeValidationStatus.VALIDATED, reason_code="validated"
        ),
        response={"kind": "ok"},
        usage=None,
        latency_ms=1,
        correlation=ExchangeCorrelation(
            run_id="run-1",
            agent_id="agent-1",
            tick=request.context.tick,
            llm_request_id=str(request.context.llm_request_id),
        ),
        component=request.context.component or "",
        cache_namespace="run-1",
    )


@pytest.mark.asyncio
async def test_http_route_survives_retry_and_reports_effective_model() -> None:
    bodies: list[dict[str, Any]] = []
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        bodies.append(json.loads(request.content))
        if attempts["count"] == 1:
            return httpx.Response(500, json={"error": "retry"})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": '{"kind":"ok"}'},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    clock = _Clock()
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport, base_url="http://llm.test/v1/")
    provider = OpenAICompatibleProvider(
        base_url="http://llm.test/v1",
        model="base-model",
        mode=StructuredOutputMode.JSON_SCHEMA,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
        client=client,
        retry=RetryPolicy(max_attempts=2, per_attempt_timeout_seconds=5.0),
        model_router=_router(),
    )
    try:
        result = await provider.generate(
            _request(component="theory_of_mind", model_component="theory_of_mind")
        )
        assert attempts["count"] == 2
        assert {body["model"] for body in bodies} == {"social-model"}
        assert result.metadata.model_name == "social-model"

        result = await provider.generate(_request(content="plan"))
        assert result.metadata.model_name == "plan-model"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_recorder_persists_routed_identity_and_replays_without_transport(
    tmp_path: Path,
) -> None:
    router = _router()
    inner = _EchoProvider(model_name="plan-model")
    consumed: list[ReplayConsumption] = []
    recorder = _recorder(
        tmp_path,
        mode=RecordingMode.RECORD,
        inner=inner,
        router=router,
        on_replay=consumed.append,
    )
    request = _request()
    first = await recorder.generate(request)
    assert first.metadata.model_name == "plan-model"
    assert recorder._store is not None
    assert recorder._store.count() == 1

    replayer = _recorder(
        tmp_path,
        mode=RecordingMode.REPLAY,
        inner=_EchoProvider(model_name="plan-model"),
        router=router,
        exact=True,
        on_replay=consumed.append,
    )
    replayed = await replayer.generate(request)
    assert replayed.output == _Out(kind="ok")
    assert replayed.metadata.model_name == "plan-model"
    assert len(consumed) == 1
    assert consumed[0].cache_key == _expected_key(request, model_name="plan-model")


@pytest.mark.asyncio
async def test_temperature_zero_and_defaults_agree(tmp_path: Path) -> None:
    router = _router()
    defaults = ProviderDefaults(temperature=0.0)
    request = _request(options=LLMRequestOptions(temperature=0.0))
    recorder = _recorder(
        tmp_path,
        mode=RecordingMode.RECORD,
        inner=_EchoProvider(model_name="plan-model"),
        router=router,
        defaults=defaults,
    )
    await recorder.generate(request)
    replayer = _recorder(
        tmp_path,
        mode=RecordingMode.REPLAY,
        inner=_EchoProvider(model_name="plan-model"),
        router=router,
        defaults=defaults,
        exact=True,
    )
    result = await replayer.generate(request)
    assert result.output == _Out(kind="ok")


@pytest.mark.asyncio
async def test_correlation_mismatch_falls_back_to_populated_requested_key(
    tmp_path: Path,
) -> None:
    router = _router()
    request = _request()
    store = FilesystemRecordingStore(tmp_path)
    key_plan = _expected_key(request, model_name="plan-model")
    foreign = _record(request, model_name="social-model")
    matching = _record(request, model_name="plan-model")
    store.put(matching, cache_key=key_plan)
    # Re-point the correlation tuple at the foreign record.
    store.put(foreign, cache_key=_expected_key(request, model_name="social-model"))

    recorder = _recorder(
        tmp_path,
        mode=RecordingMode.REPLAY,
        inner=_EchoProvider(model_name="plan-model"),
        router=router,
        lookup_mode=LookupMode.BY_CORRELATION,
        exact=True,
    )
    result = await recorder.generate(request)
    assert result.metadata.model_name == "plan-model"


@pytest.mark.asyncio
async def test_correlation_mismatch_without_key_is_a_routed_miss(
    tmp_path: Path,
) -> None:
    router = _router()
    request = _request()
    store = FilesystemRecordingStore(tmp_path)
    store.put(
        _record(request, model_name="social-model"),
        cache_key=_expected_key(request, model_name="social-model"),
    )
    with pytest.raises(RoutedReplayIntegrityError):
        await _recorder(
            tmp_path,
            mode=RecordingMode.REPLAY,
            inner=_EchoProvider(model_name="plan-model"),
            router=router,
            lookup_mode=LookupMode.BY_CORRELATION,
            exact=True,
        ).generate(request)

    inner = _EchoProvider(model_name="plan-model")
    result = await _recorder(
        tmp_path,
        mode=RecordingMode.CACHE,
        inner=inner,
        router=router,
        lookup_mode=LookupMode.BY_CORRELATION,
    ).generate(request)
    assert inner.calls == 1
    assert result.metadata.model_name == "plan-model"


@pytest.mark.asyncio
async def test_corruption_under_requested_key_fails_closed(tmp_path: Path) -> None:
    request = _request()
    store = FilesystemRecordingStore(tmp_path)
    key_plan = _expected_key(request, model_name="plan-model")
    wrong = decode_exchange_record_bytes(
        encode_exchange_record_bytes(_record(request, model_name="social-model"))
    )
    store.put(wrong, cache_key=key_plan)

    inner = _EchoProvider(model_name="plan-model")
    with pytest.raises(RoutedReplayIntegrityError):
        await _recorder(
            tmp_path,
            mode=RecordingMode.CACHE,
            inner=inner,
            router=_router(),
            exact=True,
        ).generate(request)
    assert inner.calls == 0


@pytest.mark.asyncio
async def test_persist_rejects_provider_identity_mismatch(tmp_path: Path) -> None:
    with pytest.raises(LLMError) as excinfo:
        await _recorder(
            tmp_path,
            mode=RecordingMode.RECORD,
            inner=_EchoProvider(model_name="other-model"),
            router=_router(),
        ).generate(_request())
    assert excinfo.value.code is LLMErrorCode.CONFIGURATION
    assert FilesystemRecordingStore(tmp_path).count() == 0


@pytest.mark.asyncio
async def test_exact_routed_replay_marks_the_invocation_guard(
    tmp_path: Path,
) -> None:
    request = _request()
    guard = ReplayIntegrityGuard()
    with guard:
        with pytest.raises(RoutedReplayIntegrityError):
            await _recorder(
                tmp_path,
                mode=RecordingMode.REPLAY,
                inner=_EchoProvider(model_name="plan-model"),
                router=_router(),
                exact=True,
                guard=guard,
            ).generate(request)
    assert guard.failed is True

    relaxed = ReplayIntegrityGuard()
    with relaxed:
        with pytest.raises(LLMError):
            await _recorder(
                tmp_path,
                mode=RecordingMode.REPLAY,
                inner=_EchoProvider(model_name="plan-model"),
                router=_router(),
                exact=False,
                guard=relaxed,
            ).generate(request)
    assert relaxed.failed is False


@pytest.mark.asyncio
async def test_legacy_recorder_lookup_is_unchanged(tmp_path: Path) -> None:
    request = _request()
    store = FilesystemRecordingStore(tmp_path)
    store.put(
        _record(request, model_name="base-model"),
        cache_key=_expected_key(request, model_name="base-model"),
    )
    result = await _recorder(
        tmp_path,
        mode=RecordingMode.REPLAY,
        inner=_EchoProvider(model_name="base-model"),
        router=None,
        exact=True,
    ).generate(request)
    assert result.metadata.model_name == "base-model"
