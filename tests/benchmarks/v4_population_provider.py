"""Same-config deterministic reflection transport and strict replay diagnostics."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

from agents.cognition.reflection import (
    LLMReflectionSelector,
    ReflectionCandidate,
    ReflectionConclusionKind,
    ReflectionPatternCode,
    ReflectionPolicy,
    ReflectionSelectionOutput,
)
from agents.models import AgentId
from llm.contracts import LLMProvider
from llm.errors import LLMError, LLMErrorCode
from llm.models import (
    FinishReason,
    LLMRequest,
    LLMResult,
    LLMResultMetadata,
    StructuredOutput,
    StructuredOutputMode,
)
from llm.recording.factory import (
    create_filesystem_recording_store,
    wrap_recording_provider,
)
from llm.recording.models import ReplayConsumption
from llm.recording.provider import RecordingMode
from llm.recording.store import LookupMode
from simulation.models import RunId
from simulation.runner import RunnerDependencyFactories
from simulation.runner_models import RecordingPolicy, SimulationRunnerConfig
from tests.benchmarks.v4_population_parity import canonical_json

if TYPE_CHECKING:
    from tests.benchmarks.v4_population_profiling import PopulationProbe

_MODEL = "population-reflection-v1"
_PROBE_OWNER = AgentId("agent-population-probe")
_PROBE_CANDIDATES = (
    ReflectionCandidate(
        candidate_id="reflection-probe-1",
        owner_id=_PROBE_OWNER,
        tick=4,
        kind=ReflectionConclusionKind.NEW_HYPOTHESIS,
        pattern_code=ReflectionPatternCode.REPEATED_HELP,
        evidence_ids=("memory-probe-1",),
        count=2,
        predicate="helped",
        counterpart_id="agent-population-peer",
    ),
)
_PROBE_POLICY = ReflectionPolicy(interval_ticks=1, min_gap_ticks=1, allow_provider=True)


class _Summary(TypedDict):
    calls: int
    errors: int
    replay_hits: int
    replay_misses: int
    upstream_attempts: int
    adapter_attempt_metadata_total: int
    call_identity_digest: str
    usage: dict[str, int] | None
    usage_reason: str | None
    external_latency_or_billing: str


class _SelectionResult(TypedDict):
    selected: tuple[str, ...] | None
    fallback: bool
    summary: _Summary


class _ClosableProvider(LLMProvider, Protocol):
    async def close(self) -> None: ...


def runner_provider_binding(config: SimulationRunnerConfig) -> str:
    """Name the runner's effective provider binding from its declared policy."""
    policy = config.provider.recording_policy
    if policy is RecordingPolicy.DETERMINISTIC_FAKE:
        return "runner_provider_unbound"
    return "runner_provider_bound"


class _ReflectionFake:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.attempts = 0

    async def generate[T: StructuredOutput](
        self, request: LLMRequest[T]
    ) -> LLMResult[T]:
        self.attempts += 1
        if self.fail or request.response_model is not ReflectionSelectionOutput:
            raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False)
        return cast(
            LLMResult[T],
            LLMResult(
                output=ReflectionSelectionOutput(selected_ids=()),
                metadata=LLMResultMetadata(
                    "population-fake", _MODEL, FinishReason.STOP
                ),
            ),
        )

    async def close(self) -> None:
        pass


