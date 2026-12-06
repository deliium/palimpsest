"""Recording / cache / replay decorator around an inner ``LLMProvider``."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

from llm.audit import (
    LLM_AUDIT_RECEIPT_SCHEMA,
    LLMAuditDeclaredMode,
    LLMAuditOutcome,
    LLMAuditReceipt,
    LLMAuditRecordingReference,
    LLMAuditReferenceVerification,
    llm_audit_options_identity,
)
from llm.contracts import LLMProvider
from llm.errors import LLMError, LLMErrorCode, RoutedReplayIntegrityError
from llm.models import (
    EffectiveOptions,
    FinishReason,
    LLMRequest,
    LLMResult,
    LLMResultMetadata,
    ProviderDefaults,
    StructuredOutput,
    StructuredOutputMode,
    TokenUsage,
    resolve_effective_options,
    validate_structured_output,
)
from llm.recording.cache_key import (
    derive_cache_key,
    digest_request_messages,
    schema_identity_for,
)
from llm.recording.codec import encode_exchange_record_bytes
from llm.recording.models import (
    LLM_EXCHANGE_SCHEMA_ID,
    ExchangeCorrelation,
    ExchangeEffectiveOptions,
    ExchangePromptRef,
    ExchangeUsage,
    ExchangeValidation,
    ExchangeValidationStatus,
    LLMExchangeRecord,
    ReplayConsumption,
    SchemaIdentity,
)
from llm.recording.store import (
    CorrelationKey,
    LookupMode,
    RecordingStore,
    RecordingStoreError,
)
from llm.routing import ModelRouter

_LOG: Final[logging.Logger] = logging.getLogger("llm.recording")
_DIGEST_PREFIX: Final[int] = 12

MonotonicClock = Callable[[], float]


@dataclass(slots=True)
class _AuditCall:
    """Per-invocation audit state; never persisted or serialized."""

    ordinal: int
    emitted: bool = False


class RecordingMode(StrEnum):
    """Provider-facing record / cache / replay modes (not runner policy)."""

    LIVE = "live"
    RECORD = "record"
    CACHE = "cache"
    REPLAY = "replay"


class RecordingLLMProvider:
    """Decorator that persists or replays validated structured LLM exchanges.

    Wrap order (outer → inner): ``BudgetGuardedProvider`` → this → inner provider.
    ``replay`` never calls the inner provider. Persist only validated successes.
    """

    __slots__ = (
        "_adapter_name",
        "_audit_counter",
        "_cache_namespace",
        "_defaults",
        "_inner",
        "_integrity_guard",
        "_llm_audit_sink",
        "_lookup_mode",
        "_mode",
        "_model_name",
        "_model_router",
        "_monotonic",
        "_on_replay_consumed",
        "_provider_name",
        "_require_exact_replay",
        "_store",
        "_structured_output_mode",
    )

    def __init__(
        self,
        *,
        inner: object,
        mode: RecordingMode,
        store: RecordingStore | None,
        cache_namespace: str,
        lookup_mode: LookupMode,
        structured_output_mode: StructuredOutputMode,
        provider_name: str,
        model_name: str,
        monotonic: MonotonicClock,
        defaults: ProviderDefaults | None = None,
        model_router: ModelRouter | None = None,
        require_exact_replay: bool = False,
        integrity_guard: object | None = None,
        on_replay_consumed: (Callable[[ReplayConsumption], None] | None) = None,
        adapter_name: str | None = None,
        llm_audit_sink: object | None = None,
    ) -> None:
        if not isinstance(mode, RecordingMode):
            raise TypeError("mode must be RecordingMode")
        if not isinstance(lookup_mode, LookupMode):
            raise TypeError("lookup_mode must be LookupMode")
        if not isinstance(structured_output_mode, StructuredOutputMode):
            raise TypeError("structured_output_mode must be StructuredOutputMode")
        if not callable(monotonic):
            raise TypeError("monotonic must be callable")
        if not isinstance(provider_name, str) or not provider_name.strip():
            raise ValueError("provider_name must be a non-blank string")
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("model_name must be a non-blank string")
        if defaults is not None and type(defaults) is not ProviderDefaults:
            raise TypeError("defaults must be ProviderDefaults")
        if model_router is not None and type(model_router) is not ModelRouter:
            raise TypeError("model_router must be ModelRouter or None")
        if type(require_exact_replay) is not bool:
            raise TypeError("require_exact_replay must be bool")
        if integrity_guard is not None and not hasattr(integrity_guard, "mark_failed"):
            raise TypeError("integrity_guard must expose mark_failed")
        if on_replay_consumed is not None and not callable(on_replay_consumed):
            raise TypeError("on_replay_consumed must be callable or None")
        if llm_audit_sink is not None and not callable(
            getattr(llm_audit_sink, "record", None)
        ):
            raise TypeError("llm_audit_sink must expose record")
        if adapter_name is not None and (
            not isinstance(adapter_name, str) or not adapter_name.strip()
        ):
            raise ValueError("adapter_name must be a non-blank string")

        if mode is not RecordingMode.LIVE:
            if store is None:
                _LOG.error(
                    "recording_provider_init_failed reason=recording_store_required "
                    "mode=%s",
                    mode.value,
                )
                raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False)
            if not isinstance(cache_namespace, str) or not cache_namespace.strip():
                _LOG.error(
                    "recording_provider_init_failed reason=empty_cache_namespace "
                    "mode=%s",
                    mode.value,
                )
                raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False)

        self._inner = cast(LLMProvider, inner)
        self._mode = mode
        self._store = store
        self._cache_namespace = cache_namespace.strip() if cache_namespace else ""
        self._lookup_mode = lookup_mode
        self._structured_output_mode = structured_output_mode
        self._provider_name = provider_name.strip()
        self._model_name = model_name.strip()
        self._defaults = defaults if defaults is not None else ProviderDefaults()
        self._model_router = model_router
        self._require_exact_replay = require_exact_replay
        self._integrity_guard = integrity_guard
        self._monotonic = monotonic
        self._on_replay_consumed = on_replay_consumed
        self._adapter_name = (
            provider_name.strip() if adapter_name is None else adapter_name.strip()
        )
        self._llm_audit_sink = llm_audit_sink
        self._audit_counter = 0
        _LOG.debug(
            "recording_provider_init mode=%s lookup_mode=%s "
            "store_configured=%s namespace_chars=%s",
            mode.value,
            lookup_mode.value,
            store is not None,
            len(self._cache_namespace),
        )

    @property
    def mode(self) -> RecordingMode:
        return self._mode

    @property
    def inner(self) -> object:
        return self._inner

    def __repr__(self) -> str:
        return (
            "RecordingLLMProvider("
            f"mode={self._mode.value!r}, "
            f"lookup_mode={self._lookup_mode.value!r}, "
            f"store_configured={self._store is not None}, "
            f"namespace_chars={len(self._cache_namespace)})"
        )

    async def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None and callable(close):
            await close()

    async def generate[T: StructuredOutput](
        self, request: LLMRequest[T]
    ) -> LLMResult[T]:
        if type(request) is not LLMRequest:
            raise TypeError("request must be LLMRequest")

        audit = self._new_audit_call()
        if self._mode is RecordingMode.LIVE:
            _LOG.debug(
                "recording_generate mode=live llm_request_id=%s",
                request.context.llm_request_id,
            )
            try:
                result = await self._inner.generate(request)
            except LLMError as exc:
                self._emit_failure(request, audit, exc)
                raise
            except Exception:
                self._emit_failure(request, audit, None)
                raise
            self._emit_success(
                request,
                audit,
                outcome=LLMAuditOutcome.LIVE_UNRECORDED,
                provider=result.metadata.provider_name,
                model=result.metadata.model_name,
                effective=resolve_effective_options(self._defaults, request.options),
            )
            return result

        try:
            self._require_component(request)
            started = self._monotonic()
            schema_identity = schema_identity_for(request.response_model)
            request_digest = digest_request_messages(request.messages)
            effective = resolve_effective_options(self._defaults, request.options)
            model_name = self._effective_model(request)
            cache_key = derive_cache_key(
                cache_namespace=self._cache_namespace,
                provider_name=self._provider_name,
                model_name=model_name,
                structured_output_mode=self._structured_output_mode,
                schema_identity=schema_identity,
                prompt=request.prompt,
                request_digest=request_digest,
                effective_options=effective,
                agent_id=str(request.context.agent_id),
                component=request.context.component or "",
            )
            _LOG.debug(
                "recording_generate mode=%s llm_request_id=%s key_prefix=%s "
                "lookup_mode=%s routed=%s",
                self._mode.value,
                request.context.llm_request_id,
                cache_key[:_DIGEST_PREFIX],
                self._lookup_mode.value,
                self._model_router is not None,
            )

            if self._mode is RecordingMode.REPLAY:
                return self._replay(
                    request,
                    cache_key=cache_key,
                    schema_identity=schema_identity,
                    request_digest=request_digest,
                    model_name=model_name,
                    started=started,
                    audit=audit,
                )

            if self._mode is RecordingMode.CACHE:
                hit = self._lookup(
                    request,
                    cache_key=cache_key,
                    schema_identity=schema_identity,
                    model_name=model_name,
                    fail_on_digest_mismatch=False,
                    audit=audit,
                    hit_outcome=LLMAuditOutcome.CACHE_HIT,
                    effective=effective,
                )
                if hit is not None:
                    latency_ms = self._latency_ms(started)
                    _LOG.info(
                        "recording_generate mode=cache outcome=hit key_prefix=%s "
                        "latency_ms=%s",
                        cache_key[:_DIGEST_PREFIX],
                        latency_ms,
                    )
                    return hit
                _LOG.info(
                    "recording_generate mode=cache outcome=miss key_prefix=%s",
                    cache_key[:_DIGEST_PREFIX],
                )

            result = await self._inner.generate(request)
            latency_ms = self._latency_ms(started)
            self._persist_success(
                request,
                result=result,
                cache_key=cache_key,
                schema_identity=schema_identity,
                request_digest=request_digest,
                effective=effective,
                model_name=model_name,
                latency_ms=latency_ms,
                audit=audit,
            )
            _LOG.info(
                "recording_generate mode=%s outcome=persisted key_prefix=%s "
                "latency_ms=%s",
                self._mode.value,
                cache_key[:_DIGEST_PREFIX],
                latency_ms,
            )
            return result
        except LLMError as exc:
            self._emit_failure(request, audit, exc)
            raise
        except Exception:
            self._emit_failure(request, audit, None)
            raise

    def _new_audit_call(self) -> _AuditCall | None:
        if self._llm_audit_sink is None:
            return None
        self._audit_counter += 1
        return _AuditCall(self._audit_counter)

    def _declared_mode(self) -> LLMAuditDeclaredMode:
        return {
            RecordingMode.LIVE: LLMAuditDeclaredMode.LIVE,
            RecordingMode.RECORD: LLMAuditDeclaredMode.RECORD,
            RecordingMode.CACHE: LLMAuditDeclaredMode.CACHE,
            RecordingMode.REPLAY: LLMAuditDeclaredMode.REPLAY,
        }[self._mode]

    def _emit_failure[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        audit: _AuditCall | None,
        error: LLMError | None,
    ) -> None:
        if audit is None or audit.emitted:
            return
        reason = "provider_failure" if error is None else error.code.value
        effective = resolve_effective_options(self._defaults, request.options)
        self._emit_receipt(
            request,
            audit,
            outcome=LLMAuditOutcome.FAILURE,
            provider=self._provider_name,
            model=self._effective_model(request),
            effective=effective,
            reason_code=reason,
        )

    def _emit_success[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        audit: _AuditCall | None,
        *,
        outcome: LLMAuditOutcome,
        provider: str,
        model: str,
        effective: EffectiveOptions,
        reference: LLMAuditRecordingReference | None = None,
    ) -> None:
        if audit is None or audit.emitted:
            return
        self._emit_receipt(
            request,
            audit,
            outcome=outcome,
            provider=provider,
            model=model,
            effective=effective,
            reference=reference,
        )

    def _emit_receipt[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        audit: _AuditCall,
        *,
        outcome: LLMAuditOutcome,
        provider: str,
        model: str,
        effective: EffectiveOptions,
        reference: LLMAuditRecordingReference | None = None,
        reason_code: str | None = None,
    ) -> None:
        prompt = request.prompt
        receipt = LLMAuditReceipt(
            schema_version=LLM_AUDIT_RECEIPT_SCHEMA,
            run_id=request.context.run_id,
            agent_id=request.context.agent_id,
            tick=request.context.tick,
            llm_request_id=request.context.llm_request_id,
            component=request.context.component,
            occurrence_id=f"occ-{audit.ordinal:08d}",
            attempt_ordinal=audit.ordinal,
            declared_mode=self._declared_mode(),
            outcome=outcome,
            adapter=self._adapter_name,
            provider=provider,
            model=model,
            effective_options_identity=llm_audit_options_identity(effective),
            prompt_id=None if prompt is None else prompt.name,
            prompt_version=None if prompt is None else prompt.version,
            prompt_digest=None if prompt is None else prompt.digest,
            recording_reference=reference,
            reason_code=reason_code,
        )
        audit.emitted = True
        try:
            self._llm_audit_sink.record(receipt)  # type: ignore[union-attr]
        except Exception:
            _LOG.warning(
                "llm_audit_emit_failed outcome=%s component=%s",
                outcome.value,
                request.context.component,
            )

    def _require_component[T: StructuredOutput](self, request: LLMRequest[T]) -> None:
        component = request.context.component
        if component is None or not component.strip():
            _LOG.error(
                "recording_generate_failed reason=component_required_for_recording "
                "mode=%s llm_request_id=%s",
                self._mode.value,
                request.context.llm_request_id,
            )
            raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False)

    def _latency_ms(self, started: float) -> int:
        elapsed = self._monotonic() - started
        if elapsed < 0:
            elapsed = 0.0
        return int(elapsed * 1000.0)

    def _effective_model[T: StructuredOutput](self, request: LLMRequest[T]) -> str:
        if self._model_router is None:
            return self._model_name
        return self._model_router.resolve(request.context.component).model_name

    def _routed_failure(self) -> LLMError:
        if self._model_router is None:
            return LLMError(LLMErrorCode.CONFIGURATION, retryable=False)
        if self._require_exact_replay:
            if self._integrity_guard is not None:
                self._integrity_guard.mark_failed()
            return RoutedReplayIntegrityError()
        return LLMError(LLMErrorCode.CONFIGURATION, retryable=False)

    def _replay[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        *,
        cache_key: str,
        schema_identity: SchemaIdentity,
        request_digest: str,
        model_name: str,
        started: float,
        audit: _AuditCall | None = None,
    ) -> LLMResult[T]:
        result = self._lookup(
            request,
            cache_key=cache_key,
            schema_identity=schema_identity,
            model_name=model_name,
            fail_on_digest_mismatch=True,
            audit=audit,
            hit_outcome=LLMAuditOutcome.REPLAY_HIT,
            effective=resolve_effective_options(self._defaults, request.options),
        )
        if result is None:
            _LOG.error(
                "recording_generate_failed reason=replay_miss mode=replay "
                "key_prefix=%s llm_request_id=%s routed=%s",
                cache_key[:_DIGEST_PREFIX],
                request.context.llm_request_id,
                self._model_router is not None,
            )
            if audit is not None and not audit.emitted:
                self._emit_receipt(
                    request,
                    audit,
                    outcome=LLMAuditOutcome.REPLAY_MISS,
                    provider=self._provider_name,
                    model=model_name,
                    effective=resolve_effective_options(
                        self._defaults, request.options
                    ),
                    reason_code="replay_miss",
                )
            raise self._routed_failure()
        latency_ms = self._latency_ms(started)
        _LOG.info(
            "recording_generate mode=replay outcome=hit key_prefix=%s "
            "request_digest_prefix=%s latency_ms=%s",
            cache_key[:_DIGEST_PREFIX],
            request_digest[:_DIGEST_PREFIX],
            latency_ms,
        )
        return result

    def _lookup[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        *,
        cache_key: str,
        schema_identity: SchemaIdentity,
        model_name: str,
        fail_on_digest_mismatch: bool,
        audit: _AuditCall | None = None,
        hit_outcome: LLMAuditOutcome = LLMAuditOutcome.CACHE_HIT,
        effective: EffectiveOptions | None = None,
    ) -> LLMResult[T] | None:
        assert self._store is not None
        try:
            if self._lookup_mode is LookupMode.BY_CORRELATION:
                record = self._store.get_by_correlation(
                    CorrelationKey(
                        cache_namespace=self._cache_namespace,
                        agent_id=str(request.context.agent_id),
                        tick=request.context.tick,
                        component=request.context.component or "",
                        llm_request_id=str(request.context.llm_request_id),
                    )
                )
            else:
                record = self._store.get_by_cache_key(
                    cache_key, cache_namespace=self._cache_namespace
                )
        except RecordingStoreError:
            _LOG.error(
                "recording_lookup_failed reason=store_error mode=%s routed=%s",
                self._mode.value,
                self._model_router is not None,
            )
            raise self._routed_failure() from None

        if record is None:
            return None

        if self._model_router is not None and not self._record_matches_request(
            record,
            request,
            cache_key=cache_key,
            model_name=model_name,
        ):
            if self._lookup_mode is LookupMode.BY_CORRELATION:
                _LOG.info(
                    "recording_lookup mode=%s outcome=correlation_route_mismatch "
                    "key_prefix=%s",
                    self._mode.value,
                    cache_key[:_DIGEST_PREFIX],
                )
                try:
                    key_record = self._store.get_by_cache_key(
                        cache_key, cache_namespace=self._cache_namespace
                    )
                except RecordingStoreError:
                    raise self._routed_failure() from None
                if key_record is None:
                    return None
                if not self._record_matches_request(
                    key_record,
                    request,
                    cache_key=cache_key,
                    model_name=model_name,
                ):
                    raise self._routed_failure()
                record = key_record
            else:
                _LOG.error(
                    "recording_lookup_failed reason=routed_key_corruption "
                    "mode=%s key_prefix=%s",
                    self._mode.value,
                    cache_key[:_DIGEST_PREFIX],
                )
                raise self._routed_failure()

        if not self._digests_compatible(
            record, schema_identity=schema_identity, request=request
        ):
            if self._model_router is not None or fail_on_digest_mismatch:
                _LOG.error(
                    "recording_generate_failed "
                    "reason=schema_or_prompt_version_mismatch mode=%s "
                    "schema_digest_prefix=%s",
                    self._mode.value,
                    schema_identity.digest[:_DIGEST_PREFIX],
                )
                raise self._routed_failure()
            _LOG.info(
                "recording_lookup mode=%s outcome=digest_mismatch_as_miss "
                "key_prefix=%s",
                self._mode.value,
                cache_key[:_DIGEST_PREFIX],
            )
            return None

        result = self._result_from_record(request, record)
        if self._on_replay_consumed is not None:
            prompt = record.prompt
            try:
                self._on_replay_consumed(
                    ReplayConsumption(
                        namespace=self._cache_namespace,
                        agent_id=str(request.context.agent_id),
                        tick=request.context.tick,
                        component=request.context.component or "",
                        request_id=str(request.context.llm_request_id),
                        lookup_mode=self._lookup_mode.value,
                        cache_key=cache_key,
                        record_integrity_hash=hashlib.sha256(
                            encode_exchange_record_bytes(record)
                        ).hexdigest(),
                        prompt_name=None if prompt is None else prompt.name,
                        prompt_version=None if prompt is None else prompt.version,
                        prompt_digest=None if prompt is None else prompt.digest,
                        schema_qualname=schema_identity.qualname,
                        schema_digest=schema_identity.digest,
                    )
                )
            except Exception:
                _LOG.error(
                    "recording_usage_callback_failed reason=callback_error mode=%s",
                    self._mode.value,
                )
                raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False) from None
        self._emit_success(
            request,
            audit,
            outcome=hit_outcome,
            provider=record.provider,
            model=record.model,
            effective=(
                resolve_effective_options(self._defaults, request.options)
                if effective is None
                else effective
            ),
            reference=self._reference_for_record(request, record, cache_key=cache_key),
        )
        return result

    def _reference_for_record[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        record: LLMExchangeRecord,
        *,
        cache_key: str,
    ) -> LLMAuditRecordingReference:
        record_bytes = encode_exchange_record_bytes(record)
        record_digest = hashlib.sha256(record_bytes).hexdigest()
        object_key = cache_key
        verification = LLMAuditReferenceVerification.VERIFIED_OBJECT
        if self._lookup_mode is LookupMode.BY_CORRELATION:
            verification = LLMAuditReferenceVerification.CORRELATION_ALIAS
            try:
                object_key = self._reconstructed_key(record)
                assert self._store is not None
                key_record = self._store.get_by_cache_key(
                    object_key, cache_namespace=self._cache_namespace
                )
            except (RecordingStoreError, TypeError, ValueError):
                key_record = None
            if key_record is not None and (
                encode_exchange_record_bytes(key_record) == record_bytes
            ):
                verification = LLMAuditReferenceVerification.VERIFIED_OBJECT
            else:
                record_digest = ""
        source = record.correlation
        consuming = request.context
        return LLMAuditRecordingReference(
            artifact_namespace=self._cache_namespace,
            cache_object_key=object_key,
            codec_version=LLM_EXCHANGE_SCHEMA_ID,
            record_digest=record_digest or None,
            lookup_mode=self._lookup_mode.value,
            source_run_id=source.run_id,
            source_correlation=(
                f"{source.agent_id}:{source.tick}:{record.component}:"
                f"{source.llm_request_id}"
            ),
            consuming_run_id=consuming.run_id,
            consuming_correlation=(
                f"{consuming.agent_id}:{consuming.tick}:"
                f"{consuming.component or ''}:{consuming.llm_request_id}"
            ),
            verification=verification,
        )

    def _record_matches_request[T: StructuredOutput](
        self,
        record: LLMExchangeRecord,
        request: LLMRequest[T],
        *,
        cache_key: str,
        model_name: str,
    ) -> bool:
        """Verify a stored record was produced by this exact routed request."""
        if record.model != model_name:
            return False
        if record.cache_namespace != self._cache_namespace:
            return False
        try:
            inferred_key = self._reconstructed_key(record)
        except (TypeError, ValueError):
            return False
        if inferred_key != cache_key:
            return False
        if self._lookup_mode is LookupMode.BY_CORRELATION:
            if record.correlation.tick != request.context.tick:
                return False
            if record.correlation.llm_request_id != str(request.context.llm_request_id):
                return False
        return True

    def _reconstructed_key(self, record: LLMExchangeRecord) -> str:
        options = record.effective_options
        return derive_cache_key(
            cache_namespace=record.cache_namespace,
            provider_name=record.provider,
            model_name=record.model,
            structured_output_mode=record.structured_output_mode,
            schema_identity=record.schema_identity,
            prompt=record.prompt,
            request_digest=record.request_digest,
            effective_options=EffectiveOptions(
                temperature=options.temperature,
                max_output_tokens=options.max_output_tokens,
                top_p=options.top_p,
                seed=options.seed,
                stop=options.stop,
            ),
            agent_id=record.correlation.agent_id,
            component=record.component,
        )

    def _digests_compatible[T: StructuredOutput](
        self,
        record: LLMExchangeRecord,
        *,
        schema_identity: SchemaIdentity,
        request: LLMRequest[T],
    ) -> bool:
        if record.schema_identity.digest != schema_identity.digest:
            return False
        if record.schema_identity.qualname != schema_identity.qualname:
            return False
        current_prompt = request.prompt
        stored = record.prompt
        if current_prompt is None and stored is None:
            return True
        if current_prompt is None or stored is None:
            return False
        return (
            current_prompt.name == stored.name
            and current_prompt.version == stored.version
            and current_prompt.digest == stored.digest
        )

    def _result_from_record[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        record: LLMExchangeRecord,
    ) -> LLMResult[T]:
        if record.response is None:
            _LOG.error(
                "recording_generate_failed reason=empty_stored_response mode=%s",
                self._mode.value,
            )
            raise self._routed_failure()
        try:
            output = validate_structured_output(request.response_model, record.response)
        except (TypeError, ValueError):
            _LOG.error(
                "recording_generate_failed reason=stored_response_invalid mode=%s",
                self._mode.value,
            )
            raise self._routed_failure() from None

        usage: TokenUsage | None = None
        if record.usage is not None:
            usage = TokenUsage(
                input_tokens=record.usage.input_tokens,
                output_tokens=record.usage.output_tokens,
                total_tokens=record.usage.total_tokens,
            )
        return LLMResult(
            output=output,
            metadata=LLMResultMetadata(
                provider_name=record.provider,
                model_name=record.model,
                finish_reason=FinishReason.STOP,
                usage=usage,
                upstream_request_id=record.correlation.upstream_request_id,
            ),
        )

    def _persist_success[T: StructuredOutput](
        self,
        request: LLMRequest[T],
        *,
        result: LLMResult[T],
        cache_key: str,
        schema_identity: SchemaIdentity,
        request_digest: str,
        effective: EffectiveOptions,
        model_name: str,
        latency_ms: int,
        audit: _AuditCall | None = None,
    ) -> None:
        assert self._store is not None
        if (
            result.metadata.provider_name != self._provider_name
            or result.metadata.model_name != model_name
        ):
            _LOG.error(
                "recording_persist_failed reason=provider_identity_mismatch "
                "mode=%s routed=%s",
                self._mode.value,
                self._model_router is not None,
            )
            raise self._routed_failure()
        prompt_ref: ExchangePromptRef | None = None
        if request.prompt is not None:
            prompt_ref = ExchangePromptRef(
                name=request.prompt.name,
                version=request.prompt.version,
                digest=request.prompt.digest,
            )
        usage: ExchangeUsage | None = None
        if result.metadata.usage is not None:
            usage = ExchangeUsage(
                input_tokens=result.metadata.usage.input_tokens,
                output_tokens=result.metadata.usage.output_tokens,
                total_tokens=result.metadata.usage.total_tokens,
            )
        record = LLMExchangeRecord(
            provider=result.metadata.provider_name,
            model=result.metadata.model_name,
            structured_output_mode=self._structured_output_mode,
            schema_identity=schema_identity,
            prompt=prompt_ref,
            request_digest=request_digest,
            effective_options=ExchangeEffectiveOptions(
                temperature=effective.temperature,
                max_output_tokens=effective.max_output_tokens,
                top_p=effective.top_p,
                seed=effective.seed,
                stop=effective.stop,
            ),
            validation=ExchangeValidation(
                status=ExchangeValidationStatus.VALIDATED,
                reason_code="validated",
            ),
            response=result.output.model_dump(mode="json"),
            usage=usage,
            latency_ms=latency_ms,
            correlation=ExchangeCorrelation(
                run_id=request.context.run_id,
                agent_id=str(request.context.agent_id),
                tick=request.context.tick,
                llm_request_id=str(request.context.llm_request_id),
                upstream_request_id=result.metadata.upstream_request_id,
            ),
            component=request.context.component or "",
            cache_namespace=self._cache_namespace,
        )
        try:
            self._store.put(record, cache_key=cache_key)
        except RecordingStoreError as exc:
            _LOG.error(
                "recording_persist_failed reason=%s mode=%s key_prefix=%s",
                exc.reason,
                self._mode.value,
                cache_key[:_DIGEST_PREFIX],
            )
            raise LLMError(LLMErrorCode.CONFIGURATION, retryable=False) from None
        self._emit_success(
            request,
            audit,
            outcome=LLMAuditOutcome.LIVE_RECORDED,
            provider=record.provider,
            model=record.model,
            effective=effective,
            reference=self._reference_for_record(request, record, cache_key=cache_key),
        )
