"""Provider composition for the paired model-routing benchmark.

Simulation owns this neutral bridge so research_runner does not import the LLM
package directly. Networking stays composition-only; replay is transport-free.
Record mode builds the configured OpenAI-compatible adapter from injected
credentials, while replay never resolves credentials or opens a client.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, Protocol

from llm.factory import (
    AsyncSleep,
    DeterministicFakeLLMProvider,
    MonotonicClock,
    ProviderAdapterKind,
    ProviderFactoryConfig,
    create_llm_provider,
)
from llm.models import ProviderDefaults
from llm.recording.provider import RecordingLLMProvider, RecordingMode
from llm.recording.store import FilesystemRecordingStore, LookupMode
from llm.routing import ModelRouter, RoutedSelectionProvider
from simulation.runner_models import (
    ExactReproducibilityMode,
    RecordingPolicy,
    SimulationRunnerConfig,
)

__all__ = ["build_model_routing_provider_factory"]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.model_routing_provider"
)
_MAX_NAMESPACE_CHARS: Final[int] = 64
_SUPPORTED_POLICIES: Final[frozenset[RecordingPolicy]] = frozenset(
    {
        RecordingPolicy.DETERMINISTIC_FAKE,
        RecordingPolicy.RECORD,
        RecordingPolicy.REPLAY,
    }
)


class ModelRoutingCredentials(Protocol):
    """Structural credential input; never fingerprinted or logged."""

    @property
    def api_key(self) -> str | None: ...

    @property
    def base_url(self) -> str | None: ...


class _AsyncProvider(Protocol):
    async def generate(self, request: Any) -> Any: ...

    async def close(self) -> None: ...


class _CoverageProvider:
    """Expose verified replay-hit coverage without changing results."""

    __slots__ = ("_inner", "_mode", "_verified")

    def __init__(
        self,
        inner: _AsyncProvider,
        *,
        mode: RecordingMode,
        verified: Callable[[], int],
    ) -> None:
        self._inner = inner
        self._mode = mode
        self._verified = verified

    @property
    def provider_name(self) -> str:
        return str(getattr(self._inner, "provider_name", "routed"))

    @property
    def recording_mode(self) -> str:
        return self._mode.value

    @property
    def verified_replay_count(self) -> int:
        return self._verified()

    async def generate(self, request: Any) -> Any:
        return await self._inner.generate(request)

    async def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None:
            await close()


def _namespace(comparison_id: str, arm: str, seed: int) -> str:
    digest = hashlib.sha256(
        f"{comparison_id}|{arm}|{seed}".encode()
    ).hexdigest()[:16]
    return f"{comparison_id}:{arm}:{seed}:{digest}"[:_MAX_NAMESPACE_CHARS]


def _provider_name(config: SimulationRunnerConfig) -> str:
    if config.provider.adapter_kind is ProviderAdapterKind.OPENAI_COMPATIBLE:
        return "openai_compatible"
    return config.provider.adapter_kind.value


def build_model_routing_provider_factory(
    config: SimulationRunnerConfig,
    *,
    recording_root: Path | None,
    comparison_id: str,
    credentials: ModelRoutingCredentials | None = None,
    sleep: AsyncSleep | None = None,
    monotonic: MonotonicClock | None = None,
) -> Callable[..., object]:
    """Return a factory accepting ``(router, seed=..., arm=...)``.

    Fake runs are synthetic. Record runs require injected credentials and the
    configured adapter. Replay runs use a transport-free stub and never resolve
    credentials or construct an HTTP client.
    """
    base_model = config.provider.model or "unspecified"
    policy = config.provider.recording_policy
    if policy not in _SUPPORTED_POLICIES:
        raise ValueError("unsupported_recording_policy")
    if policy is RecordingPolicy.DETERMINISTIC_FAKE:
        if recording_root is not None:
            raise ValueError("fake_rejects_recording_root")

        def _fake(router: ModelRouter, *, seed: int, arm: str) -> object:
            del seed, arm
            return RoutedSelectionProvider(
                DeterministicFakeLLMProvider(model_router=router), router
            )

        return _fake

    if recording_root is None:
        raise ValueError("recording_root_required")
    mode = RecordingMode(policy.value)
    _LOG.debug(
        "model_routing_provider_factory mode=%s adapter_kind=%s",
        mode.value,
        config.provider.adapter_kind.value,
    )
    if mode is RecordingMode.RECORD:
        if credentials is None or credentials.base_url is None:
            raise ValueError("record_credentials_required")
        base_url = credentials.base_url
        api_key = credentials.api_key
    else:
        base_url = None
        api_key = None
    store = FilesystemRecordingStore(recording_root)
    defaults = ProviderDefaults(temperature=config.provider.temperature)
    provider_name = _provider_name(config)
    sleep_fn: AsyncSleep = asyncio.sleep if sleep is None else sleep
    monotonic_fn: MonotonicClock = time.monotonic if monotonic is None else monotonic

    def _recorded(router: ModelRouter, *, seed: int, arm: str) -> object:
        _LOG.debug("model_routing_provider_created mode=%s arm=%s", mode.value, arm)
        verified = 0

        def _on_consumed(_consumption: object) -> None:
            nonlocal verified
            verified += 1

        inner: _AsyncProvider
        if mode is RecordingMode.REPLAY:
            inner = DeterministicFakeLLMProvider(
                provider_name="replay_stub", model_router=router
            )
        else:
            if base_url is None:
                raise ValueError("record_credentials_required")
            inner = create_llm_provider(
                ProviderFactoryConfig(
                    adapter_kind=config.provider.adapter_kind,
                    model=base_model,
                    base_url=base_url,
                    api_key=api_key,
                    mode=config.provider.structured_output_mode,
                    temperature=config.provider.temperature,
                    max_attempts=config.provider.retry_count,
                    per_attempt_timeout_seconds=(
                        config.provider.per_attempt_timeout_seconds
                    ),
                    total_deadline_seconds=(
                        config.provider.total_deadline_seconds
                    ),
                    max_request_bytes=config.provider.max_request_bytes,
                    max_response_bytes=config.provider.max_response_bytes,
                    max_header_bytes=config.provider.max_header_bytes,
                    send_correlation_header=(
                        config.provider.send_correlation_header
                    ),
                    provider_name=provider_name,
                ),
                sleep=sleep_fn,
                monotonic=monotonic_fn,
                model_router=router,
            )
        recorder = RecordingLLMProvider(
            inner=inner,
            mode=mode,
            store=store,
            cache_namespace=_namespace(comparison_id, arm, seed),
            lookup_mode=LookupMode.BY_CACHE_KEY,
            structured_output_mode=config.provider.structured_output_mode,
            provider_name=provider_name,
            model_name=base_model,
            monotonic=monotonic_fn,
            defaults=defaults,
            model_router=router,
            require_exact_replay=(
                config.provider.exact_reproducibility
                is ExactReproducibilityMode.REQUIRED
            ),
            on_replay_consumed=_on_consumed,
        )
        return _CoverageProvider(
            RoutedSelectionProvider(recorder, router),
            mode=mode,
            verified=lambda: verified,
        )

    return _recorded
