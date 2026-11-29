"""Frozen selector cases for the paired model-routing benchmark.

These cases reuse the production prompt names and structured-output schemas.
They are detached experiment inputs only and never enter cognition, admission,
replay, or authority.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Final

from agents.cognition.institutional_selection import (
    InstitutionalMemorySelectionOutput,
)
from agents.cognition.prospective_selection import ProspectiveSelectionOutput
from agents.cognition.reflection import ReflectionSelectionOutput
from agents.cognition.theory_of_mind_selection import TheoryOfMindSelectionOutput
from llm import LLMRequest, LLMRequestContext, LLMRequestOptions, render_prompt
from llm.routing import (
    CognitiveModelTask,
    ModelRouter,
    ModelRoutingSpec,
)

__all__ = [
    "ROUTING_TASKS",
    "CaseOutcome",
    "RoutingCase",
    "build_cases",
    "build_router",
    "invoke_case",
    "selected_id",
]

ROUTING_TASKS: Final[tuple[str, ...]] = (
    "routine_social",
    "planning",
    "reflection",
    "institutional_reasoning",
    "critical_decision",
)


@dataclass(frozen=True, slots=True)
class RoutingCase:
    task: str
    component: str
    prompt_name: str
    prompt_version: str
    schema_model: type[Any]
    candidate_json: str
    rubric_candidate_id: str

    @property
    def digest(self) -> str:
        document = json.dumps(
            {
                "task": self.task,
                "component": self.component,
                "prompt": self.prompt_name,
                "version": self.prompt_version,
                "candidates": json.loads(self.candidate_json),
                "rubric": self.rubric_candidate_id,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(document.encode("utf-8")).hexdigest()


def build_cases(seed: int) -> tuple[RoutingCase, ...]:
    """Build one deterministic two-candidate case per routing task."""
    flip = seed % 2 == 1
    social = [
        {"hypothesis_id": "h-low", "aspect": "intent", "atom_count": 1,
         "confidence_band": "low"},
        {"hypothesis_id": "h-high", "aspect": "intent", "atom_count": 2,
         "confidence_band": "high"},
    ]
    planning = [
        {"transition_id": "t-deep", "depth": 2, "direction_code": "move",
         "confidence_band": "medium"},
        {"transition_id": "t-shallow", "depth": 1, "direction_code": "move",
         "confidence_band": "medium"},
    ]
    reflection = [
        {"candidate_id": "r-one", "pattern": "goal_gap", "kind": "reflection",
         "count": 1},
        {"candidate_id": "r-three", "pattern": "goal_gap", "kind": "reflection",
         "count": 3},
    ]
    institutional = [
        {"candidate_id": "i-old", "binding_kind": "role",
         "selection_kind": "transmit", "acquisition_age_ticks": 4},
        {"candidate_id": "i-new", "binding_kind": "role",
         "selection_kind": "transmit", "acquisition_age_ticks": 1},
    ]
    critical = [
        {"transition_id": "c-deep", "depth": 2, "direction_code": "flee",
         "confidence_band": "high"},
        {"transition_id": "c-shallow", "depth": 1, "direction_code": "flee",
         "confidence_band": "high"},
    ]

    def case(
        task: str,
        component: str,
        prompt: str,
        model: type[Any],
        rows: list[dict[str, Any]],
        rubric: str,
    ) -> RoutingCase:
        ordered = list(reversed(rows)) if flip else rows
        return RoutingCase(
            task=task,
            component=component,
            prompt_name=prompt,
            prompt_version="v1",
            schema_model=model,
            candidate_json=json.dumps(
                {"candidates": ordered}, sort_keys=True, separators=(",", ":")
            ),
            rubric_candidate_id=rubric,
        )

    return (
        case(
            "routine_social", "theory_of_mind", "theory_of_mind",
            TheoryOfMindSelectionOutput, social, "h-high",
        ),
        case(
            "planning", "prospective", "prospective",
            ProspectiveSelectionOutput, planning, "t-shallow",
        ),
        case(
            "reflection", "reflection", "reflection",
            ReflectionSelectionOutput, reflection, "r-three",
        ),
        case(
            "institutional_reasoning", "institutional_memory_selection",
            "institutional_memory_selection", InstitutionalMemorySelectionOutput,
            institutional, "i-new",
        ),
        case(
            "critical_decision", "critical_prospective", "prospective",
            ProspectiveSelectionOutput, critical, "c-shallow",
        ),
    )


def selected_id(output: object) -> str | None:
    value = getattr(output, "candidate_id", None)
    if isinstance(value, str):
        return value
    ids = getattr(output, "selected_ids", None)
    if isinstance(ids, tuple) and ids and isinstance(ids[0], str):
        return ids[0]
    return None


_TASK_ENUM: Final[dict[str, CognitiveModelTask]] = {
    "routine_social": CognitiveModelTask.ROUTINE_SOCIAL,
    "planning": CognitiveModelTask.PLANNING,
    "reflection": CognitiveModelTask.REFLECTION,
    "institutional_reasoning": CognitiveModelTask.INSTITUTIONAL_REASONING,
    "critical_decision": CognitiveModelTask.CRITICAL_DECISION,
}


def build_router(
    *, base_model: str, models: dict[str, str]
) -> ModelRouter:
    return ModelRouter(
        base_model=base_model,
        spec=ModelRoutingSpec.from_mapping(
            {_TASK_ENUM[task]: model for task, model in models.items()}
        ),
    )


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    structured: bool
    selected_id: str | None
    input_tokens: int | None
    output_tokens: int | None
    replay_verified: bool | None


def _replay_coverage(
    provider: object, before: int | None
) -> bool | None:
    mode = getattr(provider, "recording_mode", None)
    if mode != "replay" or before is None:
        return None
    after = getattr(provider, "verified_replay_count", None)
    if not isinstance(after, int):
        return False
    return after - before == 1


async def invoke_case(
    provider: object,
    case: RoutingCase,
    *,
    comparison_id: str,
    seed: int,
) -> CaseOutcome:
    rendered = render_prompt(
        case.prompt_name,
        case.prompt_version,
        {
            "schema_name": case.task,
            "schema_json": json.dumps(
                case.schema_model.model_json_schema(),
                sort_keys=True,
                separators=(",", ":"),
            ),
            "candidate_json": case.candidate_json,
        },
    )
    request = LLMRequest(
        messages=rendered.messages,
        response_model=case.schema_model,
        context=LLMRequestContext(
            run_id=f"mrx-{comparison_id}",
            agent_id=f"mrx-owner-{seed}",
            tick=seed,
            llm_request_id=f"mrx-{seed}-{case.task}",
            component=case.component,
        ),
        prompt=rendered.reference,
        options=LLMRequestOptions(max_output_tokens=64),
    )
    before = getattr(provider, "verified_replay_count", None)
    try:
        result = await provider.generate(request)  # type: ignore[attr-defined]
    except Exception:
        return CaseOutcome(False, None, None, None, _replay_coverage(provider, before))
    usage = result.metadata.usage
    return CaseOutcome(
        True,
        selected_id(result.output),
        None if usage is None else usage.input_tokens,
        None if usage is None else usage.output_tokens,
        _replay_coverage(provider, before),
    )
