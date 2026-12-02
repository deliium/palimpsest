"""Explicit publication entry point for diplomacy/conflict evidence.

The neutral builder lives under ``simulation`` so the trusted finalization
layer owns occurrence extraction; this module keeps the documented composition
location without importing agent cognition from ``experiments``.
"""

from __future__ import annotations

from simulation.observer_diplomacy_conflict_publication import (
    build_observer_diplomacy_conflict_evidence,
    publish_observer_diplomacy_conflict_evidence,
)

__all__ = [
    "build_observer_diplomacy_conflict_evidence",
    "publish_observer_diplomacy_conflict_evidence",
]
