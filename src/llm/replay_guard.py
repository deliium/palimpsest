"""Invocation-local integrity guard for required exact routed replay.

The recording decorator marks the active guard before raising
``RoutedReplayIntegrityError``. Cognition never reads the guard; the runtime
maps a marked guard to its existing pre-commit cognition failure so a selector
that swallowed the error cannot commit a deterministic fallback decision.
"""

from __future__ import annotations

import logging
from typing import Final

__all__ = ["ReplayIntegrityGuard"]

_LOG: Final[logging.Logger] = logging.getLogger("llm.replay_guard")


class ReplayIntegrityGuard:
    """Stores only a failure bit for one prepare/complete await."""

    __slots__ = ("_active", "_failed")

    def __init__(self) -> None:
        self._active = False
        self._failed = False

    def __enter__(self) -> ReplayIntegrityGuard:
        self._active = True
        self._failed = False
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._active = False

    def reset(self) -> None:
        self._failed = False

    def mark_failed(self) -> None:
        if self._active:
            self._failed = True
            _LOG.debug("replay_integrity_guard_marked")

    @property
    def failed(self) -> bool:
        return self._failed

    def __repr__(self) -> str:
        return f"ReplayIntegrityGuard(active={self._active}, failed={self._failed})"
