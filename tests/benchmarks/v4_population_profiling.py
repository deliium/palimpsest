"""Scoped timers and identical work counters for both population worker modes."""

from __future__ import annotations

import inspect
import math
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from functools import wraps
from time import perf_counter
from typing import Any
from unittest.mock import patch

from agents.cognition.loop import CognitiveLoop
from memory.reconstruction import DeterministicMemoryReconstructor
from memory.service import InMemoryMemoryService
from persistence.runner_sqlalchemy import SqlAlchemyPendingFinalizationRepository
from persistence.sqlalchemy import SqlAlchemyTickJournalRepository
from simulation.agent_runtime import (
    AgentRuntime,
    AgentRuntimeStatus,
    AgentStepResult,
    PreparedObservation,
)
from simulation.engine import WorldEngine
from simulation.lifecycle import TickToken
from simulation.service import PersistentSimulationService
from social.service import InMemoryRelationshipService
from world.observations import Observation

SAMPLE_CAP = 64


def nearest_rank(samples: list[float], fraction: float) -> float:
    if not samples or not 0 < fraction <= 1:
        raise ValueError("invalid_percentile")
    return sorted(samples)[math.ceil(len(samples) * fraction) - 1]


@dataclass
class Span:
    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0
    samples: list[float] = field(default_factory=list)

    def record(self, elapsed_ms: float) -> None:
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
            raise ValueError("invalid_span_duration")
        self.count += 1
        self.total_ms += elapsed_ms
        self.max_ms = max(self.max_ms, elapsed_ms)
        if len(self.samples) < SAMPLE_CAP:
            self.samples.append(elapsed_ms)

    def summary(self) -> dict[str, object]:
        complete = self.count == len(self.samples) and self.count > 0
        return {
            "count": self.count,
            "total_ms": self.total_ms,
            "max_ms": self.max_ms,
            "sample_count": len(self.samples),
            "p50_ms": nearest_rank(self.samples, 0.50) if complete else None,
            "p95_ms": nearest_rank(self.samples, 0.95) if complete else None,
        }


# All method spans are inclusive. A component can contain several other spans.
_METHODS = (
    (AgentRuntime, "bind_effective_command", "cognition.bind"),
    (AgentRuntime, "finalize_pending", "cognition.finalize"),
    (CognitiveLoop, "prepare", "cognition.loop_prepare"),
    (CognitiveLoop, "complete", "cognition.loop_complete"),
    (WorldEngine, "observe", "world.observe"),
    (WorldEngine, "resolve_tick", "world.resolve"),
    (InMemoryMemoryService, "retrieve", "memory.retrieve"),
    (InMemoryMemoryService, "recall", "memory.recall"),
    (DeterministicMemoryReconstructor, "reconstruct", "memory.reconstruct"),
    (InMemoryRelationshipService, "sync_snapshot", "social.snapshot"),
    (InMemoryRelationshipService, "revise", "social.revise"),
    (PersistentSimulationService, "resolve_tick", "persistence.resolve"),
    (SqlAlchemyTickJournalRepository, "append_tick", "persistence.journal_append"),
    (
        SqlAlchemyPendingFinalizationRepository,
        "append_pending",
        "persistence.pending_append",
    ),
    (
        SqlAlchemyPendingFinalizationRepository,
        "mark_finalized",
        "persistence.pending_ack",
    ),
)
_SPANS = frozenset(name for _, _, name in _METHODS) | {
    "cognition.prepare",
    "worker.census",
    "worker.verification",
    "worker.heartbeat",
    "observer.scene",
    "observer.project",
    "observer.restore",
    "analytics.callback",
    "analytics.capture",
    "analytics.align",
    "analytics.detect",
    "analytics.history",
    "analytics.publish",
    "analytics.encode",
    "llm.generate",
    "social.graph",
    "social.metrics",
    "social.extract",
    "analytics.inline_physical",
    "analytics.inline_cultural",
    "persistence.checkpoint_journal_append",
}


class PopulationProbe:
    def __init__(self, *, profiled: bool) -> None:
        self.profiled = profiled
        self.spans: dict[str, Span] = {}
        self.eligible: set[tuple[int, str]] = set()
        self.completed: set[tuple[int, str]] = set()
        self.terminal_skips = 0
        self.terminal_decisions = 0
        self.counters: Counter[str] = Counter()

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        if name not in _SPANS:
            raise ValueError("unknown_population_span")
        started = perf_counter()
        try:
            yield
        finally:
            self.spans.setdefault(name, Span()).record(
                (perf_counter() - started) * 1000
            )

    def wrap(
        self, stack: ExitStack, target: object, attribute: str, name: str
    ) -> None:
        original = getattr(target, attribute)

        def count_result(result: Any) -> Any:
            if name == "social.snapshot":
                self.counters["relationship_snapshot_edges"] += len(result)
            elif name == "social.revise":
                self.counters["relationship_revisions"] += 1
            elif name == "memory.retrieve":
                self.counters["memory_hits"] += len(result.hits)
            return result

        if inspect.iscoroutinefunction(original):

            @wraps(original)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                if name == "persistence.journal_append":
                    request = args[1] if len(args) > 1 else kwargs["request"]
                    self.counters["journal_events"] += len(request.events)
                    if request.snapshot is not None:
                        self.counters["checkpoint_writes"] += 1
                        with self.measure("persistence.checkpoint_journal_append"):
                            with self.measure(name):
                                return await original(*args, **kwargs)
                with self.measure(name):
                    return count_result(await original(*args, **kwargs))

            wrapper = async_wrapper
        else:

            @wraps(original)
            def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                with self.measure(name):
                    return count_result(original(*args, **kwargs))

            wrapper = sync_wrapper
        stack.enter_context(patch.object(target, attribute, wrapper))

    @contextmanager
    def install(self) -> Iterator[ExitStack]:
        original = AgentRuntime.prepare_observation

        @wraps(original)
        async def prepare(
            runtime: AgentRuntime,
            observation: Observation,
            *,
            token: TickToken,
        ) -> PreparedObservation | AgentStepResult:
            key = (observation.tick, runtime.agent_id.value)
            terminal = runtime.status is AgentRuntimeStatus.TERMINAL
            if terminal:
                self.terminal_skips += 1
            elif key in self.eligible:
                raise ValueError("duplicate_population_cognition_invocation")
            else:
                self.eligible.add(key)
            if self.profiled:
                with self.measure("cognition.prepare"):
                    result = await original(runtime, observation, token=token)
            else:
                result = await original(runtime, observation, token=token)
            if type(result) is PreparedObservation:
                if terminal:
                    self.terminal_decisions += 1
                self.completed.add(key)
            return result

        with ExitStack() as stack:
            stack.enter_context(
                patch.object(AgentRuntime, "prepare_observation", prepare)
            )
            if self.profiled:
                for target, attribute, name in _METHODS:
                    self.wrap(stack, target, attribute, name)
            yield stack
