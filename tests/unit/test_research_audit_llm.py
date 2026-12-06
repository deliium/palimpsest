# mypy: ignore-errors
"""Research audit LLM receipt and provider-path tests."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pytest

from llm.audit import (
    AuditedLLMProvider,
    InMemoryLLMAuditSink,
    LLMAuditDeclaredMode,
    LLMAuditOutcome,
    LLMAuditReferenceVerification,
    llm_audit_receipt_digest,
)
from llm.errors import LLMError, LLMErrorCode
from llm.models import (
    FinishReason,
    LLMMessage,
    LLMRequest,
    LLMRequestContext,
    LLMResultMetadata,
    MessageRole,
    ProviderDefaults,
    StructuredOutput,
    StructuredOutputMode,
)
from llm.recording.provider import RecordingLLMProvider, RecordingMode
from llm.recording.store import FilesystemRecordingStore, LookupMode
from llm.routing import CognitiveModelTask, ModelRouter, ModelRoutingSpec
from simulation.runner import RunnerDependencyFactories
from tests.fakes.llm import FakeClock, FakeLLMProvider, ScriptedSuccess

pytestmark = pytest.mark.unit


class _Out(StructuredOutput):
    kind: str


def _request(
    *,
    component: str | None = "reconstructive_memory",
    llm_request_id: str = "req-1",
    tick: int = 0,
) -> LLMRequest[_Out]:
    return LLMRequest.create(
        messages=(LLMMessage(role=MessageRole.USER, content="hello"),),
        response_model=_Out,
        context=LLMRequestContext(
            run_id="run-1",
            agent_id="agent-1",
            tick=tick,
            llm_request_id=llm_request_id,
            component=component,
        ),
    )


def _success(
    *,
    provider: str = "fake",
    model: str = "scripted",
) -> ScriptedSuccess:
    return ScriptedSuccess(
        output=_Out(kind="wait"),
        metadata=LLMResultMetadata(
            provider_name=provider,
            model_name=model,
            finish_reason=FinishReason.STOP,
        ),
    )


def _wrap(
    tmp_path: Path,
    *,
    mode: RecordingMode,
    clock: FakeClock,
    inner: FakeLLMProvider,
    sink: InMemoryLLMAuditSink | None = None,
    lookup_mode: LookupMode = LookupMode.BY_CACHE_KEY,
    namespace: str = "run-1",
    model_router: ModelRouter | None = None,
) -> RecordingLLMProvider:
    store: FilesystemRecordingStore | None
    if mode is RecordingMode.LIVE:
        store = None
        namespace = ""
    else:
        store = FilesystemRecordingStore(tmp_path)
    return RecordingLLMProvider(
        inner=inner,
        mode=mode,
        store=store,
        cache_namespace=namespace,
        lookup_mode=lookup_mode,
        structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
        provider_name="fake",
        model_name="scripted",
        monotonic=clock.monotonic,
        model_router=model_router,
        adapter_name="deterministic",
        llm_audit_sink=sink,
    )


@pytest.mark.asyncio
async def test_record_cache_and_replay_receipts(tmp_path: Path) -> None:
    clock = FakeClock(start=10.0)
    sink = InMemoryLLMAuditSink()
    inner = FakeLLMProvider(clock=clock)
    inner.enqueue("req-1", _success())
    recorder = _wrap(
        tmp_path, mode=RecordingMode.RECORD, clock=clock, inner=inner, sink=sink
    )
    await recorder.generate(_request())
    recorded = sink.receipts[-1]
    assert recorded.outcome is LLMAuditOutcome.LIVE_RECORDED
    assert recorded.declared_mode is LLMAuditDeclaredMode.RECORD
    assert recorded.recording_reference is not None
    assert (
        recorded.recording_reference.verification
        is LLMAuditReferenceVerification.VERIFIED_OBJECT
    )
    assert recorded.recording_reference.record_digest is not None

    cache_sink = InMemoryLLMAuditSink()
    cache_inner = FakeLLMProvider(clock=clock)
    cached = _wrap(
        tmp_path,
        mode=RecordingMode.CACHE,
        clock=clock,
        inner=cache_inner,
        sink=cache_sink,
    )
    await cached.generate(_request())
    assert cache_sink.receipts[-1].outcome is LLMAuditOutcome.CACHE_HIT
    assert len(cache_inner.calls()) == 0

    replay_sink = InMemoryLLMAuditSink()
    replay_inner = FakeLLMProvider(clock=clock)
    replay = _wrap(
        tmp_path,
        mode=RecordingMode.REPLAY,
        clock=clock,
        inner=replay_inner,
        sink=replay_sink,
    )
    await replay.generate(_request())
    assert replay_sink.receipts[-1].outcome is LLMAuditOutcome.REPLAY_HIT
    assert len(replay_inner.calls()) == 0


@pytest.mark.asyncio
async def test_replay_miss_receipt_is_failure_not_replay(tmp_path: Path) -> None:
    clock = FakeClock(start=10.0)
    sink = InMemoryLLMAuditSink()
    replay = _wrap(
        tmp_path,
        mode=RecordingMode.REPLAY,
        clock=clock,
        inner=FakeLLMProvider(clock=clock),
        sink=sink,
    )
    with pytest.raises(LLMError):
        await replay.generate(_request())
    assert len(sink.receipts) == 1
    receipt = sink.receipts[0]
    assert receipt.outcome is LLMAuditOutcome.REPLAY_MISS
    assert receipt.reason_code == "replay_miss"
    assert receipt.recording_reference is None


@pytest.mark.asyncio
async def test_fake_live_and_failure_paths_are_observed() -> None:
    clock = FakeClock(start=10.0)
    fake_sink = InMemoryLLMAuditSink()
    fake_inner = FakeLLMProvider(clock=clock)
    fake_inner.enqueue("req-1", _success())
    fake = AuditedLLMProvider(
        fake_inner,
        sink=fake_sink,
        declared_mode=LLMAuditDeclaredMode.DETERMINISTIC_FAKE,
        adapter="deterministic",
        defaults=ProviderDefaults(),
    )
    await fake.generate(_request())
    assert fake_sink.receipts[-1].outcome is LLMAuditOutcome.FAKE
    assert fake_sink.receipts[-1].provider == "fake"

    live_sink = InMemoryLLMAuditSink()
    live_inner = FakeLLMProvider(clock=clock)
    live_inner.enqueue("req-1", _success())
    live = AuditedLLMProvider(
        live_inner,
        sink=live_sink,
        declared_mode=LLMAuditDeclaredMode.LIVE,
        adapter="openai_compatible",
    )
    await live.generate(_request())
    assert live_sink.receipts[-1].outcome is LLMAuditOutcome.LIVE_UNRECORDED

    failure_sink = InMemoryLLMAuditSink()

    class _Failing:
        async def generate(self, request: object) -> object:
            raise LLMError(LLMErrorCode.TIMEOUT, retryable=True)

        async def close(self) -> None:
            return None

    failing = AuditedLLMProvider(
        _Failing(),
        sink=failure_sink,
        declared_mode=LLMAuditDeclaredMode.LIVE,
        adapter="openai_compatible",
    )
    with pytest.raises(LLMError):
        await failing.generate(_request())
    assert failure_sink.receipts[-1].outcome is LLMAuditOutcome.FAILURE
    assert failure_sink.receipts[-1].reason_code == "timeout"


@pytest.mark.asyncio
async def test_correlation_alias_is_not_an_exact_byte_address(
    tmp_path: Path,
) -> None:
    clock = FakeClock(start=10.0)
    sink = InMemoryLLMAuditSink()
    inner = FakeLLMProvider(clock=clock)
    inner.enqueue("req-1", _success())
    recorder = _wrap(
        tmp_path,
        mode=RecordingMode.RECORD,
        clock=clock,
        inner=inner,
        sink=sink,
        lookup_mode=LookupMode.BY_CORRELATION,
    )
    await recorder.generate(_request())
    store = FilesystemRecordingStore(tmp_path)
    keys = store.list_cache_keys(cache_namespace="run-1")
    assert len(keys) == 1
    (tmp_path / "ns").joinpath(
        hashlib.sha256(b"run-1").hexdigest(), "keys", keys[0] + ".json"
    ).unlink()

    alias_sink = InMemoryLLMAuditSink()
    alias = _wrap(
        tmp_path,
        mode=RecordingMode.REPLAY,
        clock=clock,
        inner=FakeLLMProvider(clock=clock),
        sink=alias_sink,
        lookup_mode=LookupMode.BY_CORRELATION,
    )
    await alias.generate(_request())
    receipt = alias_sink.receipts[-1]
    assert receipt.outcome is LLMAuditOutcome.REPLAY_HIT
    assert receipt.recording_reference is not None
    assert (
        receipt.recording_reference.verification
        is LLMAuditReferenceVerification.CORRELATION_ALIAS
    )
    assert receipt.recording_reference.record_digest is None


@pytest.mark.asyncio
async def test_routed_model_is_observed(tmp_path: Path) -> None:
    clock = FakeClock(start=10.0)
    sink = InMemoryLLMAuditSink()
    router = ModelRouter(
        base_model="scripted",
        spec=ModelRoutingSpec(
            models=((CognitiveModelTask.REFLECTION, "routed-model"),)
        ),
    )
    inner = FakeLLMProvider(clock=clock)
    inner.enqueue("req-1", _success(model="routed-model"))
    recorder = _wrap(
        tmp_path,
        mode=RecordingMode.RECORD,
        clock=clock,
        inner=inner,
        sink=sink,
        model_router=router,
    )
    await recorder.generate(_request(component="reflection"))
    receipt = sink.receipts[-1]
    assert receipt.model == "routed-model"
    assert receipt.component == "reflection"


@pytest.mark.asyncio
async def test_multiple_concurrent_occurrences_and_seal() -> None:
    clock = FakeClock(start=10.0)
    sink = InMemoryLLMAuditSink()
    inner = FakeLLMProvider(clock=clock)
    for index in range(6):
        inner.enqueue(f"req-{index}", _success())
    fake = AuditedLLMProvider(
        inner,
        sink=sink,
        declared_mode=LLMAuditDeclaredMode.DETERMINISTIC_FAKE,
        adapter="deterministic",
    )
    await asyncio.gather(
        *(fake.generate(_request(llm_request_id=f"req-{index}")) for index in range(6))
    )
    occurrences = [row.occurrence_id for row in sink.receipts]
    assert len(occurrences) == len(set(occurrences)) == 6
    seal = sink.seal()
    assert seal.instrumented is True
    assert seal.receipt_count == 6
    assert len(seal.page_digests) == 1
    assert all(len(llm_audit_receipt_digest(row)) == 64 for row in sink.receipts)


def test_factory_clones_preserve_the_audit_sink() -> None:
    sink = InMemoryLLMAuditSink()
    factories = RunnerDependencyFactories(llm_audit_sink=sink)
    assert factories.llm_audit_sink is sink
    assert factories.with_criterion_factory(None).llm_audit_sink is sink
    assert (
        factories.with_generational_control(
            boundary_observer=None, recording_usage_sink=None
        ).llm_audit_sink
        is sink
    )
