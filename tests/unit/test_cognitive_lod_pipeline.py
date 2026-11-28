"""Cognitive-fidelity recall caps, deterministic reconstruction, and gates."""

from __future__ import annotations

from dataclasses import replace

import pytest

from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.memory import ReferenceMemoryRetriever, ScopedMemoryRetriever
from agents.models import AgentId
from memory.models import (
    MemoryDynamicsPolicy,
    MemoryMutationBatch,
    MemoryReconstructionPolicy,
    MemoryRunId,
    MemoryScope,
    MemoryScoreWeights,
    MemoryScoringPolicy,
)
from tests.unit.test_regional_destination_beliefs import (
    _lane_trace,
    _loop_parts,
    _observation,
    _SpyMemoryService,
)


def _policy(*, max_source_traces: int = 8) -> MemoryReconstructionPolicy:
    return MemoryReconstructionPolicy(
        policy_id="lod-recall",
        version="1",
        max_source_traces=max_source_traces,
        allow_provider=True,
    )


def _scoped_service(owner: AgentId, traces: tuple[object, ...]) -> _SpyMemoryService:
    service = _SpyMemoryService(
        MemoryScope(run_id=MemoryRunId("run-lod"), owner_id=owner)
    )
    return service


def _unique_traces(owner: AgentId, count: int, *, location: str = "loc-1") -> tuple:
    return tuple(
        _lane_trace(
            f"local-{index}",
            owner=owner,
            context_location=location,
            destination=location,
            concept=f"at_local_{index}",
        )
        for index in range(count)
    )


@pytest.mark.asyncio
async def test_low_reference_recall_caps_local_and_destination() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 5)))
    retriever = ReferenceMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-ref",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        limit=8,
        destination_memory_limit=2,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.LOW, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert service.retrieve_requests[0].limit == 1
    assert len(result.memory_ids) == 1
    assert len(service.retrieve_requests) == 1


@pytest.mark.asyncio
async def test_low_reference_destination_uses_remaining_capacity() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(
        MemoryMutationBatch(
            writes=_unique_traces(owner, 3, location="loc-2"),
        )
    )
    retriever = ReferenceMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-ref-destination",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        limit=8,
        destination_memory_limit=2,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.LOW, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert service.retrieve_requests[0].limit == 1
    assert len(service.retrieve_requests) == 2
    assert service.retrieve_requests[1].filters.location_id is None
    assert service.retrieve_requests[1].limit == 1
    assert len(result.memory_ids) <= 1


@pytest.mark.asyncio
async def test_medium_scoped_recall_caps_policy_and_destination() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 8)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-scoped",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(max_source_traces=8),
        limit=8,
        destination_memory_limit=2,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert service.retrieve_requests[0].limit == 4
    local_recall = service.recall_requests[0]
    assert local_recall.reconstruction_policy.max_source_traces == 4
    assert local_recall.deterministic_reconstruction is True
    assert local_recall.reconstruction_policy.allow_provider is False
    assert len(result.memory_ids) <= 4
    # Saturated local capacity leaves no destination request.
    assert len(service.retrieve_requests) == 1


@pytest.mark.asyncio
async def test_medium_between_scoped_recall_uses_two_source_cap() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 6)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-scoped-between",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(max_source_traces=8),
        limit=8,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.MEDIUM, expanded_pass_due=False
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert service.retrieve_requests[0].limit == 2
    assert service.recall_requests[0].reconstruction_policy.max_source_traces == 2
    assert len(result.memory_ids) <= 2


@pytest.mark.asyncio
async def test_v2_scoped_lane_counts_access_receipts_against_destination() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 6)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-v2",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(max_source_traces=4),
        dynamics_policy=MemoryDynamicsPolicy(),
        limit=4,
        destination_memory_limit=2,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    local_recall = service.recall_requests[0]
    assert local_recall.deterministic_reconstruction is True
    assert local_recall.reconstruction_policy.max_source_traces == 4
    # Four local hits/receipts saturate the cap even if V2 selects fewer
    # reconstructions, so the destination lane must not be queried.
    assert len(service.retrieve_requests) == 1
    assert len(service.recall_requests) == 1
    assert len(result.memory_ids) <= 4


def test_prospective_policy_caps_and_suppression() -> None:
    from agents.cognition.prospective import ProspectivePolicy
    from tests.unit.test_cognitive_loop import _loop

    native = ProspectivePolicy(
        max_branches=8, max_depth=4, horizon=4, max_llm_calls=2, max_tokens=64
    )
    loop = _loop(prospective_policy=native)
    low_due = loop._effective_prospective_policy(
        None,
        directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.LOW, expanded_pass_due=True
        ),
    )
    assert low_due is not None
    assert low_due.max_branches == 2
    assert low_due.max_depth == 1
    assert low_due.horizon == 1
    assert low_due.max_llm_calls == 0
    assert low_due.max_tokens == 0
    medium_due = loop._effective_prospective_policy(
        None,
        directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
        ),
    )
    assert medium_due is not None
    assert medium_due.max_branches == 4
    assert medium_due.max_depth == 2
    assert medium_due.horizon == 2
    assert (
        loop._effective_prospective_policy(
            None,
            directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.MEDIUM, expanded_pass_due=False
            ),
        )
        is None
    )
    high = loop._effective_prospective_policy(
        None,
        directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.HIGH, expanded_pass_due=True
        ),
    )
    assert high == native


@pytest.mark.asyncio
async def test_high_directive_preserves_native_recall_bounds() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 3)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-high",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(max_source_traces=8),
        limit=8,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.HIGH, expanded_pass_due=True
        ),
    )
    await retriever.retrieve(loop_input, perception)
    local_recall = service.recall_requests[0]
    assert service.retrieve_requests[0].limit == 8
    assert local_recall.reconstruction_policy.max_source_traces == 8
    assert local_recall.deterministic_reconstruction is False
    assert local_recall.reconstruction_policy.allow_provider is True
