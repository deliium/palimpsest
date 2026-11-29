"""Cognitive dispatch evidence for routed model tasks (V4-53 Task 3)."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any, cast

import pytest

from agents.cognition.institutional_memory import InstitutionalMemorySelectionKind
from agents.cognition.institutional_memory_actions import (
    institutional_memory_candidates,
)
from agents.cognition.institutional_selection import (
    InstitutionalMemorySelectionOutput,
    InstitutionalSelectionStatus,
    select_institutional_memory_candidate,
)
from agents.cognition.loop import _critical_prospective_eligible
from agents.cognition.prospective import (
    ProspectiveRollout,
    default_prospective_policy,
)
from agents.cognition.prospective_selection import (
    ProspectiveSelectionOutput,
    rank_prospective_transitions,
)
from agents.cognition.reflection import (
    LLMReflectionSelector,
    ReflectionSelectionOutput,
    materialize_reflection_candidates,
)
from agents.models import AgentId
from llm.models import (
    FinishReason,
    LLMRequest,
    LLMResult,
    LLMResultMetadata,
    StructuredOutput,
)
from llm.routing import (
    CognitiveModelTask,
    ModelRouter,
    ModelRoutingSpec,
    RoutedSelectionProvider,
)
from simulation.runner import _cognition_config_for
from simulation.runner_models import (
    AgentCognitionSpec,
    AgentRunnerSpec,
    MortalityMode,
    TeachingInteractionMode,
    V2CapabilityFlags,
)
from tests.unit.test_institutional_memory_actions import _ledger, _talk
from tests.unit.test_prospective_imagination import _rollout
from tests.unit.test_reflection_llm import _context as _reflection_context
from world.observations import ObservationAudienceRole

_OWNER = AgentId("alice")


class _SpyProvider:
    def __init__(self, output: StructuredOutput) -> None:
        self.output = output
        self.components: list[str | None] = []

    async def generate(self, request: LLMRequest[Any]) -> LLMResult[Any]:
        self.components.append(request.context.component)
        return LLMResult(
            output=self.output,
            metadata=LLMResultMetadata(
                provider_name="fake",
                model_name="routed-model",
                finish_reason=FinishReason.STOP,
            ),
        )


def _spec() -> V2CapabilityFlags:
    return replace(
        V2CapabilityFlags(), advanced_social_inference=True
    )


def _agent_spec() -> AgentRunnerSpec:
    from tests.simulation_helpers import alive_body

    body = alive_body("alice-body")
    return AgentRunnerSpec(
        agent_id=_OWNER,
        entity_id=body.entity_id,
        cognition=AgentCognitionSpec(
            agent_id=_OWNER,
            teaching_interaction_mode=TeachingInteractionMode.DETERMINISTIC,
        ),
    )


def test_routine_social_route_enables_existing_provider_policies() -> None:
    spec = _agent_spec()
    routed = _cognition_config_for(
        spec.cognition,
        mortality_mode=MortalityMode.ENABLED,
        capability_flags=_spec(),
        routed_tasks=frozenset({CognitiveModelTask.ROUTINE_SOCIAL}),
    )
    assert routed.theory_of_mind_policy is not None
    assert cast(Any, routed.theory_of_mind_policy).allow_provider is True
    assert routed.teaching_claim_policy is not None
    assert cast(Any, routed.teaching_claim_policy).allow_provider is True

    plain = _cognition_config_for(
        spec.cognition,
        mortality_mode=MortalityMode.ENABLED,
        capability_flags=_spec(),
    )
    assert plain.theory_of_mind_policy is not None
    assert cast(Any, plain.theory_of_mind_policy).allow_provider is False
    assert plain.teaching_claim_policy is not None
    assert cast(Any, plain.teaching_claim_policy).allow_provider is False


def test_reflection_only_route_does_not_enable_social_providers() -> None:
    spec = _agent_spec()
    routed = _cognition_config_for(
        spec.cognition,
        mortality_mode=MortalityMode.ENABLED,
        capability_flags=_spec(),
        routed_tasks=frozenset({CognitiveModelTask.REFLECTION}),
    )
    assert routed.theory_of_mind_policy is not None
    assert cast(Any, routed.theory_of_mind_policy).allow_provider is False
    assert routed.teaching_claim_policy is not None
    assert cast(Any, routed.teaching_claim_policy).allow_provider is False
    assert routed.prospective_policy is None


def test_institutional_candidates_are_bounded_and_newest_first() -> None:
    ledger, channel = _ledger(entry_count=3)
    candidates = institutional_memory_candidates(
        ledger,
        owner_id=_OWNER,
        command=_talk(),
        teaching_enabled=False,
        tick=4,
    )
    assert [candidate.candidate_id for candidate in candidates] == ["0", "1", "2"]
    assert candidates[0].entry_id == ledger.entries[2].entry_id
    assert all(candidate.channel_id == channel.channel_id for candidate in candidates)
    assert all(
        candidate.selection_kind is InstitutionalMemorySelectionKind.TRANSMIT
        for candidate in candidates
    )
    assert candidates[0].acquisition_age_ticks == 1

    from world.actions import Wait

    assert (
        institutional_memory_candidates(
            ledger,
            owner_id=_OWNER,
            command=Wait(),
            teaching_enabled=False,
            tick=4,
        )
        == ()
    )


@pytest.mark.asyncio
async def test_institutional_selector_maps_ordinal_and_falls_back() -> None:
    ledger, _ = _ledger(entry_count=3)
    candidates = institutional_memory_candidates(
        ledger,
        owner_id=_OWNER,
        command=_talk(),
        teaching_enabled=False,
        tick=4,
    )
    provider = _SpyProvider(InstitutionalMemorySelectionOutput(candidate_id="1"))
    outcome = await select_institutional_memory_candidate(
        candidates, provider=provider, owner_id=_OWNER, tick=4
    )
    assert outcome.status is InstitutionalSelectionStatus.SELECTED
    assert outcome.entry_id == candidates[1].entry_id
    assert provider.components == ["institutional_memory_selection"]

    foreign = _SpyProvider(
        InstitutionalMemorySelectionOutput(candidate_id="999")
    )
    fallback = await select_institutional_memory_candidate(
        candidates, provider=foreign, owner_id=_OWNER, tick=4
    )
    assert fallback.status is InstitutionalSelectionStatus.FALLBACK
    assert fallback.reason_code == "foreign_id"


@pytest.mark.asyncio
async def test_institutional_selector_skips_single_candidate() -> None:
    ledger, _ = _ledger(entry_count=1)
    candidates = institutional_memory_candidates(
        ledger,
        owner_id=_OWNER,
        command=_talk(),
        teaching_enabled=False,
        tick=4,
    )
    provider = _SpyProvider(InstitutionalMemorySelectionOutput(candidate_id="0"))
    outcome = await select_institutional_memory_candidate(
        candidates, provider=provider, owner_id=_OWNER, tick=4
    )
    assert outcome.status is InstitutionalSelectionStatus.SKIPPED
    assert provider.components == []


@pytest.mark.asyncio
async def test_critical_route_uses_the_distinct_component() -> None:
    rollout = cast(ProspectiveRollout, _rollout())
    policy = default_prospective_policy(allow_provider=True)
    provider = _SpyProvider(ProspectiveSelectionOutput(selected_ids=()))
    result = await rank_prospective_transitions(
        rollout,
        policy,
        provider=provider,
        tick=3,
        output_tokens=64,
        critical=True,
    )
    assert result.llm_call_count == 1
    assert provider.components == ["critical_prospective"]

    provider = _SpyProvider(ProspectiveSelectionOutput(selected_ids=()))
    await rank_prospective_transitions(
        rollout,
        policy,
        provider=provider,
        tick=3,
        output_tokens=64,
    )
    assert provider.components == ["prospective"]


def _health(value: float) -> object:
    return SimpleNamespace(value=value)


def _occurrence(kind: str, role: ObservationAudienceRole | None) -> object:
    return SimpleNamespace(kind=kind, audience_role=role)


def test_critical_gate_requires_route_low_health_and_fresh_target() -> None:
    tasks = frozenset({CognitiveModelTask.CRITICAL_DECISION})
    provider = object()
    target_attack = _occurrence("attack", ObservationAudienceRole.TARGET)
    observation = SimpleNamespace(
        self_body=SimpleNamespace(health=_health(25.0)),
        occurrences=(target_attack,),
    )
    assert _critical_prospective_eligible(
        observation, routed_tasks=tasks, routed_provider=provider
    )
    assert not _critical_prospective_eligible(
        SimpleNamespace(
            self_body=SimpleNamespace(health=_health(26.0)),
            occurrences=(target_attack,),
        ),
        routed_tasks=tasks,
        routed_provider=provider,
    )
    assert not _critical_prospective_eligible(
        SimpleNamespace(
            self_body=SimpleNamespace(health=_health(25.0)),
            occurrences=(
                _occurrence("attack", ObservationAudienceRole.WITNESS),
            ),
        ),
        routed_tasks=tasks,
        routed_provider=provider,
    )
    assert not _critical_prospective_eligible(
        SimpleNamespace(
            self_body=SimpleNamespace(health=_health(25.0)),
            occurrences=(_occurrence("move", None),),
        ),
        routed_tasks=tasks,
        routed_provider=provider,
    )
    assert not _critical_prospective_eligible(
        SimpleNamespace(
            self_body=SimpleNamespace(health=_health(25.0)),
            occurrences=(target_attack,),
        ),
        routed_tasks=frozenset(),
        routed_provider=provider,
    )
    assert not _critical_prospective_eligible(
        observation, routed_tasks=tasks, routed_provider=None
    )


@pytest.mark.asyncio
async def test_reflection_selector_sends_the_routed_component() -> None:
    context = _reflection_context()
    candidates = materialize_reflection_candidates(context)
    chosen = candidates[0].candidate_id
    spy = _SpyProvider(ReflectionSelectionOutput(selected_ids=(chosen,)))
    router = ModelRouter(
        base_model="base-model",
        spec=ModelRoutingSpec(
            models=((CognitiveModelTask.REFLECTION, "reflect-model"),)
        ),
    )
    selected, fallback = await LLMReflectionSelector(
        RoutedSelectionProvider(spy, router)
    ).select(
        candidates,
        policy=context.policy,
        owner_id=context.owner_id,
        tick=context.tick,
    )
    assert selected == (chosen,)
    assert fallback is False
    assert spy.components == ["reflection"]
    assert router.resolve("reflection").model_name == "reflect-model"
