"""Cognitive-fidelity recall caps, deterministic reconstruction, and gates."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import cast

import pytest

from agents.cognition.configuration import (
    CognitionConsolidationMode,
    CognitionLoopConfig,
    CognitionReflectionMode,
    CognitionTheoryOfMindMode,
    build_cognitive_loop,
)
from agents.cognition.fidelity import CognitiveFidelityDirective, CognitiveFidelityLevel
from agents.cognition.memory import ReferenceMemoryRetriever, ScopedMemoryRetriever
from agents.cognition.theory_of_mind import TheoryOfMind
from agents.models import AgentId
from memory.models import (
    MemoryDynamicsPolicy,
    MemoryMutationBatch,
    MemoryReconstructionPolicy,
    MemoryRunId,
    MemoryScope,
    MemoryScoreWeights,
    MemoryScoringPolicy,
    MemoryTrace,
    RecallEvidence,
    ReconstructedMemory,
)
from memory.service import InMemoryMemoryService
from simulation.runner import _memory_retriever_for
from simulation.runner_models import MemoryMode
from tests.cognition_helpers import build_loop_input, build_observation
from tests.unit.test_regional_destination_beliefs import (
    _lane_trace,
    _loop_parts,
    _observation,
    _SpyMemoryService,
)
from tests.unit.test_theory_of_mind import _occurrence, _watch
from world.actions import Sleep
from world.observations import Observation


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


def _unique_traces(
    owner: AgentId, count: int, *, location: str = "loc-1"
) -> tuple[MemoryTrace, ...]:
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


@pytest.mark.asyncio
async def test_deterministic_reconstruction_never_invokes_configured_provider() -> None:
    from memory.reconstruction import DeterministicMemoryReconstructor

    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 4)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-provider",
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
            CognitiveFidelityLevel.LOW, expanded_pass_due=True
        ),
    )
    await retriever.retrieve(loop_input, perception)
    request = service.recall_requests[0]
    assert request.deterministic_reconstruction is True
    assert request.reconstruction_policy.allow_provider is False

    class _SpyReconstructor:
        def __init__(self) -> None:
            self.calls = 0

        async def reconstruct(
            self, evidence: RecallEvidence
        ) -> ReconstructedMemory:
            self.calls += 1
            return await DeterministicMemoryReconstructor().reconstruct(evidence)

    for deterministic, expected_calls in ((True, 0), (False, 1)):
        spy = _SpyReconstructor()
        spy_service = InMemoryMemoryService(
            MemoryScope(run_id=MemoryRunId("run-lod"), owner_id=owner),
            reconstructor=spy,
        )
        await spy_service.apply(
            MemoryMutationBatch(writes=_unique_traces(owner, 4))
        )
        await spy_service.recall(
            replace(request, deterministic_reconstruction=deterministic)
        )
        assert spy.calls == expected_calls


@pytest.mark.asyncio
async def test_lower_tiers_downgrade_llm_assisted_sleep_consolidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import agents.cognition.consolidation as consolidation_module

    observed: list[tuple[str, bool]] = []
    original = consolidation_module.orchestrate_offline_consolidation

    from typing import Any

    def _spy(**kwargs: Any) -> object:
        observed.append(
            (str(kwargs["mode"]), bool(kwargs["policy"].allow_provider))
        )
        return original(**kwargs)

    monkeypatch.setattr(
        consolidation_module, "orchestrate_offline_consolidation", _spy
    )
    loop = build_cognitive_loop(
        CognitionLoopConfig(
            consolidation_mode=CognitionConsolidationMode.LLM_ASSISTED
        )
    )
    for directive, expected in (
        (None, ("llm_assisted", True)),
        (
            CognitiveFidelityDirective(CognitiveFidelityLevel.LOW, True),
            ("deterministic", False),
        ),
    ):
        observed.clear()
        loop_input = replace(
            build_loop_input(build_observation()), fidelity_directive=directive
        )
        proposal = await loop.prepare(
            loop_input, invocation_id=f"sleep-{expected[0]}"
        )
        plan = await loop._plan_sleep_consolidation(
            proposal=proposal, command=Sleep(), updates=()
        )
        assert plan is not None
        assert observed
        assert all(item == expected for item in observed)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    (
        MemoryMode.REFERENCE,
        MemoryMode.RECONSTRUCTIVE,
        MemoryMode.RECONSTRUCTIVE_V2,
    ),
)
async def test_runner_retriever_modes_apply_the_low_recall_cap(
    mode: MemoryMode,
) -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 5)))
    retriever = _memory_retriever_for(
        mode,
        memory_service=service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-mode",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(),
        destination_memory_limit=2,
        destination_hop_limit=1,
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", (MemoryMode.REFERENCE, MemoryMode.RECONSTRUCTIVE_V2)
)
async def test_no_local_hits_opens_one_destination_slot(
    mode: MemoryMode,
) -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(
        MemoryMutationBatch(writes=_unique_traces(owner, 3, location="loc-2"))
    )
    retriever = _memory_retriever_for(
        mode,
        memory_service=service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-no-local",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(),
        destination_memory_limit=2,
        destination_hop_limit=1,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.LOW, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert [request.limit for request in service.retrieve_requests] == [1, 1]
    assert len(result.memory_ids) <= 1


@pytest.mark.asyncio
async def test_native_request_bound_wins_below_the_medium_cap() -> None:
    owner = AgentId("agent-1")
    observation = _observation()
    service = _scoped_service(owner, ())
    await service.apply(MemoryMutationBatch(writes=_unique_traces(owner, 6)))
    retriever = ScopedMemoryRetriever(
        service,
        scoring_policy=MemoryScoringPolicy(
            policy_id="lod-native-bound",
            version="1",
            weights=MemoryScoreWeights(recency=1.0),
        ),
        reconstruction_policy=_policy(),
        limit=2,
    )
    loop_input, perception, _, _, _ = _loop_parts(observation, owner)
    loop_input = replace(
        loop_input,
        fidelity_directive=CognitiveFidelityDirective(
            CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
        ),
    )
    result = await retriever.retrieve(loop_input, perception)
    assert service.retrieve_requests[0].limit == 2
    assert len(result.memory_ids) <= 2


@pytest.mark.asyncio
async def test_low_tier_cannot_enable_native_disabled_stages() -> None:
    passthrough = build_cognitive_loop(
        CognitionLoopConfig(theory_of_mind_mode=CognitionTheoryOfMindMode.PASSTHROUGH)
    )
    result = await passthrough.run(
        replace(
            build_loop_input(_tom_observation(2), owner="agent-alice"),
            fidelity_directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.LOW, expanded_pass_due=True
            ),
        ),
        invocation_id="tom-native-off",
    )
    assert result.theory_of_mind is None

    disabled = build_cognitive_loop(
        CognitionLoopConfig(reflection_mode=CognitionReflectionMode.DISABLED)
    )
    proposal = await disabled.prepare(
        build_loop_input(build_observation()), invocation_id="reflection-native-off"
    )
    assert (
        await disabled._plan_reflection(
            proposal=replace(
                proposal,
                loop_input=replace(
                    proposal.loop_input,
                    fidelity_directive=CognitiveFidelityDirective(
                        CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
                    ),
                ),
            ),
            updates=(),
            consolidation=None,
            reflection_cursor=None,
            decision_journal=None,
        )
        is None
    )


def test_prospective_policy_caps_and_suppression() -> None:
    from agents.cognition.prospective import ProspectivePolicy
    from tests.unit.test_cognitive_loop import _loop

    native = ProspectivePolicy(
        max_branches=8, max_depth=4, horizon=4, max_llm_calls=2, max_tokens=64
    )
    loop = _loop(prospective_policy=native)
    low_due = cast(
        ProspectivePolicy | None,
        loop._effective_prospective_policy(
            None,
            directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.LOW, expanded_pass_due=True
            ),
        ),
    )
    assert low_due is not None
    assert low_due.max_branches == 2
    assert low_due.max_depth == 1
    assert low_due.horizon == 1
    assert low_due.max_llm_calls == 0
    assert low_due.max_tokens == 0
    medium_due = cast(
        ProspectivePolicy | None,
        loop._effective_prospective_policy(
            None,
            directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
            ),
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


def _tom_observation(tick: int) -> Observation:
    return _watch(
        tick=tick,
        occurrences=(
            _occurrence("eat", tick=tick, actor="body-bob", event="e-b"),
            _occurrence("eat", tick=tick, actor="body-carol", event="e-c"),
            _occurrence("eat", tick=tick, actor="body-dave", event="e-d"),
        ),
        bodies=("body-bob", "body-carol", "body-dave"),
    )


def _subjects(model: object) -> set[str]:
    return {
        hypothesis.subject_id.value
        for hypothesis in getattr(model, "hypotheses", ())
        if hypothesis.subject_id is not None
    }


@pytest.mark.asyncio
async def test_medium_due_admits_two_tom_subjects_and_holds_epistemic_state() -> None:
    loop = build_cognitive_loop(
        CognitionLoopConfig(theory_of_mind_mode=CognitionTheoryOfMindMode.ENABLED)
    )
    base_input = build_loop_input(_tom_observation(2), owner="agent-alice")

    high = await loop.run(
        replace(
            base_input,
            fidelity_directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.HIGH, expanded_pass_due=True
            ),
        ),
        invocation_id="tom-high",
    )
    assert _subjects(high.theory_of_mind) == {
        "body-bob",
        "body-carol",
        "body-dave",
    }
    high_tom = high.theory_of_mind
    assert isinstance(high_tom, TheoryOfMind)
    assert high_tom.attributions

    medium = await loop.run(
        replace(
            base_input,
            fidelity_directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.MEDIUM, expanded_pass_due=True
            ),
        ),
        invocation_id="tom-medium",
    )
    assert _subjects(medium.theory_of_mind) == {"body-bob", "body-carol"}
    medium_tom = medium.theory_of_mind
    assert isinstance(medium_tom, TheoryOfMind)
    assert medium_tom.attributions == ()

    between = await loop.run(
        replace(
            base_input,
            fidelity_directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.MEDIUM, expanded_pass_due=False
            ),
        ),
        invocation_id="tom-between",
    )
    assert between.theory_of_mind is None

    low = await loop.run(
        replace(
            base_input,
            fidelity_directive=CognitiveFidelityDirective(
                CognitiveFidelityLevel.LOW, expanded_pass_due=True
            ),
        ),
        invocation_id="tom-low",
    )
    assert low.theory_of_mind is None


@pytest.mark.asyncio
async def test_suppressed_ticks_skip_reflection_before_trigger_work(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR, logger="agents.cognition.reflection")
    loop = build_cognitive_loop(
        CognitionLoopConfig(
            reflection_mode=CognitionReflectionMode.DETERMINISTIC
        )
    )
    proposal = await loop.prepare(
        build_loop_input(build_observation()), invocation_id="reflection-gate"
    )
    # A missing snapshot makes the entered reflection pipeline log a stable
    # abort reason, so a suppressed tick is distinguishable from an entered one.
    stripped = replace(
        proposal,
        loop_input=replace(proposal.loop_input, snapshot=None),
    )

    def _entered() -> bool:
        return any(
            "reason_code=snapshot_missing" in record.getMessage()
            for record in caplog.records
        )

    caplog.clear()
    assert (
        await loop._plan_reflection(
            proposal=stripped,
            updates=(),
            consolidation=None,
            reflection_cursor=None,
            decision_journal=None,
        )
        is None
    )
    assert _entered()

    for directive in (
        CognitiveFidelityDirective(CognitiveFidelityLevel.LOW, True),
        CognitiveFidelityDirective(CognitiveFidelityLevel.MEDIUM, False),
    ):
        caplog.clear()
        suppressed = replace(
            stripped,
            loop_input=replace(
                stripped.loop_input, fidelity_directive=directive
            ),
        )
        assert (
            await loop._plan_reflection(
                proposal=suppressed,
                updates=(),
                consolidation=None,
                reflection_cursor=None,
                decision_journal=None,
            )
            is None
        )
        assert not _entered()
