"""Bounded structured selection of one institutional-memory candidate.

The selector receives only per-call ordinals and closed channel facts. It can
choose an evidenced owner-local entry for an already selected command; it can
never create an institution, change authority, choose a recipient, or write a
ledger. Every failure path returns a deterministic fallback outcome.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from agents.cognition.institutional_memory_actions import (
    InstitutionalMemoryCandidate,
)
from agents.models import AgentId
from llm import (
    LLMRequest,
    LLMRequestContext,
    LLMRequestOptions,
    StructuredOutput,
    render_prompt,
)

__all__ = [
    "InstitutionalMemorySelectionOutput",
    "InstitutionalSelectionOutcome",
    "InstitutionalSelectionStatus",
    "select_institutional_memory_candidate",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "agents.cognition.institutional_memory_selection"
)
_PROMPT = "institutional_memory_selection"
_PROMPT_VERSION = "v1"
_SCHEMA = "institutional_memory_selection.v1"
_MAX_OUTPUT_TOKENS: Final[int] = 48


class InstitutionalMemorySelectionOutput(StructuredOutput):
    """One per-call candidate ordinal. No entry ids, facts, or commands."""

    candidate_id: str


class InstitutionalSelectionStatus(StrEnum):
    SELECTED = "selected"
    SKIPPED = "skipped"
    FALLBACK = "fallback"


@dataclass(frozen=True, slots=True)
class InstitutionalSelectionOutcome:
    status: InstitutionalSelectionStatus
    entry_id: str | None
    reason_code: str

    def __post_init__(self) -> None:
        if not isinstance(self.status, InstitutionalSelectionStatus):
            raise TypeError("status must be InstitutionalSelectionStatus")
        if self.entry_id is not None and (
            not isinstance(self.entry_id, str) or not self.entry_id
        ):
            raise ValueError("entry_id must be a non-blank string or None")
        if not isinstance(self.reason_code, str) or not self.reason_code:
            raise ValueError("reason_code must be a non-blank string")


def _candidate_payload(
    candidates: tuple[InstitutionalMemoryCandidate, ...],
) -> dict[str, object]:
    return {
        "candidates": [
            {
                "candidate_id": candidate.candidate_id,
                "binding_kind": candidate.binding_kind,
                "selection_kind": candidate.selection_kind.value,
                "acquisition_age_ticks": candidate.acquisition_age_ticks,
            }
            for candidate in candidates
        ]
    }


async def select_institutional_memory_candidate(
    candidates: tuple[InstitutionalMemoryCandidate, ...],
    *,
    provider: object | None,
    owner_id: AgentId,
    tick: int,
) -> InstitutionalSelectionOutcome:
    """Select one candidate ordinal, falling back deterministically on failure."""
    if type(owner_id) is not AgentId:
        raise TypeError("owner_id must be AgentId")
    if isinstance(tick, bool) or not isinstance(tick, int) or tick < 0:
        raise ValueError("tick must be a non-negative int")
    if not candidates:
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.SKIPPED, None, "no_candidates"
        )
    if len(candidates) < 2:
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.SKIPPED, None, "single_candidate"
        )
    if provider is None or not hasattr(provider, "generate"):
        _LOG.debug(
            "institutional_selection_skipped owner_id=%s tick=%s "
            "reason_code=missing_provider candidate_count=%s",
            owner_id.value,
            tick,
            len(candidates),
        )
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.FALLBACK, None, "missing_provider"
        )
    try:
        rendered = render_prompt(
            _PROMPT,
            _PROMPT_VERSION,
            {
                "schema_name": _SCHEMA,
                "schema_json": json.dumps(
                    InstitutionalMemorySelectionOutput.model_json_schema(),
                    sort_keys=True,
                    separators=(",", ":"),
                ),
                "candidate_json": json.dumps(
                    _candidate_payload(candidates),
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            },
        )
        result = await provider.generate(
            LLMRequest(
                messages=rendered.messages,
                response_model=InstitutionalMemorySelectionOutput,
                context=LLMRequestContext(
                    run_id="institutional_memory",
                    agent_id=owner_id.value,
                    tick=tick,
                    llm_request_id=f"institutional-{tick}-{owner_id.value}",
                    component="institutional_memory_selection",
                ),
                prompt=rendered.reference,
                options=LLMRequestOptions(max_output_tokens=_MAX_OUTPUT_TOKENS),
            )
        )
    except Exception as exc:
        reason = "transport"
        if type(exc).__name__ in {"ValidationError", "ValueError"}:
            reason = "schema_rejected"
        _LOG.info(
            "institutional_selection_fallback owner_id=%s tick=%s "
            "reason_code=%s candidate_count=%s",
            owner_id.value,
            tick,
            reason,
            len(candidates),
        )
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.FALLBACK, None, reason
        )
    output = result.output
    if type(output) is not InstitutionalMemorySelectionOutput:
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.FALLBACK, None, "schema_rejected"
        )
    chosen = next(
        (
            candidate
            for candidate in candidates
            if candidate.candidate_id == output.candidate_id
        ),
        None,
    )
    if chosen is None:
        _LOG.info(
            "institutional_selection_fallback owner_id=%s tick=%s "
            "reason_code=foreign_id candidate_count=%s",
            owner_id.value,
            tick,
            len(candidates),
        )
        return InstitutionalSelectionOutcome(
            InstitutionalSelectionStatus.FALLBACK, None, "foreign_id"
        )
    _LOG.debug(
        "institutional_selection_selected owner_id=%s tick=%s "
        "candidate_count=%s binding_kind=%s",
        owner_id.value,
        tick,
        len(candidates),
        chosen.binding_kind,
    )
    return InstitutionalSelectionOutcome(
        InstitutionalSelectionStatus.SELECTED, chosen.entry_id, "selected"
    )