class PopulationProvider:
    """Count actual calls at the injected transport, including swallowed errors."""

    def __init__(
        self,
        mode: RecordingMode | None,
        recording_root: Path,
        run_id: RunId,
        probe: PopulationProbe,
    ) -> None:
        self.mode = mode
        self.probe = probe
        self.inner = _ReflectionFake(fail=mode is RecordingMode.REPLAY)
        self.provider: _ClosableProvider = self.inner
        self.calls = 0
        self.errors = 0
        self.replay_hits = 0
        self.metadata_attempts = 0
        self.call_identity = sha256()
        self.usage_count = 0
        self.input_tokens = 0
        self.output_tokens = 0
        if mode is not None:
            self.provider = wrap_recording_provider(
                inner=self.inner,
                mode=mode,
                store=create_filesystem_recording_store(recording_root),
                cache_namespace=run_id.value,
                lookup_mode=LookupMode.BY_CACHE_KEY,
                structured_output_mode=StructuredOutputMode.JSON_SCHEMA,
                provider_name="population-fake",
                model_name=_MODEL,
                monotonic=perf_counter,
                on_replay_consumed=self._hit,
            )

    def _hit(self, _consumption: ReplayConsumption) -> None:
        self.replay_hits += 1

    @property
    def factories(self) -> RunnerDependencyFactories:
        return RunnerDependencyFactories(
            provider_factory=lambda _settings, _credentials: self
        )

    async def generate[T: StructuredOutput](
        self, request: LLMRequest[T]
    ) -> LLMResult[T]:
        self.calls += 1
        self.call_identity.update(canonical_json(request.context.llm_request_id))
        try:
            with self.probe.measure("llm.generate"):
                result = await self.provider.generate(request)
        except Exception:
            self.errors += 1
            raise
        self.metadata_attempts += result.metadata.attempts
        if result.metadata.usage is not None:
            self.usage_count += 1
            self.input_tokens += result.metadata.usage.input_tokens
            self.output_tokens += result.metadata.usage.output_tokens
        return result

    async def close(self) -> None:
        await self.provider.close()

    def summary(self) -> _Summary:
        return {
            "calls": self.calls,
            "errors": self.errors,
            "replay_hits": self.replay_hits,
            "replay_misses": self.calls - self.replay_hits
            if self.mode is RecordingMode.REPLAY
            else 0,
            "upstream_attempts": self.inner.attempts,
            "adapter_attempt_metadata_total": self.metadata_attempts,
            "call_identity_digest": self.call_identity.hexdigest(),
            "usage": {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
            }
            if self.usage_count and self.usage_count == self.calls
            else None,
            "usage_reason": None
            if self.usage_count and self.usage_count == self.calls
            else "provider_usage_unavailable",
            "external_latency_or_billing": "unmeasured_offline_transport",
        }


async def select_reflection_probe(
    provider: LLMProvider,
) -> tuple[tuple[str, ...] | None, bool]:
    """One production-selector call over the fixed native-shaped candidate set."""
    return await LLMReflectionSelector(provider).select(
        _PROBE_CANDIDATES,
        policy=_PROBE_POLICY,
        owner_id=_PROBE_OWNER,
        tick=4,
    )


async def _selector_pass(
    mode: RecordingMode,
    recording_root: Path,
    run_id: RunId,
    probe: PopulationProbe,
) -> _SelectionResult:
    provider = PopulationProvider(mode, recording_root, run_id, probe)
    try:
        selected, fallback = await select_reflection_probe(provider)
    finally:
        await provider.close()
    return {
        "selected": selected,
        "fallback": fallback,
        "summary": provider.summary(),
    }


async def run_selector_transport_probe(
    recording_root: Path, run_id: RunId, probe: PopulationProbe
) -> dict[str, object]:
    """Drive the production reflection selector through RECORD then REPLAY.

    The runner does not bind an LLM provider under ``deterministic_fake``; this
    benchmark-local probe supplies the nonzero record/replay call set while the
    runner config and memory reconstruction stay fixed. Diagnostic only.
    """
    record = await _selector_pass(RecordingMode.RECORD, recording_root, run_id, probe)
    replay = await _selector_pass(RecordingMode.REPLAY, recording_root, run_id, probe)
    recorded, replayed = record["summary"], replay["summary"]
    calls = recorded["calls"]
    outputs_equal = (
        record["selected"] == replay["selected"]
        and record["fallback"] == replay["fallback"]
    )
    call_sets_equal = (
        recorded["call_identity_digest"] == replayed["call_identity_digest"]
    )
    verified = bool(
        calls > 0
        and calls == replayed["calls"]
        and call_sets_equal
        and outputs_equal
        and recorded["errors"] == 0
        and replayed["errors"] == 0
        and replayed["replay_hits"] == calls
        and replayed["replay_misses"] == 0
        and replayed["upstream_attempts"] == 0
    )
    reason = None
    if not verified:
        if calls == 0:
            reason = "probe_call_set_empty"
        elif not call_sets_equal or calls != replayed["calls"]:
            reason = "probe_call_set_mismatch"
        elif not outputs_equal:
            reason = "probe_output_mismatch"
        elif replayed["replay_misses"] or replayed["upstream_attempts"]:
            reason = "probe_replay_miss"
        else:
            reason = "probe_error"
    return {
        "status": "verified" if verified else "unverified",
        "reason": reason,
        "call_count": calls,
        "call_sets_equal": call_sets_equal,
        "outputs_equal": outputs_equal,
        "record": recorded,
        "replay": replayed,
        "external_latency_or_billing": "unmeasured_offline_transport",
    }
