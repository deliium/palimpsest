"""CLI bridge for the paired model-routing experiment.

Provider construction lives in :mod:`simulation.model_routing_provider` so
research_runner keeps its package dependency allowlist.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from simulation.model_routing_provider import build_model_routing_provider_factory

__all__ = [
    "build_model_routing_provider_factory",
    "reserve_comparison",
    "run_experiment_sync",
]

_LOG = logging.getLogger("research_runner.model_routing")


def run_experiment_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Small stdlib-only bridge for the CLI entry point."""
    return asyncio.run(coro)


def reserve_comparison(recording_root: Path, comparison_id: str) -> None:
    """Reserve one record attempt with exclusive creation.

    Reservations are intentionally preserved after interruption; a new attempt
    must use a fresh comparison ID. Replay never calls this helper.
    """
    if not isinstance(recording_root, Path):
        raise TypeError("recording_root must be Path")
    if not comparison_id:
        raise ValueError("comparison_id must be non-blank")
    path = recording_root / "comparisons" / f"{comparison_id}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        _LOG.warning("model_routing_comparison_in_use")
        raise ValueError("comparison_id_in_use") from exc
    try:
        os.write(descriptor, comparison_id.encode("utf-8"))
    finally:
        os.close(descriptor)
    _LOG.info("model_routing_comparison_reserved")
