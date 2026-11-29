"""Immutable cognitive-task model routing for the LLM boundary.

Routing selects one configured model name from trusted local component
identity. Model identifiers are opaque configuration values: nothing here
infers task, size, cost, or capability from a name, and no provider-specific
name is recognised. The request, option, and upstream schemas are unchanged;
only the effective model supplied to the adapter and recorder varies.

The module never reads environment variables, credentials, prices, endpoints,
or recording storage paths. Composition owns those concerns.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Final, cast

from llm.models import LLMRequest, LLMResult

__all__ = [
    "COGNITIVE_MODEL_TASKS",
    "EMITTED_ONLY_WHEN_CONFIGURED",
    "MAX_MODEL_ROUTING_ENTRIES",
    "MAX_MODEL_SELECTIONS",
    "MODEL_ROUTING_POLICY_VERSION",
    "CognitiveModelTask",
    "ModelRouter",
    "ModelRoutingSpec",
    "ModelSelectionCapture",
    "ModelSelectionOutcome",
    "ModelSelectionPhase",
    "ModelSelectionReceipt",
    "ResolvedModelRoute",
    "RoutedSelectionProvider",
    "capture_scope",
    "component_task",
    "current_capture",
    "require_model_id",
]

_LOG: Final[logging.Logger] = logging.getLogger("llm.routing")

MODEL_ROUTING_POLICY_VERSION: Final[str] = "model-routing.v1"
MAX_MODEL_ROUTING_ENTRIES: Final[int] = 5
_MAX_MODEL_ID_CHARS: Final[int] = 128
_MODEL_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,127}$"
)


class CognitiveModelTask(StrEnum):
    """Closed cognitive tasks eligible for a configured model override."""

    ROUTINE_SOCIAL = "routine_social"
    PLANNING = "planning"
    REFLECTION = "reflection"
    INSTITUTIONAL_REASONING = "institutional_reasoning"
    CRITICAL_DECISION = "critical_decision"


COGNITIVE_MODEL_TASKS: Final[tuple[CognitiveModelTask, ...]] = tuple(
    CognitiveModelTask
)

# Tasks whose dedicated component labels are emitted only when configured.
# Other task components keep their existing names regardless of routing.
EMITTED_ONLY_WHEN_CONFIGURED: Final[frozenset[CognitiveModelTask]] = frozenset(
    {
        CognitiveModelTask.INSTITUTIONAL_REASONING,
        CognitiveModelTask.CRITICAL_DECISION,
    }
)

_TASK_ORDER: Final[dict[CognitiveModelTask, int]] = {
    task: index for index, task in enumerate(COGNITIVE_MODEL_TASKS)
}

_COMPONENT_TASKS: Final[Mapping[str, CognitiveModelTask]] = {
    "theory_of_mind": CognitiveModelTask.ROUTINE_SOCIAL,
    "teaching": CognitiveModelTask.ROUTINE_SOCIAL,
    "prospective": CognitiveModelTask.PLANNING,
    "reflection": CognitiveModelTask.REFLECTION,
    "institutional_memory_selection": CognitiveModelTask.INSTITUTIONAL_REASONING,
    "critical_prospective": CognitiveModelTask.CRITICAL_DECISION,
}


def require_model_id(name: str, value: object) -> str:
    """Validate one opaque model identifier without interpreting it."""
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str")
    if not value:
        raise ValueError(f"{name} must not be empty")
    if len(value) > _MAX_MODEL_ID_CHARS:
        raise ValueError(f"{name} exceeds maximum length")
    if _MODEL_ID_RE.fullmatch(value) is None:
        raise ValueError(f"{name} contains unsupported characters")
    return value


def component_task(component: str | None) -> CognitiveModelTask | None:
    """Classify one trusted local component label, if it maps to a task."""
    if component is None:
        return None
    return _COMPONENT_TASKS.get(component)


@dataclass(frozen=True, slots=True)
class ModelRoutingSpec:
    """Canonically ordered one-to-five task overrides.

    The wire document is a mapping; instances hold a detached, ordered tuple so
    insertion order can never change equality, encoding, or fingerprints.
    """

    models: tuple[tuple[CognitiveModelTask, str], ...] = ()
    policy_version: str = MODEL_ROUTING_POLICY_VERSION

    def __post_init__(self) -> None:
        if type(self.policy_version) is not str:
            raise TypeError("ModelRoutingSpec.policy_version must be str")
        if self.policy_version != MODEL_ROUTING_POLICY_VERSION:
            _LOG.error(
                "model_routing_spec_rejected policy_version=%r "
                "reason_code=model_routing_policy_unsupported",
                self.policy_version,
            )
            raise ValueError(
                f"unsupported model routing policy_version={self.policy_version!r} "
                "(code=model_routing_policy_unsupported)"
            )
        raw = self.models
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
            raise TypeError("ModelRoutingSpec.models must be a sequence")
        if not 1 <= len(raw) <= MAX_MODEL_ROUTING_ENTRIES:
            raise ValueError(
                "model routing requires between 1 and "
                f"{MAX_MODEL_ROUTING_ENTRIES} entries "
                "(code=model_routing_entry_count)"
            )
        entries: dict[CognitiveModelTask, str] = {}
        for item in raw:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError("ModelRoutingSpec.models entries must be pairs")
            task, model = item
            if not isinstance(task, CognitiveModelTask):
                raise TypeError("model routing task must be CognitiveModelTask")
            if task in entries:
                raise ValueError(
                    f"duplicate model routing task={task.value!r} "
                    "(code=model_routing_duplicate_task)"
                )
            entries[task] = require_model_id(
                f"model routing model for {task.value}", model
            )
        ordered = tuple(
            (task, entries[task])
            for task in COGNITIVE_MODEL_TASKS
            if task in entries
        )
        object.__setattr__(self, "models", ordered)
        _LOG.debug(
            "model_routing_spec_built policy_version=%s entry_count=%s tasks=%s",
            self.policy_version,
            len(ordered),
            ",".join(task.value for task, _ in ordered),
        )

    @classmethod
    def from_mapping(
        cls, mapping: Mapping[CognitiveModelTask, str]
    ) -> ModelRoutingSpec:
        """Build a canonical spec from a trusted composition mapping."""
        if not isinstance(mapping, Mapping):
            raise TypeError("mapping must be a mapping")
        return cls(models=tuple(mapping.items()))

    def model_for(self, task: CognitiveModelTask) -> str | None:
        for entry_task, model in self.models:
            if entry_task is task:
                return model
        return None

    def tasks(self) -> tuple[CognitiveModelTask, ...]:
        return tuple(task for task, _ in self.models)

    def __repr__(self) -> str:
        return (
            "ModelRoutingSpec("
            f"policy_version={self.policy_version!r}, "
            f"entries={tuple(task.value for task, _ in self.models)!r})"
        )


@dataclass(frozen=True, slots=True)
class ResolvedModelRoute:
    """One pure routing outcome for a single logical call."""

    task: CognitiveModelTask | None
    model_name: str
    explicit_override: bool

    def __post_init__(self) -> None:
        if self.task is not None and not isinstance(self.task, CognitiveModelTask):
            raise TypeError("task must be CognitiveModelTask or None")
        require_model_id("ResolvedModelRoute.model_name", self.model_name)
        if type(self.explicit_override) is not bool:
            raise TypeError("explicit_override must be bool")

    def __repr__(self) -> str:
        return (
            "ResolvedModelRoute("
            f"task={None if self.task is None else self.task.value!r}, "
            f"explicit_override={self.explicit_override})"
        )


class ModelRouter:
    """Pure resolver from trusted component identity to an effective model."""
    __slots__ = ("_base_model", "_spec")

    def __init__(
        self,
        *,
        base_model: str,
        spec: ModelRoutingSpec | None = None,
    ) -> None:
        if spec is not None and type(spec) is not ModelRoutingSpec:
            raise TypeError("spec must be ModelRoutingSpec or None")
        self._base_model = require_model_id("base_model", base_model)
        self._spec = spec

    @property
    def base_model(self) -> str:
        return self._base_model

    @property
    def spec(self) -> ModelRoutingSpec | None:
        return self._spec

    def __repr__(self) -> str:
        return (
            "ModelRouter("
            f"routed={self._spec is not None}, "
            f"entry_count={0 if self._spec is None else len(self._spec.models)})"
        )

    def resolve(self, component: str | None) -> ResolvedModelRoute:
        """Return the effective model for ``component`` without side effects."""
        task = component_task(component)
        if task is None or self._spec is None:
            return ResolvedModelRoute(
                task=task,
                model_name=self._base_model,
                explicit_override=False,
            )
        override = self._spec.model_for(task)
        if override is None:
            return ResolvedModelRoute(
                task=task,
                model_name=self._base_model,
                explicit_override=False,
            )
        return ResolvedModelRoute(
            task=task,
            model_name=override,
            explicit_override=True,
        )


MAX_MODEL_SELECTIONS: Final[int] = 32


class ModelSelectionPhase(StrEnum):
    PREPARE = "prepare"
    COMPLETE = "complete"


class ModelSelectionOutcome(StrEnum):
    STRUCTURED_RESULT = "structured_result"
    PROVIDER_ERROR = "provider_error"


@dataclass(frozen=True, slots=True)
class ModelSelectionReceipt:
    """One payload-free logical-call selection receipt."""

    ordinal: int
    phase: ModelSelectionPhase
    component: str
    task: CognitiveModelTask | None
    model_name: str
    explicit_override: bool
    outcome: ModelSelectionOutcome

    def __post_init__(self) -> None:
        if isinstance(self.ordinal, bool) or not isinstance(self.ordinal, int):
            raise TypeError("ordinal must be an int")
        if self.ordinal < 0:
            raise ValueError("ordinal must be non-negative")
        if not isinstance(self.phase, ModelSelectionPhase):
            raise TypeError("phase must be ModelSelectionPhase")
        if not isinstance(self.component, str) or not self.component:
            raise ValueError("component must be a non-blank string")
        if self.task is not None and not isinstance(self.task, CognitiveModelTask):
            raise TypeError("task must be CognitiveModelTask or None")
        require_model_id("ModelSelectionReceipt.model_name", self.model_name)
        if type(self.explicit_override) is not bool:
            raise TypeError("explicit_override must be bool")
        if not isinstance(self.outcome, ModelSelectionOutcome):
            raise TypeError("outcome must be ModelSelectionOutcome")


_ALLOWED_COMPONENTS: Final[frozenset[str]] = frozenset(
    set(_COMPONENT_TASKS) | {"other"}
)


class ModelSelectionCapture:
    """Invocation-local, bounded collector for logical-call selections."""

    __slots__ = ("_closed", "_next", "_phase", "_rows", "_truncated")

    def __init__(self, phase: ModelSelectionPhase) -> None:
        if not isinstance(phase, ModelSelectionPhase):
            raise TypeError("phase must be ModelSelectionPhase")
        self._phase = phase
        self._rows: list[ModelSelectionReceipt | None] = []
        self._next = 0
        self._closed = False
        self._truncated = False

    def reserve(
        self,
        *,
        component: str | None,
        route: ResolvedModelRoute,
    ) -> int | None:
        if self._closed:
            return None
        if len(self._rows) >= MAX_MODEL_SELECTIONS:
            self._truncated = True
            return None
        ordinal = self._next
        self._next += 1
        label = component if component in _ALLOWED_COMPONENTS else "other"
        self._rows.append(
            ModelSelectionReceipt(
                ordinal=ordinal,
                phase=self._phase,
                component=label,
                task=route.task,
                model_name=route.model_name,
                explicit_override=route.explicit_override,
                outcome=ModelSelectionOutcome.PROVIDER_ERROR,
            )
        )
        return ordinal

    def finish(self, ordinal: int | None, outcome: ModelSelectionOutcome) -> None:
        if self._closed or ordinal is None:
            return
        if not isinstance(outcome, ModelSelectionOutcome):
            raise TypeError("outcome must be ModelSelectionOutcome")
        if not 0 <= ordinal < len(self._rows):
            return
        row = self._rows[ordinal]
        if row is None:
            return
        self._rows[ordinal] = replace(row, outcome=outcome)

    def close(self) -> None:
        self._closed = True

    @property
    def truncated(self) -> bool:
        return self._truncated

    def snapshot(self) -> tuple[ModelSelectionReceipt, ...]:
        return tuple(row for row in self._rows if row is not None)


_CAPTURE: ContextVar[ModelSelectionCapture | None] = ContextVar(
    "llm_model_selection_capture", default=None
)


def current_capture() -> ModelSelectionCapture | None:
    return _CAPTURE.get()


@contextmanager
def capture_scope(
    phase: ModelSelectionPhase,
) -> Iterator[ModelSelectionCapture]:
    capture = ModelSelectionCapture(phase)
    token = _CAPTURE.set(capture)
    try:
        yield capture
    finally:
        capture.close()
        _CAPTURE.reset(token)


class RoutedSelectionProvider:
    """Record one receipt per logical routed call without changing results."""

    __slots__ = ("_inner", "_router")

    def __init__(self, inner: object, router: ModelRouter) -> None:
        if not isinstance(router, ModelRouter):
            raise TypeError("router must be ModelRouter")
        self._inner = inner
        self._router = router

    @property
    def provider_name(self) -> str:
        return str(getattr(self._inner, "provider_name", "routed"))

    async def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if close is not None:
            await close()

    async def generate(
        self, request: LLMRequest[Any]
    ) -> LLMResult[Any]:
        capture = current_capture()
        route = self._router.resolve(request.context.component)
        ordinal = (
            None
            if capture is None
            else capture.reserve(
                component=request.context.component,
                route=route,
            )
        )
        try:
            result = await self._inner.generate(request)  # type: ignore[attr-defined]
        except BaseException:
            if capture is not None:
                capture.finish(ordinal, ModelSelectionOutcome.PROVIDER_ERROR)
            raise
        if capture is not None:
            capture.finish(ordinal, ModelSelectionOutcome.STRUCTURED_RESULT)
        return cast(LLMResult[Any], result)
