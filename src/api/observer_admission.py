"""Process-local Observer admission with immediate, unbounded-free limits.

Saturation never queues a waiter: callers get a closed failure and may retry
with their own cursor. Permits are released synchronously in ``finally`` and
are never held across socket I/O.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final


class ObserverOverloaded(RuntimeError):
    """A closed admission failure; callers surface a retryable code."""

    code: Final[str] = "observer_overloaded"


class ObserverAdmission:
    """Bounded concurrent session and read admission for Observer consumers."""

    __slots__ = ("_active_reads", "_active_sessions", "_max_reads", "_max_sessions")

    def __init__(self, *, max_sessions: int, max_concurrent_reads: int) -> None:
        if type(max_sessions) is not int or max_sessions < 1:
            raise ValueError("max_sessions must be a positive int")
        if type(max_concurrent_reads) is not int or max_concurrent_reads < 1:
            raise ValueError("max_concurrent_reads must be a positive int")
        self._max_sessions = max_sessions
        self._max_reads = max_concurrent_reads
        self._active_sessions = 0
        self._active_reads = 0

    @property
    def active_sessions(self) -> int:
        return self._active_sessions

    @property
    def active_reads(self) -> int:
        return self._active_reads

    @property
    def max_sessions(self) -> int:
        return self._max_sessions

    @property
    def max_concurrent_reads(self) -> int:
        return self._max_reads

    def try_acquire_session(self) -> bool:
        if self._active_sessions >= self._max_sessions:
            return False
        self._active_sessions += 1
        return True

    def release_session(self) -> None:
        if self._active_sessions > 0:
            self._active_sessions -= 1

    def try_acquire_read(self) -> bool:
        if self._active_reads >= self._max_reads:
            return False
        self._active_reads += 1
        return True

    def release_read(self) -> None:
        if self._active_reads > 0:
            self._active_reads -= 1

    @contextmanager
    def read(self) -> Iterator[None]:
        if not self.try_acquire_read():
            raise ObserverOverloaded()
        try:
            yield
        finally:
            self.release_read()


__all__ = ["ObserverAdmission", "ObserverOverloaded"]
