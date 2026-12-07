"""Payload-free LLM audit receipts and bounded receipt sinks.

The audit stream records what the provider actually resolved and consumed. It
is deliberately independent of prompts, messages, structured outputs, headers,
endpoint URLs, and recording-store paths. A receipt never changes provider
selection, caching, replay, or error behavior.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from enum import StrEnum
from typing import Any, Final, NoReturn, Protocol, cast

from llm.contracts import LLMProvider
from llm.models import EffectiveOptions

__all__ = [
    "LLM_AUDIT_RECEIPT_SCHEMA",
    "AuditedLLMProvider",
    "InMemoryLLMAuditSink",
    "LLMAuditDeclaredMode",
    "LLMAuditError",
    "LLMAuditOutcome",
    "LLMAuditReceipt",
    "LLMAuditRecordingReference",
    "LLMAuditReferenceVerification",
    "LLMAuditSeal",
    "LLMAuditSink",
    "llm_audit_options_identity",
    "llm_audit_receipt_digest",
]

_LOG: Final[logging.Logger] = logging.getLogger("llm.audit")

LLM_AUDIT_RECEIPT_SCHEMA: Final[str] = "llm-audit-receipt-v1"
LLM_AUDIT_PAGE_SIZE: Final[int] = 32
MAX_LLM_AUDIT_RECEIPTS: Final[int] = 10_000

_SAFE_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SAFE_SEGMENT_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
)
_HEX64_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")


class LLMAuditError(ValueError):
    """Fail-closed LLM audit contract violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "llm_audit_invalid"
        return str(self.args[0])


def _fail(code: str) -> NoReturn:
    raise LLMAuditError(code)


def _text(name: str, value: object, *, maximum: int = 256) -> str:
    if type(value) is not str or not value or value != value.strip():
        _fail("llm_audit_invalid_text")
    if len(value) > maximum:
        _fail("llm_audit_invalid_text")
    return value


def _safe_id(name: str, value: object) -> str:
    text = _text(name, value, maximum=128)
    if _SAFE_ID_RE.fullmatch(text) is None:
        _fail("llm_audit_invalid_identifier")
    return text


def _segment(name: str, value: object) -> str:
    text = _text(name, value, maximum=64)
    if _SAFE_SEGMENT_RE.fullmatch(text) is None:
        _fail("llm_audit_invalid_identifier")
    return text


def _digest(value: object) -> str:
    if type(value) is not str or _HEX64_RE.fullmatch(value) is None:
        _fail("llm_audit_invalid_digest")
    return value


def _nonneg_int(name: str, value: object) -> int:
    if isinstance(value, bool) or type(value) is not int or value < 0:
        _fail("llm_audit_invalid_integer")
    return value


def _enum(enum_type: type[StrEnum], value: object) -> StrEnum:
    if isinstance(value, enum_type):
        return value
    if type(value) is str:
        try:
            return enum_type(value)
        except ValueError:
            _fail("llm_audit_invalid_enum")
    _fail("llm_audit_invalid_enum")


class LLMAuditDeclaredMode(StrEnum):
    """Configured provider/recording mode, independent of the observed outcome."""

    DETERMINISTIC_FAKE = "deterministic_fake"
    LIVE = "live"
    RECORD = "record"
    CACHE = "cache"
    REPLAY = "replay"
    DISABLED = "disabled"


class LLMAuditOutcome(StrEnum):
    """Closed observed outcome for one LLM invocation."""

    FAKE = "fake"
    LIVE_RECORDED = "live_recorded"
    LIVE_UNRECORDED = "live_unrecorded"
    CACHE_HIT = "cache_hit"
    REPLAY_HIT = "replay_hit"
    REPLAY_MISS = "replay_miss"
    FAILURE = "failure"
    CAPTURE_INCOMPLETE = "capture_incomplete"


