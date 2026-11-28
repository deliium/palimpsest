"""Closed cognitive-fidelity levels and per-invocation directives.

The directive is a simulation-independent, immutable description of the work an
owner invocation may perform. It never carries owner state, copied memories, or
a model selection; lower levels only cap or suppress existing optional channels.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

__all__ = [
    "COGNITIVE_FIDELITY_LEVELS",
    "CognitiveFidelityDirective",
    "CognitiveFidelityLevel",
    "fidelity_cadence",
    "is_cognitive_fidelity_level",
]


class CognitiveFidelityLevel(StrEnum):
    """Closed fidelity levels used by the v4-49 controlled treatment."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


COGNITIVE_FIDELITY_LEVELS: Final[tuple[CognitiveFidelityLevel, ...]] = (
    CognitiveFidelityLevel.HIGH,
    CognitiveFidelityLevel.MEDIUM,
    CognitiveFidelityLevel.LOW,
)

_CADENCE: Final[dict[CognitiveFidelityLevel, int]] = {
    CognitiveFidelityLevel.HIGH: 1,
    CognitiveFidelityLevel.MEDIUM: 2,
    CognitiveFidelityLevel.LOW: 4,
}


def is_cognitive_fidelity_level(value: object) -> bool:
    """Return True only for an exact closed-level member."""
    return type(value) is CognitiveFidelityLevel


def fidelity_cadence(level: CognitiveFidelityLevel) -> int:
    """Return the expanded-cognition cadence for one level."""
    if type(level) is not CognitiveFidelityLevel:
        raise TypeError("fidelity_cadence requires CognitiveFidelityLevel")
    return _CADENCE[level]


@dataclass(frozen=True, slots=True)
class CognitiveFidelityDirective:
    """One owner/tick decision derived from an immutable level schedule.

    ``expanded_pass_due`` records schedule cadence only. It does not claim that
    an optional stage ran; native disabled stages, budgets, and policy triggers
    still decide actual work.
    """

    level: CognitiveFidelityLevel
    expanded_pass_due: bool

    def __post_init__(self) -> None:
        if type(self.level) is not CognitiveFidelityLevel:
            raise TypeError("directive level must be CognitiveFidelityLevel")
        if type(self.expanded_pass_due) is not bool:
            raise TypeError("directive expanded_pass_due must be bool")

    @property
    def cadence(self) -> int:
        return fidelity_cadence(self.level)

    @property
    def uses_provider(self) -> bool:
        """HIGH keeps the run's configured provider; lower tiers do not."""
        return self.level is CognitiveFidelityLevel.HIGH

    @property
    def recall_source_cap_due(self) -> int | None:
        """Recall source cap on an expanded pass; None preserves native bounds."""
        if self.level is CognitiveFidelityLevel.MEDIUM:
            return 4
        if self.level is CognitiveFidelityLevel.LOW:
            return 1
        return None

    @property
    def recall_source_cap_between(self) -> int | None:
        """Recall source cap between expanded passes; None preserves native."""
        if self.level is CognitiveFidelityLevel.MEDIUM:
            return 2
        if self.level is CognitiveFidelityLevel.LOW:
            return 1
        return None

    @property
    def recall_source_cap(self) -> int | None:
        """Effective recall source cap for this invocation."""
        if self.expanded_pass_due:
            return self.recall_source_cap_due
        return self.recall_source_cap_between

    @property
    def prospective_branch_cap(self) -> int | None:
        """Prospective branch cap; None preserves the native budget."""
        if self.level is CognitiveFidelityLevel.MEDIUM:
            return 4
        if self.level is CognitiveFidelityLevel.LOW:
            return 2
        return None

    @property
    def prospective_depth_cap(self) -> int | None:
        """Prospective depth cap; None preserves the native budget."""
        if self.level is CognitiveFidelityLevel.MEDIUM:
            return 2
        if self.level is CognitiveFidelityLevel.LOW:
            return 1
        return None

    @property
    def suppresses_theory_of_mind(self) -> bool:
        """Return True when the carried ToM model must be held unchanged."""
        if self.level is CognitiveFidelityLevel.LOW:
            return True
        return (
            self.level is CognitiveFidelityLevel.MEDIUM
            and not self.expanded_pass_due
        )

    @property
    def max_new_tom_subjects(self) -> int | None:
        """Bound distinct new ToM cue subjects on a MEDIUM due pass."""
        if self.level is CognitiveFidelityLevel.MEDIUM and self.expanded_pass_due:
            return 2
        return None

    @property
    def refreshes_epistemic_attributions(self) -> bool:
        """Only HIGH performs the native separate epistemic refresh."""
        return self.level is CognitiveFidelityLevel.HIGH

    @property
    def reflection_suppressed(self) -> bool:
        """True when reflection work must not run on this invocation."""
        if self.level is CognitiveFidelityLevel.LOW:
            return True
        return (
            self.level is CognitiveFidelityLevel.MEDIUM
            and not self.expanded_pass_due
        )

    @property
    def reflection_allows_provider(self) -> bool:
        """MEDIUM due passes remain deterministic even with an injected policy."""
        if self.level is CognitiveFidelityLevel.MEDIUM:
            return False
        return self.level is CognitiveFidelityLevel.HIGH

    @property
    def retrospective_counterfactuals_enabled(self) -> bool:
        """Lower levels suppress retrospective counterfactual generation."""
        return self.level is CognitiveFidelityLevel.HIGH

    @property
    def prospective_imagination_enabled(self) -> bool:
        """Only a due expanded pass performs prospective imagination."""
        return self.expanded_pass_due
