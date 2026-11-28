"""Metadata-only cognitive-fidelity capture contracts.

Rows describe the level actually applied to a successfully prepared and bound
owner invocation. They never carry prompts, memories, beliefs, or commands.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.models import AgentId

__all__ = [
    "MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS",
    "CognitiveLodCaptureQuotaExceeded",
    "CognitiveLodCoverage",
    "CognitiveLodFinalizedTick",
    "CognitiveLodOwnerRow",
    "CognitiveLodSink",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.cognitive_lod_evidence")

MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS: Final[int] = 100_000


class CognitiveLodCaptureQuotaExceeded(Exception):
    """Raised by a capture sink when a report quota would be exceeded."""


class CognitiveLodSink(Protocol):
    """Bounded finalized-frame sink implemented by a detached collector."""

    def publish(self, frame: CognitiveLodFinalizedTick) -> None: ...


def _require_tick(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an exact int")
    if value < 0:
        raise ValueError(f"{field} must be non-negative")
    return value


@dataclass(frozen=True, slots=True)
class CognitiveLodOwnerRow:
    """One finalized owner invocation's applied fidelity."""

    agent_id: AgentId
    level: CognitiveFidelityLevel
    expanded_pass_due: bool

    def __post_init__(self) -> None:
        if type(self.agent_id) is not AgentId:
            raise TypeError("CognitiveLodOwnerRow.agent_id must be AgentId")
        if type(self.level) is not CognitiveFidelityLevel:
            raise TypeError("CognitiveLodOwnerRow.level must be CognitiveFidelityLevel")
        if type(self.expanded_pass_due) is not bool:
            raise TypeError("CognitiveLodOwnerRow.expanded_pass_due must be bool")


@dataclass(frozen=True, slots=True)
class CognitiveLodFinalizedTick:
    """One completely finalized tick's applied rows in lexical owner order."""

    observation_tick: int
    resulting_tick: int
    owners: tuple[CognitiveLodOwnerRow, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "observation_tick",
            _require_tick(self.observation_tick, field="observation_tick"),
        )
        object.__setattr__(
            self,
            "resulting_tick",
            _require_tick(self.resulting_tick, field="resulting_tick"),
        )
        if self.resulting_tick != self.observation_tick + 1:
            raise ValueError(
                "CognitiveLodFinalizedTick.resulting_tick must follow observation_tick"
            )
        if isinstance(self.owners, (str, bytes)) or not isinstance(
            self.owners, Sequence
        ):
            raise TypeError("CognitiveLodFinalizedTick.owners must be a sequence")
        owners = tuple(self.owners)
        if len(owners) > MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS:
            raise ValueError("CognitiveLodFinalizedTick.owners exceeds the row cap")
        previous: str | None = None
        seen: set[AgentId] = set()
        for index, row in enumerate(owners):
            if type(row) is not CognitiveLodOwnerRow:
                raise TypeError(
                    f"CognitiveLodFinalizedTick.owners[{index}] must be "
                    "CognitiveLodOwnerRow"
                )
            if row.agent_id in seen:
                raise ValueError("CognitiveLodFinalizedTick owner ids must be unique")
            if previous is not None and row.agent_id.value <= previous:
                raise ValueError(
                    "CognitiveLodFinalizedTick owners must be lexically sorted"
                )
            seen.add(row.agent_id)
            previous = row.agent_id.value
        object.__setattr__(self, "owners", owners)


@dataclass(frozen=True, slots=True)
class CognitiveLodCoverage:
    """Detached extent view exported to the optional collector."""

    committed_through_boundary: int
    finalized_through_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "committed_through_boundary",
            _require_tick(
                self.committed_through_boundary,
                field="committed_through_boundary",
            ),
        )
        object.__setattr__(
            self,
            "finalized_through_boundary",
            _require_tick(
                self.finalized_through_boundary,
                field="finalized_through_boundary",
            ),
        )

    @property
    def has_unfinalized_commit(self) -> bool:
        return self.finalized_through_boundary < self.committed_through_boundary