class LLMAuditReferenceVerification(StrEnum):
    """How strongly a recording reference is bound to consumed bytes."""

    VERIFIED_OBJECT = "verified_object"
    CORRELATION_ALIAS = "correlation_alias"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class LLMAuditRecordingReference:
    """Payload-free pointer to an existing validated exchange record."""

    artifact_namespace: str
    cache_object_key: str
    codec_version: str
    record_digest: str | None
    lookup_mode: str
    source_run_id: str
    source_correlation: str
    consuming_run_id: str
    consuming_correlation: str
    verification: LLMAuditReferenceVerification

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "artifact_namespace",
            _text("artifact_namespace", self.artifact_namespace, maximum=256),
        )
        object.__setattr__(self, "cache_object_key", _digest(self.cache_object_key))
        object.__setattr__(
            self, "codec_version", _text("codec_version", self.codec_version)
        )
        if self.record_digest is not None:
            object.__setattr__(self, "record_digest", _digest(self.record_digest))
        object.__setattr__(self, "lookup_mode", _text("lookup_mode", self.lookup_mode))
        for name in (
            "source_run_id",
            "consuming_run_id",
        ):
            object.__setattr__(self, name, _safe_id(name, getattr(self, name)))
        for name in ("source_correlation", "consuming_correlation"):
            object.__setattr__(
                self, name, _text(name, getattr(self, name), maximum=512)
            )
        object.__setattr__(
            self,
            "verification",
            _enum(LLMAuditReferenceVerification, self.verification),
        )
        if (
            self.verification is LLMAuditReferenceVerification.UNAVAILABLE
            and self.record_digest is not None
        ):
            _fail("llm_audit_invalid_reference")


@dataclass(frozen=True, slots=True)
class LLMAuditReceipt:
    """One payload-free observation of a resolved LLM invocation."""

    schema_version: str
    run_id: str
    agent_id: str
    tick: int
    llm_request_id: str
    component: str | None
    occurrence_id: str
    attempt_ordinal: int
    declared_mode: LLMAuditDeclaredMode
    outcome: LLMAuditOutcome
    adapter: str
    provider: str
    model: str
    effective_options_identity: str
    prompt_id: str | None
    prompt_version: str | None
    prompt_digest: str | None
    recording_reference: LLMAuditRecordingReference | None = None
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version != LLM_AUDIT_RECEIPT_SCHEMA:
            _fail("llm_audit_unsupported_receipt_schema")
        for name in ("run_id", "agent_id", "llm_request_id", "occurrence_id"):
            object.__setattr__(self, name, _safe_id(name, getattr(self, name)))
        object.__setattr__(self, "tick", _nonneg_int("tick", self.tick))
        if self.component is not None:
            object.__setattr__(self, "component", _segment("component", self.component))
        ordinal = _nonneg_int("attempt_ordinal", self.attempt_ordinal)
        if ordinal < 1:
            _fail("llm_audit_invalid_attempt_ordinal")
        object.__setattr__(self, "attempt_ordinal", ordinal)
        object.__setattr__(
            self,
            "declared_mode",
            _enum(LLMAuditDeclaredMode, self.declared_mode),
        )
        object.__setattr__(self, "outcome", _enum(LLMAuditOutcome, self.outcome))
        object.__setattr__(self, "adapter", _text("adapter", self.adapter, maximum=64))
        object.__setattr__(
            self, "provider", _text("provider", self.provider, maximum=64)
        )
        object.__setattr__(self, "model", _text("model", self.model, maximum=128))
        object.__setattr__(
            self,
            "effective_options_identity",
            _digest(self.effective_options_identity),
        )
        for name in ("prompt_id", "prompt_version"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _segment(name, value))
        if self.prompt_digest is not None:
            object.__setattr__(self, "prompt_digest", _digest(self.prompt_digest))
        if self.recording_reference is not None:
            if type(self.recording_reference) is not LLMAuditRecordingReference:
                _fail("llm_audit_invalid_reference")
        if self.reason_code is not None:
            object.__setattr__(
                self, "reason_code", _segment("reason_code", self.reason_code)
            )


