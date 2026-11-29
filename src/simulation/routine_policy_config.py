"""Opt-in routine-policy wire specification (V4-51).

The specification is intentionally opaque: it selects one fixed, versioned
policy and exposes no targets, preferences, learning seeds, thresholds, or
tuning controls. Behavior is derived from owner-visible evidence only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final

__all__ = [
    "ROUTINE_POLICY_ID_V1",
    "SUPPORTED_ROUTINE_POLICY_IDS",
    "RoutinePolicySpec",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.routine_policy_config")

ROUTINE_POLICY_ID_V1: Final[str] = "routine-policies.v1"
SUPPORTED_ROUTINE_POLICY_IDS: Final[frozenset[str]] = frozenset({ROUTINE_POLICY_ID_V1})


@dataclass(frozen=True, slots=True)
class RoutinePolicySpec:
    """Fixed policy choice carried by the ``runner-config-v66`` envelope."""

    policy_id: str = ROUTINE_POLICY_ID_V1

    def __post_init__(self) -> None:
        if type(self.policy_id) is not str:
            raise TypeError("RoutinePolicySpec.policy_id must be str")
        if self.policy_id not in SUPPORTED_ROUTINE_POLICY_IDS:
            _LOG.error(
                "routine_policy_spec_rejected policy_id=%r "
                "reason_code=routine_policy_unsupported",
                self.policy_id,
            )
            raise ValueError(
                f"unsupported routine policy_id={self.policy_id!r} "
                "(code=routine_policy_unsupported)"
            )
        _LOG.debug(
            "routine_policy_spec_built policy_id=%s",
            self.policy_id,
        )