@dataclass(frozen=True, slots=True)
class LLMAuditSeal:
    """Sealed stream summary; zero calls are claimed only when instrumented."""

    instrumented: bool
    receipt_count: int
    page_digests: tuple[str, ...]
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if type(self.instrumented) is not bool:
            _fail("llm_audit_invalid_seal")
        object.__setattr__(
            self, "receipt_count", _nonneg_int("receipt_count", self.receipt_count)
        )
        if type(self.page_digests) is not tuple:
            _fail("llm_audit_invalid_seal")
        for digest in self.page_digests:
            _digest(digest)
        if self.reason_code is not None:
            object.__setattr__(
                self, "reason_code", _segment("reason_code", self.reason_code)
            )


class LLMAuditSink(Protocol):
    """Run-scoped optional receipt sink."""

    def record(self, receipt: LLMAuditReceipt) -> None: ...

    def seal(self, *, reason_code: str | None = None) -> LLMAuditSeal: ...


def _to_json(value: object) -> Any:
    if isinstance(value, StrEnum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _to_json(getattr(value, field.name)) for field in fields(value)
        }
    if isinstance(value, tuple):
        return [_to_json(item) for item in value]
    if isinstance(value, list):
        return [_to_json(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _to_json(item) for key, item in value.items()}
    return value


def _canonical_json(payload: object) -> str:
    return json.dumps(
        _to_json(payload),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    )


def llm_audit_receipt_digest(receipt: LLMAuditReceipt) -> str:
    """Return the canonical SHA-256 digest of one receipt."""

    if type(receipt) is not LLMAuditReceipt:
        _fail("llm_audit_invalid_receipt")
    return hashlib.sha256(_canonical_json(receipt).encode("utf-8")).hexdigest()


def llm_audit_options_identity(options: EffectiveOptions) -> str:
    """Return a canonical identity for the effective generation options."""

    if type(options) is not EffectiveOptions:
        _fail("llm_audit_invalid_options")
    payload = {
        "temperature": options.temperature,
        "max_output_tokens": options.max_output_tokens,
        "top_p": options.top_p,
        "seed": options.seed,
        "stop": options.stop,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


class InMemoryLLMAuditSink:
    """Bounded in-memory sink for tests and local composition checks."""

    __slots__ = (
        "_lock",
        "_page_digests",
        "_page_receipts",
        "_receipts",
        "_seal_reason",
        "_sealed",
    )

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._receipts: list[LLMAuditReceipt] = []
        self._page_receipts: list[LLMAuditReceipt] = []
        self._page_digests: list[str] = []
        self._sealed = False
        self._seal_reason: str | None = None

    @property
    def receipts(self) -> tuple[LLMAuditReceipt, ...]:
        with self._lock:
            return tuple(self._receipts)

    def record(self, receipt: LLMAuditReceipt) -> None:
        if type(receipt) is not LLMAuditReceipt:
            raise TypeError("receipt must be LLMAuditReceipt")
        with self._lock:
            if self._sealed:
                raise LLMAuditError("llm_audit_sink_sealed")
            if len(self._receipts) >= MAX_LLM_AUDIT_RECEIPTS:
                self._seal_reason = "receipt_cap"
                return
            self._receipts.append(receipt)
            self._page_receipts.append(receipt)
            if len(self._page_receipts) == LLM_AUDIT_PAGE_SIZE:
                self._page_digests.append(
                    hashlib.sha256(
                        _canonical_json(self._page_receipts).encode("utf-8")
                    ).hexdigest()
                )
                self._page_receipts.clear()
        _LOG.debug(
            "llm_audit_receipt_recorded outcome=%s component=%s",
            receipt.outcome.value,
            receipt.component,
        )

    def seal(self, *, reason_code: str | None = None) -> LLMAuditSeal:
        with self._lock:
            if self._sealed:
                return LLMAuditSeal(
                    instrumented=True,
                    receipt_count=len(self._receipts),
                    page_digests=tuple(self._page_digests),
                    reason_code=self._seal_reason,
                )
            if self._page_receipts:
                self._page_digests.append(
                    hashlib.sha256(
                        _canonical_json(self._page_receipts).encode("utf-8")
                    ).hexdigest()
                )
                self._page_receipts.clear()
            self._sealed = True
            self._seal_reason = reason_code or self._seal_reason
            return LLMAuditSeal(
                instrumented=True,
                receipt_count=len(self._receipts),
                page_digests=tuple(self._page_digests),
                reason_code=self._seal_reason,
            )


class AuditedLLMProvider:
    """Delegating wrapper that emits receipts for fake/live/disabled paths."""

    _inner: LLMProvider

    __slots__ = (
        "_adapter",
        "_declared_mode",
        "_defaults",
        "_inner",
        "_occurrence_counter",
        "_sink",
    )

    def __init__(
        self,
        inner: object,
        *,
        sink: LLMAuditSink,
        declared_mode: LLMAuditDeclaredMode,
        adapter: str,
        defaults: object | None = None,
    ) -> None:
        from llm.models import ProviderDefaults

        if not hasattr(inner, "generate"):
            raise TypeError("inner must expose generate")
        if not hasattr(sink, "record"):
            raise TypeError("sink must expose record")
        if defaults is not None and type(defaults) is not ProviderDefaults:
            raise TypeError("defaults must be ProviderDefaults")
        self._inner = cast(LLMProvider, inner)
        self._sink = sink
        self._declared_mode = declared_mode
        self._adapter = adapter
        self._defaults = defaults if defaults is not None else ProviderDefaults()
        self._occurrence_counter = 0

    async def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None and callable(close):
            await close()

    def _next_ordinal(self) -> int:
        self._occurrence_counter += 1
        return self._occurrence_counter

    async def generate[T](self, request: object) -> T:
        from llm.errors import LLMError
        from llm.models import LLMRequest

        if type(request) is not LLMRequest:
            raise TypeError("request must be LLMRequest")
        ordinal = self._next_ordinal()
        try:
            result = await self._inner.generate(request)
        except LLMError as exc:
            self._emit_failure(request, ordinal, exc)
            raise
        except Exception:
            self._emit_failure(request, ordinal, None)
            raise
        outcome = (
            LLMAuditOutcome.FAKE
            if self._declared_mode is LLMAuditDeclaredMode.DETERMINISTIC_FAKE
            else LLMAuditOutcome.LIVE_UNRECORDED
        )
        self._emit(request, ordinal, outcome=outcome, result=result)
        return cast(T, result)

    def _emit_failure(
        self, request: object, ordinal: int, error: object | None
    ) -> None:
        reason = "provider_failure"
        if error is not None:
            code = getattr(error, "code", None)
            value = getattr(code, "value", None)
            if type(value) is str and value:
                reason = value
        self._emit(
            request,
            ordinal,
            outcome=LLMAuditOutcome.FAILURE,
            result=None,
            reason_code=reason,
        )

    def _emit(
        self,
        request: object,
        ordinal: int,
        *,
        outcome: LLMAuditOutcome,
        result: object | None,
        reason_code: str | None = None,
    ) -> None:
        from llm.models import (
            LLMRequest,
            LLMResult,
            resolve_effective_options,
        )

        assert type(request) is LLMRequest
        provider = "unavailable"
        model = "unavailable"
        if type(result) is LLMResult:
            provider = result.metadata.provider_name
            model = result.metadata.model_name
        effective = resolve_effective_options(self._defaults, request.options)
        prompt = request.prompt
        receipt = LLMAuditReceipt(
            schema_version=LLM_AUDIT_RECEIPT_SCHEMA,
            run_id=request.context.run_id,
            agent_id=request.context.agent_id,
            tick=request.context.tick,
            llm_request_id=request.context.llm_request_id,
            component=request.context.component,
            occurrence_id=f"occ-{ordinal:08d}",
            attempt_ordinal=ordinal,
            declared_mode=self._declared_mode,
            outcome=outcome,
            adapter=self._adapter,
            provider=provider,
            model=model,
            effective_options_identity=llm_audit_options_identity(effective),
            prompt_id=None if prompt is None else prompt.name,
            prompt_version=None if prompt is None else prompt.version,
            prompt_digest=None if prompt is None else prompt.digest,
            reason_code=reason_code,
        )
        self._record(receipt)

    def _record(self, receipt: LLMAuditReceipt) -> None:
        try:
            self._sink.record(receipt)
        except Exception:
            _LOG.warning(
                "llm_audit_emit_failed outcome=%s component=%s",
                receipt.outcome.value,
                receipt.component,
            )
